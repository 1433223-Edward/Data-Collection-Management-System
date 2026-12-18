"""排班工作台与学生周意愿。"""

import json
from datetime import date, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, model_validator

from .core import TZ, audit, ctx, fail, notify, now, one, require, rows, today, setting
from .plan_engine import DEFAULT, Board, config, intersects, solve

router = APIRouter(tags=["排班"])


def legacy_write(c=Depends(ctx)):
    if setting(c, "field_roster"):
        fail("现场已使用统一排班，请在排班中心选择设备与任务并登记到场", 403)
    return c


class Period(BaseModel):
    start: int = Field(ge=0, lt=1440)
    end: int = Field(gt=0, le=1440)

    @model_validator(mode="after")
    def ordered(self):
        if self.end <= self.start:
            raise ValueError("结束时间需晚于开始时间")
        return self


class Template(Period):
    kind: Literal["早班", "中班", "晚班", "临时班"]
    count: int = Field(ge=0, le=100)


class Setup(Period):
    day: date
    default: bool = False
    templates: list[Template] = Field(min_length=1, max_length=12)
    deadline: int = Field(default=0, ge=0, le=744)


def days(day):
    return [(day + timedelta(days=i - day.weekday())).isoformat() for i in range(7)]


def deadline(day, cfg):
    return (
        datetime.fromisoformat(day).replace(tzinfo=TZ)
        + timedelta(minutes=cfg["start"], hours=-cfg["deadline"])
    ).isoformat()


@router.post("/schedules/config")
def setup(data: Setup, c=Depends(legacy_write)):
    require(c, "plan")
    ts = sorted(data.templates, key=lambda t: t.start)
    if any(a.end > b.start for a, b in zip(ts, ts[1:])):
        fail("班次不能重叠")
    if any(sum(t.kind == k for t in ts) > 1 for k in ["早班", "中班", "晚班"]):
        fail("标准班次每天限一次")
    if next((t.start for t in ts if t.kind == "早班"), -1) >= next(
        (t.start for t in ts if t.kind == "晚班"), 1441
    ):
        fail("早晚班顺序不正确")
    day = "*" if data.default else data.day.isoformat()
    c.db.execute(
        "insert or replace into plan_days values(?,?,?,?,?,?)",
        (
            c.site,
            day,
            data.start,
            data.end,
            json.dumps([t.model_dump() for t in ts]),
            data.deadline,
        ),
    )
    return config(c, data.day.isoformat())


class Slot(Period):
    day: date
    preferred: bool = False
    temporary: bool = False
    double_ok: bool = False


class Intent(BaseModel):
    day: date
    slots: list[Slot] = Field(max_length=70)
    rev: str | None = None


def rolling_dates():
    first = date.fromisoformat(today())
    return [(first + timedelta(days=n)).isoformat() for n in range(7)]


def application_window(c, config):
    from .field import applications, own, revision, roster

    dates = rolling_dates()
    members = roster(c)
    account = own(c, members) if c.role == "student" else None
    member = members.get(account)
    shifts, slots, week = [], [], []
    for day in dates:
        plan = member["plan"].get(day, []) if member else []
        if plan:
            shifts.append(dict(day=day, slots=plan))
        intents = applications(c, day)[c.uid] if member else []
        slots.extend(dict(s, day=day) for s in intents)
        reason = ""
        if not member:
            reason = "请联系管理员绑定在岗名单"
        elif day in config.get("stops", []):
            reason = "停产日"
        elif any(s["action"] != "排除" for s in plan):
            reason = "已排班，如需调整请联系领班"
        week.append(
            dict(
                day=day,
                templates=DEFAULT,
                closed=bool(reason),
                reason=reason,
                rev=revision(member, day, c.uid, intents) if member else None,
            )
        )
    return dict(week=week, fieldShifts=shifts, slots=slots, shifts=[], requests=[])


def submit_day(data, c, config):
    if c.role != "student":
        fail("仅在岗采集员可提交排班申请", 403)
    d = data.day.isoformat()
    window = application_window(c, config)
    current = next((i for i in window["week"] if i["day"] == d), None)
    if not current or any(s.day != data.day for s in data.slots):
        fail("一次只申请一天，请选择今天起七天内的日期")
    if current["closed"]:
        fail(current["reason"], 409 if current["rev"] else 403)
    previous = [s for s in window["slots"] if s["day"] == d]
    if (data.rev is not None or previous) and data.rev != current["rev"]:
        fail("申请已变化，请刷新后确认", 409)
    values = sorted(data.slots, key=lambda s: s.start)
    if any(a.end > b.start for a, b in zip(values, values[1:])):
        fail("申请时段不能重叠")
    stamp = now()
    minute = int(stamp[11:13]) * 60 + int(stamp[14:16])
    for s in values:
        if d == stamp[:10] and s.start <= minute:
            fail("申请时段已开始，请选择其他时间或联系领班")
        if s.start < DEFAULT[0]["start"] or s.end > DEFAULT[-1]["end"]:
            fail("申请时间须在 08:30 至 22:30 之间")
    args = (c.site, c.uid, d)
    c.db.execute(
        "delete from availability where site_id=? and user_id=? and day=?", args
    )
    c.db.executemany(
        """insert into availability(site_id,user_id,day,start,end,preferred,temporary,double_ok)
           values (?,?,?,?,?,?,?,?)""",
        [
            (*args, s.start, s.end, s.preferred, s.temporary, s.double_ok)
            for s in values
        ],
    )
    audit(c, "提交排班申请" if values else "撤回排班申请", d)
    return application_window(c, config)


@router.get("/availability")
def mine(day: date, c=Depends(ctx)):
    from .field import my_week

    if cfg := setting(c, "field_roster"):
        return application_window(c, cfg)
    week = days(day)
    values = (c.site, c.uid, week[0], week[-1])
    dates = []
    for d in week:
        cfg = config(c, d)
        cutoff = deadline(d, cfg)
        dates.append(
            dict(
                day=d,
                templates=cfg["templates"],
                deadline=cutoff,
                closed=now() >= cutoff,
            )
        )
    return dict(
        week=dates,
        fieldShifts=my_week(c, week),
        slots=rows(
            c,
            "select * from availability where site_id=? and user_id=? and day between ? and ? order by day,start",
            values,
        ),
        shifts=rows(
            c,
            """select s.*,t.name task,d.name device,a.start arrived,a.end departed from shifts s join tasks t on s.task_id=t.id
        join devices d on d.id=s.device_id left join attendance a on a.shift_id=s.id
        where s.site_id=? and s.user_id=? and s.day between ? and ? and s.status!='草稿' order by s.day,s.start""",
            values,
        ),
        requests=rows(
            c,
            "select * from plan_requests where site_id=? and user_id=? and day between ? and ? order by id desc",
            values,
        ),
    )


@router.post("/availability")
def submit(data: Intent, c=Depends(ctx)):
    if cfg := setting(c, "field_roster"):
        return submit_day(data, c, cfg)
    week = days(data.day)
    if any(s.day.isoformat() not in week for s in data.slots):
        fail("只能提交本周意愿")
    for d in week:
        arr = sorted(
            [s for s in data.slots if s.day.isoformat() == d], key=lambda s: s.start
        )
        if now() >= deadline(d, config(c, d)):
            if arr:
                fail(d + " 已截止")
            continue
        if any(a.end > b.start for a, b in zip(arr, arr[1:])):
            fail(d + " 意愿时段重叠")
        p = (c.site, c.uid, d)
        existing = rows(
            c,
            """select * from shifts where site_id=? and user_id=? and day=? and (status in ('已发布','已确认') or (status='草稿' and locked=1))""",
            p,
        )
        for s in existing:
            if not any(
                a.start <= s["start"]
                and a.end >= s["end"]
                and (s["kind"] != "临时班" or a.temporary)
                and (not s["double_ok"] or a.double_ok)
                for a in arr
            ):
                fail(d + " 已排班，请联系领班或提交请假申请")
        c.db.execute(
            "delete from availability where site_id=? and user_id=? and day=?", p
        )
        c.db.executemany(
            """insert into availability(site_id,user_id,day,start,end,preferred,temporary,double_ok) values(?,?,?,?,?,?,?,?)""",
            [(*p, a.start, a.end, a.preferred, a.temporary, a.double_ok) for a in arr],
        )
    return mine(data.day, c)


def own_shift(c, id):
    s = one(c, "select * from shifts where site_id=? and id=?", (c.site, id))
    if not s or c.uid != s["user_id"]:
        fail("无权操作该班次", 403)
    return s


@router.post("/schedules/confirm/{id}")
def confirm(id: int, c=Depends(legacy_write)):
    s = own_shift(c, id)
    if s["status"] == "已确认":
        return {"ok": True}
    if s["status"] != "已发布":
        fail("仅可确认已发布班次")
    b = Board(c, s["day"])
    problem = b.check(s, [i for i in b.active if i["id"] != id])
    if problem:
        fail(problem + "，请联系管理员")
    c.db.execute(
        "update shifts set status='已确认',confirmed=? where id=?", (now(), id)
    )
    notify(c, None, f"{s['day']} 班次 #{id} 已确认")
    return {"ok": True}


class Request(BaseModel):
    day: date
    shift_id: int | None = None
    offer: Period | None = None
    kind: Literal["调班", "请假", "补位"]
    reason: str = Field(min_length=1, max_length=300)


@router.post("/schedules/request")
def request(data: Request, c=Depends(legacy_write)):
    d = data.day.isoformat()
    if data.kind != "补位":
        s = own_shift(c, data.shift_id)
        if s["day"] != d or s["status"] not in ("已确认", "已发布"):
            fail("班次已变动")
        if one(c, "select 1 from attendance where shift_id=?", (s["id"],)):
            fail("已登记到场")
    elif data.shift_id or d < today():
        fail("请选择今天及未来的补位日期")
    elif not data.offer:
        fail("请明确补位起止时间")
    elif d == today() and data.offer.end <= int(now()[11:13]) * 60 + int(now()[14:16]):
        fail("所选时段已经结束")
    result = c.db.execute(
        "insert or ignore into plan_requests(site_id,user_id,day,shift_id,kind,reason,stamp) values(?,?,?,?,?,?,?)",
        (c.site, c.uid, d, data.shift_id, data.kind, data.reason, now()),
    )
    if not result.rowcount:
        fail("已提交申请")
    if data.kind == "补位":
        c.db.execute(
            "insert into plan_offers values(?,?,?)",
            (result.lastrowid, data.offer.start, data.offer.end),
        )
    notify(c, None, d + " 收到" + data.kind + "申请")
    return {"ok": True}


class Decision(BaseModel):
    accept: bool
    response: str = Field(min_length=1, max_length=300)


@router.post("/schedules/decide/{id}")
def decide(id: int, data: Decision, c=Depends(legacy_write)):
    require(c, "plan")
    q = one(
        c,
        "select * from plan_requests where site_id=? and id=? and status='待处理'",
        (c.site, id),
    )
    if not q:
        fail("申请不存在或已处理")
    if data.accept and q["shift_id"]:
        release(c, q["shift_id"], "请假")
    elif data.accept and q["kind"] == "补位":
        offer = one(c, "select * from plan_offers where request_id=?", (id,))
        if not offer or q["day"] < today():
            fail("补位日期过期或缺少补位时段")
        board = Board(c, q["day"])
        if q["user_id"] not in board.users or any(
            s["user_id"] == q["user_id"] for s in board.shifts
        ):
            fail("人员不合格或当天已有排班记录")
        overlapping = [
            a for a in board.av.get(q["user_id"], []) if intersects(a, offer)
        ]
        if not overlapping:
            c.db.execute(
                "insert into availability(site_id,user_id,day,start,end,temporary) values(?,?,?,?,?,1)",
                (c.site, q["user_id"], q["day"], offer["start"], offer["end"]),
            )
        elif (
            len(overlapping) == 1
            and overlapping[0]["start"] == offer["start"]
            and overlapping[0]["end"] == offer["end"]
        ):
            c.db.execute(
                "update availability set temporary=1 where id=?",
                (overlapping[0]["id"],),
            )
        elif not any(
            a["temporary"] and a["start"] <= offer["start"] and a["end"] >= offer["end"]
            for a in overlapping
        ):
            fail("与已有意愿部分重叠，请拒绝并让学生按原时段申请")
    status = "同意" if data.accept else "拒绝"
    c.db.execute(
        "update plan_requests set status=?,response=?,actor=? where id=?",
        (status, data.response, c.uid, id),
    )
    notify(
        c,
        q["user_id"],
        q["day"] + " " + q["kind"] + "申请已" + status + " · " + data.response,
    )
    return {"ok": True}


@router.get("/schedules")
def board(day: date, c=Depends(ctx)):
    require(c, "plan")
    d = day.isoformat()
    b = Board(c, d)
    week = days(day)
    period = (c.site, week[0], week[-1])
    calendar = [dict(day=i, supply=(b if i == d else Board(c, i)).supply) for i in week]
    av = rows(
        c,
        "select * from availability where site_id=? and day between ? and ? order by day,start",
        period,
    )
    submitted = {a["user_id"] for a in av}
    for s in b.active:
        s["conflict"] = b.check(s, [i for i in b.active if i["id"] != s["id"]])
    return dict(
        config=b.cfg,
        shifts=b.shifts,
        gaps=b.gaps(),
        calendar=calendar,
        maintenance=b.maintenance,
        devices=list(b.devices.values()),
        tasks=list(b.tasks.values()),
        qualified=len(b.users),
        temporary=len(
            {r["user_id"] for r in av if r["temporary"] and r["user_id"] in b.users}
        ),
        people=[
            dict(u, submitted=u["id"] in submitted, slots=b.av.get(u["id"], []))
            for u in b.users.values()
        ],
        requests=rows(
            c,
            """select r.*,u.name,o.start,o.end from plan_requests r join users u on r.user_id=u.id left join plan_offers o on o.request_id=r.id where r.site_id=? and r.day between ? and ? order by r.id desc""",
            period,
        ),
        runs=rows(
            c,
            "select id,stamp,mode,minutes,whole,strict,cost,proof from plan_runs where site_id=? and day=? order by id desc limit 25",
            (c.site, d),
        ),
    )


@router.get("/schedules/runs/{id}")
def run(id: int, c=Depends(ctx)):
    require(c, "plan")
    row = one(
        c, "select snapshot from plan_runs where site_id=? and id=?", (c.site, id)
    )
    if not row:
        fail("方案不存在", 404)
    return json.loads(row["snapshot"])


@router.get("/schedules/recommend")
def recommend(day: date, device_id: int, start: int, end: int, c=Depends(ctx)):
    require(c, "plan")
    b = Board(c, day.isoformat())
    found = {}
    if not 0 <= start < end <= 1440:
        fail("时间不合法")
    # 支持局部补位；每人保留最长方案，长度相同时优先高优任务。
    for r in b.candidates(b.active, device_id):
        uid = r["user_id"]
        if not intersects(r, dict(start=start, end=end)):
            continue
        left, right = max(start, r["start"]), min(end, r["end"])
        if uid in found and found[uid]["end"] - found[uid]["start"] >= right - left:
            continue
        item = dict(
            user_id=uid,
            start=left,
            end=right,
            device_id=device_id,
            task_id=r["task_id"],
        )
        if not b.check(item, b.active):
            found[uid] = dict(
                item, name=b.users[uid]["name"], task=b.tasks[item["task_id"]]["name"]
            )
    return sorted(found.values(), key=lambda r: r["start"] - r["end"])


def put(c, day, s):
    return c.db.execute(
        """insert into shifts(site_id,day,user_id,device_id,task_id,start,end,kind,scarce,material,double_ok)
        values(?,?,?,?,?,?,?,?,?,?,?)""",
        (
            c.site,
            day,
            *[
                s[k]
                for k in [
                    "user_id",
                    "device_id",
                    "task_id",
                    "start",
                    "end",
                    "kind",
                    "scarce",
                    "material",
                    "double_ok",
                ]
            ],
        ),
    ).lastrowid


class Assignment(Period):
    day: date
    id: int | None = None
    user_id: int
    device_id: int
    task_id: int
    double_ok: bool = False


@router.post("/schedules/manual")
def manual(data: Assignment, c=Depends(legacy_write)):
    require(c, "plan")
    d = data.day.isoformat()
    b = Board(c, d)
    if data.id:
        if not any(
            s["id"] == data.id and s["status"] == "草稿" and not s["locked"]
            for s in b.active
        ):
            fail("只能修改未锁定草稿")
    r = data.model_dump()
    problem = b.check(r, [s for s in b.active if s["id"] != data.id])
    if problem:
        fail(problem)
    if data.id:
        c.db.execute("delete from shifts where id=?", (data.id,))
    return {"id": put(c, d, r)}


class Run(BaseModel):
    day: date
    device_id: int = 0
    mode: Literal["平衡", "产量优先", "成本优先"] = "平衡"
    floor: float = Field(default=0, ge=0, le=2400)
    double_ok: bool = False


@router.post("/schedules/generate")
def generate(data: Run, c=Depends(legacy_write)):
    require(c, "plan")
    d = data.day.isoformat()
    b = Board(c, d)
    if data.device_id and data.device_id not in b.devices:
        fail("设备不存在")
    old, new, summary = solve(b, data.device_id, data.mode, data.floor, data.double_ok)
    for s in old:
        c.db.execute("delete from shifts where id=?", (s["id"],))
    for s in new:
        put(c, d, s)
    snapshot = [
        {k: s[k] for k in ("name", "start", "end", "task", "device", "kind", "status")}
        for s in Board(c, d).active
    ]
    c.db.execute(
        "insert into plan_runs values(null,?,?,?,?,?,?,?,?,?,?)",
        (
            c.site,
            d,
            data.mode,
            now(),
            summary["minutes"],
            summary["strict"],
            summary["cost"],
            summary["whole"],
            summary["proof"],
            json.dumps(snapshot),
        ),
    )
    return summary


class Day(BaseModel):
    day: date


@router.post("/schedules/publish")
def publish(data: Day, c=Depends(legacy_write)):
    require(c, "plan")
    b = Board(c, data.day.isoformat())
    count = 0
    for s in b.active:
        problem = b.check(s, [i for i in b.active if i["id"] != s["id"]])
        if problem:
            fail(s["device"] + " · " + s["name"] + " · " + problem)
        if s["status"] == "草稿":
            c.db.execute("update shifts set status='已发布' where id=?", (s["id"],))
            notify(
                c,
                s["user_id"],
                s["day"]
                + " "
                + s["kind"]
                + " · "
                + s["device"]
                + " 已发布，请确认班次",
            )
            count += 1
    return dict(count=count)


def release(c, id, status):
    s = one(
        c,
        "select * from shifts where id=? and site_id=? and status in ('已发布','已确认')",
        (id, c.site),
    )
    if (
        not s
        or s["locked"]
        or one(c, "select 1 from attendance where shift_id=?", (id,))
    ):
        fail("无法操作已锁定、已到场或非有效班次")
    c.db.execute("update shifts set status=? where id=?", (status, id))
    notify(c, s["user_id"], s["day"] + " " + s["kind"] + " 已登记" + status)
    notify(c, None, f"{s['day']} 班次 #{id} {status}，请安排补位")
    audit(c, status, id)


class Action(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=100)
    action: Literal["锁定", "解锁", "缺席", "删除"]


@router.post("/schedules/action")
def action(data: Action, c=Depends(legacy_write)):
    require(c, "plan")
    for id in data.ids:
        if data.action == "缺席":
            release(c, id, "缺席")
        elif data.action == "删除":
            if not c.db.execute(
                "delete from shifts where site_id=? and id=? and locked=0 and status='草稿'",
                (c.site, id),
            ).rowcount:
                fail("仅可删除未锁定草稿")
        elif not c.db.execute(
            "update shifts set locked=? where site_id=? and id=? and status not in ('缺席','请假')",
            (data.action == "锁定", c.site, id),
        ).rowcount:
            fail("无效班次")
    return {"ok": True}


class Recruit(Period):
    day: date


@router.post("/schedules/recruit")
def recruit(data: Recruit, c=Depends(legacy_write)):
    require(c, "plan")
    d = data.day.isoformat()
    if d < today():
        fail("不能招募过往日期")
    b = Board(c, d)
    busy = {s["user_id"] for s in b.shifts}
    if not any(
        g["reason"] == "缺少人员" and intersects(g, data.model_dump()) for g in b.gaps()
    ):
        fail("该时段无人员缺口")

    def hm(m):
        return f"{m // 60:02}:{m % 60:02}"

    text = (
        f"紧缺班招募 · {d} {hm(data.start)}–{hm(data.end)}，有意请在排班页提交补位申请"
    )
    recipients = set(b.users) - busy
    for uid in recipients:
        notify(c, uid, text)
    return dict(count=len(recipients))


class Presence(Period):
    id: int


@router.post("/attendance")
def attend(data: Presence, c=Depends(legacy_write)):
    from .people import reward_check

    require(c, "plan")
    s = one(
        c,
        "select * from shifts where site_id=? and id=? and status in ('已发布','已确认')",
        (c.site, data.id),
    )
    if not s or s["day"] > today():
        fail("必须是今日或过去的已发布班次")
    if not intersects(s, data.model_dump()):
        fail("到场记录应与所排班次相交")
    if one(
        c,
        """select 1 from attendance a join shifts s on s.id=a.shift_id where a.site_id=? and a.day=? and
            (a.user_id=? or s.device_id=?) and a.start<? and a.end>?""",
        (c.site, s["day"], s["user_id"], s["device_id"], data.end, data.start),
    ):
        fail("人员或设备已有重叠考勤")
    if one(c, "select 1 from attendance where shift_id=?", (data.id,)):
        fail("已登记到场")
    c.db.execute(
        "insert into attendance values(null,?,?,?,?,?,?,?,?)",
        (c.site, s["user_id"], s["day"], data.start, data.end, s["id"], c.uid, now()),
    )
    c.db.execute(
        "update shifts set status='已确认',confirmed=coalesce(confirmed,?) where id=?",
        (now(), data.id),
    )
    reward_check(c, s["user_id"])
    return {"ok": True}


def seed(c):
    if one(c, "select id from shifts where site_id=?", (c.site,)):
        return
    for offset in range(-13, 8):
        d = (date.fromisoformat(today()) + timedelta(days=offset)).isoformat()
        for i in range(15 if offset <= 0 else 23):
            k = i // 5 if offset <= 0 else (i + offset) % 3
            t = DEFAULT[k]
            a, b = t["start"], t["end"]
            uid, device = 11 + i, i % 5 + 1
            if offset > 0 and i >= 15 and k == 2 and offset % 2:
                continue
            c.db.execute(
                "insert into availability values(null,?,?,?,?,?,?,?,?)",
                (c.site, uid, d, a, b, i % 4 != 1, i % 3 == 0, 0),
            )
            if offset > 0:
                continue
            task = device + (k % 2) * 5
            material = one(c, "select material from tasks where id=?", (task,))[
                "material"
            ]
            sid = put(
                c,
                d,
                dict(
                    user_id=uid,
                    device_id=device,
                    task_id=task,
                    start=a,
                    end=b,
                    kind=t["kind"],
                    scarce=int(offset < -10 and k == 0),
                    material=material,
                    double_ok=0,
                ),
            )
            missing = offset == -1 and i == 14
            c.db.execute(
                "update shifts set status=?,confirmed=? where id=?",
                ("缺席" if missing else "已确认", d + "T08:00:00+08:00", sid),
            )
            if not missing:
                c.db.execute(
                    "insert into attendance values(null,?,?,?,?,?,?,?,?)",
                    (c.site, uid, d, a + i % 6, b, sid, c.uid, now()),
                )
