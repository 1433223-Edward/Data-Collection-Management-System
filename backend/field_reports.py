"""DCMS copy of salary counter reporting functions, adapted to scoped snapshots.

Derived from hourly_charts.py and report.py. No dependency on the old project,
HTML exports, CSVs or private offline payslips at runtime.
"""

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from .pay_rules import calculate
from .pay_service import rule_for
from .core import now


def hourly(pay, minutes):
    return (pay * 60 / minutes).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def summarize(eligible, payments):
    accounts = defaultdict(lambda: [0, Decimal(0), Decimal(0)])
    for key, minutes in eligible.items():
        person = accounts[key[1]]
        person[0] += minutes
        for index, pay in enumerate(payments[key], 1):
            person[index] += pay
    samples = []
    duration = sum(eligible.values())
    for index in [1, 2]:
        rates = [hourly(person[index], person[0]) for person in accounts.values()]
        bands = [[], [], []]
        for rate in rates:
            bands[int(rate >= 10) + int(rate >= 15)].append(rate)
        overall = (
            hourly(sum(person[index] for person in accounts.values()), duration)
            if duration
            else None
        )
        samples.append(dict(rates=rates, bands=bands, overall=overall))
    return samples


def average(values):
    if not values:
        return None
    return (sum(values) / len(values)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def review_status(facts, records):
    grouped = defaultdict(list)
    for key, info in facts.items():
        grouped[key[1]].append((info, records.get(key)))
    result = {}
    for account, rows in grouped.items():
        active = [(info, record) for info, record in rows if info["kind"] != "排除"]
        if any(record and record["pending"] for _, record in active):
            status = "未审完"
        elif any(not record or record["missing"] for _, record in active):
            status = "审核未知"
        elif not any(info["included"] for info, _ in active):
            status = "未计薪"
        else:
            status = "已审完"
        result[account] = status
    return result


def chart_data(attendance, payments):
    return [
        dict(
            overall=sample["overall"],
            count=len(sample["rates"]),
            bands=[
                dict(count=len(group), mean=average(group)) for group in sample["bands"]
            ],
        )
        for sample in summarize(attendance, payments)
    ]


def amount(keys, payments):
    return [sum(payments[key][index] for key in keys) for index in (0, 1)]


def duration(keys, records):
    return sum(records[key]["hours"][0] for key in keys)


def percent(numerator, denominator):
    return round(numerator * 100 / denominator, 2) if denominator else None


def period_data(
    start,
    end,
    facts,
    records,
    people,
    payments,
    devices,
    switch,
    approved_only=False,
    imported=frozenset(),
    stopped=frozenset(),
):
    selected = {key: info for key, info in facts.items() if start <= key[0] <= end}
    status = review_status(selected, records)
    paid = {key for key, info in selected.items() if info["included"]}
    if approved_only:
        paid = {key for key in paid if status[key[1]] == "已审完"}
        selected = {key: info for key, info in selected.items() if key in paid}
    timed = {
        key: selected[key]["attendance"] for key in paid if selected[key]["attendance"]
    }
    versions = [
        chart_data(
            {key: value for key, value in timed.items() if (key[0] >= switch) == newer},
            payments,
        )
        for newer in (False, True)
    ]
    by_person = defaultdict(list)
    by_day = defaultdict(list)
    for key in selected:
        by_day[key[0]].append(key)
        if key in paid:
            by_person[key[1]].append(key)
    employees = []
    for account, keys in by_person.items():
        measured = timed.keys() & set(keys)
        mins = sum(timed[key] for key in measured)
        uploaded = duration(keys, records)
        passed = sum(records[key]["hours"][1] for key in keys)
        valid = [passed, sum(records[key]["effective"] for key in keys)]
        employees.append(
            dict(
                name=people.get(account) or account,
                account=account,
                status=status[account],
                count=len(keys),
                pay=amount(keys, payments),
                mins=mins,
                hourly=[
                    hourly(pay, mins) if mins else None
                    for pay in amount(measured, payments)
                ],
                upload=uploaded,
                valid=valid,
                use=percent(duration(measured, records) * 60, mins),
                rates=[percent(value, uploaded) for value in valid],
            )
        )
    days = []
    for offset in range((end - start).days + 1):
        day = start + timedelta(days=offset)
        keys = by_day[day]
        planned = [
            key
            for key in keys
            if selected[key]["attendance"] and selected[key]["kind"] != "排除"
        ]
        captured = [
            key for key in keys if key in records and not records[key]["missing"]
        ]
        matched = set(planned).intersection(captured)
        minutes = sum(selected[key]["attendance"] for key in planned)
        paired = sum(selected[key]["attendance"] for key in matched)
        used = duration(matched, records)
        clients = sorted(
            {
                device.strip()
                for key in keys
                if key in records
                for device in records[key]["clients"].split(",")
                if device.strip()
            }
        )
        payroll_keys = [key for key in keys if key in paid]
        zero_day = day in imported and not keys and not approved_only
        days.append(
            dict(
                date=str(day),
                stopped=day in stopped,
                minutes=minutes,
                planned=len(planned),
                matched=len(matched),
                cost=amount(payroll_keys, payments) if payroll_keys else None,
                paidUpload=duration(payroll_keys, records) if payroll_keys else None,
                shifts=sum(selected[key]["shifts"] for key in planned),
                upload=duration(captured, records) if captured or zero_day else None,
                measured=used,
                utilization=percent(used * 60, paired),
                clients=clients,
                restricted=any(records[key]["filtered"] for key in captured),
                devices={} if approved_only else devices.get(day, {}),
            )
        )
    return dict(
        start=str(start),
        end=str(end),
        people=employees,
        days=days,
        pending=sum(status[person] == "未审完" for person in {key[1] for key in paid}),
        unknown=sum(
            status[person] == "审核未知" for person in {key[1] for key in paid}
        ),
        held=sum(
            not info["included"] and info["kind"] != "排除"
            for info in selected.values()
        ),
        paid=len(employees),
        count=len(paid),
        timedCount=len(timed),
        total=amount(paid, payments),
        upload=duration(paid, records),
        valid=[
            sum(employee["valid"][index] for employee in employees) for index in (0, 1)
        ],
        charts=chart_data(timed, payments),
        versions=versions,
    )


def scenarios(rule, pay, minutes):
    """One change at a time, repriced with the same rule as the actual person-day."""
    u, a, b = (Decimal(pay[k]) for k in ("uploaded", "strict", "ignored"))
    attended = Decimal(minutes) / 60
    scale = 1 + min(attended / 10, max(0, attended - u)) / u if u else 1
    tactile = (b - a) / 4
    other = (u - b) / 4
    result = []
    for upload, valid, relaxed in [
        (u * scale, a * scale, b * scale),
        (u, a + tactile, b),
        (u, a + other, b + other),
    ]:
        sim = calculate(
            rule,
            pay["kind"],
            pay["holiday"],
            upload,
            valid,
            relaxed,
            allowance_minutes=minutes,
        )
        result.append(
            [
                valid,
                Decimal(sim["effective"]),
                Decimal(sim["plan_a"]),
                Decimal(sim["plan_b"]),
            ]
        )
    return result


def build(c, start, end, days, entries, records, stops):
    # Only the account-filtered task/client contributions are used. Never use the
    # full cloud device report, which includes other sites in the same scene.
    measures = defaultdict(list)
    machines = defaultdict(list)
    for item in records:
        d = date.fromisoformat(item["day"])
        measures[d, item["account"]].append(item)
        machines[d, item["device_id"]].append(item)

    def hours(items):
        return [
            Decimal(sum(x[k] for x in items)) / 3600000
            for k in ("uploadedMs", "strictMs", "ignoredMs")
        ]

    quality = []
    devices = defaultdict(dict)
    for (d, device), items in sorted(machines.items()):
        if any(x["missing"] for x in items):
            continue
        u, a, b = hours(items)
        devices[d][device] = u
        quality.append(
            dict(
                date=str(d),
                device=device,
                u=u,
                a=a,
                touch=b - a,
                pending=sum(x["pending"] for x in items),
            )
        )
    facts, source, people, payments = {}, {}, {}, {}
    rows, blocked = [], []
    excluded = 0
    for entry in entries:
        from .field_roster import key as identity

        d = date.fromisoformat(entry["day"])
        account = entry["account"]
        key = d, account
        items = measures[d, identity(account)]
        people[account] = entry["name"]
        pay = entry["pay"]
        slots = entry["slots"]
        omit = entry["status"] in ("名单不计薪", "班次排除")
        kind = "排除" if omit else pay["kind"] if pay else "待核"
        facts[key] = dict(
            kind=kind,
            attendance=entry["minutes"],
            included=bool(pay),
            shifts=len(slots),
        )
        missing = any(x["missing"] for x in items)
        if items:
            source[key] = dict(
                hours=hours(items) if not missing else None,
                missing=missing,
                pending=entry["pending"],
                clients="",
                filtered=False,
                effective=Decimal(pay["effective"]) if pay else None,
            )
        if not pay:
            if omit:
                excluded += 1
            else:
                blocked.append(
                    [str(d), account, bool(not items or missing or entry["pending"])]
                )
            continue
        payments[key] = [Decimal(pay["plan_a"]), Decimal(pay["plan_b"])]
        u, a, b = source[key]["hours"]
        version, rule = rule_for(c, entry["day"])
        timed = entry["minutes"]
        rows.append(
            dict(
                date=str(d),
                id=account,
                name=entry["name"],
                shift="多段合并" if len(slots) > 1 else slots[0]["shift"] or "未指定",
                kind=kind,
                version=pay["model"],
                time=timed,
                pending=entry["pending"],
                u=u,
                a=a,
                relaxed=b,
                effective=Decimal(pay["effective"]),
                money=payments[key],
                fixed=Decimal(pay["base"]),
                reward=Decimal(pay["bonus"]),
                sims=scenarios(rule, pay, timed)
                if timed and not entry["pending"]
                else None,
            )
        )
    switch = date(2026, 12, 9)
    imported = {date.fromisoformat(day) for day in days}
    stopped = {
        date.fromisoformat(day) for day in stops if str(start) <= day <= str(end)
    } - {k[0] for k in facts}
    spans = []
    monday = start - timedelta(days=start.weekday())
    while monday <= end:
        spans.append((max(start, monday), min(end, monday + timedelta(days=6))))
        monday += timedelta(days=7)
    spans.reverse()
    spans.append((start, end))
    generated = now().replace("T", " ")[:19]

    def weekly(approved):
        return dict(
            periods=[
                period_data(
                    a,
                    b,
                    facts,
                    source,
                    people,
                    payments,
                    devices,
                    switch,
                    approved,
                    imported,
                    stopped,
                )
                for a, b in spans
            ],
            generated=generated,
            switch=str(switch),
            approvedOnly=approved,
        )

    return dict(
        weekly=weekly(False),
        approved=weekly(True),
        efficiency=dict(
            rows=rows,
            blocked=blocked,
            excluded=excluded,
            quality=quality,
            start=str(start),
            end=str(end),
            stops=sorted(map(str, stopped)),
            generated=generated,
        ),
    )
