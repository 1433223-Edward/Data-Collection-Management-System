"""Inspect equipment by number. Health observations do not imply downtime."""

import json
from typing import Annotated, Literal, get_args

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from . import downtime, ops
from .core import Context, audit, ctx, fail, now, one, require, rows
from .field_roster import key

router = APIRouter(prefix="/work")
Session = Annotated[Context, Depends(ctx)]

COMPONENTS = {
    "gloveL": "左手套",
    "gloveR": "右手套",
    "gloveCable": "手套连接线",
    "cameraCable": "摄像头连接线",
    "emfL": "左 EMF",
    "emfR": "右 EMF",
    "headCamera": "头部双目摄像机",
    "wristCamera": "腕部双目摄像机",
    "pedal": "踏板",
    "network": "网络",
    "software": "软件版本",
    "host": "主机",
}
Status = Literal["待检查", "正常", "异常", "故障"]


class Part(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    status: Status = "待检查"
    asset: str = Field(default="", max_length=100)
    note: str = Field(default="", max_length=240)


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    device: str = Field(default="", max_length=256)
    name: str = Field(default="", max_length=50)
    active: bool = Field(default=False, strict=True)
    revision: int = Field(ge=0)
    version: str = Field(default="", max_length=100)
    parts: dict[str, Part] = Field(default_factory=dict, max_length=len(COMPONENTS))
    reason: str = Field(default="", max_length=240)


def apply_commission_dates(c, devices):
    """Keep a new local station out of historical capacity, even after cloud sync."""
    dates = {
        row["device_id"]: row["day"]
        for row in rows(
            c,
            """select e.device_id,e.day from equipment_commissions e
               join devices d on d.id=e.device_id where d.site_id=?""",
            (c.site,),
        )
    }
    for device in devices.values():
        start = dates.get(device.get("local"))
        if start:
            device["activeFrom"] = max(start, device.get("activeFrom") or "")


def _parts(kit):
    saved = json.loads(kit["parts"]) if kit else {}
    return {name: saved.get(name, Part().model_dump()) for name in COMPONENTS}


def _health(parts):
    statuses = {part["status"] for part in parts.values()}
    return next(s for s in ("故障", "异常", "待检查", "正常") if s in statuses)


@router.get("/equipment")
def overview(c: Session):
    data = downtime.overview(c)
    scope = downtime._scope(c)
    kits = {
        kit["number"]: kit
        for kit in rows(
            c,
            "select * from equipment_kits where site_id=? and scene=?",
            scope,
        )
    }
    numbers = {}
    for row in data["devices"]:
        number = key(row["name"])
        numbers[number] = row["id"]
        kit = kits.get(number)
        parts = _parts(kit)
        row.update(
            parts=parts,
            health=_health(parts),
            version=parts["software"]["asset"],
            configured=bool(kit),
            revision=kit["revision"] if kit else 0,
            updated=kit["updated"] if kit else None,
        )
    entries = rows(
        c,
        """select l.id,l.device,l.number,l.name,l.component,l.action,l.reason,l.before,
                  l.after,l.stamp,l.revision,u.name actor
           from equipment_log l join users u on u.id=l.actor
           where l.site_id=? and l.scene=? order by l.id desc""",
        scope,
    )
    for entry in entries:
        entry["device"] = numbers.get(entry.pop("number"), entry["device"])
        entry["before"] = json.loads(entry["before"])
        entry["after"] = json.loads(entry["after"])
    return {
        "editable": data["editable"],
        "available": data["available"],
        "devices": data["devices"],
        "components": COMPONENTS,
        "statuses": get_args(Status),
        "entries": entries,
    }


def _register(c, body, devices, day):
    number = key(body.name)
    if number in {
        "unassigned",
        "__proto__",
        "constructor",
        "prototype",
    } or number.startswith("local:"):
        fail("此设备号为系统保留，请换一个编号")
    if any(
        number in (key(device["name"]), key(did)) for did, device in devices.items()
    ):
        fail("设备号已存在，请选择已有设备建档或更新", 409)
    local = ops.save_device(ops.Device(name=body.name), c)["id"]
    c.db.execute(
        "insert into equipment_commissions(device_id,day) values(?,?)",
        (local, day),
    )
    did = "local:" + str(local)
    if not body.active:
        # A time-bounded reserve record uses the same restore flow as all other
        # stations. A static devices.status of 备用 would block it permanently.
        downtime.change(
            downtime.Change(
                action="备用",
                device=did,
                start=day + "T00:00",
                reason="新设备登记，暂作备用",
            ),
            c,
        )
    return did, body.name


def _event(component, old, new):
    if old["status"] != new["status"]:
        if old["status"] in ("异常", "故障") and new["status"] == "正常":
            return "恢复正常"
        return "登记" + new["status"]
    if old["asset"] != new["asset"]:
        if component == "software":
            return "更新版本"
        if not new["asset"]:
            return "移除编号"
        return "更换" if old["asset"] else "登记编号"
    return "更新备注" if old != new else "复查"


@router.post("/equipment")
def change(body: Change, c: Session):
    require(c, "assets")
    if not downtime._editable(c):
        fail("无权修改设备组合", 403)
    if bool(body.name) == bool(body.device) or (body.active and body.device):
        fail("请选择已有设备或单独填写新设备号")
    if body.parts.keys() - COMPONENTS.keys():
        fail("请核对部件名称")
    stamp = now()
    if body.name:
        did, name = _register(c, body, downtime._catalog(c), stamp[:10])
    else:
        devices = downtime.overview(c)["devices"]
        row = next((x for x in devices if x["id"] == body.device), None)
        if not row:
            fail("请选择当前现场的有效设备")
        did, name = row["id"], row["name"]

    # dbctx uses BEGIN IMMEDIATE for writes; the comparison and append are atomic.
    identity = (*downtime._scope(c), key(name))
    kit = one(
        c,
        "select * from equipment_kits where site_id=? and scene=? and number=?",
        identity,
    )
    if body.revision != (kit["revision"] if kit else 0):
        fail("设备资料已变更，请刷新后重试", 409)
    parts = _parts(kit)
    edits = {k: v.model_dump(exclude_unset=True) for k, v in body.parts.items()}
    if "version" in body.model_fields_set:
        edits.setdefault("software", {})["asset"] = body.version
    events = []
    for component, patch in edits.items():
        before = parts[component]
        after = {**before, **patch}
        if before == after and not (len(edits) == 1 and body.reason):
            continue
        if after["status"] in ("异常", "故障") and not (after["note"] or body.reason):
            fail("请填写" + COMPONENTS[component] + "的异常说明或操作备注")
        parts[component] = after
        events.append(
            (
                component,
                _event(component, before, after),
                json.dumps(before, ensure_ascii=False),
                json.dumps(after, ensure_ascii=False),
            )
        )
    if kit and not events:
        return {"id": did, "revision": body.revision}

    # Reuse this station in the asset ledger. The scheduling catalog deduplicates
    # local registry entries against cloud clients by normalized device name.
    if not body.name and not any(
        key(x["name"]) == key(name) for x in ops.listed(c, "devices")
    ):
        ops.store(c, "devices", dict(name=name))
    revision = body.revision + 1
    c.db.execute(
        """insert into equipment_kits(site_id,scene,number,parts,revision,updated)
           values(?,?,?,?,?,?) on conflict(site_id,scene,number) do update set
           parts=excluded.parts,revision=excluded.revision,updated=excluded.updated""",
        (*identity, json.dumps(parts, ensure_ascii=False), revision, stamp),
    )
    c.db.executemany(
        """insert into equipment_log(site_id,scene,number,device,name,component,
               action,before,after,reason,actor,stamp,revision)
           values(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        [
            (*identity, did, name, *event, body.reason, c.uid, stamp, revision)
            for event in events
        ],
    )
    audit(c, "设备组合 · " + ("更新" if kit else "建档"), name)
    return {"id": did, "revision": revision}
