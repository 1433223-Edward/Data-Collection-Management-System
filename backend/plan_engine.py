"""构建当日资源快照；自动、手动、发布、补位共用相同可行性检查。"""

import json
from collections import defaultdict
from decimal import Decimal
from functools import lru_cache

from .core import fail, one, rows
from .pay_rules import calculate, weekend

DEFAULT = [
    dict(kind=name, start=a, end=b, count=5)
    for name, a, b in [("早班", 510, 750), ("中班", 750, 1050), ("晚班", 1050, 1350)]
]
INACTIVE = ("缺席", "请假", "已撤回")


def config(c, day):
    cfg = one(
        c,
        "select * from plan_days where site_id=? and day in (?, '*') order by day desc limit 1",
        (c.site, day),
    )
    if not cfg:
        return dict(start=510, end=1350, templates=DEFAULT, deadline=0)
    cfg["templates"] = json.loads(cfg["templates"])
    return cfg


def slots(c, day):
    return rows(
        c,
        """select s.*,u.name,d.name device,t.name task,a.start arrived,a.end departed from shifts s
        join users u on u.id=s.user_id join devices d on d.id=s.device_id join tasks t on t.id=s.task_id
        left join attendance a on a.shift_id=s.id where s.site_id=? and s.day=? order by s.start,s.device_id""",
        (c.site, day),
    )


def intersects(a, b):
    return a["start"] < b["end"] and b["start"] < a["end"]


def covers(a, b):
    return a["start"] <= b["start"] and b["end"] <= a["end"]


def parts(a, b, busy):
    for r in sorted(busy, key=lambda r: r["start"]):
        if r["start"] >= b:
            break
        if r["start"] > a:
            yield a, r["start"]
        a = max(a, r["end"])
    if a < b:
        yield a, b


def compatible(t, d):
    return (
        t["status"] in ("待分配", "已分配", "录制中", "待返工")
        and (not t["devices"] or str(d["id"]) in t["devices"].split(","))
        and (not d["scenarios"] or t["scenario"] in d["scenarios"].split(","))
    )


class Board:
    def __init__(self, c, day):
        self.c, self.day = c, day
        self.cfg = config(c, day)

        def query(sql, *p):
            return rows(c, sql, (c.site, *p))

        self.devices = {
            d["id"]: d
            for d in query(
                "select * from devices where site_id=? and status!='备用' order by id"
            )
        }
        self.tasks = {
            t["id"]: t
            for t in query(
                "select * from tasks where site_id=? order by priority desc,id"
            )
        }
        self.kits = {
            r["serial"]
            for r in query(
                "select serial from assets where site_id=? and status in ('可用','备用','使用中')"
            )
        }
        self.users = {
            u["id"]: u
            for u in query(
                "select id,name,skills,major,grade from users where site_id=? and qualified=1 and status not in ('暂停参与','退出') order by id"
            )
        }
        self.av = defaultdict(list)
        self.shifts = slots(c, day)
        self.active = [s for s in self.shifts if s["status"] not in INACTIVE]
        blocked = {s["user_id"] for s in self.shifts if s["status"] in ("缺席", "请假")}
        for r in query("select * from availability where site_id=? and day=?", day):
            if r["user_id"] in self.users and r["user_id"] not in blocked:
                self.av[r["user_id"]].append(r)
        self.maintenance = query(
            "select * from maintenance where site_id=? and day=?", day
        )
        self.supply = []
        for t in self.cfg["templates"]:
            count = sum(
                any(
                    covers(a, t) and (t["kind"] != "临时班" or a["temporary"])
                    for a in arr
                )
                for arr in self.av.values()
            )
            self.supply.append(
                dict(
                    t,
                    supply=count,
                    ratio=round(count / t["count"], 2) if t["count"] else None,
                    short=max(0, t["count"] - count),
                )
            )
        self.needs = [
            dict(t, device_id=d)
            for t in self.supply
            for d in list(self.devices)[: t["count"]]
        ]

    def check(self, r, others):
        uid, did, tid = r["user_id"], r["device_id"], r["task_id"]
        d, t = self.devices.get(did), self.tasks.get(tid)
        template = next(
            (k for k in self.needs if k["device_id"] == did and covers(k, r)), None
        )
        if not template or not covers(self.cfg, r):
            return "场地限制"
        if d["status"] != "运行" or any(
            m["device_id"] == did and intersects(m, r) for m in self.maintenance
        ):
            return "设备故障"
        if not t or not compatible(t, d):
            return "缺少任务"
        if (
            uid not in self.users
            or t["skill"]
            and t["skill"] not in self.users[uid]["skills"].split(",")
        ):
            return "资格不符"
        if t["material"] and t["material"] not in self.kits:
            return "缺少物料"
        if "material" in r and r["material"] != t["material"]:
            return "任务物料已变更"
        kind = template["kind"] if covers(r, template) else "临时班"
        if r.get("kind", kind) != kind:
            return "班型已变更"
        av = next(
            (
                a
                for a in self.av.get(uid, [])
                if covers(a, r) and (kind != "临时班" or a["temporary"])
            ),
            None,
        )
        if not av:
            return "不在意愿范围"
        r.update(
            kind=kind,
            material=t["material"],
            preferred=av["preferred"],
            scarce=r.get("scarce", int(template["short"] > 0)),
            double_ok=int(bool(av["double_ok"] and r.get("double_ok"))),
        )
        for s in others:
            if intersects(s, r):
                if s["device_id"] == did:
                    return "设备冲突"
                if r["material"] and r["material"] == s["material"]:
                    return "缺少物料"
            if s["user_id"] == uid and not (
                {s["kind"], kind} == {"早班", "晚班"}
                and s["double_ok"]
                and r["double_ok"]
                and (s["end"] < r["start"] or r["end"] < s["start"])
            ):
                return "人员冲突或未双方确认双班"

    def gaps(self):
        result = []
        for t in self.supply:
            for _ in range(t["count"] - len(self.devices)):
                result.append(dict(t, device_id=None, reason="场地限制"))
        for t in self.needs:
            did = t["device_id"]
            dev = self.devices[did]
            maintenance = [r for r in self.maintenance if r["device_id"] == did]
            busy = [s for s in self.active if s["device_id"] == did]
            for a, b in parts(t["start"], t["end"], busy):
                boundaries = sorted(
                    {a, b}
                    | {
                        x
                        for m in maintenance + [self.cfg] + self.active
                        for x in [m["start"], m["end"]]
                        if a < x < b
                    }
                )
                for i, j in zip(boundaries, boundaries[1:]):
                    gap = dict(device_id=did, start=i, end=j)
                    tasks = [v for v in self.tasks.values() if compatible(v, dev)]
                    used = {s["material"] for s in self.active if intersects(s, gap)}
                    if not covers(self.cfg, gap):
                        reason = "场地限制"
                    elif dev["status"] != "运行" or any(
                        intersects(m, gap) for m in maintenance
                    ):
                        reason = "设备故障"
                    elif not tasks:
                        reason = "缺少任务"
                    elif all(
                        v["material"]
                        and (v["material"] not in self.kits or v["material"] in used)
                        for v in tasks
                    ):
                        reason = "缺少物料"
                    else:
                        reason = "缺少人员"
                    if (
                        result
                        and result[-1]["device_id"] == did
                        and result[-1]["reason"] == reason
                        and result[-1]["end"] == i
                        and i != t["start"]
                    ):
                        result[-1]["end"] = j
                    else:
                        result.append(dict(gap, reason=reason))
        result.extend(
            dict(
                device_id=s["device_id"],
                start=s["start"],
                end=s["end"],
                reason="等待确认",
            )
            for s in self.active
            if s["status"] == "已发布"
        )
        return result

    def candidates(self, fixed, device=0, double=False):
        for t in self.needs:
            did = t["device_id"]
            if device and did != device:
                continue
            occupied = [s for s in fixed + self.maintenance if s["device_id"] == did]
            for task in self.tasks.values():
                if not compatible(task, self.devices[did]):
                    continue
                busy = occupied + [
                    s
                    for s in fixed
                    if s["material"] and s["material"] == task["material"]
                ]
                for lo, hi in parts(
                    max(t["start"], self.cfg["start"]),
                    min(t["end"], self.cfg["end"]),
                    busy,
                ):
                    avail = [
                        a
                        for arr in self.av.values()
                        for a in arr
                        if a["start"] < hi and a["end"] > lo
                    ]
                    # 以可用时间边界作为交接点，保留每段完整交集及交接前后子段。
                    edges = {
                        x
                        for a in avail + fixed + self.maintenance
                        for x in (a["start"], a["end"])
                        if lo < x < hi
                    }
                    for a in avail:
                        i, j = max(lo, a["start"]), min(hi, a["end"])
                        intervals = {(i, j)}
                        if a["temporary"]:
                            cuts = sorted({i, j} | {x for x in edges if i < x < j})
                            intervals.update(
                                (l, h) for l in cuts for h in cuts if l < h
                            )
                        for start, end in sorted(intervals):
                            r = dict(
                                device_id=did,
                                user_id=a["user_id"],
                                task_id=task["id"],
                                start=start,
                                end=end,
                                double_ok=double,
                            )
                            if not self.check(r, fixed):
                                yield r


def estimator(b):
    from .pay import rule_for

    _, rule = rule_for(b.c, b.day)
    obs = rows(
        b.c,
        """select q.user_id,q.day,sum(q.strict) e,sum(q.uploaded) u,p.mins
        from quality q join (select user_id,day,sum(end-start) mins from attendance where site_id=? group by user_id,day) p
        on p.user_id=q.user_id and q.day=p.day where q.site_id=? and q.day<?
        group by q.user_id,q.day having count(q.strict)=count(*) and count(q.uploaded)=count(*) and count(q.pending)=count(*) and sum(q.pending)=0 and max(exists(
        select 1 from maintenance m where m.site_id=q.site_id and m.device_id=q.device_id and m.day=q.day))=0
        order by q.day desc""",
        (b.c.site, b.c.site, b.day),
    )
    history = defaultdict(list)
    for q in obs:
        history[q["user_id"]].append(q)

    @lru_cache(None)
    def predict(uid, kind, minutes, difficulty):
        # 三个先验班次，最近八次递减权重。设备维护同日样本排除。
        e, u, w = 1.05, 1.71, 3
        for i, q in enumerate(history[uid][:8]):
            d = 0.85**i
            e += d * min(1, q["e"] * 60 / q["mins"])
            u += d * min(1, q["u"] * 60 / q["mins"])
            w += d
        strict = round(min(1, e / w / max(0.1, difficulty)) * minutes * 60)
        upload = max(strict, round(min(1, u / w) * minutes * 60))
        h = Decimal(strict) / 3600
        cost = calculate(
            rule, kind, weekend(b.day, rule), Decimal(upload) / 3600, h, h
        )["total"]
        return strict, int(Decimal(cost) * 100), len(history[uid])

    def apply(r):
        task = b.tasks[r["task_id"]]
        mins = r["end"] - r["start"]
        e, c, n = predict(r["user_id"], r["kind"], mins, task["difficulty"])
        r.update(
            minutes=mins,
            seconds=e,
            cents=c,
            whole=int(r["kind"] != "临时班"),
            fair=max(0, 30 - n),
            priority=task["priority"],
        )

    return apply


def solve(b, device, mode, floor, double):
    from ortools.sat.python import cp_model

    fixed = [
        s
        for s in b.active
        if s["locked"] or s["status"] != "草稿" or (device and s["device_id"] != device)
    ]
    draft = [s for s in b.active if s not in fixed]
    predict = estimator(b)
    for r in fixed:
        problem = b.check(r, [s for s in fixed if s["id"] != r["id"]])
        if problem:
            fail("固定班次存在冲突，请先处理 " + r["name"] + " · " + problem)
        predict(r)
    model = cp_model.CpModel()
    candidates = []
    resources = defaultdict(list)
    people = defaultdict(list)
    for r in b.candidates(fixed, device, double):
        if len(candidates) >= 30000:
            fail("候选组合过多，请按设备局部排班")
        predict(r)
        x = model.new_bool_var("")
        candidates.append((x, r))
        resources["device", r["device_id"]].append((x, r))
        if r["material"]:
            resources["kit", r["material"]].append((x, r))
        people[r["user_id"]].append((x, r))
    for values in resources.values():
        for minute in {r["start"] for _, r in values}:
            model.add_at_most_one(
                x for x, r in values if r["start"] <= minute < r["end"]
            )
    early = next((s for s in b.supply if s["kind"] == "早班"), None)
    late = next((s for s in b.supply if s["kind"] == "晚班"), None)
    if early and late and early["end"] >= late["start"]:
        double = False
    for values in people.values():
        if not double:
            model.add_at_most_one(x for x, _ in values)
            continue
        for kind in ("早班", "晚班"):
            model.add_at_most_one(
                x
                for x, r in values
                if not r["double_ok"]
                or r["kind"] not in ("早班", "晚班")
                or r["kind"] == kind
            )

    def metric(name):
        return sum(r[name] for r in fixed if name in r) + sum(
            x * r[name] for x, r in candidates
        )

    seconds, cents = metric("seconds"), metric("cents")
    if mode == "成本优先":
        model.add(seconds >= max(1, round(floor * 3600)))
    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.linearization_level = 2
    solver.parameters.max_time_in_seconds = 0.65
    proof = []
    chosen = []

    def optimize(label, expr, lock=True):
        nonlocal chosen
        model.maximize(expr)
        status = solver.solve(model)
        if status == cp_model.INFEASIBLE:
            fail("无法满足最低产量，降低约束后再试")
        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            if not proof:
                fail("本次求解超时，请缩小范围重试")
            proof.append(label + "超时")
            return False
        chosen = [r for x, r in candidates if solver.value(x)]
        model.clear_hints()
        for x, _ in candidates:
            model.add_hint(x, solver.value(x))
        if lock:
            model.add(expr == solver.value(expr))
        proof.append(label + ("最优" if status == cp_model.OPTIMAL else "可行"))
        return status == cp_model.OPTIMAL

    ok = (
        optimize("覆盖", metric("minutes"))
        and optimize("整班", metric("whole"))
        and optimize("交接", -sum(x for x, r in candidates))
    )
    if ok and mode == "成本优先":
        # Dinkelbach：在已锁定覆盖、整班及交接数下最小化 W/E。
        for _ in range(8):
            e, w = solver.value(seconds), solver.value(cents)
            objective = w * seconds - e * cents
            ok = optimize("单位成本", objective, False)
            if not ok:
                break
            if solver.value(objective) == 0:
                model.add(objective == 0)
                break
        else:
            ok = False
    if ok:
        ok = optimize("产量", seconds)
    if ok:
        ok = optimize("成本", -cents)
    if ok:
        ok = optimize("偏好", metric("preferred"))
    if ok and mode == "平衡":
        ok = optimize("培养", metric("fair"))
    if ok:
        optimize("任务优先级", metric("priority"))
    total = fixed + chosen

    def value(k):
        return sum(r[k] for r in total)

    return (
        draft,
        chosen,
        dict(
            minutes=value("minutes"),
            strict=round(value("seconds") / 3600, 3),
            cost=value("cents") / 100,
            whole=value("whole"),
            proof=" · ".join(proof),
        ),
    )
