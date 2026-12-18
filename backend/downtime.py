"""Minute-level availability of physical workstations within a cloud scene."""

from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from .core import audit, ctx, fail, now, one, require, rows, setting
from .field_roster import directory, key

router = APIRouter(prefix="/work")


def _scope(c):
    return c.site, str(setting(c, "cloud_scene", ""))


def _station(device):
    return key(device.get("station") or device["name"])


def _active(device, day):
    return (not device.get("activeFrom") or day >= device["activeFrom"]) and (
        not device.get("activeUntil") or day <= device["activeUntil"]
    )


def _effective_end(event, devices):
    # On the transition date both client IDs refer to one workstation. From
    # the next day an unresolved fault on the retired machine stops applying.
    until = devices.get(event["device"], {}).get("activeUntil")
    if until and (not event["end"] or event["end"][:10] > until):
        return (date.fromisoformat(until) + timedelta(days=1)).isoformat() + "T00:00"
    return event["end"]


def _minute(value):
    return int(value[11:13]) * 60 + int(value[14:16])


def _merge(spans):
    merged = []
    for a, b in sorted(spans):
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        elif b > a:
            merged.append([a, b])
    return merged


def _station_for(event, devices):
    # A replacement client can have a different ID but the same station name.
    device = devices.get(event["device"])
    return _station(device) if device else key(event["label"])


def device_windows(c, devices, days):
    """Map day -> client ID -> union of local [start, end) unavailable minutes."""
    days = sorted(set(days))
    if not days:
        return {}
    spans = {day: defaultdict(list) for day in days}
    local = {}
    for device in devices.values():
        name = _station(device)
        if device.get("local"):
            local[device["local"]] = device
        if device.get("status") in ("故障", "备用") or device.get("fault"):
            for day in days:
                if _active(device, day):
                    spans[day][name].append((0, 1440))
    if local:
        for item in rows(
            c,
            """select device_id,day,start,end from maintenance
            where site_id=? and day between ? and ?""",
            (c.site, days[0], days[-1]),
        ):
            unit = local.get(item["device_id"])
            if unit and item["day"] in spans and _active(unit, item["day"]):
                spans[item["day"]][_station(unit)].append((item["start"], item["end"]))
    for item in rows(
        c,
        """select device,label,start,end from device_downtime
        where site_id=? and scene=? and void_at is null
          and start<? and (end is null or end>?)""",
        (*_scope(c), days[-1] + "T24:00", days[0] + "T00:00"),
    ):
        name = _station_for(item, devices)
        start, end = item["start"], _effective_end(item, devices)
        for day in days:
            if (
                not _active(devices.get(item["device"], {}), day)
                or day < start[:10]
                or (end and day > end[:10])
            ):
                continue
            a = _minute(start) if day == start[:10] else 0
            b = _minute(end) if end and day == end[:10] else 1440
            if a < b:
                spans[day][name].append((a, b))
    return {
        day: {
            did: _merge(spans[day][_station(device)])
            if _active(device, day)
            else [[0, 1440]]
            for did, device in devices.items()
        }
        for day in days
    }


def _catalog(c):
    from .field import device_catalog

    return device_catalog(c, directory(c))


def _editable(c):
    return c.can("manage") or c.role == "lead"


@router.get("/downtime")
def overview(c=Depends(ctx)):
    require(c, "assets")
    devices = _catalog(c)
    clock = now()[:16]
    day = clock[:10]
    windows = device_windows(c, devices, [day])[day]
    entries = rows(
        c,
        """select e.id,e.device,e.label,e.kind,e.start,e.end,e.reason,e.stamp,
            u.name actor,e.restore_reason,e.restored_at,r.name restored_by,
            e.void_reason,e.void_at,v.name void_by,e.revision
           from device_downtime e join users u on u.id=e.actor
           left join users r on r.id=e.restored_by left join users v on v.id=e.void_by
           where e.site_id=? and e.scene=? order by e.start desc,e.id desc""",
        _scope(c),
    )
    stations = {}
    # Prefer the replacement number on its first day in service.
    for did, device in sorted(
        devices.items(), key=lambda x: x[1].get("activeFrom") or "", reverse=True
    ):
        if not _active(device, day):
            continue
        station = _station(device)
        row = stations.setdefault(
            station,
            dict(
                id=did,
                name=device["name"],
                aliases=[],
                previous=[],
                status="在用",
                current=None,
            ),
        )
        if device.get("status") in ("备用", "故障") or device.get("fault"):
            row["status"] = (
                "本机故障" if device.get("fault") else "本机" + device["status"]
            )
        elif row["status"] == "在用" and any(
            a <= _minute(clock) < b for a, b in windows[did]
        ):
            row["status"] = "维护"
    for did, device in devices.items():
        row = stations.get(_station(device))
        if row:
            row["aliases"].append(did)
            if (
                device.get("activeUntil")
                and device["activeUntil"] <= day
                and did != row["id"]
            ):
                row["previous"].append(
                    dict(id=did, name=device["name"], until=device["activeUntil"])
                )
    for item in entries:
        row = stations.get(_station_for(item, devices))
        item["station"] = row["id"] if row else item["device"]
        effective = _effective_end(item, devices)
        if effective != item["end"]:
            item.update(end=effective, retired=True)
        if (
            row
            and not item["void_at"]
            and _active(devices.get(item["device"], {}), day)
            and item["start"] <= clock
            and (item["end"] is None or item["end"] > clock)
        ):
            row.update(status=item["kind"], current=item["id"])
    return dict(
        now=clock,
        available=sum(row["status"] == "在用" for row in stations.values()),
        devices=list(stations.values()),
        entries=entries,
        editable=_editable(c),
        correct=c.can("manage"),
    )


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    action: Literal["停机", "备用", "恢复", "作废"]
    device: str | None = Field(default=None, min_length=1, max_length=256)
    id: int | None = Field(default=None, ge=1)
    revision: int | None = Field(default=None, ge=1)
    start: str | None = Field(default=None, max_length=16)
    end: str | None = Field(default=None, max_length=16)
    reason: str = Field(min_length=1, max_length=240)


def _checked(value):
    try:
        stamp = datetime.strptime(value or "", "%Y-%m-%dT%H:%M")
    except ValueError:
        fail("请填写正确的日期和时间，精确到分钟")
    return stamp.isoformat(timespec="minutes")


@router.post("/downtime")
def change(body: Change, c=Depends(ctx)):
    require(c, "assets")
    if not _editable(c) or (body.action == "作废" and not c.can("manage")):
        fail("无权更改此记录", 403)
    scope = _scope(c)
    if body.action in ("停机", "备用"):
        devices = _catalog(c)
        if body.device not in devices or body.id or body.revision:
            fail("请选择当前现场的设备")
        device = devices[body.device]
        start = _checked(body.start)
        end = _checked(body.end) if body.end is not None else None
        if not _active(device, start[:10]):
            fail("所选设备号在此日期尚未启用或已换机，请核对设备号和时间")
        if end and end <= start:
            fail("恢复时间须晚于开始时间")
        # The request transaction uses BEGIN IMMEDIATE, so check and insert are atomic.
        limit = _effective_end({"device": body.device, "end": end}, devices)
        overlapping = rows(
            c,
            """select device,label,end from device_downtime
              where site_id=? and scene=? and void_at is null
                and (end is null or end>?) and (? is null or start<?)""",
            (*scope, start, limit, limit),
        )
        for record in overlapping:
            prior_end = _effective_end(record, devices)
            if _station_for(record, devices) == _station(device) and (
                not prior_end or prior_end > start
            ):
                fail("此设备已有重叠的停机或备用时段，请先核对记录", 409)
        rid = c.db.execute(
            """insert into device_downtime
               (site_id,scene,device,label,kind,start,end,reason,actor,stamp)
               values(?,?,?,?,?,?,?,?,?,?)""",
            (
                *scope,
                body.device,
                device["name"],
                body.action,
                start,
                end,
                body.reason,
                c.uid,
                now(),
            ),
        ).lastrowid
    else:
        rid = body.id
        item = one(
            c,
            """select * from device_downtime
          where site_id=? and scene=? and id=?""",
            (*scope, rid),
        )
        if not item:
            fail("当前现场找不到该记录", 404)
        if body.start is not None or body.device is not None:
            fail("恢复和作废时不能更换设备或修改开始时间")
        if item["void_at"] or (
            body.revision is not None and item["revision"] != body.revision
        ):
            fail("记录已发生变化，请刷新后核对", 409)
        if body.action == "恢复":
            if item["end"] is not None:
                fail("本次停机或备用已登记结束时间，请刷新后核对", 409)
            end = _checked(body.end)
            if end <= item["start"]:
                fail("恢复时间须晚于开始时间")
            c.db.execute(
                """update device_downtime set end=?,restored_by=?,restored_at=?,
                   restore_reason=?,revision=revision+1 where id=?""",
                (end, c.uid, now(), body.reason, rid),
            )
        else:
            if body.end is not None:
                fail("作废时不能指定恢复时间")
            c.db.execute(
                """update device_downtime set void_by=?,void_at=?,void_reason=?,
                   revision=revision+1 where id=?""",
                (c.uid, now(), body.reason, rid),
            )
    audit(c, "设备可用状态 · " + body.action, rid)
    return {"id": rid}
