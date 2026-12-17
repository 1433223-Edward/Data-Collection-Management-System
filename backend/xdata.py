"""Site-scoped reconciliation and explicit approval into the existing DCMS importer."""

import json, time
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from .core import Context, ctx, require, rows, one, now, audit, fail
from .pay import commit_import
from .pay_service import dump, group
from .xdata_client import Client, Problem, config, sha, KEYS
from .xdata_check import fetch, diff, trial, export, UP, ADJ, PASS, MISS

router = APIRouter(prefix="/xdata")
TABLES = {"collectors": "users", "tasks": "tasks", "collection-clients": "devices"}
COLUMNS = "b.id,b.scene,b.start,b.end,b.basis,b.cutoff,b.status,b.actor,b.created,b.error,b.previous,b.reviewer,b.reviewed,b.import_id,i.revoked,b.digest"
JOIN = " from xdata_batches b left join import_batches i on i.id=b.import_id where b.site_id=? and b.source=? and b.scene=? "


def access(c, required=True):
    require(c, "xdata")
    try:
        cfg = config(c)
    except Problem as e:
        fail(str(e), 503)
    if not cfg and required:
        fail("本场地未配置云端连接", 503)
    return cfg


def scope(c, cfg):
    return (c.site, cfg["source"], cfg["scene"])


def upstream(c, cfg, operation=lambda api: None, *, factory=Client):
    # Never serialize unrelated attendance/import writes behind an external HTTP request.
    c.db.commit()
    try:
        client = factory(cfg)
        with client:
            value = operation(client)
            return value, client
    except Problem as exc:
        fail(str(exc), 502)
    except (KeyError, ValueError, TypeError, AttributeError, OSError, OverflowError):
        fail("XData 响应或配置不符合 v1 契约，请核对接口版本", 502)
    finally:
        c.db.execute("begin immediate")
        account = one(
            c,
            "select role from users join sessions on users.id=sessions.user_id where users.id=? and site_id=? and token=? and expires>? and status!='退出'",
            (c.uid, c.site, c.token, time.time()),
        )
        if not account:
            fail("会话失效，请重新登录", 401)
        updated = Context(c.db, c.uid, c.site, account["role"])
        if updated.role != c.role or updated.permissions != c.permissions:
            fail("权限已变更，请刷新", 403)


def find(c, cfg, bid):
    row = one(
        c,
        "select " + COLUMNS + ",b.snapshot,b.mapping" + JOIN + "and b.id=?",
        (*scope(c, cfg), bid),
    )
    if not row:
        fail("找不到该场景的批次", 404)
    return row


@router.get("")
def index(c=Depends(ctx)):
    cfg = access(c, False)
    if not cfg:
        return {"mode": "off"}
    _, client = upstream(c, cfg)
    history = rows(
        c, "select " + COLUMNS + JOIN + "order by b.id desc limit 100", scope(c, cfg)
    )
    return dict(mode=cfg["mode"], scene=cfg["scene"], name=client.name, history=history)


class Window(BaseModel):
    start: date
    end: date
    basis: Literal["captured", "uploaded"] = "captured"
    cutoff: str = Field(default="", max_length=50)


def window(start, end, basis, cutoff):
    data = dict(
        date_from=start,
        date_to=end,
        grain="day",
        date_basis=basis,
        time_from="00:00",
        time_to="23:59",
    )
    if cutoff:
        try:
            if not datetime.fromisoformat(cutoff).tzinfo:
                fail("截止时间必须包含时区")
        except ValueError:
            fail("截止时间格式错误")
        data["as_of"] = cutoff
    return data


@router.post("/sync")
def sync(q: Window, c=Depends(ctx)):
    cfg = access(c)
    if not 0 <= (q.end - q.start).days < 31:
        fail("每批请选 1 至 31 个自然日")
    start, end = q.start.isoformat(), q.end.isoformat()
    params = window(start, end, q.basis, q.cutoff)

    def pull(api):
        try:
            return fetch(api, params), None
        except Problem as e:
            return None, str(e)
        except (
            ValueError,
            KeyError,
            TypeError,
            AttributeError,
            OverflowError,
            OSError,
        ):
            return None, "响应缺字段或格式错误，本批次拒绝入账"

    (data, error), client = upstream(c, cfg, pull)
    return save_batch(c, cfg, params, data, error, client.logs)


def save_batch(c, cfg, params, data, error, logs):
    """Persist a reconciled pull inside the caller's transaction."""
    start, end, basis = params["date_from"], params["date_to"], params["date_basis"]
    previous = one(
        c,
        "select b.id,b.digest,b.cutoff,i.revoked"
        + JOIN
        + "and b.start=? and b.end=? and b.basis=? and b.error is null order by b.id desc limit 1",
        (*scope(c, cfg), start, end, basis),
    )
    snapshot = dump(data) if data else None
    digest = sha(snapshot.encode()) if data else None
    if (
        data
        and previous
        and not previous["revoked"]
        and digest == previous["digest"]
        and previous["cutoff"] == params["as_of"]
    ):
        return dict(id=previous["id"], duplicate=True)
    bid = c.db.execute(
        """insert into xdata_batches(site_id,source,scene,actor,created,start,end,basis,cutoff,status,error,digest,snapshot,previous)
      values(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            *scope(c, cfg),
            c.uid,
            now(),
            start,
            end,
            basis,
            params.get("as_of"),
            "同步失败" if error else "已对账",
            error,
            digest,
            snapshot,
            previous and previous["id"],
        ),
    ).lastrowid
    c.db.executemany(
        "insert into xdata_pages values(?,?,?,?,?,?)",
        [(bid, i, path, dump(p), h, b) for i, (path, p, h, b) in enumerate(logs, 1)],
    )
    audit(c, "XData 同步失败" if error else "XData 全量同步", bid)
    return dict(id=bid, error=error)


def bindings(c, cfg):
    return rows(
        c,
        "select id,kind,external,local_id,start,end from xdata_links where site_id=? and source=? and scene=? and revoked is null order by id",
        scope(c, cfg),
    )


def lookup(c):
    return {
        k: rows(
            c, f"select id,name from {table} where site_id=? order by id", (c.site,)
        )
        for k, table in TABLES.items()
    }


class Link(BaseModel):
    kind: Literal["collectors", "collection-clients", "tasks"]
    external: str
    local_id: int
    start: date
    end: date


@router.post("/{bid}/links")
def link(bid: int, body: Link, c=Depends(ctx)):
    require(c, "pay")
    cfg = access(c)
    upstream(c, cfg)
    b = find(c, cfg, bid)
    if not b["snapshot"] or b["import_id"]:
        fail("请选择未导入的有效批次")
    data = json.loads(b["snapshot"])
    if body.start > body.end or body.external not in {
        i[KEYS[body.kind]] for i in data["reports"][body.kind]
    }:
        fail("外部 ID 或生效区间无效")
    if not one(
        c,
        f"select id from {TABLES[body.kind]} where id=? and site_id=?",
        (body.local_id, c.site),
    ):
        fail("目标不属于当前场地")
    start, end = body.start.isoformat(), body.end.isoformat()
    if one(
        c,
        "select id from xdata_links where site_id=? and source=? and scene=? and kind=? and external=? and revoked is null and start<=? and end>=?",
        (*scope(c, cfg), body.kind, body.external, end, start),
    ):
        fail("该 ID 已有重叠映射，请先撤回或调整有效期")
    lid = c.db.execute(
        "insert into xdata_links values(null,?,?,?,?,?,?,?,?,?,?,null)",
        (
            *scope(c, cfg),
            body.kind,
            body.external,
            body.local_id,
            start,
            end,
            c.uid,
            now(),
        ),
    ).lastrowid
    audit(c, "XData 绑定", lid)
    return {"id": lid}


@router.post("/links/{lid}/revoke")
def unlink(lid: int, c=Depends(ctx)):
    require(c, "pay")
    cfg = access(c)
    upstream(c, cfg)
    if not c.db.execute(
        "update xdata_links set revoked=? where site_id=? and source=? and scene=? and id=? and revoked is null",
        (now(), *scope(c, cfg), lid),
    ).rowcount:
        fail("找不到生效中的映射")
    audit(c, "XData 撤销绑定", lid)
    return {"ok": True}


def prepare(c, b, data, links):
    people = {
        r["id"]: r
        for r in rows(
            c, "select id,name,username from users where site_id=?", (c.site,)
        )
    }
    entries = []
    issues = []
    orphan = 0
    pending = 0
    index = defaultdict(list)
    for item in links:
        index[item["kind"], item["external"]].append(item)

    def resolve(kind, key, day):
        return next(
            (r["local_id"] for r in index[kind, key] if r["start"] <= day <= r["end"]),
            None,
        )

    for i, r in enumerate(data["split"], 1):
        identity = r["contribution"]["identity_id"]
        day = r["period_start"]
        uid = resolve("collectors", identity, day)
        task = resolve("tasks", r["collection_task_id"], day)
        device = resolve("collection-clients", r["client_id"], day)
        missing = [
            k for k, v in zip(("人员", "任务", "设备"), (uid, task, device)) if not v
        ]
        reasons = []
        if identity is None:
            orphan += 1
            reasons.append("未归属，排除个人计薪")
        else:
            if missing:
                reasons.append("未绑定" + "、".join(missing))
            if any(r[k] for k in MISS) or any(r[k] is None for k in (UP, PASS, ADJ)):
                reasons.append("时长缺失")
        if reasons:
            issues.append(
                dict(
                    day=day,
                    line=i,
                    identity=identity,
                    task=r["collection_task_id"],
                    client=r["client_id"],
                    reason=" / ".join(reasons),
                )
            )
            continue
        ms = dict(uploaded=r[UP], strict=r[PASS], ignored=r[ADJ])
        count = r["uploaded_count"] - r["screened_count"]
        pending += count
        entries.append(
            dict(
                source="成绩",
                day=day,
                username=people[uid]["username"],
                name=people[uid]["name"],
                line=i,
                ms=ms,
                segment=str(i),
                device=str(device),
                task=str(task),
                recorded=None,
                pending=count,
                reason=f"XData #{b['id']} · {b['basis']}",
                **{k: str(Decimal(v) / 3600000) for k, v in ms.items()},
            )
        )
    return entries, issues, orphan, pending


def validate_import(c, b, data, links):
    entries, issues, orphan, pending = prepare(c, b, data, links)
    blocks = []
    warnings = []
    groups = {}
    if len(issues) > orphan:
        blocks.append("请补全人员、设备、任务映射及缺失时长")
    if not entries:
        blocks.append("没有可导入的人员成绩")
    if b["basis"] != "captured":
        blocks.append("上传日仅用于核对，计薪请按采集日重新同步")
    if not blocks:
        try:
            groups = group(c, entries)
        except HTTPException as e:
            blocks.append(e.detail)
    for uid, day, _ in groups:
        existing = one(
            c,
            "select batch_id from quality where site_id=? and user_id=? and day=?",
            (c.site, uid, day),
        )
        if existing:
            warnings.append(f"{day} 人员 #{uid} 将替换成绩批次 #{existing['batch_id']}")
    # A re-screen that removes a person-day must never silently leave an earlier amount in place.
    past = rows(
        c,
        """select distinct q.user_id,q.day,b.id,b.cutoff from quality q join xdata_batches b on q.batch_id=b.import_id
        where q.site_id=? and q.day between ? and ?""",
        (c.site, b["start"], b["end"]),
    )
    for p in past:
        if p["id"] > b["id"] or datetime.fromisoformat(
            p["cutoff"]
        ) > datetime.fromisoformat(b["cutoff"]):
            blocks.append("已导入更新的云端成绩，请重新同步")
            break
        if (p["user_id"], p["day"], "成绩") not in groups:
            blocks.append(
                f"{p['day']} 原云端成绩人员 #{p['user_id']} 在本批消失，请先复核旧批次"
            )
    review = sha(dump([b["digest"], links, entries, warnings, blocks]).encode())
    return (
        dict(
            issues=issues,
            orphan=orphan,
            pending=pending,
            blocks=blocks,
            warnings=warnings,
            token=review,
            days=len(groups),
            preview=[
                {
                    k: x.get(k)
                    for k in (
                        "line",
                        "day",
                        "user_id",
                        "name",
                        "device_id",
                        "task_id",
                        "match",
                        "pending",
                        "ms",
                    )
                }
                for x in entries
            ],
        ),
        entries,
        groups,
    )


def payload(b):
    if not b["snapshot"] or sha(b["snapshot"].encode()) != b["digest"]:
        fail("批次不可用或校验失败")
    return json.loads(b["snapshot"])


def safe(obj):
    if isinstance(obj, dict):
        return {k: safe(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [safe(x) for x in obj]
    if type(obj) is int and abs(obj) > 2**53 - 1:
        return str(obj)
    return obj


@router.get("/{bid}")
def detail(bid: int, c=Depends(ctx)):
    cfg = access(c)
    upstream(c, cfg)
    b = find(c, cfg, bid)
    pages = rows(
        c,
        "select seq,path,params,digest from xdata_pages where batch_id=? order by seq",
        (bid,),
    )
    if b["error"]:
        return dict(error=b["error"], pages=pages)
    data = payload(b)
    result = dict(**data, pages=pages, changes=[])
    if b["previous"]:
        result["changes"] = diff(payload(find(c, cfg, b["previous"])), data)
    if c.can("pay"):
        links = json.loads(b["mapping"]) if b["mapping"] else bindings(c, cfg)
        result.update(links=links, targets=lookup(c))
        if not b["import_id"]:
            result["review"] = validate_import(c, b, data, links)[0]
    return safe(result)


@router.post("/{bid}/trial")
def estimate(bid: int, rates: dict[str, int], c=Depends(ctx)):
    require(c, "pay")
    cfg = access(c)
    upstream(c, cfg)
    data = payload(find(c, cfg, bid))
    if any(not 0 <= v <= 10000000 for v in rates.values()):
        fail("单价应为非负整数分/小时")
    audit(c, "XData 试算", bid)
    return safe(trial(data["split"], rates))


@router.post("/{bid}/import")
def publish(bid: int, body: dict, c=Depends(ctx)):
    require(c, "pay")
    cfg = access(c)
    upstream(c, cfg)
    b = find(c, cfg, bid)
    if b["import_id"]:
        fail("批次已经复核，请重新同步", 409)
    data = payload(b)
    links = bindings(c, cfg)
    review, entries, groups = validate_import(c, b, data, links)
    if review["blocks"]:
        fail(review["blocks"][0])
    if body.get("token") != review["token"] or body.get("confirm") is not True:
        fail("请重新检查变更、未归属及替换范围", 409)
    if review["orphan"] and body.get("exclude_orphans") is not True:
        fail("请明确确认排除未归属贡献")
    if review["warnings"] and body.get("replace") is not True:
        fail("请明确确认替换旧人日")
    raw = dump(
        dict(
            scene=b["scene"],
            start=b["start"],
            end=b["end"],
            basis=b["basis"],
            digest=b["digest"],
            mapping=links,
        )
    ).encode()
    digest = sha(raw)
    if one(
        c,
        "select id from import_batches where site_id=? and digest=? and revoked is null",
        (c.site, digest),
    ):
        fail("相同映射和成绩已入库，无需重复导入", 409)
    result = commit_import(
        c, f"XData-{b['scene']}-{bid}.json", digest, raw, entries, groups
    )
    c.db.execute(
        "update xdata_batches set import_id=?,status='已导入',reviewer=?,reviewed=?,mapping=? where id=?",
        (result["id"], c.uid, now(), dump(links), bid),
    )
    audit(c, "XData 复核导入", bid)
    return result


@router.post("/{bid}/export/{kind}")
def download(bid: int, kind: str, daily: bool = False, c=Depends(ctx)):
    cfg = access(c)
    b = find(c, cfg, bid)
    if b["error"]:
        fail("失败批次不可导出")
    params = window(b["start"], b["end"], b["basis"], b["cutoff"])
    (name, content), _ = upstream(c, cfg, lambda api: export(api, kind, params, daily))
    audit(c, "XData 原表导出", f"{bid}/{kind}/{daily}")
    return Response(
        content,
        media_type="application/zip" if daily else "text/csv",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )
