from statistics import median
import json
from collections import defaultdict, Counter
from datetime import date, timedelta
from decimal import Decimal
from .core import one, rows, setting, fail
from .ops_events import production
from .plan_engine import config


def ratio(a, b):
    return a / b if b and a is not None else None


def add(xs):
    v = [x for x in xs if x is not None]
    return sum(v) if v else None


def money(xs, k):
    v = add(Decimal(x[k]) for x in xs if x.get(k) != None)
    return float(v) if v is not None else None


def funnel(c):
    entries = rows(
        c,
        """select u.id,u.status,u.qualified,u.role,m.visited,
        (select count(distinct day) from attendance where user_id=u.id) visits,
        (select count(*) from progress p join courses t on t.id=p.course_id and p.version=t.version where p.user_id=u.id and t.active and p.finished is not null) done,
        (select min(started) from progress where user_id=u.id) start,
        (select max(finished) from progress where user_id=u.id) finish,
        exists(select 1 from onboarding_exams where user_id=u.id) confirmed,
        (exists(select 1 from exams where user_id=u.id and passed=1) or
         exists(select 1 from onboarding_exams where user_id=u.id and passed=1)) passed,
        exists(select 1 from practical where user_id=u.id and passed=1) practice,
        exists(select 1 from quality where user_id=u.id and uploaded>0) produced
        from users u left join onboarding_members m on m.user_id=u.id
        where site_id=? and role in ('applicant','trainee','student')""",
        (c.site,),
    )
    n = one(c, "select count(*) n from courses where site_id=? and active", (c.site,))[
        "n"
    ]
    count = lambda test: sum(bool(test(x)) for x in entries)
    d = {
        "报名": len(entries),
        "审核": count(lambda x: x["status"] == "待实操" if x["role"] == "applicant"
                    else x["status"] not in ["已报名", "待审核"]),
        "开始学习": count(lambda x: x["start"] or x["visited"] or x["confirmed"]),
        # Opening materials does not prove completion. Count an explicit
        # confirmation at exam start, never infer external playback duration.
        "完成课程": count(lambda x: x["confirmed"] or (n and x["done"] == n)),
        "考试通过": count(lambda x: x["passed"]),
        "首次到场": count(lambda x: x["visits"]),
        "实操通过": count(lambda x: x["practice"]),
        "首次采集": count(lambda x: x["produced"]),
        "参与三次": count(lambda x: x["visits"] >= 3),
        "稳定参与": count(lambda x: x["visits"] >= 5),
    }
    from datetime import datetime

    spans = [
        (
            datetime.fromisoformat(x["finish"]) - datetime.fromisoformat(x["start"])
        ).total_seconds()
        / 60
        for x in entries
        if x["finish"] and x["done"] == n
    ]
    cost = setting(c, "rules", {}).get("trainingCost")
    return {
        "funnel": d,
        "trainingMinutes": ratio(sum(spans), len(spans)),
        "acquisition": ratio(float(cost), d["稳定参与"]) if cost else None,
    }


def summary(c, start, end, filters=None, detail=True):
    if setting(c, "cloud_scene"):
        from .cloud_metrics import summary as cloud_summary

        return cloud_summary(c, start, end, filters, detail)
    filters = filters or {}
    days = (date.fromisoformat(end) - date.fromisoformat(start)).days + 1
    if not 1 <= days <= 366:
        fail("请选择 1 到 366 天")
    scope = (c.site, start, end)

    def read(t):
        return rows(
            c, f"select * from {t} where site_id=? and day between ? and ?", scope
        )

    shifts = read("shifts")
    key = lambda x: (x["user_id"], x["day"])
    scheduled = defaultdict(list)
    for s in shifts:
        if s["status"] in ("已发布", "已确认"):
            scheduled[key(s)].append(s)
    pay = {key(x): x for x in read("payroll")}
    present = defaultdict(int)
    for x in read("attendance"):
        present[key(x)] += x["end"] - x["start"]
    snapshots = {k: json.loads(v["snapshot"]) for k, v in pay.items()}
    for k, snap in snapshots.items():
        if k not in present and snap.get("minutes"):
            present[k] = snap["minutes"]
    for adj in rows(
        c,
        """select a.id,a.delta,p.user_id,p.day from payroll_adjustments a
            join payroll p on p.id=a.payroll_id where p.site_id=? and p.day between ? and ?
            and a.settled is not null and p.status='已结算'""",
        scope,
    ):
        k = key(adj)
        if not any(x["id"] == adj["id"] for x in snapshots[k].get("adjustments", [])):
            for field in ("total", "plan_a", "plan_b"):
                pay[k][field] = str(Decimal(pay[k][field]) + Decimal(adj["delta"]))

    def match(x):
        k = key(x)
        for name in ["user_id", "device_id", "task_id"]:
            if filters.get(name) and str(x.get(name)) != filters[name]:
                return False
        if filters.get("kind") and not any(
            s["kind"] == filters["kind"]
            for s in snapshots.get(k, {}).get("segments") or scheduled.get(k, [])
        ):
            return False
        if (
            filters.get("version")
            and pay.get(k, {}).get("version") != filters["version"]
        ):
            return False
        if (
            filters.get("review")
            and ("待审" if x["pending"] else "已审") != filters["review"]
        ):
            return False
        if filters.get("glove") and not one(
            c,
            """select 1 from events where site_id=? and day=? and device_id=? and user_id=? and component_id=?""",
            (c.site, x["day"], x["device_id"], x["user_id"], filters["glove"]),
        ):
            return False
        return True

    allq = read("quality")
    q = [x for x in allq if match(x)]
    counts = Counter(key(x) for x in allq)
    entire = {key(x) for x in q} - {key(x) for x in allq if not match(x)}

    def metrics(data, extra=()):
        keys = {key(x) for x in data}
        complete = {
            k for k, v in Counter(key(x) for x in data).items() if counts[k] == v
        }
        ps = [
            pay[k]
            for k in complete.union(extra)
            if k in pay and pay[k]["total"] is not None
        ]
        paired = {k for k in complete if present.get(k)}
        ta = sum(present[k] for k in paired) / 60 if paired else None
        u = add(x["uploaded"] for x in data)
        e = add(x["strict"] for x in data)
        r = add(x["recorded"] for x in data)
        w = money(ps, "total")
        b = money(ps, "plan_b")
        a = money(ps, "plan_a")
        cost_ready = keys == complete and keys.issubset({key(x) for x in ps})
        p_hours = [
            (float(x["total"]), present[key(x)] / 60) for x in ps if present.get(key(x))
        ]
        return dict(
            n=len(keys),
            people=len({x["user_id"] for x in data}),
            paid=len(ps),
            hours=ta,
            recorded=r,
            uploaded=u,
            strict=e,
            total=w,
            plan_a=a,
            plan_b=b,
            compensation=add(
                (x["ignored"] - x["strict"])
                * float(snapshots.get(key(x), {}).get("rule", {}).get("comp", 0.8))
                for x in data
                if x["ignored"] != None and x["strict"] != None
            ),
            pending=sum(x["pending"] or 0 for x in data),
            awaiting=add(
                max(0, x["recorded"] - x["uploaded"])
                for x in data
                if x["recorded"] is not None and x["uploaded"] is not None
            ),
            rate=ratio(e, u),
            uploadRate=ratio(add(x["uploaded"] for x in data if key(x) in paired), ta),
            efficiency=ratio(add(x["strict"] for x in data if key(x) in paired), ta),
            cost=ratio(w, e) if cost_ready else None,
            costB=ratio(b, e) if cost_ready else None,
            unmatched=len(keys - {key(x) for x in ps}),
            reviewed=add(x["strict"] for x in data if x["pending"] == 0),
            ignored=add(x["ignored"] for x in data),
            hourly=ratio(sum(v for v, h in p_hours), sum(h for v, h in p_hours)),
            median=median(v / h for v, h in p_hours) if p_hours else None,
            **{k: money(ps, k) for k in ("base", "bonus", "performance")},
        )

    unfiltered = not any(
        filters.get(k)
        for k in (
            "user_id",
            "device_id",
            "task_id",
            "kind",
            "version",
            "review",
            "glove",
        )
    )
    extra = set(pay) - entire if unfiltered else set()
    totals = metrics(q, extra)
    devices = rows(c, "select id,name,status from devices where site_id=?", (c.site,))
    count = sum(d["status"] != "备用" for d in devices)
    target = 5 * count
    totals.update(
        target=target * days,
        recordTarget=count * days * 8,
        achievement=ratio(totals["strict"], target * days),
    )
    capacity = demand = 0
    daily = []
    for i in range(days):
        d = (date.fromisoformat(start) + timedelta(days=i)).isoformat()
        cfg = config(c, d)
        capacity += (cfg["end"] - cfg["start"]) * count
        demand += sum((t["end"] - t["start"]) * t["count"] for t in cfg["templates"])
        m = metrics([x for x in q if x["day"] == d], [k for k in extra if k[1] == d])
        daily.append(dict(day=d, achievement=ratio(m["strict"], target), **m))
    totals.update(
        coverage=ratio(
            sum(s["end"] - s["start"] for v in scheduled.values() for s in v), demand
        ),
        utilization=ratio(totals["recorded"], capacity / 60),
    )
    result = dict(start=start, end=end, totals=totals, daily=daily, **funnel(c))
    if not detail:
        return result

    def groups(col, names):
        return [
            dict(id=i, name=n, **metrics([x for x in q if x[col] == i]))
            for i, n in names.items()
        ]

    people = {
        r["id"]: r["name"]
        for r in rows(
            c,
            "select id,name from users where site_id=? and (qualified or role='student')",
            (c.site,),
        )
    }
    devices = groups("device_id", {r["id"]: r["name"] for r in devices})
    persons = groups("user_id", people)
    if not c.can("pay"):
        for row in persons:
            for field in (
                "base",
                "bonus",
                "performance",
                "total",
                "cost",
                "costB",
                "hourly",
                "median",
                "plan_a",
                "plan_b",
            ):
                row.pop(field, None)
    losses = Counter()
    faults = Counter()
    for day in daily[-31:]:
        for v in production(day["day"], c):
            if v["status"] == "备用":
                continue
            losses.update(v["loss"])
            faults[v["name"]] += v["fault_seconds"]
    result.update(
        devices=devices,
        persons=persons,
        losses=losses,
        faults=faults,
        tasks=rows(c, "select id,name from tasks where site_id=?", (c.site,)),
        versions=list({p["version"] for p in pay.values()}),
        systems={
            k: metrics([x for x in q if pay.get(key(x), {}).get("version") == k])
            for k in {p["version"] for p in pay.values()}
        },
    )
    return result
