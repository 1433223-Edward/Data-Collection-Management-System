"""Compute operational metrics from complete, reconciled XData capture days only."""

from collections import defaultdict
from datetime import date, datetime, timedelta
import re
from .core import fail, rows, setting, require
from .xdata_archive import archive
from .xdata_client import STAGING, Problem
from .xdata import payload
from .xdata_check import UP, PASS, ADJ
from .field_roster import attendance, directory, matches, label


def order(batch):
    stamp = batch["cutoff"]
    frac = re.search(r"[.,](\d+)", stamp)
    tail = int(((frac[1] if frac else "") + "000000000")[:9])
    return datetime.fromisoformat(stamp), tail, batch["id"]


def selected(a, scene, start, end):
    # Select whole days, so rows removed by re-screening are not carried forward.
    found = {}
    batches = rows(
        a,
        """select id,start,end,cutoff,digest from xdata_batches
      where site_id=1 and scene=? and source=? and error is null and status='已对账'
      and basis='captured' and snapshot is not null and start<=? and end>=?""",
        (scene, STAGING, end, start),
    )
    for batch in sorted(batches, key=order, reverse=True):
        d = date.fromisoformat(max(start, batch["start"]))
        last = date.fromisoformat(min(end, batch["end"]))
        while d <= last:
            found.setdefault(d.isoformat(), batch)
            if d == last:
                break
            d += timedelta(days=1)
    return found


def facts(scene, start, end, members=None, *, observe=None):
    names = {"user_id": {}, "task_id": {}, "device_id": {}}
    records = []
    allowed = {}
    with archive(scene) as a:
        if a is None:
            fail("本场景的云端归档暂不可用", 503)
        days = selected(a, scene, start, end)
        ids = defaultdict(set)
        for day, batch in days.items():
            ids[batch["id"]].add(day)
        for bid, dates in ids.items():
            raw = a.db.execute(
                "select digest,snapshot from xdata_batches where id=?", (bid,)
            ).fetchone()
            data = payload(raw)
            if observe is not None:
                observe(data, dates)
            matched = (
                matches(data["reports"]["collectors"], members)
                if members is not None
                else None
            )
            if matched is not None:
                for uid, account in matched.items():
                    if allowed.setdefault(uid, account) != account:
                        fail("不同批次的采集账号不一致，请核对人员对照", 409)
            for kind, field, external in (
                ("collectors", "user_id", "identity_id"),
                ("tasks", "task_id", "collection_task_id"),
                ("collection-clients", "device_id", "client_id"),
            ):
                for r in data["reports"][kind]:
                    if r["period_start"] in dates:
                        value = r[external] or "unassigned"
                        names[field].setdefault(
                            value,
                            (r.get("display_name") or value)
                            if r[external]
                            else "未归属",
                        )
            for r in data["split"]:
                if r["period_start"] not in dates:
                    continue
                uid = r["contribution"]["identity_id"] or "unassigned"
                if matched is not None and uid not in matched:
                    continue
                records.append(
                    dict(
                        **({"account": matched[uid]} if matched is not None else {}),
                        day=r["period_start"],
                        batch=bid,
                        user_id=uid,
                        task_id=r["collection_task_id"],
                        device_id=r["client_id"],
                        uploadedMs=r[UP],
                        strictMs=r[PASS],
                        ignoredMs=r[ADJ],
                        uploadedCount=r["uploaded_count"],
                        screened=r["screened_count"],
                        passed=r["passed_count"],
                        pending=r["uploaded_count"] - r["screened_count"],
                        missing=sum(
                            r[k[:-2] + "missing_count"] for k in (UP, PASS, ADJ)
                        ),
                    )
                )
    if members is not None:
        for column in names:
            used = {r[column] for r in records}
            names[column] = {k: v for k, v in names[column].items() if k in used}
        names["user_id"] = {
            uid: label(members[allowed[uid]]) for uid in names["user_id"]
        }
    return days, names, records


def divide(a, b):
    return a / b if b and a is not None else None


def bounds(scene):
    with archive(scene) as a:
        if a is None:
            fail("未找到本机场景归档", 503)
        start, end = a.db.execute(
            """select min(start),max(end) from xdata_batches
            where site_id=1 and scene=? and source=? and basis='captured' and status='已对账' and error is null""",
            (scene, STAGING),
        ).fetchone()
        if not end:
            fail("尚无按采集日拉取的快照")
        return max(
            start, (date.fromisoformat(end) - timedelta(days=30)).isoformat()
        ), end


def metrics(items, known=True):
    def amount(field):
        if not known or any(x[field] is None for x in items):
            return None
        return sum(x[field] for x in items)

    def hours(ms):
        return divide(ms, 3600000)

    uploaded, strict, ignored = map(amount, ("uploadedMs", "strictMs", "ignoredMs"))
    passed = amount("passed")
    screened = amount("screened")
    missing = amount("missing")
    return dict(
        uploadedMs=uploaded,
        strictMs=strict,
        ignoredMs=ignored,
        uploaded=hours(uploaded),
        strict=hours(strict),
        ignored=hours(ignored),
        rate=None if missing else divide(strict, uploaded),
        passRate=divide(passed, screened),
        missing=missing,
        uploadedCount=amount("uploadedCount"),
        screened=screened,
        passed=passed,
        pending=amount("pending"),
        people=len({x["user_id"] for x in items} - {"unassigned"}) if known else None,
        clients=len({x["device_id"] for x in items}) if known else None,
        taskCount=len({x["task_id"] for x in items}) if known else None,
        n=len({(x["user_id"], x["day"]) for x in items if x["user_id"] != "unassigned"})
        if known
        else None,
        total=None,
        cost=None,
        costB=None,
        hours=None,
        recorded=None,
        paid=0,
        efficiency=None,
        awaiting=None,
        target=None,
        recordTarget=None,
        achievement=None,
    )


def profiles(c, start, end, uid=None):
    from .field import field_window, links, price, wage_summary
    from .newcomers import Newcomers, permitted

    personal = c.role == "student"
    if personal:
        if uid != c.uid:
            fail("只能查看本人档案", 403)
    else:
        require(c, "roster")
        require(c, "xdata")
    members = directory(c)
    if members is None:
        return dict(fieldSite=None, members=[])
    if uid is not None:
        bound = links(c)
        members = {
            k: v
            for k, v in members.items()
            if k in bound
            and bound[k]["id"] == uid
            and bound[k]["name"].strip() == v["name"]
            and v["group"] == "active"
        }
        if not members:
            return dict(fieldSite=None, members=[])
    scene = setting(c, "cloud_scene")
    show_pay = personal or c.can("pay")
    notes = {}
    if c.can("people"):
        notes = {
            (n["account"], n["name"]): dict(
                body=n["body"], revision=n["revision"], stamp=n["stamp"]
            )
            for n in rows(
                c,
                "select account,name,body,revision,stamp from field_notes where site_id=? and scene=?",
                (c.site, scene),
            )
        }
    try:
        if start is None and end is None:
            start, end = field_window(scene, members)
        if not start or not end or not 0 <= (end - start).days < 366:
            fail("请选择 1 到 366 天")
        newcomers = Newcomers(c, members) if uid is None and permitted(c) else None
        days, names, records = facts(
            scene, start.isoformat(), end.isoformat(), members,
            observe=newcomers.collect if newcomers else None,
        )
    except Problem as exc:
        fail(str(exc), 503)
    calendar = [
        (start + timedelta(days=i)).isoformat() for i in range((end - start).days + 1)
    ]
    by_account = defaultdict(list)
    for row in records:
        by_account[row["account"]].append(row)

    def totals(items, known=True):
        t = metrics(items, known)
        return {
            k: t[k]
            for k in (
                "uploaded",
                "strict",
                "rate",
                "passRate",
                "uploadedCount",
                "screened",
                "passed",
                "pending",
                "missing",
            )
        }

    def profile(account, person):
        items = by_account[account]
        grouped = defaultdict(list)
        for row in items:
            for field in ("day", "task_id", "device_id"):
                grouped[field, row[field]].append(row)

        def distribution(field):
            groups = [
                dict(id=value, name=names[field][value], **totals(rows))
                for (col, value), rows in grouped.items()
                if col == field
            ]
            return sorted(groups, key=lambda r: r["strict"] or 0, reverse=True)

        plan = {d: person["plan"][d] for d in calendar if d in person["plan"]}
        daily = [dict(day=d, **totals(grouped["day", d], d in days)) for d in calendar]
        paired_minutes = recorded_ms = strict_ms = paired_days = 0
        wages = []
        for entry in daily:
            day = entry["day"]
            slots = plan.get(day, [])
            minutes, note = attendance(slots)
            entry.update(
                attendanceMinutes=minutes,
                attendanceNote=note,
                efficiency=None,
                strictEfficiency=None,
            )
            contributions = grouped["day", day]
            if show_pay and (slots or contributions):
                row = price(c, day, person, slots, contributions, day in days)
                wages.append(row)
                summary = wage_summary([row])
                entry["salary"] = dict(
                    status=row["status"],
                    total=summary["total"],
                    hourly=summary["hourly"],
                )
            # Never compare a full day's cloud output with only part of its attendance.
            if (
                minutes
                and day in days
                and not entry["missing"]
                and entry["uploaded"] is not None
                and entry["strict"] is not None
                and not any(s["action"] == "排除" for s in slots)
            ):
                uploaded = sum(r["uploadedMs"] for r in contributions)
                strict = sum(r["strictMs"] for r in contributions)
                entry["efficiency"] = uploaded / (minutes * 60000)
                entry["strictEfficiency"] = strict / (minutes * 60000)
                paired_days += 1
                paired_minutes += minutes
                recorded_ms += uploaded
                strict_ms += strict
        timed = [d["attendanceMinutes"] for d in daily if d["attendanceMinutes"]]
        active = [r["day"] for r in daily if r["uploadedCount"]]
        return {
            **{
                k: person[k]
                for k in ("account", "name", "pinyin", "role", "status", "group")
            },
            "plan": plan
            if show_pay
            else {
                day: [{k: v for k, v in slot.items() if k != "rate"} for slot in slots]
                for day, slots in plan.items()
            },
            **(
                {
                    "note": notes.get(
                        (account, person["name"]), dict(body="", revision=0, stamp=None)
                    )
                }
                if c.can("people")
                else {}
            ),
            **({"salary": wage_summary(wages)} if show_pay else {}),
            "attendanceDays": len(timed),
            "attendanceMinutes": sum(timed) if timed else None,
            "pairedDays": paired_days,
            "pairedMinutes": paired_minutes,
            "pairedUploaded": recorded_ms / 3600000 if paired_days else None,
            "efficiency": divide(recorded_ms, paired_minutes * 60000),
            "strictEfficiency": divide(strict_ms, paired_minutes * 60000),
            "scheduledDays": sum(
                any(s["action"] != "排除" for s in slots) for slots in plan.values()
            ),
            "activeDays": len(active) if days else None,
            "lastDay": max(active, default=None),
            "daily": daily,
            "tasks": distribution("task_id"),
            "devices": distribution("device_id"),
            **totals(items, bool(days)),
        }

    return dict(
        fieldSite=setting(c, "field_roster")["site"],
        start=start,
        end=end,
        daysCovered=len(days),
        **({"newcomers": newcomers.result()} if newcomers else {}),
        members=[profile(k, v) for k, v in members.items()],
    )


def summary(c, start, end, filters=None, detail=True):
    scene = setting(c, "cloud_scene")
    require(c, "xdata")
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    length = (last - first).days + 1
    if not 1 <= length <= 366:
        fail("请选择 1 到 366 天")
    filters = filters or {}
    if any(filters.get(k) for k in ("kind", "version", "glove")):
        fail("云端统计没有班型、工资制度或手套编号")
    try:
        days, names, records = facts(scene, start, end, directory(c))
    except Problem as exc:
        fail(str(exc), 503)

    # Each field is a union of values. Apply all fields to the same contribution
    # before computing any per-day or per-entity aggregate.
    selected_values = {}
    for k in (*names, "day"):
        value = filters.get(k)
        if value:
            selected_values[k] = {value} if isinstance(value, str) else set(value)
    if "user_id" in selected_values and not c.can("pay"):
        fail("按人查询需财务授权", 403)
    calendar = [(first + timedelta(days=i)).isoformat() for i in range(length)]
    requested = selected_values.get("day")
    if requested and not requested.issubset(calendar):
        fail("勾选的采集日必须在查询范围内")
    dates = [day for day in calendar if not requested or day in requested]
    covered = [days[day] for day in dates if day in days]

    def match(row):
        if any(row[k] not in values for k, values in selected_values.items()):
            return False
        if (
            filters.get("review")
            and ("待审" if row["pending"] else "已审") != filters["review"]
        ):
            return False
        return True

    grouped = defaultdict(list)
    by_day = defaultdict(list)
    filtered = []
    for r in records:
        if not match(r):
            continue
        for k in names:
            grouped[k, r[k]].append(r)
        filtered.append(r)
        by_day[r["day"]].append(r)
    daily = []
    for day in dates:
        ref = days.get(day, {})
        daily.append(
            dict(
                day=day,
                batch=ref.get("id"),
                cutoff=ref.get("cutoff"),
                **metrics(by_day[day], bool(ref)),
            )
        )
    result = dict(
        source="XData",
        fieldSite=setting(c, "field_roster", {}).get("site"),
        scene=scene,
        start=start,
        end=end,
        daysCovered=len(covered),
        daysRequested=len(dates),
        cutoff=max(covered, key=order)["cutoff"] if covered else None,
        totals=metrics(filtered, bool(covered)),
        daily=daily,
    )
    if detail:
        result["syncedDates"] = sorted(days)
        result["matchedRows"] = len(filtered)
        result["choices"] = {}
        for kind, col in (
            ("persons", "user_id"),
            ("tasks", "task_id"),
            ("devices", "device_id"),
        ):
            result["choices"][col] = [dict(id=k, name=v) for k, v in names[col].items()]
            result[kind] = [
                dict(id=k, name=v, **metrics(grouped[col, k]))
                for k, v in names[col].items()
                if grouped[col, k]
            ]
        if c.can("pay"):
            result["lines"] = [
                dict(
                    **r,
                    person=names["user_id"][r["user_id"]],
                    device=names["device_id"][r["device_id"]],
                    task=names["task_id"][r["task_id"]],
                )
                for r in filtered
            ]
    return result
