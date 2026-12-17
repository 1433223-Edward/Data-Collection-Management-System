"""Read-only adapters for platform daily CSV, roster and pay reconciliation books."""

import csv
import re
from datetime import date
from decimal import Decimal as D
from io import BytesIO, StringIO
from zipfile import ZipFile

import openpyxl

from .pay_rules import MULTI, dec

FIELDS = {
    "username": "统计对象 人员账号 账号 原始账号 username",
    "name": "姓名 name",
    "day": "日期 day",
    "device": "主机编号 设备ID 采集客户端ID device_id",
    "task": "任务编号 任务ID task_id",
    "recorded": "录制时长小时 录制时长 recorded",
    "uploaded": "上传时长小时 上传时长 上传(h) uploaded",
    "strict": "通过时长小时 严格通过时长 strict",
    "ignored": "不考虑触觉问题的通过时长小时 忽略触觉通过时长 忽略触觉(h) ignored",
    "pending": "未筛选条数 pending",
    "reason": "失败原因 reason",
    "segment": "段号 segment",
}


def strings(values):
    return [str(v).strip() if v is not None else "" for v in values]


def sheets(filename, b):
    if filename.lower().endswith(".csv"):
        try:
            content = b.decode("utf-8-sig")
        except UnicodeDecodeError:
            content = b.decode("gb18030")
        yield "", csv.reader(StringIO(content)), {}
    elif filename.lower().endswith(".xlsx"):
        with ZipFile(BytesIO(b)) as z:
            if sum(m.file_size for m in z.infolist()) > 36 * 1024**2:
                raise ValueError("解压文件过大")
        w = openpyxl.load_workbook(
            BytesIO(b), read_only=True, data_only=True, keep_links=False
        )
        try:
            if "标准排班" in w.sheetnames:
                members = {}
                if "人员对照" in w.sheetnames:
                    for row in w["人员对照"].iter_rows(
                        min_row=7, max_col=7, values_only=True
                    ):
                        _, account, _, _, _, state, scope = strings(row)
                        if account:
                            members[account] = (
                                "不计入" if state == "仅来一次后退出" else scope
                            )
                names = ["标准排班"]
            elif "薪资汇总" in w.sheetnames:
                names = [
                    n for n in w.sheetnames if re.fullmatch(r"\d{4}-\d{2}-\d{2}", n)
                ]
                members = {}
            else:
                names, members = [w.sheetnames[0]], {}
            for name in names:
                sheet = w[name]
                if (sheet.max_row or 0) > 10000 or (sheet.max_column or 0) > 150:
                    raise ValueError("工作表过大")
                yield name, sheet.values, members
        finally:
            w.close()
    else:
        raise ValueError("仅接受 CSV、XLSX")


def minutes(period):
    if not period:
        return None
    start, end = period.split("-")

    def parse(t):
        h, m = map(int, t.split(":"))
        if not (0 <= h <= 24 and 0 <= m < 60 and h * 60 + m <= 1440):
            raise ValueError("时段有误")
        return h * 60 + m

    a, b = parse(start), parse(end)
    if a >= b:
        raise ValueError("时段起止有误")
    return [a, b]


def parse(filename, b, mapping):
    result = []
    fileday = re.findall(r"\d{4}-\d\d-\d\d", filename)
    if len(fileday) > 1:
        raise ValueError("请使用单日平台报表或包含日期列的明细表")
    for sheet, data, members in sheets(filename, b):
        roster = sheet == "标准排班"
        book = bool(re.fullmatch(r"\d{4}-\d\d-\d\d", sheet))
        header = None
        total = None
        subtotal = D(0)
        for line, values in enumerate(data, 1):
            if line > 10000 or len(result) > 10000:
                raise ValueError("每批最多一万行")
            cells = strings(values)
            if not header:
                if line > 20:
                    break
                found = {
                    key: next(
                        (
                            s
                            for s in [mapping.get(key)] + spec.split()
                            if s and s in cells
                        ),
                        None,
                    )
                    for key, spec in FIELDS.items()
                }
                if book and "通过 A(h)" in cells:
                    found["strict"] = "通过 A(h)"
                if (found["username"] or found["name"] or found["device"]) and (
                    roster or found["uploaded"]
                ):
                    header = cells
                    isdevice = bool(
                        "采集客户端ID" in cells
                        and "上传体积字节" in cells
                        or not (found["username"] or found["name"])
                        and found["device"]
                    )
                continue
            if not any(cells):
                continue
            raw = dict(zip(header, cells))

            def get(key):
                return raw.get(found.get(key), "")

            if book and not get("username"):
                continue
            if get("username") in ("总计", "合计") or get("device") in ("总计", "合计"):
                if get("uploaded"):
                    total = dec(get("uploaded"), 100000)
                continue
            day = get("day")[:10] or (sheet if book else fileday[0] if fileday else "")
            day = date.fromisoformat(day).isoformat()
            if any(
                d and d != day
                for d in [*fileday, raw.get("开始日期"), raw.get("结束日期")]
            ):
                raise ValueError(f"第 {line} 行日期冲突")
            base = dict(day=day, line=line, username=get("username"), name=get("name"))
            if roster or book:
                mode = raw.get("手选班型") if roster else raw.get("班型", "")
                if members and members.get(get("username")) != "计入":
                    mode = (
                        "排除" if members.get(get("username")) == "不计入" else "待核"
                    )
                if mode == "整班" or (mode == "整班＋临时" and day < "2026-12-09"):
                    mode = (
                        raw.get("班次")
                        if roster
                        else {"240": "早班", "300": "中班", "420": "原班"}.get(
                            raw.get("计津贴(分)")
                        )
                    ) or ("原班" if day < "2026-12-09" else "待核")
                special = raw.get("计薪日", "")
                if special not in ("", "工作日", "周末及节假日"):
                    raise ValueError("计薪日有误")
                period = minutes(raw.get("到场时间段")) if roster else None
                duration = raw.get("仅时长(分钟)" if roster else "到场(分)")
                if duration and period:
                    raise ValueError("请勿同时指定时段和分钟数")
                result.append(
                    dict(
                        base,
                        source="排班",
                        kind=mode,
                        **({"daily_book": True} if book and mode in MULTI else {}),
                        period=period,
                        duration=duration,
                        special=special,
                    )
                )
                if roster or not get("uploaded"):
                    continue
            if any(
                dec(v or 0) > 0 for k, v in raw.items() if k.endswith("时长缺失条数")
            ):
                raise ValueError(f"第 {line} 行存在时长缺失")
            u = dec(get("uploaded"), 24)
            e = dec(get("strict"), u) if not isdevice or get("strict") else None
            i = dec(get("ignored"), u, e or 0) if get("ignored") else e
            pending = get("pending")
            if not (isdevice and pending == "") and not pending.isdigit():
                raise ValueError(f"第 {line} 行须填未筛选条数，完成请填 0")
            if get("recorded"):
                dec(get("recorded"), 24)
            subtotal += u
            result.append(
                dict(
                    base,
                    source="设备" if isdevice else "成绩",
                    device=get("device"),
                    task=get("task"),
                    segment=get("segment"),
                    uploaded=str(u),
                    strict=str(e) if e is not None else None,
                    ignored=str(i) if i is not None else None,
                    recorded=get("recorded") or None,
                    pending=int(pending) if pending else None,
                    reason=get("reason"),
                )
            )
        if not header:
            raise ValueError("未识别表头，请核对字段映射")
        if total is not None and abs(total - subtotal) > D("0.00001"):
            raise ValueError("上传明细与合计不一致")
    return result
