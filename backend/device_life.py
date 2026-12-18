"""Service intervals for a physical unit mounted on a cloud capture client."""

from collections import defaultdict
from datetime import date, timedelta
from itertools import groupby
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from .cloud_metrics import facts
from .core import audit, ctx, fail, now, one, require, rows, setting, today
from .field_roster import directory
from .xdata_client import Problem

router = APIRouter()
PHASES = ("录制前", "录制中", "录制后")
PARTS = (
    "左手套",
    "右手套",
    "相机",
    "迷你主机",
    "左数据线",
    "右数据线",
    "整机",
    "其他配件",
)


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    version: int = Field(ge=0)
    id: int | None = Field(default=None, ge=1)
    device: str = Field(min_length=1, max_length=256)
    part: str
    day: date
    phase: str
    serial: str = Field(default="", max_length=80, pattern=r"^[\w.-]*$")
    reason: str = Field(min_length=1, max_length=200)
    action: Literal["安装", "拆下", "撤销"]


def load(c):
    require(c, "assets")
    scene = setting(c, "cloud_scene")
    if not scene:
        fail("尚未关联云端场景", 404)
    scope = c.site, str(scene)
    version = one(
        c,
        "select coalesce(sum(revision),0) as v from device_changes where site_id=? and scene=?",
        scope,
    )["v"]
    history = rows(
        c,
        """select d.id,d.device,d.label,d.part,d.day,d.phase,d.serial,d.reason,d.stamp,u.name actor
           from device_changes d join users u on d.actor=u.id
           where d.site_id=? and d.scene=? and d.void=0""",
        scope,
    )
    try:
        days, names, facts_by_task = facts(
            scope[1], "0001-01-01", today(), directory(c)
        )
    except Problem as exc:
        fail(str(exc), 503)
    devices = {k: v for k, v in names["device_id"].items() if k and k != "unassigned"}
    for e in history:
        devices.setdefault(e["device"], e["label"])
    return scope, version, history, days, devices, facts_by_task


def at(event):
    return event["day"], PHASES.index(event["phase"])


def chain(history):
    """Derive each end from the next change, including backdated corrections."""
    occupied = {}
    mounted = {}
    for _, events in groupby(sorted(history, key=at), key=at):
        simultaneous = list(events)
        # Release all retired parts first, so a transfer at the same boundary
        # doesn't depend on row order or which device was registered first.
        for event in simultaneous:
            slot = event["device"], event["part"]
            prior = mounted.get(slot)
            if prior:
                if at(event) == at(prior):
                    fail("同一设备部位在这个时间已有记录，请核对更换日期和时段", 409)
                prior["until"] = event["day"]
                prior["untilPhase"] = event["phase"]
                occupied.pop(prior["serial"], None)
            old = event["old"] = prior["serial"] if prior else ""
            if event["serial"] == old:
                fail("新旧编号相同" if old else "该部位暂无在用部件，不能拆下", 409)
            mounted[slot] = event
        for event in simultaneous:
            serial = event["serial"]
            if serial:
                if serial in occupied:
                    fail(f"{serial} 在同一时段仍装在其他部位，请先登记拆下", 409)
                occupied[serial] = (event["device"], event["part"])


def usage(event, uploads, days, stops, as_of):
    # The provider exposes whole capture days. Never prorate a mid-session swap.
    start = date.fromisoformat(event["day"]) + timedelta(
        days=event["phase"] != "录制前"
    )
    last = date.fromisoformat(as_of)
    if "until" in event:
        last = date.fromisoformat(event["until"]) - timedelta(
            days=event["untilPhase"] != "录制后"
        )
    split = set()
    if event["phase"] == "录制中":
        split.add(event["day"])
    if event.get("untilPhase") == "录制中":
        split.add(event["until"])
    span = max(0, (last - start).days + 1)
    first, end = start.isoformat(), last.isoformat()
    recorded = partial = 0
    total = None
    for d, (ms, incomplete) in uploads.items():
        if first <= d <= end:
            if ms is not None:
                total = (total or 0) + ms
            recorded += 1
            partial += incomplete
    observed = sum(first <= d <= end for d in days | stops)
    missing = span - observed
    quiet = (
        observed - recorded - sum(first <= d <= end and d not in uploads for d in stops)
    )
    return dict(
        start=first,
        end=end,
        calendarDays=span,
        reported=recorded,
        uploadedMs=total,
        unsynced=missing,
        absent=quiet,
        partial=partial,
        splitDays=sorted(split),
        splitUploads={d: uploads[d][0] if d in uploads else None for d in split},
        provisional=bool(missing or quiet or partial or split or not recorded),
    )


@router.get("/life")
def lifetime(c=Depends(ctx)):
    _, version, history, days, devices, records = load(c)
    chain(history)
    amounts = defaultdict(lambda: defaultdict(lambda: [None, False]))
    for r in records:
        item = amounts[r["device_id"]][r["day"]]
        if r["uploadedMs"] is not None:
            item[0] = (item[0] or 0) + r["uploadedMs"]
        item[1] |= bool(r["missing"] or r["uploadedMs"] is None)
    stops = set(setting(c, "field_roster", {}).get("stops", []))
    synced = set(days)
    as_of = today()
    totals = {}
    for e in history:
        if e["serial"]:
            u = e["usage"] = usage(e, amounts[e["device"]], synced, stops, as_of)
            t = totals.setdefault(
                e["serial"], {"count": 0, "total": None, "pending": False}
            )
            t["count"] += 1
            if u["uploadedMs"] is not None:
                t["total"] = (t["total"] or 0) + u["uploadedMs"]
            t["pending"] |= u["provisional"]
    return dict(
        devices=devices,
        parts=PARTS,
        phases=PHASES,
        version=version,
        entries=sorted(history, key=at, reverse=True),
        totals=totals,
        assets=rows(
            c,
            "select serial,name,side from assets where site_id=? order by serial",
            (c.site,),
        ),
        site=setting(c, "field_roster", {}).get("site"),
        latest=max(days, default=None),
        today=as_of,
        editable=c.can("manage") or c.role == "lead",
        correct=c.can("manage"),
    )


@router.post("/life")
def change(body: Change, c=Depends(ctx)):
    require(c, "assets")
    if not c.can("manage") and (c.role != "lead" or body.id or body.action == "撤销"):
        fail("仅主管理账号可更正或撤销记录", 403)
    scope, version, history, _, devices, _ = load(c)
    if version != body.version:
        fail("更换记录已更新，请刷新核对后再登记", 409)
    item = next((e for e in history if e["id"] == body.id), None)
    if (body.id or body.action == "撤销") and not item:
        fail("找不到本场景的更换记录", 404)
    if item:
        history.remove(item)
    if body.device not in devices or body.part not in PARTS or body.phase not in PHASES:
        fail("请选择现场设备、部位和更换时段")
    day = body.day.isoformat()
    if day > today() or body.day == date.min:
        fail("请选择已发生的更换日期")
    void = body.action == "撤销"
    if not void:
        if bool(body.serial) != (body.action == "安装"):
            fail("安装需填写新件编号，拆下无需填写")
        if body.serial:
            asset = one(
                c,
                "select side from assets where site_id=? and serial=?",
                (c.site, body.serial),
            )
            if asset and asset["side"] and body.part != asset["side"] + "手套":
                fail("手套左右与资产台账不符")
        history.append(
            dict(
                device=body.device,
                part=body.part,
                day=day,
                phase=body.phase,
                serial=body.serial,
            )
        )
    chain(history)
    args = (
        body.device,
        devices[body.device],
        body.part,
        day,
        body.phase,
        body.serial,
        body.reason,
        c.uid,
        now(),
    )
    uid = body.id
    if void:
        c.db.execute(
            "update device_changes set void=1,revision=revision+1 where id=?",
            (body.id,),
        )
    elif item:
        c.db.execute(
            """update device_changes set device=?,label=?,part=?,day=?,phase=?,serial=?,
                   reason=?,actor=?,stamp=?,revision=revision+1 where id=?""",
            (*args, body.id),
        )
    else:
        uid = c.db.execute(
            """insert into device_changes
           (site_id,scene,device,label,part,day,phase,serial,reason,actor,stamp) values(?,?,?,?,?,?,?,?,?,?,?)""",
            (*scope, *args),
        ).lastrowid
    audit(
        c,
        "撤销设备更换" if void else "更正设备更换" if item else "登记设备更换",
        f"#{uid} {item or ''} {body.reason}",
    )
    return dict(id=uid)
