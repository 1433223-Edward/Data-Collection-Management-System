"""Validated ingestion and disjoint, second-resolution timelines in Asia/Shanghai."""

from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
import json
from typing import Annotated
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from .core import ctx, require, notify, today, fail, rows, one
from .plan_engine import config

router = APIRouter()
TZ = timezone(timedelta(hours=8))
EVENTS = set(
    """CLIENT_STARTED USER_LOGIN TASK_SELECTED RECORD_PAGE_ENTERED
RECORD_STARTED RECORD_STOPPED SAVE_COMPLETED UPLOAD_STARTED UPLOAD_COMPLETED
UPLOAD_FAILED UPLOAD_RETRY DEVICE_ERROR DEVICE_RECOVERED GLOVE_CONNECTED
GLOVE_DISCONNECTED CALIBRATION_COMPLETED SHIFT_HANDOVER USER_LOGOUT HEARTBEAT
BREAK_STARTED BREAK_ENDED PRESSURE_WARNING""".split()
)


class Details(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    blocking: bool = False
    duration_seconds: float | None = Field(default=None, ge=0, le=86400)
    pending_bytes: int | None = Field(default=None, ge=0)
    upload_id: str | None = Field(default=None, max_length=100)
    pressure: float | None = None


class Event(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_id: str = Field(min_length=1, max_length=128)
    event_type: str
    project_id: int
    site_id: int
    device_id: int
    session_id: str = Field(min_length=1, max_length=128)
    timestamp: datetime
    user_id: int | None = None
    task_id: int | None = None
    component_id: str | None = Field(default=None, max_length=100)
    error_code: str | None = Field(default=None, max_length=80)
    metadata: Details = Field(default_factory=Details)


def normalize(dt):
    return dt.astimezone(TZ) if dt.tzinfo else dt.replace(tzinfo=TZ)


def persist(c, e):
    t = normalize(e.timestamp)
    payload = (
        c.site,
        e.device_id,
        t.date().isoformat(),
        e.event_type,
        t.isoformat(),
        e.session_id,
        e.component_id,
        e.error_code,
        e.metadata.model_dump_json(exclude_none=True),
        e.task_id,
        e.user_id,
        e.event_id,
    )
    inserted = c.db.execute(
        """INSERT INTO events
        (site_id,device_id,day,event_type,timestamp,session_id,component_id,error_code,metadata,task_id,user_id,event_id)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(site_id,event_id) DO NOTHING""",
        payload,
    ).rowcount
    if not inserted:
        existing = c.db.execute(
            """SELECT site_id,device_id,day,event_type,timestamp,session_id,component_id,error_code,metadata,task_id,user_id,event_id
            FROM events WHERE site_id=? AND event_id=?""",
            (c.site, e.event_id),
        ).fetchone()
        if tuple(existing) != payload:
            fail("事件编号已绑定其他内容", 409)
    if inserted and e.event_type in (
        "DEVICE_ERROR",
        "GLOVE_DISCONNECTED",
        "PRESSURE_WARNING",
        "UPLOAD_FAILED",
    ):
        notify(
            c, None, f"主机 {e.device_id} 异常 · {e.event_type} {e.error_code or ''}"
        )
    return inserted


@router.post("/events")
def ingest(
    data: Annotated[list[Event], Field(min_length=1, max_length=200)] | Event,
    c=Depends(ctx),
):
    if not c.can("ops"):
        require(c, "events")
    batch = data if isinstance(data, list) else [data]
    project = one(c, "SELECT project_id FROM sites WHERE id=?", (c.site,))["project_id"]
    for e in batch:
        if e.site_id != c.site or e.project_id != project:
            fail("事件项目或场地不匹配", 403)
        if e.event_type not in EVENTS or normalize(e.timestamp) > datetime.now(
            TZ
        ) + timedelta(minutes=5):
            fail("事件类型或时间无效，请核对主机时钟")
        for table, pk in [
            ("devices", e.device_id),
            ("users", e.user_id),
            ("tasks", e.task_id),
        ]:
            if pk is not None and not one(
                c, f"SELECT id FROM {table} WHERE site_id=? AND id=?", (c.site, pk)
            ):
                fail("事件引用了无效主机、任务或人员")
    n = sum(persist(c, e) for e in batch)
    return dict(inserted=n, duplicates=len(batch) - n)


def merge(intervals):
    result = []
    for start, end in sorted(intervals):
        if end <= start:
            continue
        if result and result[-1][1] >= start:
            result[-1] = (result[-1][0], max(result[-1][1], end))
        else:
            result.append((start, end))
    return result


def duration(spans):
    return sum(b - a for a, b in merge(spans))


def partition(groups, left, right):
    # Earliest category wins. Recorded intervals take precedence over all waits.
    edges = defaultdict(Counter)
    for name, spans in groups.items():
        for a, b in merge(spans):
            if a < right and b > left:
                edges[max(left, a)][name] += 1
                edges[min(right, b)][name] -= 1
    edges[right]
    active = Counter()
    last = left
    result = []
    for point in sorted(edges):
        if point > last:
            label = next((k for k in groups if active[k]), "未解释")
            if result and result[-1][2] == label:
                result[-1][1] = point
            else:
                result.append([last, point, label])
        last = point
        active.update(edges[point])
    return result


def pair(log):
    """Pair only in-session boundaries. Unclosed spans never accrue inferred time."""
    spans = defaultdict(list)
    opened = {}
    incomplete = []
    starts = {
        "USER_LOGIN": "登录准备",
        "RECORD_PAGE_ENTERED": "开录准备",
        "RECORD_STARTED": "录制",
        "DEVICE_ERROR": "设备故障",
        "BREAK_STARTED": "休息",
        "TASK_SELECTED": "任务切换",
        "SHIFT_HANDOVER": "交接",
        "UPLOAD_STARTED": "上传等待",
        "UPLOAD_RETRY": "上传等待",
    }
    stops = {
        "RECORD_PAGE_ENTERED": ["登录准备"],
        "RECORD_STARTED": ["开录准备", "任务切换", "交接"],
        "RECORD_STOPPED": ["录制"],
        "DEVICE_RECOVERED": ["设备故障"],
        "BREAK_ENDED": ["休息"],
        "UPLOAD_COMPLETED": ["上传等待"],
        "UPLOAD_FAILED": ["上传等待"],
        "USER_LOGIN": ["交接"],
        "USER_LOGOUT": ["交接"],
    }
    for e in log:
        ts = e["sec"]
        typ = e["event_type"]
        meta = e["metadata"]

        def key(label):
            suffix = (
                meta.get("upload_id")
                if label == "上传等待"
                else e.get("component_id")
                if label == "设备故障"
                else ""
            )
            return (e["session_id"], label, suffix)

        for label in stops.get(typ, []):
            start = opened.pop(key(label), None)
            if start is not None:
                if 0 < ts - start <= 12 * 3600:
                    spans[label].append((start, ts))
                elif ts != start:
                    incomplete.append(label)
            elif typ == "RECORD_STOPPED":
                incomplete.append("缺少开录")
        label = starts.get(typ)
        if label == "设备故障" and not meta.get("blocking"):
            label = "非阻塞故障"
        if typ == "DEVICE_RECOVERED":
            k = (e["session_id"], "非阻塞故障", e.get("component_id"))
            prior = opened.pop(k, None)
            if prior is not None:
                if 0 < ts - prior <= 12 * 3600:
                    spans["非阻塞故障"].append((prior, ts))
                else:
                    incomplete.append("非阻塞故障")
        if not label or (label == "上传等待" and not meta.get("blocking")):
            continue
        k = (
            (e["session_id"], label, e.get("component_id"))
            if label == "非阻塞故障"
            else key(label)
        )
        if k in opened:
            incomplete.append(label)
        opened[k] = ts
    incomplete.extend(k[1] for k in opened)
    return spans, incomplete


def analyze(c, device, day, start, end, templates):
    did = device["id"]
    p = (c.site, day, did)
    log = rows(
        c,
        """SELECT * FROM events WHERE site_id=? AND day=? AND device_id=? ORDER BY timestamp,id""",
        p,
    )
    for e in log:
        t = datetime.fromisoformat(e["timestamp"])
        e["sec"] = t.hour * 3600 + t.minute * 60 + t.second
        e["metadata"] = json.loads(e["metadata"])
    spans, incomplete = pair(log)
    groups = {
        k: spans[k]
        for k in [
            "录制",
            "设备故障",
            "上传等待",
            "休息",
            "交接",
            "登录准备",
            "开录准备",
            "任务切换",
        ]
    }
    intervals = lambda sql: merge(
        [(r["start"] * 60, r["end"] * 60) for r in rows(c, sql, p)]
    )
    scheduled = intervals(
        "SELECT start,end FROM shifts WHERE site_id=? AND day=? AND device_id=? AND status IN ('已发布','已确认')"
    )
    attended = intervals("""SELECT a.start,a.end FROM attendance a JOIN shifts s ON s.id=a.shift_id
      WHERE a.site_id=? AND a.day=? AND s.device_id=?""")
    maintenance = intervals(
        "SELECT start,end FROM maintenance WHERE site_id=? AND day=? AND device_id=?"
    )
    groups["计划维护"] = maintenance
    groups["未排班"] = [
        (a, b)
        for a, b, label in partition({"排班": scheduled}, start, end)
        if label == "未解释"
    ]
    timeline = partition(groups, start, end)
    loss = Counter()
    for a, b, label in timeline:
        loss[label] += b - a
    failures = [e for e in log if e["event_type"] == "DEVICE_ERROR"]
    intervals_between = [b["sec"] - a["sec"] for a, b in zip(failures, failures[1:])]
    uploaded = list(
        {
            e["metadata"].get("upload_id") or e["event_id"]: e["metadata"].get(
                "duration_seconds"
            )
            for e in log
            if e["event_type"] == "UPLOAD_COMPLETED"
        }.values()
    )

    def latest(column, events):
        return next(
            (e[column] for e in reversed(events) if e.get(column) is not None), None
        )

    heartbeat = latest("timestamp", [e for e in log if e["event_type"] == "HEARTBEAT"])
    state = latest("event_type", [e for e in log if e["event_type"] != "HEARTBEAT"])
    pending = latest("pending_bytes", [e["metadata"] for e in log])
    # A heartbeat covers at most the following 90 s, never more.
    online_seconds = duration(
        [
            (max(start, e["sec"]), min(end, e["sec"] + 90))
            for e in log
            if e["event_type"] == "HEARTBEAT"
        ]
    )

    def ratio(a, b):
        observed = duration([(max(a, x), min(b, y)) for x, y in spans["录制"]])
        return round(observed / (b - a) * 100, 1)

    def per_hour():
        for slot in templates:
            left = max(start, slot["start"] * 60)
            right = min(end, slot["end"] * 60)
            for hour in range(left // 3600, (right + 3599) // 3600):
                a, b = max(hour * 3600, left), min(hour * 3600 + 3600, right)
                if a < b:
                    yield (
                        f"{slot['kind']} {a // 3600:02}:{a % 3600 // 60:02}",
                        ratio(a, b),
                    )

    handovers = [
        e["sec"]
        for e in log
        if e["event_type"] == "SHIFT_HANDOVER" and 900 <= e["sec"] < 85500
    ]
    scores = one(
        c,
        """SELECT SUM(uploaded) u,SUM(strict) e,SUM(ignored) g FROM quality 
        WHERE site_id=? AND day=? AND device_id=? AND pending=0""",
        p,
    )
    last_user = latest("user_id", log) if c.can("people") or c.can("plan") else None
    faults = spans["设备故障"] + spans["非阻塞故障"]
    return dict(
        device_id=did,
        name=device["name"],
        status=device["status"],
        timeline=timeline,
        loss=dict(loss),
        scheduled=duration(scheduled),
        attended=duration(attended),
        maintenance=duration(maintenance),
        opening=end - start,
        recorded=duration(spans["录制"]) if log else None,
        uploaded=sum(uploaded)
        if log and all(x is not None for x in uploaded)
        else None,
        pending_bytes=pending,
        failures=sum(e["event_type"] == "UPLOAD_FAILED" for e in log),
        heartbeat=heartbeat,
        online=bool(
            heartbeat
            and -5
            <= (
                datetime.now(TZ) - normalize(datetime.fromisoformat(heartbeat))
            ).total_seconds()
            <= 90
        ),
        online_rate=online_seconds / (end - start) if heartbeat else None,
        task_id=latest("task_id", log),
        user_id=last_user if state != "USER_LOGOUT" else None,
        state=state,
        incomplete=incomplete,
        faults=len(failures),
        fault_seconds=loss["设备故障"],
        fault_elapsed=duration(faults),
        mtbf=sum(intervals_between) / len(intervals_between)
        if intervals_between
        else None,
        mttr=sum(b - a for a, b in faults) / len(faults) if faults else None,
        strict_rate=scores["e"] / scores["u"]
        if scores["u"] and scores["e"] is not None
        else None,
        touch_gap=(scores["g"] - scores["e"]) / scores["u"]
        if scores["u"] and scores["g"] is not None and scores["e"] is not None
        else None,
        hourly=dict(per_hour()) if log else {},
        handovers=[[t, ratio(t - 900, t), ratio(t, t + 900)] for t in handovers],
        errors=Counter(e["error_code"] for e in log if e["error_code"]),
    )


@router.get("/production")
def production(day: str = "", c=Depends(ctx)):
    if not c.can("analytics"):
        require(c, "ops")
    day = date.fromisoformat(day or today()).isoformat()
    window = config(c, day)
    start, end = window["start"], window["end"]
    if start >= end:
        return []
    return [
        analyze(c, d, day, start * 60, end * 60, window["templates"])
        for d in rows(c, "SELECT * FROM devices WHERE site_id=?", (c.site,))
    ]


@router.get("/events")
def trace(device_id: int, day: date, c=Depends(ctx)):
    require(c, "ops")
    data = rows(
        c,
        "SELECT * FROM events WHERE site_id=? AND day=? AND device_id=? ORDER BY timestamp DESC,id DESC",
        (c.site, day.isoformat(), device_id),
    )
    if not (c.can("people") or c.can("plan")):
        for e in data:
            e.pop("user_id")
    return data


@router.get("/uploads")
def uploads(day: date, c=Depends(ctx)):
    """上传事件回执。绝不返回原始视频。"""
    require(c, "ops")
    return rows(
        c,
        """select event_id,device_id,session_id,task_id,timestamp,event_type,error_code,metadata
        from events where site_id=? and day=? and event_type like 'UPLOAD_%' order by timestamp desc""",
        (c.site, day.isoformat()),
    )
