"""Local task catalogue and dispatch, based on reconciled capture days."""

from collections import defaultdict
from datetime import date
import re
from typing import Literal
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from .core import today, ctx, setting, rows, one, require, fail, notify, audit, now
from .cloud_metrics import facts, bounds, selected, metrics
from .field_roster import directory, key
from .field import links, own
from .xdata_archive import archive
from .xdata import payload
from .xdata_client import Problem
from .xdata_check import UP, PASS
from .device_life import router as life_router

router = APIRouter(prefix="/work")
CAP = 36_000_000


def scene_id(c):
    scene = setting(c, "cloud_scene")
    if not scene:
        fail("尚未关联云端场景", 404)
    return str(scene)


def family(name, uid):
    match = re.fullmatch(r"(?:HN)?(T[0-9]+)", name.strip().upper())
    return match[1] if match else "id-" + uid


def task_data(scene):
    # Same latest-complete-day rule as analytics. No personnel or device filter.
    with archive(scene) as a:
        if not a:
            fail("缺少场景归档", 404)
        days = selected(a, scene, "0001-01-01", "9999-12-31")
        if not days:
            fail("尚无按采集日对账的任务数据")
        chosen = defaultdict(set)
        for day, ref in days.items():
            chosen[ref["id"]].add(day)
        names = {}
        tasks = defaultdict(list)
        for index, (bid, dates) in enumerate(chosen.items()):
            data = payload(
                a.db.execute(
                    "select digest,snapshot from xdata_batches where id=?", (bid,)
                ).fetchone()
            )
            if not index:
                for item in data["options"]["tasks"]:
                    if item.get("collection_task_id") and item.get("name"):
                        names[str(item["collection_task_id"])] = item["name"]
            for item in data["reports"]["tasks"]:
                if item["period_start"] not in dates:
                    continue
                uid = str(item["collection_task_id"])
                names.setdefault(uid, item.get("display_name") or uid)
                tasks[uid].append(item)
    return days, names, tasks


def catalog(c):
    scene = scene_id(c)
    try:
        days, names, tasks = task_data(scene)
    except Problem as exc:
        fail(str(exc), 503)
    meta = {
        v["family"]: v
        for v in rows(
            c, "select * from task_labels where site_id=? and scene=?", (c.site, scene)
        )
    }
    groups = {}
    library = setting(c, "task_sop:" + scene, {})
    entries = library.get("records", {})
    for uid, name in names.items():
        k = family(name, uid)
        doc = entries.get(k)
        label = meta.get(k, doc or {})
        group = groups.setdefault(
            k,
            dict(
                key=k,
                code=k if not k.startswith("id-") else name,
                title=label.get("title", ""),
                scenario=label.get("scenario", ""),
                tags=label["tags"].split() if k in meta else label.get("tags", []),
                sop=(
                    {
                        **doc,
                        "url": library["url"] + "#" + doc["anchor"],
                        "guidance": library["guidance"],
                    }
                    if doc
                    else None
                ),
                strictMs=0,
                missing=False,
                variants=[],
            ),
        )
        records = tasks.get(uid, [])

        def total(field):
            return sum(it[field] for it in records if it[field] is not None)

        strict = total(PASS)
        uploaded = total(UP)
        missing = any(
            it[PASS] is None or it["passed_duration_missing_count"] for it in records
        )
        incomplete = missing or any(
            it[UP] is None or it["uploaded_duration_missing_count"] for it in records
        )
        group["strictMs"] += strict
        group["missing"] |= missing
        group["variants"].append(
            dict(
                id=uid,
                name=name,
                strictMs=strict,
                uploadedMs=uploaded,
                rate=strict / uploaded if uploaded and not incomplete else None,
                pending=total("uploaded_count") - total("screened_count"),
                missing=incomplete,
                days=len(records),
            )
        )
    for g in groups.values():
        g["capped"] = g["strictMs"] >= CAP
        g["remainingMs"] = max(0, CAP - g["strictMs"])
    return days, groups


def crew(c):
    return {k: p for k, p in (directory(c) or {}).items() if p["group"] == "active"}


def assignments(c, account=None):
    params = [c.site, scene_id(c)]
    query = """select id,task_id,task_name,account,person,day,shift,note,stamp from task_dispatch
          where site_id=? and scene=? and state='已分配'"""
    if account is not None:
        query += " and account=? and person=?"
        params.extend([account, crew(c)[account]["name"]])
    return rows(c, query + " order by day desc,id desc", params)


def scheduled(members):
    current = today()
    for account, person in members.items():
        for day, slots in sorted(person["plan"].items()):
            if day < current:
                continue
            for index, slot in enumerate(slots):
                if (
                    slot.get("mode") != "培训"
                    and slot.get("task_id")
                    and slot["action"] != "排除"
                ):
                    yield dict(
                        id=f"field-{account}-{day}-{index}",
                        account=account,
                        day=day,
                        shift=slot["shift"] or slot["action"],
                        person=person["name"],
                        task_id=slot["task_id"],
                        task_name=slot["task_name"],
                        scheduled=True,
                        note=slot["device_name"] + " · " + slot["planned"],
                        stamp=person["edits"][day]["stamp"],
                    )


@router.get("/instructions")
def instructions(c=Depends(ctx)):
    if c.role != "student" and not c.can("ops"):
        fail("仅供现场人员查看", 403)
    library = setting(c, "task_sop:" + scene_id(c), {})
    return {
        "url": library.get("url", ""),
        "guidance": library.get("guidance", ""),
        "items": [
            {"code": code, **record}
            for code, record in library.get("records", {}).items()
        ],
    }


@router.get("/tasks")
def tasks(c=Depends(ctx)):
    require(c, "ops")
    days, groups = catalog(c)
    editable = c.can("plan")
    staff = crew(c)
    bound = links(c) if staff else {}
    return dict(
        first=min(days),
        last=max(days),
        covered=len(days),
        capMs=CAP,
        groups=list(groups.values()),
        editable=editable,
        assignments=assignments(c) + list(scheduled(staff)),
        people=[
            dict(
                account=k,
                name=p["name"],
                linked=k in bound and bound[k]["name"].strip() == p["name"],
            )
            for k, p in staff.items()
        ],
    )


class Clean(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Label(Clean):
    family: str
    title: str = Field(max_length=100)
    scenario: str = Field(max_length=100)
    tags: str = Field(max_length=240)


@router.post("/labels")
def label(body: Label, c=Depends(ctx)):
    require(c, "ops")
    require(c, "plan")
    if body.family not in catalog(c)[1]:
        fail("找不到对应任务", 404)
    tags = " ".join(dict.fromkeys(re.split(r"[,，、\s]+", body.tags))).strip()
    c.db.execute(
        """insert into task_labels values(?,?,?,?,?,?)
    on conflict(site_id,scene,family) do update set title=excluded.title,scenario=excluded.scenario,tags=excluded.tags""",
        (c.site, scene_id(c), body.family, body.title, body.scenario, tags),
    )
    audit(c, "修改任务场景和标签", body.family)
    return {"ok": True}


class Dispatch(Clean):
    task_id: str
    account: str
    day: date
    shift: Literal["全天", "早班", "中班", "晚班", "临时班"]
    note: str = Field(default="", max_length=300)


def tell(c, k, name, message):
    target = links(c).get(k)
    if target and target["name"].strip() == name:
        notify(c, target["id"], message)


@router.post("/assign")
def assign(body: Dispatch, c=Depends(ctx)):
    require(c, "ops")
    require(c, "plan")
    require(c, "manage")
    k = key(body.account)
    person = crew(c).get(k)
    if not person:
        fail("请选择在岗采集员")
    for group in catalog(c)[1].values():
        task = next((v for v in group["variants"] if v["id"] == body.task_id), None)
        if task:
            break
    else:
        fail("任务不存在", 404)
    if group["capped"]:
        fail("同类任务严格有效时长已达 10 小时，请改派其他任务", 409)
    if group["missing"]:
        fail("有效时长缺失，请先核对云端数据", 409)
    params = (c.site, scene_id(c), task["id"], k, body.day.isoformat(), body.shift)
    if one(
        c,
        """select id from task_dispatch where site_id=? and scene=? and task_id=? and account=?
       and day=? and shift=? and state='已分配'""",
        params,
    ):
        fail("该人员在这个班次已分配同一任务", 409)
    uid = c.db.execute(
        """insert into task_dispatch(site_id,scene,task_id,account,day,shift,task_name,person,note,actor,stamp)
     values(?,?,?,?,?,?,?,?,?,?,?)""",
        (*params, task["name"], person["name"], body.note, c.uid, now()),
    ).lastrowid
    tell(
        c,
        k,
        person["name"],
        f"{body.day} {body.shift} · 采集任务 {task['name']} {body.note}".strip(),
    )
    audit(c, "分配采集任务", uid)
    return dict(id=uid)


class Finish(Clean):
    state: Literal["已完成", "已撤回"]


@router.post("/assign/{uid}")
def close(uid: int, body: Finish, c=Depends(ctx)):
    require(c, "ops")
    require(c, "plan")
    r = one(
        c,
        "select * from task_dispatch where site_id=? and scene=? and id=? and state='已分配'",
        (c.site, scene_id(c), uid),
    )
    if not r:
        fail("任务分配已变更", 409)
    c.db.execute("update task_dispatch set state=? where id=?", (body.state, uid))
    tell(
        c,
        r["account"],
        r["person"],
        f"{r['day']} {r['shift']} · 采集任务 {r['task_name']} {body.state}",
    )
    audit(c, "采集任务" + body.state, uid)
    return {"ok": True}


@router.get("/mine")
def mine(c=Depends(ctx)):
    if c.role != "student":
        fail("仅采集员可查看", 403)
    members = crew(c)
    account = own(c, members)
    items = assignments(c, account) if account else []
    # Current field assignments follow the latest saved shift, including withdrawals.
    if account:
        items.extend(scheduled({account: members[account]}))
        items.sort(key=lambda r: r["day"])
    if items:
        assigned = {v["id"]: g for g in catalog(c)[1].values() for v in g["variants"]}
        for item in items:
            g = assigned.get(item["task_id"])
            item["blocked"] = not g or g["capped"] or g["missing"]
            if g:
                item.update(title=g["title"], sop=g["sop"])
    return items


def compact(records):
    m = metrics(records)
    return {k: m[k] for k in ("uploadedMs", "strictMs", "pending", "missing")}


@router.get("/devices")
def devices(start: date | None = None, end: date | None = None, c=Depends(ctx)):
    require(c, "assets")
    scene = scene_id(c)
    members = directory(c)
    try:
        if not start and not end:
            start, end = map(date.fromisoformat, bounds(scene))
        if not start or not end or not 0 <= (end - start).days < 366:
            fail("请选择 1 到 366 天")
        days, names, records = facts(scene, start.isoformat(), end.isoformat(), members)
    except Problem as exc:
        fail(str(exc), 503)
    can_open = (c.can("people") or c.can("roster")) and c.can("xdata")
    grouped = defaultdict(list)
    for r in records:
        grouped[r["day"], r["device_id"]].append(r)
    entries = []
    for (day, device), items in sorted(grouped.items(), reverse=True):
        staff = defaultdict(list)
        if can_open:
            for r in items:
                staff[r.get("account", r["user_id"])].append(r)
        people = []
        for k, person in staff.items():
            p = members[k] if members else None
            people.append(
                dict(
                    name=p["name"] if p else names["user_id"].get(k, k),
                    account=p["account"] if p else None,
                    slots=[
                        {
                            k: slot[k]
                            for k in ("shift", "action", "planned", "period", "minutes")
                            if k in slot
                        }
                        for slot in p["plan"].get(day, [])
                    ]
                    if p
                    else [],
                    **compact(person),
                )
            )
        entries.append(dict(day=day, device=device, people=people, **compact(items)))
    return dict(
        start=start,
        end=end,
        days=sorted(days, reverse=True),
        devices=names["device_id"],
        entries=entries,
        fieldSite=setting(c, "field_roster", {}).get("site"),
        stops=setting(c, "field_roster", {}).get("stops", []),
        canOpen=can_open,
    )


router.include_router(life_router)
