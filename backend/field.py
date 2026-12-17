"""Site-scoped dispatch and provisional cloud payroll. No writeback to XData or Excel."""

import hashlib
import json
import re
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from .core import audit, ctx, fail, now, notify, one, rows, require, setting, today
from .field_roster import directory, key, attendance, sync_source
from .cloud_metrics import bounds, facts, metrics, profiles
from .xdata_client import Problem
from .pay_service import rule_for
from .pay_rules import amount, calculate, shift_kind, weekend
from .people import provision

router = APIRouter(prefix="/field")
WINDOWS = {"早班": (510, 750), "中班": (750, 1050), "晚班": (1050, 1350)}
SWITCH = "2026-12-09"


def roster(c):
    members = directory(c)
    if not members:
        fail("尚未关联现场名单", 404)
    return members


def links(c):
    return {
        r["account"]: r
        for r in rows(
            c,
            """select l.account,u.id,u.username,u.name from field_links l join users u
        on u.site_id=l.site_id and u.id=l.user_id where l.site_id=? and u.role='student' and u.qualified=1
        and u.status in ('正式采集','机动人员')""",
            (c.site,),
        )
    }


def own(c, members):
    return next(
        (
            k
            for k, v in links(c).items()
            if v["id"] == c.uid
            and k in members
            and members[k]["group"] == "active"
            and members[k]["name"] == v["name"].strip()
        ),
        None,
    )


def my_week(c, week):
    if not setting(c, "field_roster") or c.role != "student":
        return []
    members = roster(c)
    account = own(c, members)
    if not account:
        return []
    plan = members[account]["plan"]
    return [dict(day=d, slots=plan[d]) for d in week if plan.get(d)]


@router.get("/profile/{uid}")
def linked_profile(
    uid: int, start: date | None = None, end: date | None = None, c=Depends(ctx)
):
    return profiles(c, start, end, uid)


class ProfileNote(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    account: str
    name: str
    body: str = Field(max_length=1000)
    revision: int = Field(ge=0)


@router.post("/note")
def save_note(data: ProfileNote, c=Depends(ctx)):
    require(c, "people")
    require(c, "xdata")
    if c.role == "student":
        fail("仅人员管理端可修改备注", 403)
    account = key(data.account)
    person = roster(c).get(account)
    if not person or person["name"] != data.name:
        fail("名单有变化，请刷新后核对人员", 409)
    scope = (c.site, setting(c, "cloud_scene"), account, person["name"])
    row = one(
        c,
        "select revision from field_notes where site_id=? and scene=? and account=? and name=?",
        scope,
    )
    if data.revision != (row["revision"] if row else 0):
        fail("备注已被其他人修改，请复制当前内容后刷新核对", 409)
    stamp = now()
    rev = data.revision + 1
    c.db.execute(
        """insert into field_notes(site_id,scene,account,name,body,revision,actor,stamp)
      values(?,?,?,?,?,?,?,?) on conflict(site_id,scene,account,name) do update set
      body=excluded.body,revision=excluded.revision,actor=excluded.actor,stamp=excluded.stamp""",
        (*scope, data.body, rev, c.uid, stamp),
    )
    audit(c, "修改档案备注", account)
    return dict(body=data.body, revision=rev, stamp=stamp)


class Binding(BaseModel):
    account: str
    uid: int | None = None
    password: SecretStr | None = None
    unlink: bool = False


@router.post("/binding")
def bind(body: Binding, c=Depends(ctx)):
    if c.role != "admin":
        fail("仅系统管理员可绑定登录账号", 403)
    account = key(body.account)
    p = roster(c).get(account)
    if not p or p["group"] != "active":
        fail("只允许绑定在岗采集员")
    if body.unlink:
        c.db.execute(
            "delete from field_links where site_id=? and account=? and user_id=?",
            (c.site, account, body.uid),
        )
        audit(c, "解除现场账号绑定", account)
        return {"ok": True}
    uid = body.uid
    if body.password:
        uid = provision(
            dict(
                username=p["account"],
                name=p["name"],
                password=body.password.get_secret_value(),
                role="student",
                reason="现场管理员确认在岗并开通选班",
            ),
            c,
        )["id"]
    student = one(
        c,
        """select id,name from users where site_id=? and id=? and role='student'
              and qualified=1 and status in ('正式采集','机动人员')""",
        (c.site, uid),
    )
    if not student or student["name"].strip() != p["name"]:
        fail("请选择姓名一致、已验收的采集员账号")
    c.db.execute("insert into field_links values(?,?,?)", (c.site, account, uid))
    audit(c, "绑定现场账号", f"{account}/{uid}")
    return {"ok": True}


def revision(person, day):
    data = [person["plan"].get(day, []), person["edits"].get(day), person["group"]]
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def locked(c, uid, day):
    return bool(
        uid
        and one(
            c,
            "select id from payroll where site_id=? and user_id=? and day=? and status in ('已确认','已结算')",
            (c.site, uid, day),
        )
    )


@router.get("/day")
def board(day: date, c=Depends(ctx)):
    require(c, "plan", "pay")
    members = roster(c)
    d = day.isoformat()
    bound = links(c)
    intents = defaultdict(list)
    for s in rows(
        c,
        "select user_id,start,end,temporary,preferred,double_ok from availability where site_id=? and day=? order by start",
        (c.site, d),
    ):
        intents[s.pop("user_id")].append(s)
    result = []
    for account, p in members.items():
        link = bound.get(account, {})
        uid = link.get("id")
        edit = p["edits"].get(d, {})
        editable = (
            c.can("plan")
            and p["group"] in ("active", "management")
            and not locked(c, uid, d)
        )
        result.append(
            dict(
                account=p["account"],
                name=p["name"],
                group=p["group"],
                editable=editable,
                intents=intents[uid] if c.can("plan") else [],
                slots=p["plan"].get(d, []),
                linked=bool(uid),
                link=link if c.role == "admin" and uid else None,
                rev=revision(p, d),
                manual=edit.get("manual", False),
                stamp=edit.get("stamp"),
            )
        )
    available = (
        rows(
            c,
            """select id,username,name from users where site_id=? and role='student' and qualified=1
          and status in ('正式采集','机动人员') and id not in (select user_id from field_links)""",
            (c.site,),
        )
        if c.role == "admin"
        else []
    )
    active_names = {p["name"] for p in members.values() if p["group"] == "active"}
    return dict(
        day=d,
        people=result,
        accounts=[a for a in available if a["name"].strip() in active_names],
        canEdit=c.can("plan"),
        canBind=c.role == "admin",
    )


@router.post("/sync")
def sync(c=Depends(ctx)):
    if c.role != "admin":
        fail("仅系统管理员可同步源排班表", 403)
    return sync_source(c)


@router.get("/history")
def history(c=Depends(ctx)):
    require(c, "plan", "pay")
    cfg = setting(c, "field_roster", {})
    members = roster(c)
    result = []
    for p in members.values():
        for d in sorted(p["plan"].keys() | p["edits"].keys()):
            slots = p["plan"].get(d, [])
            edit = p["edits"].get(d, {})
            if not slots and not edit.get("manual"):
                continue
            result.append(
                dict(
                    day=d,
                    name=p["name"],
                    account=p["account"],
                    slots=slots,
                    minutes=attendance(slots)[0],
                    origin="现场修改"
                    if edit.get("manual")
                    else slots[0].get("origin", "排班表"),
                    stamp=edit.get("stamp"),
                )
            )
    return dict(
        items=sorted(result, key=lambda r: r["day"], reverse=True),
        synced=cfg.get("synced"),
        version=cfg.get("snapshot"),
        stops=cfg.get("stops", []),
        people=len(members),
        canSync=c.role == "admin",
    )


class Segment(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    shift: Literal["", "原班", "早班", "中班", "晚班"] = ""
    action: Literal["整班", "临时班", "待核", "排除"]
    period: str = Field("", max_length=16)
    minutes: str = Field("", max_length=4)
    rate: Literal["", "工作日", "周末及节假日"] = ""
    planned: str = Field("", max_length=16)


class Edit(BaseModel):
    account: str
    day: date
    rev: str
    slots: list[Segment] | None = Field(default=None, max_length=8)
    restore: bool = False


def interval(value):
    match = re.fullmatch(
        r"(\d{1,2}):([0-5]\d)[-–](\d{1,2}):([0-5]\d)",
        value.replace("：", ":").replace(" ", ""),
    )
    if not match:
        fail("时间段请填写 08:30-12:30")
    a, b, x, y = map(int, match.groups())
    if not a * 60 + b < x * 60 + y <= 1440:
        fail("结束时间须晚于开始时间，且在同一天")
    return a * 60 + b, x * 60 + y


def validate(d, slots):
    if len({s["rate"] for s in slots if s["rate"]}) > 1:
        fail("同一天请使用相同的计薪日")
    planned, actual = [], []
    for s in slots:
        shift = s["shift"]
        if shift and shift not in (["原班"] if d < SWITCH else WINDOWS):
            fail("班次与当天制度不符")
        if d >= SWITCH and s["action"] == "整班" and not shift:
            fail("整班需要选择早、中或晚班")
        if s["period"] and s["minutes"]:
            fail("到场时间段和分钟数只能填一项")
        bounds = WINDOWS.get(shift, (0, 1440))
        if s["minutes"] and (
            not s["minutes"].isdecimal()
            or not 0 < int(s["minutes"]) <= bounds[1] - bounds[0]
        ):
            fail("到场分钟数不符合班次范围")
        for field, spans in (("period", actual), ("planned", planned)):
            if s.get(field):
                start, end = interval(s[field])
                if start < bounds[0] or end > bounds[1]:
                    fail("时间超出所选班次，请核对或拆段")
                if any(a < end and b > start for a, b in spans):
                    fail("同一天的班次不能重叠")
                spans.append((start, end))
    if len(slots) > 1 and any(s["minutes"] for s in slots):
        fail("同日多段需填写具体到场时间段，避免重复统计")
    if d >= SWITCH:
        shifts = [s["shift"] for s in slots if s["shift"] and s["action"] != "排除"]
        if len(set(shifts)) != len(shifts):
            fail("同一班次请合并填写")


@router.post("/day")
def edit(body: Edit, c=Depends(ctx)):
    require(c, "plan")
    account = key(body.account)
    p = roster(c).get(account)
    d = body.day.isoformat()
    uid = links(c).get(account, {}).get("id")
    if not p or p["group"] not in ("active", "management") or locked(c, uid, d):
        fail("不在可排班名单内或工资已锁定", 403)
    if body.rev != revision(p, d):
        fail("其他人已修改当日排班，请刷新后重试", 409)
    payload = None
    if not body.restore:
        if body.slots is None:
            fail("请提交班次")
        slots = [s.model_dump() for s in body.slots]
        validate(d, slots)
        if d > today() and any(s["period"] or s["minutes"] for s in slots):
            fail("未来班次请只填计划时间，到场后再登记实际时长")
        payload = json.dumps(slots, ensure_ascii=False)
    c.db.execute(
        "insert into field_edits(site_id,account,day,segments,actor,stamp) values(?,?,?,?,?,?)",
        (c.site, account, d, payload, c.uid, now()),
    )
    audit(c, "恢复表内排班" if body.restore else "调整现场班型", f"{d}/{account}")
    if uid:
        notify(c, uid, d + " 现场班次有更新，请在排班页核对")
    return {"ok": True}


def price(c, day, p, slots, items, covered):
    t = metrics(items, covered and bool(items))
    special = {s["rate"] for s in slots if s["rate"]}
    version, rule = rule_for(c, day)
    holiday = (
        next(iter(special)) != "工作日" if len(special) == 1 else weekend(day, rule)
    )
    full = [
        s["shift"] or ("原班" if day < SWITCH else "")
        for s in slots
        if s["action"] == "整班"
    ]
    kind = shift_kind(full + ["临时班" for s in slots if s["action"] == "临时班"])
    row = dict(
        day=day,
        account=p["account"],
        name=p["name"],
        version=version,
        holiday=holiday,
        slots=slots,
        minutes=attendance(slots)[0],
        uploaded=t["uploaded"],
        strict=t["strict"],
        pending=t["pending"],
        batch=items[0]["batch"] if items else None,
        pay=None,
        scope=p["payScope"],
    )
    if p["payScope"] != "计入":
        status = "名单不计薪" if p["payScope"] == "不计入" else "资格待确认"
    elif not slots:
        status = "缺排班"
    elif all(s["action"] == "排除" for s in slots):
        status = "班次排除"
    elif (
        len(special) > 1
        or not kind
        or any(s["action"] not in ("整班", "临时班") for s in slots)
        or any(k not in (("原班",) if day < SWITCH else WINDOWS) for k in full)
    ):
        status = "班型待核"
    elif len(slots) > 1 and (not row["minutes"] or not all(s["period"] for s in slots)):
        status = "时段待核"
    elif not items:
        status = "无采集记录" if covered else "未同步"
    elif t["missing"] or any(
        t[k] is None for k in ("uploadedMs", "strictMs", "ignoredMs")
    ):
        status = "时长缺失"
    else:
        try:
            row["pay"] = calculate(
                rule,
                kind,
                holiday,
                *(
                    Decimal(t[k]) / 3600000
                    for k in ("uploadedMs", "strictMs", "ignoredMs")
                ),
                allowance_minutes=row["minutes"],
            )
            status = "暂算待审" if t["pending"] else "已审试算"
        except ValueError:
            status = "时长待核"
    row["status"] = status
    return row


def wage_summary(entries):
    paid = [r for r in entries if r["pay"]]
    timed = [r for r in paid if r["minutes"]]
    minutes = sum(r["minutes"] for r in timed)

    def total(rows):
        return sum(Decimal(r["pay"]["total"]) for r in rows)

    return dict(
        total=amount(total(paid)) if paid else None,
        hourly=amount(total(timed) * 60 / minutes) if minutes else None,
        paidDays=len(paid),
        pendingDays=sum(bool(r["pending"]) for r in paid),
        timedDays=len(timed),
        timedMinutes=minutes,
        unpaidDays=sum(
            r["pay"] is None and r["status"] not in ("班次排除", "名单不计薪")
            for r in entries
        ),
    )


def field_window(scene, members):
    start, end = map(date.fromisoformat, bounds(scene))
    current = today()
    previous = [
        date.fromisoformat(d)
        for p in members.values()
        for d, slots in p["plan"].items()
        if slots and d <= current
    ]
    if previous:
        end = max(end, max(previous))
        start = max(min(start, min(previous)), end - timedelta(days=365))
    return start, end


@router.get("/wages")
def wages(
    start: date | None = None,
    end: date | None = None,
    c=Depends(ctx),
    reports: bool = False,
):
    full = c.can("pay") and c.role != "student"
    if reports and not full:
        fail("薪资周报和成本分析仅限工资权限", 403)
    analysis = (
        not full and c.can("analytics") and c.can("xdata") and c.role != "student"
    )
    if not (full or analysis or c.role == "student"):
        fail("没有现场工资查看权限", 403)
    members = roster(c)
    if not full and not analysis:
        identity = own(c, members)
        if not identity:
            return dict(mode="unbound")
        members = {identity: members[identity]}
    scene = setting(c, "cloud_scene")
    try:
        if not start and not end:
            start, end = field_window(scene, members)
        if not start or not end or not 0 <= (end - start).days < 366:
            fail("请选择 1 至 366 天")
        first, last = start.isoformat(), end.isoformat()
        days, _, records = facts(scene, first, last, members)
    except Problem as exc:
        fail(str(exc), 503)
    groups = defaultdict(list)
    for r in records:
        groups[r["account"], r["day"]].append(r)
    for account, p in members.items():
        for d, slots in p["plan"].items():
            if first <= d <= last and slots:
                groups.setdefault((account, d), [])
    entries = []
    for (account, d), items in sorted(
        groups.items(), key=lambda x: x[0][1], reverse=True
    ):
        person = members[account]
        slots = person["plan"].get(d, [])
        if analysis:
            t = metrics(items, bool(items))
            entries.append(
                dict(
                    day=d,
                    account=person["account"],
                    name=person["name"],
                    minutes=attendance(slots)[0],
                    uploaded=t["uploaded"],
                    strict=t["strict"],
                    pending=t["pending"],
                )
            )
        else:
            entries.append(price(c, d, person, slots, items, d in days))
    report_data = None
    if reports:
        from .field_reports import build

        report_data = build(
            c,
            start,
            end,
            days,
            entries,
            records,
            setting(c, "field_roster").get("stops", []),
        )
    return dict(
        reports=report_data,
        mode="finance" if full else "analysis" if analysis else "personal",
        coverage=dict(first=min(days, default=None), last=max(days, default=None)),
        start=first,
        end=last,
        covered=len(days),
        entries=entries,
        canEdit=full and c.can("plan"),
        site=setting(c, "field_roster")["site"],
    )
