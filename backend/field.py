"""Site-scoped dispatch and provisional cloud payroll. No writeback to XData or Excel."""

import hashlib
import json
import os
import re
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, UploadFile
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from .core import audit, ctx, fail, now, notify, one, rows, require, setting, today
from .field_roster import directory, key, attendance, sync_source
from .cloud_metrics import bounds, facts, metrics, profiles
from .xdata_client import Problem
from .pay_service import rule_for
from .pay_rules import amount, calculate, shift_kind, weekend
from .people import provision
from .downtime import device_windows
from .coverage import SWITCH, WINDOWS, coverage

router = APIRouter(prefix="/field")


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
    if not c.can("manage"):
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
    if not c.can("manage"):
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


def revision(person, day, uid, intents):
    data = [
        person["name"],
        person["plan"].get(day, []),
        person["edits"].get(day),
        person["group"],
        uid,
        intents,
    ]
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def _applications_by_day(c, first, last):
    result = defaultdict(lambda: defaultdict(list))
    for item in rows(
        c,
        """select day,user_id,start,end,temporary,preferred,double_ok from availability
                    where site_id=? and day between ? and ? order by day,start""",
        (c.site, first, last),
    ):
        result[item.pop("day")][item.pop("user_id")].append(item)
    return result


def applications(c, day):
    return _applications_by_day(c, day, day)[day]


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
def board(
    day: date,
    c=Depends(ctx),
    include_week: bool = False,
    include_capacity: bool = False,
):
    from .plan import days, rolling_dates

    require(c, "plan_read", "plan", "pay")
    members = roster(c)
    d = day.isoformat()
    bound = links(c)
    try:
        week = days(day) if include_week else [d]
    except OverflowError:
        fail("所选日期无法显示完整的一周")
    intents_by_day = _applications_by_day(c, week[0], week[-1])
    intents = intents_by_day[d]
    show_intents = c.can("plan") or c.can("plan_read")
    stops = setting(c, "field_roster", {}).get("stops", [])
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
                intents=intents[uid] if show_intents else [],
                slots=p["plan"].get(d, []),
                linked=bool(uid),
                link=link if c.can("manage") and uid else None,
                rev=revision(p, d, uid, intents[uid]),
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
        if c.can("manage")
        else []
    )
    active_names = {p["name"] for p in members.values() if p["group"] == "active"}
    active = [
        (p, bound.get(k, {}).get("id"))
        for k, p in members.items()
        if p["group"] == "active"
    ]
    dates = rolling_dates()
    submitted = defaultdict(set)
    for row in rows(
        c,
        "select distinct day,user_id from availability where site_id=? and day between ? and ?",
        (c.site, dates[0], dates[-1]),
    ):
        submitted[row["day"]].add(row["user_id"])
    response = dict(
        day=d,
        upcoming=[
            dict(
                day=date,
                applied=sum(uid in submitted[date] for _, uid in active),
                assigned=sum(
                    any(
                        s["action"] in ("整班", "临时班")
                        for s in person["plan"].get(date, [])
                    )
                    for person, _ in active
                ),
            )
            for date in dates
        ],
        people=result,
        accounts=[a for a in available if a["name"].strip() in active_names],
        canEdit=c.can("plan"),
        canBind=c.can("manage"),
        stopped=d in stops,
    )
    if include_week:
        if include_capacity:
            devices = device_catalog(c, members)
            down = device_windows(c, devices, week)
        response["week"] = []
        for date_key in week:
            entries = []
            for account, person in members.items():
                uid = bound.get(account, {}).get("id")
                slots = person["plan"].get(date_key, [])
                requests = intents_by_day[date_key].get(uid, []) if show_intents else []
                if slots or requests:
                    entries.append(
                        dict(account=person["account"], slots=slots, intents=requests)
                    )
            item = dict(day=date_key, stopped=date_key in stops, entries=entries)
            if include_capacity:
                item["coverage"] = coverage(
                    date_key, entries, devices, down[date_key], item["stopped"]
                )
            response["week"].append(item)
    return response


@router.post("/sync")
def sync(c=Depends(ctx), file: UploadFile | None = None):
    if not c.can("manage"):
        fail("仅原始 admin 可同步源排班表", 403)
    if os.getenv("RAILWAY_PUBLIC_DOMAIN") and file is None:
        fail("请先选择要同步的 .xlsx 排班表")
    return sync_source(c, file)


@router.get("/history")
def history(c=Depends(ctx)):
    require(c, "plan_read", "plan", "pay")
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
        canSync=c.can("manage"),
        uploadRequired=bool(os.getenv("RAILWAY_PUBLIC_DOMAIN")),
    )


class Segment(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    mode: Literal["采集", "培训"] = "采集"
    shift: Literal["", "原班", "早班", "中班", "晚班"] = ""
    action: Literal["整班", "临时班", "待核", "排除"]
    period: str = Field("", max_length=16)
    minutes: str = Field("", max_length=4)
    rate: Literal["", "工作日", "周末及节假日"] = ""
    planned: str = Field("", max_length=16)
    device_id: str = Field("", max_length=256)
    task_id: str = Field("", max_length=256)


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
    busy = []
    for s in slots:
        shift = s["shift"]
        if s["action"] != "排除":
            spans = [interval(t) for t in (s.get("planned"), s.get("period")) if t]
            if not spans and s["action"] == "整班" and d >= SWITCH and shift in WINDOWS:
                spans = [WINDOWS[shift]]
            if any(a < y and b > x for a, b in spans for x, y in busy):
                fail("同一人的培训、采集或到场时间不能重叠")
            busy.extend(spans)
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


def device_catalog(c, members):
    """One catalog for device management and field scheduling."""
    from .workbench import scene_id

    scene = scene_id(c)
    try:
        _, names, _ = facts(scene, *bounds(scene), members)
    except Problem as exc:
        fail(str(exc), 503)
    devices = {
        str(uid): dict(id=str(uid), name=name, fault=False, status="运行")
        for uid, name in names["device_id"].items()
        if uid and uid != "unassigned"
    }
    # Coalesce matching local inventory names with cloud IDs (including replacement clients).
    for device in rows(
        c, "select id,name,status from devices where site_id=?", (c.site,)
    ):
        matching = [
            item
            for item in devices.values()
            if key(item["name"]) == key(device["name"])
        ]
        if not matching:
            uid = "local:" + str(device["id"])
            devices[uid] = dict(id=uid, name=device["name"])
            matching = [devices[uid]]
        for item in matching:
            item.update(
                local=device["id"],
                fault=device["status"] == "故障",
                status=device["status"],
            )
    # A confirmed client replacement keeps its physical seat and both raw identities.
    transitions = setting(c, "station_replacements", {}).get(str(scene), [])
    for change in transitions:
        old, new, date_key = change["old"], change["new"], change["day"]
        labels = {old, new}
        for uid, item in devices.items():
            if uid not in labels:
                continue
            item["station"] = new
            if uid == old:
                item["activeUntil"] = date_key
            else:
                item["activeFrom"] = date_key
    from .equipment import apply_commission_dates

    apply_commission_dates(c, devices)
    return devices


def resources(c, members):
    from .workbench import catalog

    devices = device_catalog(c, members)
    days, groups = catalog(c)
    tasks = {
        str(v["id"]): dict(
            id=str(v["id"]),
            name=v["name"],
            title=g["title"],
            scenario=g["scenario"],
            remainingMs=g["remainingMs"],
            capped=g["capped"],
            missing=g["missing"],
        )
        for g in groups.values()
        for v in g["variants"]
    }
    return dict(devices=devices, tasks=tasks, updated=max(days))


@router.get("/resources")
def resource_choices(c=Depends(ctx), day: date | None = None):
    require(c, "plan_read", "plan")
    result = resources(c, roster(c))
    if day:
        d = day.isoformat()
        result["unavailable"] = device_windows(c, result["devices"], [d])[d]
    return result


def assign_resources(c, members, account, d, slots, available=None, original_plan=None):
    """Each physical station is exclusive unless all overlapping bookings are training."""
    previous = (
        members[account]["plan"].get(d, []) if original_plan is None else original_plan
    )
    old_unassigned = (
        sum(not s.get("device_id") and s.get("mode") != "培训" for s in previous)
        if d < today()
        else 0
    )
    occupied = defaultdict(list)
    changes = setting(c, "station_replacements", {}).get(
        str(setting(c, "cloud_scene")), []
    )
    stations = {uid: key(r["new"]) for r in changes for uid in (r["old"], r["new"])}
    others = []
    for other, person in members.items():
        if other == account:
            continue
        assignments = person["plan"].get(d, [])
        others.append(dict(account=other, slots=assignments))
        for s in assignments:
            if s.get("device_id") and s["action"] != "排除":
                name = stations.get(s["device_id"], key(s["device_name"]))
                for value in {s.get("planned"), s.get("period")}:
                    if value:
                        occupied[name].append(
                            (*interval(value), person["name"], s.get("mode") == "培训")
                        )
    down = None
    for slot in slots:
        if slot["action"] == "排除":
            slot.update(device_id="", task_id="")
            continue
        did, tid = slot["device_id"], slot["task_id"]
        training = slot.get("mode") == "培训"
        if not did and not tid and training:
            pending = next(
                (
                    s
                    for s in previous
                    if s.get("training_group")
                    and not s.get("device_id")
                    and s.get("mode") == "培训"
                    and (s.get("planned") or s.get("period"))
                    == (slot["planned"] or slot["period"])
                ),
                None,
            )
            if pending and slot["action"] in ("临时班", "整班"):
                slot["training_group"] = pending["training_group"]
                continue
        if not did and not tid and not training and old_unassigned:
            old_unassigned -= 1
            continue
        if not did or (not tid and not training):
            fail(
                "培训请选择设备号"
                if training
                else "每段排班都要选择具体设备号和采集任务"
            )
        if not slot["planned"]:
            fail("请填写计划时间段，供系统检查设备冲突")
        if slot["action"] == "待核":
            fail("请明确选择整班或临时班")
        original = next(
            (
                s
                for s in previous
                if s.get("device_id") == did
                and s.get("task_id", "") == tid
                and s.get("mode", "采集") == slot.get("mode", "采集")
                and s.get("planned") == slot["planned"]
                and s["shift"] == slot["shift"]
                and s["action"] != "排除"
            ),
            None,
        )
        if original:
            slot.update(
                {
                    k: original.get(k, "")
                    for k in ("device_name", "task_name", "task_title")
                }
            )
        else:
            if d in setting(c, "field_roster", {}).get("stops", []):
                fail("停产日不可安排采集班次")
            if available is None:
                available = resources(c, members)
            if down is None:
                down = device_windows(c, available["devices"], [d])[d]
            device = available["devices"].get(did)
            task = available["tasks"].get(tid)
            if not device or (tid and not task):
                fail("任务或设备不在现场可选范围内，请刷新后重选")
            if task and (task["capped"] or task["missing"]):
                fail("同类任务有效时长已达 10 小时或数据未核全，请改派其他任务", 409)
            a, b = interval(slot["planned"])
            if device["fault"] or any(x < b and y > a for x, y in down[did]):
                fail("该设备在所选时段停机、维护或备用，请更换设备或时间", 409)
            slot.update(
                device_name=device["name"],
                task_name=task["name"] if task else "",
                task_title=task["title"] if task else "",
            )
            # Recompute with the proposed slot. A trainee can join an occupied training
            # station even when all other workstations are already in use.
            spans = coverage(
                d,
                [*others, dict(account=account, slots=[slot])],
                available["devices"],
                down,
            )["spans"]
            if any(
                s["used"] > s["capacity"] and a < s["end"] and b > s["start"]
                for s in spans
            ):
                fail("所选时段可用设备不足，请按空缺时间安排", 409)
        device_key = stations.get(did, key(slot["device_name"]))
        for value in {slot["planned"], slot["period"]}:
            if not value:
                continue
            a, b = interval(value)
            for start, end, name, shared in occupied[device_key]:
                if a < end and b > start and not (training and shared):
                    fail(
                        f"{slot['device_name']} 在所选时段已安排 {name}，仅培训可与培训共用设备",
                        409,
                    )


def check_edit(c, members, account, d, rev, bound, requests):
    p = members.get(account)
    uid = bound.get(account, {}).get("id")
    if not p or p["group"] not in ("active", "management") or locked(c, uid, d):
        fail("不在可排班名单内或工资已锁定", 403)
    if rev != revision(p, d, uid, requests[uid]):
        fail("排班或申请已变化，请刷新后重新核对", 409)
    return uid


def record_day(c, account, d, slots, uid, action):
    payload = json.dumps(slots, ensure_ascii=False) if slots is not None else None
    c.db.execute(
        "insert into field_edits(site_id,account,day,segments,actor,stamp) values(?,?,?,?,?,?)",
        (c.site, account, d, payload, c.uid, now()),
    )
    audit(c, action, f"{d}/{account}")
    if uid:
        changes = [
            " · ".join(
                filter(
                    None,
                    [
                        "培训" if s.get("mode") == "培训" else "",
                        s["shift"],
                        s.get("planned") or s.get("period"),
                        s.get("device_name"),
                        s.get("task_name"),
                    ],
                )
            )
            for s in slots or []
            if s["action"] != "排除"
        ]
        notify(c, uid, d + " 现场班次有更新，请在排班页核对 " + "，".join(changes))


@router.post("/day")
def edit(body: Edit, c=Depends(ctx)):
    require(c, "plan")
    account = key(body.account)
    members = roster(c)
    d = body.day.isoformat()
    uid = check_edit(c, members, account, d, body.rev, links(c), applications(c, d))
    slots = None
    if not body.restore:
        if body.slots is None:
            fail("请提交班次")
        slots = [s.model_dump() for s in body.slots]
        validate(d, slots)
        if d > today() and any(s["period"] or s["minutes"] for s in slots):
            fail("未来班次请只填计划时间，到场后再登记实际时长")
        assign_resources(c, members, account, d, slots)
    record_day(
        c, account, d, slots, uid, "恢复表内排班" if body.restore else "调整现场班型"
    )
    return {"ok": True}


class Participant(BaseModel):
    account: str
    rev: str


class Training(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    day: date
    planned: str = Field(max_length=16)
    device_id: str = Field("", max_length=256)
    group: str = Field("", max_length=64)
    participants: list[Participant] = Field(min_length=1, max_length=100)


@router.post("/training")
def schedule_training(body: Training, c=Depends(ctx)):
    """Atomically schedule a class or annotate matching historical attendance."""
    require(c, "plan")
    d = body.day.isoformat()
    window = interval(body.planned)
    members = roster(c)
    bound, requests = links(c), applications(c, d)
    selected = {key(p.account): p.rev for p in body.participants}
    if len(selected) != len(body.participants):
        fail("同一人不能重复参加")
    if d in setting(c, "field_roster", {}).get("stops", []) or d == "2026-12-04":
        fail("停产或试运行日不安排培训")
    if body.group:
        existing = {
            a
            for a, p in members.items()
            if any(s.get("training_group") == body.group for s in p["plan"].get(d, []))
        }
        if not body.device_id or existing != set(selected):
            fail("待补设备的人员已变动，请刷新后整组补录", 409)
    pending = not body.device_id
    if pending and d >= today():
        fail("新增培训必须选择具体设备")
    group = uuid4().hex if pending else ""
    updates = {}
    projected = dict(members)
    for a, rev in selected.items():
        uid = check_edit(c, members, a, d, rev, bound, requests)
        person = members[a]
        slots = [dict(s) for s in person["plan"].get(d, [])]
        # Never replace another assignment or change attendance/pay type when annotating.
        matching = next(
            (
                s
                for s in slots
                if not s.get("device_id")
                and not s.get("task_id")
                and s["action"] in ("整班", "临时班")
                and s.get("training_group", "") == body.group
                and (s.get("planned") or s.get("period"))
                and interval(s.get("planned") or s["period"]) == window
            ),
            None,
        )
        if matching is None:
            if pending or body.group:
                fail("只有已登记且时段完全相同的历史记录可以暂缺设备号", 409)
            if len(slots) >= 8:
                fail("同一天最多登记 8 个时段")
            matching = Segment(
                mode="培训", action="临时班", planned=body.planned
            ).model_dump()
            slots.append(matching)
        matching.update(mode="培训", device_id=body.device_id, task_id="")
        if pending:
            matching["training_group"] = group
        else:
            matching.pop("training_group", None)
            matching["planned"] = body.planned
        validate(d, slots)
        projected[a] = {**person, "plan": {**person["plan"], d: slots}}
        updates[a] = (uid, slots, matching)
    if not pending:
        devices = device_catalog(c, members)
        if body.device_id not in devices:
            fail("设备不在现场可选范围内，请刷新后重选")
        for _, _, s in updates.values():
            s["device_name"] = devices[body.device_id]["name"]
        for a, (_, _, s) in updates.items():
            assign_resources(
                c,
                projected,
                a,
                d,
                [s],
                available=dict(devices=devices, tasks={}),
                original_plan=members[a]["plan"].get(d, []),
            )
    for a, (uid, slots, _) in updates.items():
        record_day(
            c,
            a,
            d,
            slots,
            uid if d >= today() else None,
            "补录培训设备" if body.group else "同机培训",
        )
    return dict(ok=True, participants=len(updates), pending=pending)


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
