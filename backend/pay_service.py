"""Persisted day snapshots. Caller owns the transaction."""

import json
from decimal import Decimal as D

from .core import fail, notify, now, one, rows
from .pay_rules import DEFAULT, LEGACY, MULTI, amount, calculate, shift_kind, weekend


def dump(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def rule_for(c, day):
    version, rule = ("V1", LEGACY) if day < "2026-12-09" else ("V2", DEFAULT)
    active = one(
        c,
        "select * from payroll_rules where site_id=? and since<=? order by since desc,id desc limit 1",
        (c.site, day),
    )
    if active and (active["since"] >= "2026-12-09" or day < "2026-12-09"):
        return active["version"], json.loads(active["config"])
    return version, rule


def latest(c, key, source):
    record = one(
        c,
        """select payload from import_entries e join import_batches b on e.batch_id=b.id
        where e.site_id=? and user_id=? and day=? and e.source=? and revoked is null order by batch_id desc limit 1""",
        (*key, source),
    )
    return json.loads(record["payload"]) if record else []


def save_quality(c, key):
    c.db.execute("delete from quality where site_id=? and user_id=? and day=?", key)
    for q in latest(c, key, "成绩"):
        c.db.execute(
            """insert into quality(site_id,user_id,day,device_id,task_id,uploaded,recorded,strict,ignored,pending,reason,line,batch_id,precise)
            values(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                *key,
                *(
                    q.get(k)
                    for k in (
                        "device_id",
                        "task_id",
                        "uploaded",
                        "recorded",
                        "strict",
                        "ignored",
                        "pending",
                        "reason",
                        "line",
                        "batch_id",
                    )
                ),
                dump(
                    {k: q[k] for k in ("uploaded", "strict", "ignored", "ms") if k in q}
                ),
            ),
        )


def inputs(c, key, rule):
    day = key[2]
    roster = latest(c, key, "排班")
    shifts = rows(
        c,
        """select s.id,kind,s.start,s.end,s.status,a.end-a.start duration from shifts s left join attendance a on a.shift_id=s.id
        where s.site_id=? and s.user_id=? and s.day=? and s.status in ('已确认','已发布')""",
        key,
    )
    schedule = roster or shifts
    kinds = [r["kind"] for r in schedule]
    days = {r.get("special") for r in schedule if r.get("special")}
    holiday = next(iter(days)) != "工作日" if days else weekend(day, rule)
    kind = shift_kind(kinds)
    if len(schedule) == 1 and schedule[0].get("daily_book") and kinds[0] in MULTI:
        kind = kinds[0]
    q = rows(
        c,
        "select precise,pending,line,batch_id from quality where site_id=? and user_id=? and day=?",
        key,
    )
    duration = [
        r.get("duration")
        or (r["period"][1] - r["period"][0] if r.get("period") else None)
        for r in schedule
    ]
    brief = dict(
        kind=kind,
        holiday=holiday,
        special=bool(days),
        minutes=sum(int(x) for x in duration) if all(duration) and duration else None,
        segments=schedule,
        sources=q,
    )
    if kinds and set(kinds) == {"排除"}:
        return "已排除", brief
    if not q:
        return "待核缺CSV", brief
    if not kinds:
        return "待核缺排班", brief
    if kind in MULTI and not brief["minutes"]:
        return "待核时段", brief
    if not kind or len(days) > 1 or (kind == "原班" and rule["model"] != "V1"):
        return "待核班型", brief
    if not roster and any(r["status"] != "已确认" for r in shifts):
        return "待确认排班", brief
    measures = [json.loads(r["precise"]) for r in q]
    totals = {
        k: str(
            D(sum(m["ms"][k] for m in measures)) / 3600000
            if all("ms" in m for m in measures)
            else sum(D(m[k]) for m in measures)
        )
        for k in ["uploaded", "strict", "ignored"]
    }
    pending = sum(r["pending"] for r in q)
    return ("暂算待审" if pending else "已计入"), dict(brief, **totals, pending=pending)


def recalc(c, uid, day):
    key = (c.site, uid, day)
    old = one(c, "select * from payroll where site_id=? and user_id=? and day=?", key)
    if old and old["status"] == "已结算":
        return old
    version, rule = rule_for(c, day)
    status, info = inputs(c, key, rule)
    reward = rows(
        c,
        "select id,amount from rewards where site_id=? and user_id=? and day=? and status='已确认'",
        key,
    )
    if old:
        adjustments = rows(
            c,
            "select id,delta,reason from payroll_adjustments where payroll_id=? and settled is null",
            (old["id"],),
        )
    else:
        adjustments = []
    extra = sum((D(r["amount"]) for r in reward), D(0)) + sum(
        D(a["delta"]) for a in adjustments
    )
    values = {}
    if status in ("暂算待审", "已计入"):
        values = calculate(
            rule,
            info["kind"],
            info["holiday"],
            info["uploaded"],
            info["strict"],
            info["ignored"],
            allowance_minutes=info["minutes"],
        )
    elif not info["sources"] and not info["segments"]:
        if not reward and not adjustments:
            if old:
                c.db.execute(
                    "update payroll set status='已撤销',total=null,plan_a=null,plan_b=null,base=null,bonus=null,performance=null where id=?",
                    (old["id"],),
                )
            return None
        values = dict.fromkeys(
            ["total", "plan_a", "plan_b", "base", "bonus", "performance"], "0.00"
        )
        status = "已计入"
    if values:
        for k in ["total", "plan_a", "plan_b"]:
            values[k] = amount(D(values[k]) + extra)
    snapshot = dump(
        dict(
            info,
            rule=rule,
            version=version,
            rewards=reward,
            adjustments=adjustments,
            values=values,
        )
    )
    if old and old["snapshot"] == snapshot and old["status"] != "已撤销":
        return old
    if old:
        c.db.execute(
            "insert into payroll_history(site_id,payroll_id,snapshot,created) values(?,?,?,?)",
            (c.site, old["id"], old["snapshot"], now()),
        )
    cols = ["total", "plan_a", "plan_b", "base", "bonus", "performance"]
    c.db.execute(
        """insert into payroll(site_id,user_id,day,total,plan_a,plan_b,base,bonus,performance,version,status,snapshot,extra,updated)
        values(?,?,?,?,?,?,?,?,?,?,?,?,?,?) on conflict(site_id,user_id,day) do update set
        total=excluded.total,plan_a=excluded.plan_a,plan_b=excluded.plan_b,base=excluded.base,bonus=excluded.bonus,
        performance=excluded.performance,version=excluded.version,status=excluded.status,snapshot=excluded.snapshot,extra=excluded.extra,updated=excluded.updated""",
        (
            *key,
            *(values.get(k) for k in cols),
            version,
            status,
            snapshot,
            amount(extra),
            now(),
        ),
    )
    return one(c, "select * from payroll where site_id=? and user_id=? and day=?", key)


def settle(c, r):
    snap = json.loads(r["snapshot"])
    if r["status"] != "已确认" or D(r["total"]) < 0:
        fail("仅可结算非负且已确认的工资")
    for reward in snap["rewards"]:
        if not c.db.execute(
            "update rewards set status='已结算' where site_id=? and id=? and status='已确认'",
            (c.site, reward["id"]),
        ).rowcount:
            fail("奖励已变化，请重新核算")
    c.db.execute(
        "insert into payroll_settlements(site_id,payroll_id,actor,snapshot,created) values(?,?,?,?,?)",
        (c.site, r["id"], c.uid, r["snapshot"], now()),
    )
    c.db.execute("update payroll set status='已结算' where id=?", (r["id"],))
    c.db.execute(
        "update payroll_adjustments set settled=? where payroll_id=?", (now(), r["id"])
    )
    notify(c, r["user_id"], f"{r['day']} 工资 {r['total']} 元已结算，请核对明细。")


def member(c, entry):
    login = entry.get("username")
    name = entry.get("name")
    if not login and not name:
        fail("缺少账号或姓名")
    people = rows(
        c,
        "select id,username,name from users where site_id=? and "
        + ("username=?" if login else "name=?"),
        (c.site, login or name),
    )
    if len(people) != 1:
        fail(f"第 {entry['line']} 行存在重名或人员尚未绑定，请核对账号")
    person = people[0]
    if name and person["name"] != name:
        fail(f"第 {entry['line']} 行姓名与账号不匹配")
    entry.update(user_id=person["id"], name=person["name"], username=person["username"])


def resource(c, table, value):
    if not value:
        return None
    col = "id" if value.isdigit() else "name"
    found = rows(
        c, f"select id from {table} where site_id=? and {col}=?", (c.site, value)
    )
    if len(found) != 1:
        fail("任务或设备未匹配，请使用数字 ID")
    return found[0]["id"]


def group(c, entries):
    groups = {}
    devices = set()
    for r in entries:
        if r["source"] == "设备":
            key = r["day"], r["device"]
            if not key[1] or key in devices:
                fail("缺失或重复设备日报")
            devices.add(key)
            continue
        member(c, r)
        key = (r["user_id"], r["day"], r["source"])
        group = groups.setdefault(key, [])
        if r["source"] == "成绩":
            r["task_id"] = resource(c, "tasks", r["task"])
            r["device_id"] = resource(c, "devices", r["device"])
            if any(
                (x["segment"], x["device_id"], x["task_id"])
                == (r["segment"], r["device_id"], r["task_id"])
                for x in group
            ):
                fail("人日重复，多段成绩请指定不同段号")
            if sum(D(x["uploaded"]) for x in group + [r]) > 24:
                fail("日上传合计超出 24 小时")
        else:
            if r["duration"] and not (
                r["duration"].isdigit() and 0 < int(r["duration"]) <= 1440
            ):
                fail("到场分钟应为正整数")
            for x in group:
                a, b = r["period"], x["period"]
                if not a or not b or a[0] < b[1] and b[0] < a[1]:
                    fail("同日多段需填写不重叠的时段")
        group.append(r)
    for uid, day, source in groups:
        key = (c.site, uid, day)
        if one(
            c,
            "select id from payroll where site_id=? and user_id=? and day=? and status='已结算'",
            key,
        ):
            fail(f"{day} 有已结算工资，请走差额调整")
        shifts = rows(
            c,
            "select * from shifts where site_id=? and user_id=? and day=? and status in ('已确认','已发布')",
            key,
        )
        for item in groups[uid, day, source]:
            if source == "成绩":
                if len(shifts) == 1:
                    for k in ("device_id", "task_id"):
                        if item[k] and shifts[0][k] and item[k] != shifts[0][k]:
                            fail("班表设备或任务冲突")
                        item[k] = item[k] or shifts[0][k]
                item["match"] = (
                    "历史排班"
                    if (uid, day, "排班") in groups or latest(c, key, "排班")
                    else "、".join(x["kind"] for x in shifts) or "待核缺排班"
                )
    return groups
