"""Offline aggregate report for a verified staging batch. No personal identifiers."""

from datetime import datetime
from html import escape
import sqlite3
from contextlib import closing
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.core import TZ
from backend.xdata import payload
from backend.xdata_client import sha, check
from backend.xdata_check import UP, PASS


def hours(v):
    return "—" if v is None else f"{v / 3600000:,.2f}"


def rate(a, b):
    return f"{a / b:.2%}" if b and a is not None else "—"


def report(path, bid):
    path = Path(path).resolve()
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        b = db.execute("select * from xdata_batches where id=?", (bid,)).fetchone()
        check(
            b
            and b["status"] == "已对账"
            and b["basis"] == "captured"
            and b["start"] == b["end"]
            and not b["import_id"],
            "需要未导入的单日采集快照",
        )
        data = payload(b)
        hashes = [
            sha(raw) == digest
            for raw, digest in db.execute(
                "select payload,digest from xdata_pages where batch_id=?", (bid,)
            )
        ]
        check(hashes and all(hashes), "响应摘要异常")
    day = escape(b["start"])
    scene = escape(b["scene"])
    cutoff = (
        datetime.fromisoformat(b["cutoff"]).astimezone(TZ).strftime("%Y-%m-%d %H:%M:%S")
    )
    t = data["totals"]["tasks"]
    r = data["reports"]
    n, s, p = t["uploaded_count"], t["screened_count"], t["passed_count"]
    cards = [
        ("上传时长", hours(t[UP]) + " h", f"{n:,} 条上传"),
        ("严格通过时长", hours(t[PASS]) + " h", f"{p:,} 条通过"),
        ("严格有效率", rate(t[PASS], t[UP]), "严格通过时长 ÷ 上传时长"),
        ("已筛通过率", rate(p, s), "通过条数 ÷ 已筛条数"),
    ]
    metrics = "".join(
        f"<div><small>{a}</small><strong>{v}</strong><small>{note}</small></div>"
        for a, v, note in cards
    )
    lines = ""
    for name, rows in [
        ("任务", r["tasks"]),
        ("采集员（含未归属分组）", r["collectors"]),
        ("采集客户端", r["collection-clients"]),
        ("设备人员贡献", r["contributions"]),
        ("分任务贡献", data["split"]),
    ]:
        sums = []
        for k in [UP, PASS]:
            values = [x[k] for x in rows if x[k] is not None]
            value = sum(values) if values else (0 if t[k] == 0 else None)
            check(value == t[k], "时长未对齐")
            sums.append(f"{value:,}" if value is not None else "—")
        lines += f"<tr><td>{name}</td><td>{len(rows)}</td><td>{sums[0]}</td><td>{sums[1]}</td></tr>"
    complete = s / n * 100 if n else 0
    note = (
        f"尚有 {n - s:,} 条待筛，严格通过时长可能随审核进度变化。"
        if n > s
        else ("当日无上传记录。" if not n else "当日上传均已筛选。")
    )
    if t["uploaded_duration_missing_count"] or t["passed_duration_missing_count"]:
        note += " 存在缺失时长，请复核后使用。"
    html = f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'"><title>DCMS · {day} 采集日报</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;background:#eff5f5;color:#143237;font:15px/1.6 "Microsoft YaHei",sans-serif}}main{{max-width:1024px;margin:auto;padding:4vw 18px}}
header,section{{background:white;padding:24px;border-radius:18px;margin-bottom:16px}}header{{background:#103c40;color:white}}h1{{font-size:clamp(22px,4vw,32px);margin:8px 0}}h2{{font-size:18px;margin:0 0 10px}}header small{{color:#a9ded7}}small,footer{{color:#536d71}}strong{{display:block;font-size:clamp(21px,3vw,30px);color:#007662;margin:4px 0}}.grid{{display:grid;grid-template-columns:repeat(4,1fr);gap:16px}}.bar{{background:#e3edec;border-radius:10px;height:11px;margin:12px 0}}.bar div{{height:100%;background:#0b9d86;border-radius:10px}}table{{border-collapse:collapse;width:100%;white-space:nowrap;font-variant-numeric:tabular-nums}}td,th{{padding:10px 8px;border-bottom:1px solid #deebea;text-align:right}}td:first-child,th:first-child{{text-align:left}}th{{background:#f1f7f6}}footer{{padding:0 8px;font-size:13px}}@media(max-width:720px){{.grid{{grid-template-columns:1fr 1fr}}section,header{{padding:16px}}}}
</style><main><header><small>DCMS　/　XData 预发布　·　场景 {scene}　·　批次 #{bid}</small><h1>{day} 采集日报</h1>按采集日统计　·　数据截至 {cutoff}（上海时间）</header>
<section class="grid">{metrics}</section>
<section><h2>筛选进度　{rate(s, n)}</h2>已筛 {s:,} 条 / 上传 {n:,} 条<div class="bar"><div style="width:{complete}%"></div></div>{note}</section>
<section><h2>时长对账</h2><small>各视图统计同一批上传，请勿相加。已校验 {len(hashes)} 份原始响应和批次摘要。</small><div style="overflow:auto"><table><tr><th>统计视图</th><th>行数</th><th>上传（毫秒）</th><th>严格通过（毫秒）</th></tr>{lines}</table></div></section>
<footer>来源　XData 预发布环境　·　只读快照，未导入成绩或工资。此报告仅含汇总数据。</footer></main></html>"""
    output = path.with_name(f"{path.stem}-{day}-batch-{bid}.html")
    output.write_text(html, encoding="utf-8")
    return output


if __name__ == "__main__":
    print(report(sys.argv[1], int(sys.argv[2])))
