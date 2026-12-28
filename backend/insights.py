import asyncio, json, logging
from markdown_it import MarkdownIt
from datetime import date, timedelta
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from .core import (
    ctx,
    require,
    setting,
    notify,
    now,
    today,
    fail,
    rows,
    one,
    connect,
    Context,
)
from .training import version
from .analytics import summary
from .integrations import Feishu, explain
from .newcomers import NameEntry, record_name

router = APIRouter()


@router.get("/roster")
def roster(start: date | None = None, end: date | None = None, c=Depends(ctx)):
    from .cloud_metrics import profiles

    require(c, "roster")
    require(c, "xdata")
    return profiles(c, start, end)


@router.post("/roster/newcomer")
def newcomer(entry: NameEntry, c=Depends(ctx)):
    return record_name(c, entry)


@router.post("/knowledge/preview")
def preview(data: dict, c=Depends(ctx)):
    if not isinstance(data.get("body"), str) or len(data["body"]) > 100000:
        fail("正文长度上限十万字符")
    md = MarkdownIt("commonmark", {"html": False}).enable("table").disable("image")
    return {"html": md.render(data["body"])}


@router.get("/analytics")
def analytics(
    start: str = "",
    end: str = "",
    user_id: str = "",
    device_id: str = "",
    task_id: str = "",
    glove: str = "",
    kind: str = "",
    version: str = "",
    review: str = "",
    c=Depends(ctx),
):
    if setting(c, "cloud_scene"):
        require(c, "analytics", "pay")
        if not start and not end:
            from .cloud_metrics import bounds

            start, end = bounds(setting(c, "cloud_scene"))
    else:
        require(c, "analytics")
    if not start or not end:
        fail("请选择起止日期")
    if user_id and not c.can("pay"):
        fail("按人查询含工资数据，需财务授权", 403)
    return summary(
        c, start, end, {k: v for k, v in locals().items() if isinstance(v, str)}
    )


class CloudFilter(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start: date
    end: date
    task_id: list[str] = Field(default_factory=list, max_length=10000)
    device_id: list[str] = Field(default_factory=list, max_length=10000)
    user_id: list[str] = Field(default_factory=list, max_length=10000)
    day: list[date] = Field(default_factory=list, max_length=366)


@router.post("/analytics/filter")
def filtered_analytics(query: CloudFilter, c=Depends(ctx)):
    require(c, "analytics", "pay")
    if not setting(c, "cloud_scene"):
        fail("该筛选仅用于云端工作库")
    values = query.model_dump(mode="json", exclude={"start", "end"})
    return summary(c, query.start.isoformat(), query.end.isoformat(), values)


@router.get("/knowledge")
def knowledge(c=Depends(ctx)):
    manager = c.can("teach")
    data = rows(
        c, "select * from documents where site_id=? order by id desc", (c.site,)
    )
    if not manager:
        data = [
            r
            for r in data
            if r["public"]
            and c.role != "applicant"
            and (not r["visibility"] or c.role in r["visibility"].split(","))
        ]
    return dict(
        documents=data,
        versions=rows(
            c,
            "select * from versions where site_id=? and kind='document' order by id desc",
            (c.site,),
        )
        if manager
        else [],
    )


@router.post("/knowledge")
def document(data: dict, c=Depends(ctx)):
    require(c, "teach")
    fields = (
        data["category"],
        data["title"],
        data["body"],
        data.get("link", ""),
        data.get("attachment", ""),
        data.get("course"),
        int(data.get("public", False)),
        now(),
        c.uid,
        data.get("visibility", ""),
    )
    if data.get("id"):
        r = one(
            c, "select * from documents where site_id=? and id=?", (c.site, data["id"])
        )
        if not r:
            fail("文档不存在")
        version(c, "document", r)
        c.db.execute(
            "update documents set category=?,title=?,body=?,link=?,attachment=?,course=?,public=?,stamp=?,actor=?,visibility=? where id=?",
            (*fields, r["id"]),
        )
    else:
        c.db.execute(
            "insert into documents values(null,?,?,?,?,?,?,?,?,?,?,?)",
            (c.site, *fields),
        )
    return {"ok": True}


@router.post("/knowledge/sync")
def sync(data: dict, c=Depends(ctx)):
    require(c, "teach")
    provider = Feishu()
    try:
        return dict(mock=provider.mock, body=provider.read(data["link"]))
    except Exception:
        fail("读取失败，请检查授权和文档地址", 502)


def fmt(x):
    return f"{x:.2f}" if x != None else "暂无"


def generate(c, kind, end):
    if kind not in ("日报", "周报"):
        fail("报表类型错误")
    existing = one(
        c,
        "select * from reports where site_id=? and kind=? and end=?",
        (c.site, kind, end),
    )
    if existing and not setting(c, "cloud_scene"):
        return {"id": existing["id"]}
    diff = timedelta(days=7 if kind == "周报" else 1)
    last = date.fromisoformat(end)
    start = last - diff + timedelta(days=1)
    result = summary(c, start.isoformat(), end, detail=False)
    prior = summary(
        c, (start - diff).isoformat(), (last - diff).isoformat(), detail=False
    )
    t = result["totals"]
    p = prior["totals"]
    if result.get("source") == "XData":
        if not result["daysCovered"]:
            fail("所选周期没有采集日快照，请先在云端数据中拉取")
        title = f"{end} · 运营{kind}"

        def percent(x):
            return "暂无" if x is None else f"{100 * x:.2f}%"

        scope = result.get("fieldSite")
        body = f"""# {title}

{scope + " · 名单内全部成员 · " if scope else ""}XData 预发布场景 {result["scene"]}，采集日 {start.isoformat()} 至 {end}，已同步 {result["daysCovered"]}/{result["daysRequested"]} 天。仅统计已同步日期。

## 产出
上传 {fmt(t["uploaded"])} h，严格通过 {fmt(t["strict"])} h，严格有效率 {percent(t["rate"])}。忽略触觉通过 {fmt(t["ignored"])} h。上期严格通过 {fmt(p["strict"])} h，上期覆盖 {prior["daysCovered"]}/{prior["daysRequested"]} 天。

## 审核
上传 {t["uploadedCount"]} 条，已筛 {t["screened"]} 条，严格通过 {t["passed"]} 条，待筛 {t["pending"]} 条。已筛通过率 {percent(t["passRate"])}。

## 人员与资源
采集员 {t["people"]} 人，客户端 {t["clients"]} 个，任务 {t["taskCount"]} 个。云端统计不含考勤和工资，未估算人工成本。"""
        snap = dict(current=result, previous=prior, source="XData", generated=body)
        if existing:
            stored = json.loads(existing["snapshot"])
            if stored == snap:
                return existing
            if existing["link"] or existing["body"] != stored.get("generated"):
                fail("此报告已编辑或发布，保留原文。最新数据请查看运营总览。", 409)
            version(c, "report", existing)
            c.db.execute(
                "update reports set body=?,snapshot=?,stamp=?,actor=? where id=? and site_id=?",
                (
                    body,
                    json.dumps(snap, ensure_ascii=False),
                    now(),
                    c.uid,
                    existing["id"],
                    c.site,
                ),
            )
            return one(c, "select * from reports where id=?", (existing["id"],))
        rid = c.db.execute(
            "insert into reports values(null,?,?,?,?,?,?,?,?,?,'')",
            (
                c.site,
                kind,
                start.isoformat(),
                end,
                title,
                body,
                json.dumps(snap, ensure_ascii=False),
                now(),
                c.uid,
            ),
        ).lastrowid
        return one(c, "select * from reports where id=?", (rid,))
    params = (c.site, start.isoformat(), end)

    def count(table, cond="1"):
        return one(
            c,
            f"select count(*) n from {table} where site_id=? and day between ? and ? and {cond}",
            params,
        )["n"]

    title = f"{end} · 运营{kind}"
    tasks = rows(c, "select name,accepted,target from tasks where site_id=?", (c.site,))
    tickets = rows(
        c,
        "select id,status,category from feedback where site_id=? and status not in ('已解决','已归档')",
        (c.site,),
    )
    inventory = rows(
        c,
        "select id,category from assets where site_id=? and status in ('维修中','遗失','待检测')",
        (c.site,),
    )
    logs = rows(
        c,
        "select id,title from documents where site_id=? and category like '08%' and substr(stamp,1,10) between ? and ? and public",
        params,
    )
    body = f"""# {title}

{start} 至 {end}，按场地业务日汇总。未审核数据后续可能调整。

## 生产与成本
录制 {fmt(t["recorded"])} / {t["recordTarget"]} h，上传 {fmt(t["uploaded"])} h，严格通过 {fmt(t["strict"])} / {t["target"]} h。上期严格通过 {fmt(p["strict"])} h。
配对综合效率 {fmt(t["efficiency"])}，上期 {fmt(p["efficiency"])}。
暂算及已结算工资 {fmt(t["total"])} 元，单位严格成本 {fmt(t["cost"])} 元/h，上期 {fmt(p["cost"])} 元/h。成本变化需同时核对上期工资 {fmt(p["total"])} 元与通过时长。

## 现场复盘
参与 {t["people"]} 人，可用时段 {count("availability")} 段，缺席 {count("shifts", "status='缺席'")} 班。累计实操通过 {result["funnel"]["实操通过"]} 人。
设备异常 {count("events", "event_type='DEVICE_ERROR'")} 次，待核资产 {len(inventory)} 件，待传估计 {fmt(t["awaiting"])} h，待筛选 {t["pending"]} 条。
任务累计验收 / 目标（生成时快照） · {"，".join(f"{x['name']} {x['accepted']}/{x['target']}" for x in tasks) or "暂无"}

## 遗留问题与下一周期安排
未关闭反馈 {len(tickets)} 项。{"，".join(f"#{x['id']} {x['category']} {x['status']}" for x in tickets)}
关联日志 · {"，".join(x["title"] for x in logs) or "暂无"}
建议优先核对待传与待审数据，再安排设备检查、补位和复训。原因待现场确认。"""
    snap = dict(
        current=result,
        previous=prior,
        tasks=tasks,
        tickets=tickets,
        assets=inventory,
        logs=logs,
        source="quality / shifts / attendance / payroll / events",
    )
    rid = c.db.execute(
        "insert into reports values(null,?,?,?,?,?,?,?,?,?,'')",
        (
            c.site,
            kind,
            start.isoformat(),
            end,
            title,
            body,
            json.dumps(snap, ensure_ascii=False),
            now(),
            c.uid,
        ),
    ).lastrowid
    notify(c, None, title + " 已生成")
    return {"id": rid}


@router.get("/reports")
def reports(c=Depends(ctx), limit: int = 80, offset: int = 0):
    require(c, "reports")
    return rows(
        c,
        "select * from reports where site_id=? order by id desc limit ? offset ?",
        (c.site, min(max(limit, 1), 500), max(0, offset)),
    )


@router.post("/reports")
def report(data: dict, c=Depends(ctx)):
    require(c, "reports")
    return generate(c, data["kind"], data["end"])


@router.post("/reports/{rid}")
def change(rid: int, data: dict, c=Depends(ctx)):
    require(c, "reports")
    r = one(c, "select * from reports where site_id=? and id=?", (c.site, rid))
    if not r:
        fail("找不到报告")
    version(c, "report", r)
    if data.get("publish"):
        require(c, "settings")
        provider = Feishu()
        try:
            link = provider.publish(r["title"], r["body"], data.get("link", ""))
        except Exception:
            fail("发布失败，请检查飞书权限或网络", 502)
        if not provider.mock:
            c.db.execute("update reports set link=? where id=?", (link, rid))
        return dict(link=link, mock=provider.mock)
    if data.get("explain"):
        try:
            return {"text": explain(json.loads(r["snapshot"])["current"]["totals"])}
        except Exception:
            fail("模型未响应，原报告已保留", 502)
    c.db.execute("update reports set body=? where id=?", (data["body"], rid))
    return {"ok": True}


def tick():
    db = connect()
    try:
        for r in db.execute(
            "select id,site_id from users where role='admin' group by site_id"
        ):
            c = Context(db, r["id"], r["site_id"])
            if not setting(c, "brand", {}).get("auto"):
                continue
            db.execute("begin immediate")
            last = date.fromisoformat(today()) - timedelta(days=1)
            generate(c, "日报", last.isoformat())
            if last.weekday() == 6:
                generate(c, "周报", last.isoformat())
            db.commit()
    finally:
        db.close()


async def scheduler():
    while True:
        await asyncio.sleep(1800)
        try:
            await asyncio.to_thread(tick)
        except Exception:
            logging.exception("定时报表生成失败")
