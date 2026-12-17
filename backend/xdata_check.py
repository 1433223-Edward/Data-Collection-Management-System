"""Reconcile XData day reports using integer measurements, never displayed ratios."""

import base64, io, zipfile
from collections import defaultdict
from datetime import date, timedelta
from .xdata_client import REPORTS, KEYS, valid_id, check, Problem, SAMPLE, CUTOFF

UP = "uploaded_duration_ms"
PASS = "passed_duration_ms"
ADJ = "tactile_adjusted_passed_duration_ms"
MISS = tuple(k[:-2] + "missing_count" for k in (UP, PASS, ADJ))
FIELDS = (
    UP,
    PASS,
    ADJ,
    *MISS,
    "uploaded_count",
    "screened_count",
    "passed_count",
    "automatic_passed_count",
    "automatic_excluded_count",
    "tactile_only_excluded_count",
)
SCREEN = (
    "screened_duration_ms",
    "screened_duration_missing_count",
    "screened_count",
    "sampled_count",
    "sample_passed_count",
    "sample_failed_count",
    "covered_count",
)
DEVICE = (*FIELDS, "total_size_bytes")


def sum_rows(items, metrics):
    def total(k):
        values = [x[k] for x in items if x[k] is not None]
        return None if items and not values else sum(values)

    return {k: total(k) for k in metrics}


def dimensions(row):
    return (row["period_start"], row["client_id"], row["contribution"]["identity_id"])


def grouped(data, key, fields):
    groups = defaultdict(list)
    for r in data:
        groups[key(r)].append(r)
    return {k: sum_rows(rs, fields) for k, rs in groups.items()}


def compare(name, left, right):
    for key in left.keys() | right.keys():
        check(key in left and key in right, f"{name} 缺少分组 {key}")
        for col, val in left[key].items():
            check(
                right[key][col] == val,
                f"{name} {key} · {col} 不一致，明细 {val}，汇总 {right[key][col]}",
            )


def verify(kind, items, totals):
    fields = (
        SCREEN
        if kind == "screeners"
        else DEVICE
        if kind in ("collection-clients", "contributions")
        else FIELDS
    )
    for r in [*items, totals]:
        for k in fields:
            check(
                (k.endswith("_ms") and r[k] is None)
                or (type(r[k]) is int and r[k] >= 0),
                f"{kind} · {k} 不是有效计量",
            )
        if fields == SCREEN:
            check(
                r["sample_passed_count"] + r["sample_failed_count"]
                == r["sampled_count"]
                and r["covered_count"] <= r["screened_count"],
                "筛选与抽检计数不符",
            )
        else:
            check(
                r["uploaded_count"]
                >= r["screened_count"]
                >= r["passed_count"] + r["tactile_only_excluded_count"],
                f"{kind} 筛选计数不符",
            )
            if not any(r[k] for k in MISS) and all(
                r[k] != None for k in (UP, PASS, ADJ)
            ):
                check(r[PASS] <= r[ADJ] <= r[UP], f"{kind} 通过时长超出范围")
    computed = sum_rows(items, fields)
    if not items:
        check(all(totals[k] in (0, None) for k in fields), f"{kind} 空表合计异常")
    else:
        compare(kind, {"合计": computed}, {"合计": totals})
    if kind == "contributions":
        den = grouped(items, lambda r: dimensions(r)[:2], (UP, PASS))
        for r in items:
            for key in (UP, PASS):
                check(
                    den[dimensions(r)[:2]][key] == r["contribution"]["client_" + key],
                    "设备日贡献分母异常",
                )


def fetch(client, window):
    if client.mock:
        check(
            (window["date_from"], window["date_to"]) == SAMPLE
            and window["date_basis"] == "captured"
            and window.get("as_of", CUTOFF) == CUTOFF,
            "离线样例仅提供 2026-10-26 至 27 采集日快照",
        )
    reports = {}
    totals = {}
    options = {}

    def load(kind, task=None):
        items, total = client.pages(kind, window, task)
        verify(kind, items, total)
        return items, total

    for kind in REPORTS:
        reports[kind], totals[kind] = load(kind)
        if kind != "contributions":
            options[kind] = client.get(kind, {}, "options")["items"]
    task_ids = {x["collection_task_id"] for x in reports["tasks"]}
    check(None not in task_ids, "发现未归属任务，无法按单任务分解")
    check(
        task_ids.issubset({x["collection_task_id"] for x in options["tasks"]}),
        "统计出现不在任务选项中的 ID，请核对场景",
    )
    split = []
    for task in sorted(task_ids):
        check(valid_id(task), "任务编号无效")
        items, _ = load("contributions", task)
        split.extend(dict(r, collection_task_id=task) for r in items)
    for kind, dim in (
        ("tasks", lambda r: (r["period_start"], r["collection_task_id"])),
        ("collectors", lambda r: (r["period_start"], r["contribution"]["identity_id"])),
        ("collection-clients", lambda r: dimensions(r)[:2]),
        ("contributions", dimensions),
    ):
        metrics = FIELDS if kind in ("tasks", "collectors") else DEVICE
        match = (
            dimensions
            if kind == "contributions"
            else lambda r: (r["period_start"], r[KEYS[kind]])
        )
        compare(
            kind, grouped(split, dim, metrics), grouped(reports[kind], match, metrics)
        )
    return dict(reports=reports, totals=totals, options=options, split=split)


def diff(old, new):
    def indexed(data):
        return {(*dimensions(r), r["collection_task_id"]): r for r in data["split"]}

    a, b = indexed(old), indexed(new)
    changes = []
    for k in a.keys() | b.keys():
        x = a.get(k, {})
        y = b.get(k, {})
        change = {
            field: [x.get(field), y.get(field)]
            for field in DEVICE
            if x.get(field) != y.get(field)
        }
        if change or not x or not y:
            changes.append(
                dict(day=k[0], client=k[1], person=k[2], task=k[3], change=change)
            )
    return changes


def trial(split, rates):
    grouped_rows = defaultdict(list)
    for r in split:
        uid = r["contribution"]["identity_id"]
        if uid is not None:
            grouped_rows[uid].append(r)
    result = []
    for uid, items in grouped_rows.items():
        errors = set()
        numerator = 0
        lines = []
        for r in items:
            task = r["collection_task_id"]
            price = rates.get(task)
            if price is None:
                errors.add("缺单价 " + task)
            if r[PASS] is None or r["passed_duration_missing_count"]:
                errors.add("通过时长缺失")
            if not errors:
                numerator += r[PASS] * price
            lines.append(
                dict(
                    day=r["period_start"],
                    task=task,
                    client=r["client_id"],
                    ms=r[PASS],
                    rate=price,
                )
            )
        result.append(
            dict(
                identity=uid,
                lines=lines,
                errors=sorted(errors),
                numerator=None if errors else str(numerator),
                cents=None if errors else (numerator + 1800000) // 3600000,
            )
        )
    return result


def export(client, kind, window, daily):
    check(kind in REPORTS, "不支持的报表")
    params = window.copy()
    if kind == "screeners":
        params.pop("date_basis", None)
    if daily:
        params["split_by_day"] = "true"
    data = client.get(kind, params, "exports")
    start, end = params["date_from"], params["date_to"]
    name = f"{kind}-{start}-{end}." + ("zip" if daily else "csv")
    check(data["file_name"] == name, "导出文件名不符")
    if not daily:
        check(isinstance(data["content"], str) and data["content"].strip(), "空 CSV")
        return name, data["content"].encode("utf-8")
    try:
        raw = base64.b64decode(data["content"], validate=True)
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            first = date.fromisoformat(start)
            expected = [
                f"{kind}-{first + timedelta(days=i)}.csv"
                for i in range((date.fromisoformat(end) - first).days + 1)
            ]
            check(
                sorted(z.namelist()) == expected
                and sum(i.file_size for i in z.infolist()) <= 64 * 1024**2,
                "日表清单不完整或超出大小限制",
            )
            for f in expected:
                z.read(f).decode("utf-8-sig")
        return name, raw
    except (ValueError, zipfile.BadZipFile, RuntimeError, NotImplementedError) as exc:
        raise Problem("日表压缩包无效") from exc
