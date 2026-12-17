"""XData 统计示例离线验收。Python 3.10+，仅标准库，无需账号或网络。"""

import base64
import csv
import io
import json
import math
import sys
import zipfile
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parent
EXAMPLES = ROOT / "examples"
DAYS = ("2026-10-26", "2026-10-27")
CUTOFF = "2026-10-29T00:00:00Z"
REPORTS = ("collection-clients", "collectors", "tasks", "screeners")
UP = "uploaded_duration_ms"
PASS = "passed_duration_ms"
PRODUCTION = {
    "上传时长毫秒": UP,
    "通过时长毫秒": PASS,
    "不考虑触觉问题的通过时长毫秒": "tactile_adjusted_passed_duration_ms",
    "上传条数": "uploaded_count",
    "已筛选条数": "screened_count",
    "筛选通过条数": "passed_count",
}
SCREENING = {
    "筛选时长毫秒": "screened_duration_ms",
    "筛选时长缺失条数": "screened_duration_missing_count",
    "筛选条数": "screened_count",
    "被抽检数": "sampled_count",
    "抽检通过数": "sample_passed_count",
    "抽检不通过数": "sample_failed_count",
    "覆盖已抽检数": "covered_count",
}


def check(ok, message):
    # 即使以 python -O 执行也保留每一项校验。
    if not ok:
        raise ValueError(message)


def same(actual, expected, label):
    if actual != expected:
        raise ValueError(f"{label}，应为 {str(expected)[:180]}，实际为 {str(actual)[:180]}")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def load_examples():
    spec = read_json(ROOT / "openapi.json")
    routes = {p.replace("{scene_id}", "42") for p, methods in spec["paths"].items()
              if "/analytics/" in p and "get" in methods}
    same(len(routes), 12, "OpenAPI 的统计 GET 路由数")
    requests = read_json(EXAMPLES / "requests.json")
    files = {p.name for p in EXAMPLES.glob("*.json")} - {"requests.json"}
    same(set(requests), files, "请求清单与响应文件")
    same(len(files), 29, "本地响应数")
    seen, data = set(), {}
    errors = {"error-400": "VALIDATION_ERROR", "error-401": "SESSION_INVALID",
              "error-403": "PERMISSION_DENIED"}
    for filename in sorted(files):
        name = Path(filename).stem
        url = urlsplit(requests[filename])
        check(not url.netloc and not url.scheme, f"{filename} 必须是本地示例路径")
        check(url.path.startswith("/api/v1/"), f"{name} 缺少 API 版本前缀")
        route = url.path.removeprefix("/api/v1")
        kind = next((kind for kind in REPORTS if name.startswith(kind)), "collection-clients")
        suffix = "/options" if name.endswith("-options") else ""
        if name.endswith(("-daily", "-export")):
            suffix = "/exports"
        same(route, f"/scenes/42/analytics/{kind}{suffix}", f"{name} 路由")
        query = parse_qs(url.query, strict_parsing=True)
        obj = read_json(EXAMPLES / filename)
        check(obj["correlation_id"], f"{name} 缺失关联 ID")
        if name in errors:
            check(obj["success"] is False and obj["error"]["retryable"] is False, name)
            same(obj["error"]["code"], errors[name], name)
            continue
        check(obj["success"] is True, f"{name} 响应失败")
        seen.add(route)
        data[name] = obj["data"]
        if name.endswith("-options"):
            same(query, {}, f"{name} 不带报表筛选")
            continue
        expected = {"date_from": DAYS[0], "date_to": DAYS[1], "as_of": CUTOFF,
                    "time_from": "00:00", "time_to": "23:59",
                    "grain": "summary" if name == "collectors-summary" else "day"}
        if name.startswith("screeners"):
            check("date_basis" not in query, f"{name} 按工作日期统计")
        else:
            expected["date_basis"] = "uploaded" if name == "tasks-uploaded" else "captured"
        if name.startswith("contributions"):
            expected["by_collector"] = "true"
        if name.endswith("-daily"):
            expected["split_by_day"] = "true"
        if name.endswith("-filtered-client"):
            expected["client_ids"] = "host-a"
        if name == "contributions-empty":
            expected["client_ids"] = "host-none"
        if name.startswith("contributions-task-"):
            expected["collection_task_ids"] = name.rsplit("-", 1)[1]
        if name == "contributions-identity-51":
            expected["identity_ids"] = "51"
        if not route.endswith("/exports"):
            same(data[name]["as_of"], CUTOFF, f"{name} 截止时间")
            expected["page_number"] = str(data[name]["page_number"])
            expected["page_size"] = "5" if "-page-" in name else "100"
        same(set(query), set(expected), f"{name} 参数清单")
        for key, value in expected.items():
            same(query[key], [value], f"{name} 参数 {key}")
    same(seen, routes, "实际覆盖的统计路由")
    for kind, key, ids in [
        ("tasks", "collection_task_id", {"61", "62"}),
        ("collectors", "identity_id", {"51", "52", "53"}),
        ("screeners", "identity_id", {"54"}),
        ("collection-clients", "client_id", {"host-a", "host-b"}),
    ]:
        same({row[key] for row in data[kind + "-options"]["items"]}, ids, f"{kind} 可选 ID")
    print("通过 | 29 个模拟响应，覆盖 12 个统计 GET 路由、4 组选项和 400/401/403 错误")
    return data


def check_totals(data):
    full = data["contributions"]
    pages = [data[f"contributions-page-{n}"] for n in (1, 2)]
    for n, page in enumerate(pages, 1):
        same(page["page_number"], n, "贡献明细页码")
        same(page["total_count"], 9, "分页返回的是全量行数")
        same(page["totals"], full["totals"], "每页重复全量合计，不得跨页相加")
        same(page["items"], full["items"][(n - 1) * 5:n * 5], f"第 {n} 页明细")
    for name, report in data.items():
        if "totals" not in report or "-page-" in name:
            continue
        rows = report["items"]
        same(report["total_count"], len(rows), f"{name} 全量行数")
        for key, total in report["totals"].items():
            if key == "latest_committed_at":
                continue
            values = [total, *(r[key] for r in rows)]
            check(all(type(v) is int and v >= 0 for v in values), f"{name} 的 {key} 应为非负整数")
            same(sum(values[1:]), total, f"{name} 的 {key} 明细合计")
    same(data["contributions-empty"]["items"], [], "无匹配设备时返回空数组")
    print("通过 | 固定 as_of，5 + 4 行还原全部 9 条贡献明细，分页合计只取一次，空结果为零")


def identity(row):
    return row.get("contribution", row)["identity_id"]


def grouped(rows, key):
    """按给定维度独立累加整数毫秒与条数，绝不累加占比或设备分母。"""
    result = defaultdict(Counter)
    for row in rows:
        result[key(row)].update({field: row[field] for field in PRODUCTION.values()})
    return dict(result)


def check_shares(rows, label):
    by_client = grouped(rows, lambda r: (r["period_start"], r["client_id"]))
    for row in rows:
        detail = row["contribution"]
        key = (row["period_start"], row["client_id"])
        for metric in (UP, PASS):
            denom = by_client[key][metric]
            same(detail["client_" + metric], denom, f"{label} {key} {metric} 分母")
            share = detail[metric.removesuffix("_ms") + "_share"]
            if denom:
                check(math.isclose(share, row[metric] / denom, rel_tol=1e-12), f"{label} {key} {metric} 占比不符")
            else:
                same(share, None, f"{label} {key} 零分母应返回 null")


def reconcile(data):
    rows = data["contributions"]["items"]
    by_day = grouped(rows, lambda r: r["period_start"])
    same({k: (v[UP], v[PASS]) for k, v in by_day.items()},
         {DAYS[0]: (4_350_708, 3_300_429), DAYS[1]: (6_900_985, 3_300_154)}, "每天上传/通过毫秒")
    for kind in ("tasks", "collectors", "collection-clients"):
        report = data[kind]
        same(grouped(report["items"], lambda r: r["period_start"]), by_day, f"{kind} 每日核对")
        same((report["totals"][UP], report["totals"][PASS]), (11_251_693, 6_600_583), f"{kind} 区间合计")
    for kind, key in [
        ("collectors", lambda r: (r["period_start"], identity(r))),
        ("collection-clients", lambda r: (r["period_start"], r["client_id"])),
        ("collectors-summary", identity),
    ]:
        expected = data[kind]["items"]
        same(len(grouped(expected, key)), len(expected), f"{kind} 分组唯一")
        same(grouped(rows, key), grouped(expected, key), f"{kind} 跨设备、人员或日期核对")

    check_shares(rows, "全量")
    split = {task: data["contributions-task-" + task]["items"] for task in ("61", "62")}
    tasks = data["tasks"]["items"]
    for task, parts in split.items():
        check_shares(parts, f"任务 {task}")
        daily = [r for r in tasks if r["collection_task_id"] == task]
        same(grouped(parts, lambda r: r["period_start"]), grouped(daily, lambda r: r["period_start"]),
             f"任务 {task} 每日明细")

    def key(row):
        return row["period_start"], row["client_id"], identity(row)

    same(len(grouped(rows, key)), len(rows), "每天每台设备每人仅一行")
    same(grouped(split["61"] + split["62"], key), grouped(rows, key), "按任务拆分后逐日逐设备逐人还原")
    uploaded = data["tasks-uploaded"]
    same(uploaded["totals"], data["tasks"]["totals"], "样例两种日期口径的区间总计")
    day1 = grouped(uploaded["items"], lambda r: r["period_start"])[DAYS[0]]
    same(by_day[DAYS[0]][UP] - day1[UP], 300_074, "切换上传日期后跨日的毫秒数")
    print("通过 | 两个任务按天、设备和人员交叉核对，区间上传 11,251,693 毫秒，通过 6,600,583 毫秒")
    return split


def check_filters(data):
    rows = data["contributions"]["items"]
    unassigned = [r for r in rows if identity(r) is None]
    same([(r["contribution"]["display_name"], r[UP]) for r in unassigned], [("未归属", 300_074)], "未归属")
    zero = [r for r in rows if r["contribution"]["client_passed_duration_ms"] == 0]
    same(len(zero), 2, "零通过时长分母样例数")
    only_51 = data["contributions-identity-51"]["items"]
    same(only_51, [r for r in rows if identity(r) == "51"], "筛选 51 号后设备当日分母和占比不变")
    selected = data["contributions-filtered-client"]
    same(selected["items"], [r for r in rows if r["client_id"] == "host-a"], "设备明细只取 host-a")
    # 数采员报表按人员和日期选组，组内包括其他设备，并跳过未归属。
    matching = {(r["period_start"], identity(r)) for r in selected["items"] if identity(r) is not None}
    filtered = data["collectors-filtered-client"]
    same(filtered["items"], [r for r in data["collectors"]["items"] if (r["period_start"], identity(r)) in matching],
         "按设备筛数采员应保留命中人员当天的所有设备")
    same((selected["totals"][UP], filtered["totals"][UP]), (7_050_774, 8_551_566), "两种设备筛选口径")
    print("通过 | 未归属、零分母、筛人保留分母。host-a 明细上传 7,050,774 毫秒，筛人报表 8,551,566 毫秒")


def check_screening(report):
    for row in report["items"]:
        same(row["sampled_count"], row["sample_passed_count"] + row["sample_failed_count"], "每日抽检数")
    totals = report["totals"]
    same(tuple(totals[key] for key in SCREENING.values()), (9_000_566, 1, 8, 4, 3, 1, 4), "筛选与抽检合计")
    first = next(row for row in report["items"] if row["period_start"] == DAYS[0])
    same((first["screened_duration_missing_count"], first["covered_count"], first["sampled_count"]),
         (1, 3, 2), "首日缺失条数、覆盖已抽检数和被抽检数")
    print("通过 | 筛选 8 条，已知时长 9,000,566 毫秒，缺失 1 条。抽检 4 条，通过 3 条，未通过 1 条")


def csv_fields(kind, row):
    fields = {"日期": row["period_start"]}
    metrics = SCREENING if kind == "screeners" else PRODUCTION
    fields.update({label: str(row[field]) for label, field in metrics.items()})
    if kind == "contributions":
        detail = row["contribution"]
        fields.update({"采集客户端ID": row["client_id"], "数采员ID": identity(row) or "",
                       "数采员": detail["display_name"]})
        for label, metric in (("上传", UP), ("通过", PASS)):
            share = detail[metric.removesuffix("_ms") + "_share"]
            fields[f"客户端当日{label}时长毫秒"] = str(detail["client_" + metric])
            fields[f"{label}时长占比"] = "" if share is None else f"{share:.2%}"
    else:
        # 常规任务、人员 CSV 只展示名称。这里比对多重集合，不用名称作为业务主键。
        fields["筛选员" if kind == "screeners" else "统计对象"] = row["display_name"]
        if kind == "collection-clients":
            fields["采集客户端ID"] = row["client_id"]
    return fields


def check_csv(kind, content, items, day=None):
    label = f"{kind} {day or '区间'} CSV"
    check(content.startswith("\ufeff"), f"{label} 缺少 UTF-8 BOM")
    reader = csv.DictReader(io.StringIO(content[1:], newline=""))
    rows = list(reader)
    same(len(set(reader.fieldnames)), len(reader.fieldnames), f"{label} 表头唯一")
    for row in rows:
        same((row["场景ID"], row["报表时间"], row["开始日期"], row["结束日期"]),
             ("42", CUTOFF, day or DAYS[0], day or DAYS[1]), f"{label} 范围")
        if kind == "screeners":
            for rate, top, base in (("抽检通过率", "抽检通过数", "被抽检数"),
                                    ("抽检覆盖率", "覆盖已抽检数", "筛选条数")):
                count = int(row[base])
                want = f"{int(row[top]) / count:.2%}" if count else "—"
                same(row[rate], want, f"{label} {rate}")
    details = [row for row in rows if row["日期"]]
    totals = [row for row in rows if not row["日期"]]
    same(len(totals), 0 if kind == "contributions" else 1, f"{label} 合计行数")
    expected = [csv_fields(kind, row) for row in items]
    columns = list(expected[0])
    actual_rows = Counter(tuple(row[col] for col in columns) for row in details)
    expected_rows = Counter(tuple(row[col] for col in columns) for row in expected)
    same(actual_rows, expected_rows, f"{label} 逐行对照 JSON，检查重复或遗漏")
    if totals:
        name = "筛选员" if kind == "screeners" else "统计对象"
        same(totals[0][name], "合计", f"{label} 合计标识")
    # 只加明细，合计行和重复的客户端当日分母均不参与求和。
    for col, field in (SCREENING if kind == "screeners" else PRODUCTION).items():
        total = sum(int(row[col]) for row in details)
        same(total, sum(row[field] for row in items), f"{label} {col}")
        if totals:
            same(totals[0][col], str(total), f"{label} {col} 合计行")


def check_exports(data):
    for kind in (*REPORTS, "contributions"):
        export = data[kind + "-export"]
        stem = f"{kind}-{DAYS[0]}-{DAYS[1]}"
        same(export["file_name"], stem + ".csv", "区间文件名")
        items = data[kind]["items"]
        check_csv(kind, export["content"], items)
        if kind not in ("contributions", "collectors"):
            continue
        daily = data[kind + "-daily"]
        same(daily["file_name"], stem + ".zip", "按日归档名")
        raw = base64.b64decode(daily["content"], validate=True)
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            same(sorted(archive.namelist()), [f"{kind}-{day}.csv" for day in DAYS], "每日文件清单")
            for day in DAYS:
                entry = archive.getinfo(f"{kind}-{day}.csv")
                check(entry.file_size < 1_000_000, "模拟 CSV 超出预期大小")
                text = archive.read(entry).decode("utf-8")
                check_csv(kind, text, [row for row in items if row["period_start"] == day], day)
    print("通过 | 5 份区间 CSV 与 2 个 ZIP 内共 4 份日表逐行匹配 JSON，无重复计入合计或分母")


def fictional_pay(split):
    """虚构示例，仅演示整数计算。单价和金额均不代表实际薪资。"""
    rates = {"61": 3000, "62": 4500}  # 分/小时
    numerator = 0
    for task, rate in rates.items():
        rows = [row for row in split[task] if identity(row) == "51"]
        check(all(r["passed_duration_missing_count"] == 0 for r in rows), f"任务 {task} 通过时长缺失，停止试算")
        millis = sum(row[PASS] for row in rows)
        numerator += millis * rate
        print(f"虚构试算 | 51 号全设备跨两日，任务 {task} 通过 {millis:,} 毫秒，单价 {rate:,} 分/小时")
    # 非负数四舍五入至分。各任务共用 3,600,000 毫秒/小时的分母，只在最后舍入一次。
    cents = (numerator + 1_800_000) // 3_600_000
    same((numerator, cents), (9_001_264_500, 2500), "虚构计价分子与结果")
    print(f"虚构试算 | 分子合计 {numerator:,}，一次四舍五入得 {cents:,} 分（{cents // 100}.{cents % 100:02d} 元）")


def main():
    data = load_examples()
    check_totals(data)
    split = reconcile(data)
    check_filters(data)
    check_screening(data["screeners"])
    check_exports(data)
    fictional_pay(split)
    print("离线验收全部通过。仅使用包内模拟数据，未连接真实服务。")


if __name__ == "__main__":
    # 保持终端与自动化日志中的中文编码一致。
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, IndexError, StopIteration,
            csv.Error, zipfile.BadZipFile) as exc:
        sys.exit(f"离线验收失败 | {exc}")
