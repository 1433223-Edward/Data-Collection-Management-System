"""Device registry, material ledger, work orders and operations demo fixtures."""

from datetime import date, timedelta
import base64
import io
import json
from typing import Literal
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, ConfigDict
import qrcode
from .core import ctx, require, notify, now, today, fail, rows, one
from .ops_events import (
    router as events_router,
    Event,
    persist,
    production as production,
)

router = APIRouter()
router.include_router(events_router)


class Record(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True, allow_inf_nan=False, str_max_length=1500
    )
    id: int | None = None


def record(c, table, pk):
    x = one(c, f"SELECT * FROM {table} WHERE id=? AND site_id=?", (pk, c.site))
    if not x:
        fail("找不到记录", 404)
    return x


def store(c, table, data):
    pk = data.pop("id", None)
    if pk:
        record(c, table, pk)
        cols = ",".join(f"{key}=?" for key in data)
        c.db.execute(
            f"UPDATE {table} SET {cols} WHERE site_id=? AND id=?",
            (*data.values(), c.site, pk),
        )
        return pk
    cols = ",".join(data)
    holders = ",".join("?" for _ in data)
    return c.db.execute(
        f"INSERT INTO {table} (site_id,{cols}) VALUES (?,{holders})",
        (c.site, *data.values()),
    ).lastrowid


def listed(c, table):
    return rows(c, f"SELECT * FROM {table} WHERE site_id=? ORDER BY id", (c.site,))


class Device(Record):
    name: str = Field(min_length=1, max_length=50)
    status: Literal["运行", "备用", "故障"] = "运行"
    scenarios: str = ""


@router.get("/devices")
def devices(c=Depends(ctx)):
    require(c, "assets")
    return dict(items=listed(c, "devices"), maintenance=listed(c, "maintenance"))


@router.post("/devices")
def save_device(data: Device, c=Depends(ctx)):
    require(c, "assets")
    info = data.model_dump()
    info["scenarios"] = ",".join(
        x.strip() for x in data.scenarios.replace("，", ",").split(",") if x.strip()
    )
    pk = store(c, "devices", info)
    if data.status == "故障":
        notify(c, None, f"{data.name} 已标故障，请复核排班并维修。")
    return dict(id=pk)


class Maintenance(Record):
    device_id: int
    day: date
    start: int = Field(ge=0)
    end: int = Field(le=1440)
    reason: str = Field(min_length=1)


@router.post("/devices/maintenance")
def service(data: Maintenance, c=Depends(ctx)):
    require(c, "assets")
    record(c, "devices", data.device_id)
    if data.end <= data.start:
        fail("维护结束须晚于开始")
    if one(
        c,
        """SELECT id FROM maintenance WHERE site_id=? AND day=? AND device_id=? AND start<? AND end>? AND id<>?""",
        (
            c.site,
            data.day.isoformat(),
            data.device_id,
            data.end,
            data.start,
            data.id or -1,
        ),
    ):
        fail("该时段已有维护计划")
    conflicts = rows(
        c,
        "SELECT id FROM shifts WHERE site_id=? AND day=? AND device_id=? AND start<? AND end>? AND status NOT IN ('请假','缺席')",
        (c.site, data.day.isoformat(), data.device_id, data.end, data.start),
    )
    if conflicts:
        notify(
            c,
            None,
            f"{data.day} 设备 {data.device_id} 维护与 {len(conflicts)} 个班位冲突，请重新安排。",
        )
    return dict(
        id=store(c, "maintenance", data.model_dump(mode="json")),
        conflicts=len(conflicts),
    )


AssetStatus = Literal[
    "可用", "使用中", "备用", "待检测", "维修中", "已返厂", "遗失", "报废", "出库"
]
Category = Literal[
    "触觉手套", "EMF", "相机", "踏板", "迷你主机", "数据线", "网络设备", "物料套件", "其他"
]


class Position(Record):
    status: AssetStatus
    location: str = Field(min_length=1, max_length=64)
    keeper: str = ""
    device_id: int | None = None


class Asset(Position):
    serial: str = Field(min_length=1, max_length=80, pattern=r"^[\w.-]+$")
    name: str = Field(min_length=1, max_length=80)
    category: Category
    side: Literal["左", "右", ""] = ""
    batch: str = ""
    received: date
    notes: str = ""
    hours: float = Field(default=0, ge=0)
    faults: int = Field(default=0, ge=0)


def check_position(c, pos):
    if pos.device_id:
        record(c, "devices", pos.device_id)
        if pos.status != "使用中":
            fail("绑定主机后状态须为使用中")
    if pos.status == "使用中" and not pos.device_id:
        fail("使用中须指定主机")


def movement(c, pk, action, reason, change, stamp=None):
    a = record(c, "assets", pk)
    store(
        c,
        "asset_movements",
        dict(
            asset_id=pk,
            actor=c.uid,
            created_at=stamp or now(),
            device_id=a["device_id"],
            status=a["status"],
            location=a["location"],
            keeper=a["keeper"],
            action=action,
            reason=reason,
            change=change,
        ),
    )


@router.post("/assets")
def create(data: Asset, c=Depends(ctx)):
    require(c, "assets")
    if data.id or data.status in ("出库", "报废"):
        fail("请登记新增资产")
    check_position(c, data)
    if (data.category == "触觉手套") != bool(data.side):
        fail("仅触觉手套需要左右手属性")
    pk = store(c, "assets", data.model_dump(mode="json"))
    movement(c, pk, "入库", "首次登记", 1)
    return dict(id=pk)


class AssetInfo(Record):
    id: int
    name: str = Field(min_length=1, max_length=80)
    batch: str = ""
    received: date
    notes: str = ""
    reason: str = Field(min_length=1)


@router.post("/assets/update")
def update_asset(data: AssetInfo, c=Depends(ctx)):
    require(c, "assets")
    old = record(c, "assets", data.id)
    info = data.model_dump(mode="json", exclude={"reason"})
    fields = {"name": "名称", "batch": "批次", "received": "入库日期", "notes": "备注"}
    edits = [
        f"{title} {old[key] or '无'} → {info[key] or '无'}"
        for key, title in fields.items()
        if old[key] != info[key]
    ]
    if not edits:
        fail("资产资料没有变化")
    store(c, "assets", info)
    movement(c, data.id, "更新资料", " · ".join([data.reason, *edits]), 0)
    return dict(id=data.id)


class Move(Position):
    id: int
    reason: str = Field(min_length=1)
    hours_added: float = Field(default=0, ge=0, le=10000)


def relocate(c, a, pos, reason, stamp=None, hours=0):
    before = a["status"]
    after = pos.status
    if before == "报废":
        fail("已报废资产不能再次流转")
    check_position(c, pos)
    if before == "维修中" and after == "使用中":
        fail("请先验收恢复可用状态")
    if (
        a["side"]
        and a["device_id"]
        and pos.device_id
        and a["device_id"] != pos.device_id
    ):
        fail("需先归还旧主机的手套")
    change = int(before == "出库") - int(after in ("报废", "出库"))
    if after == "报废":
        action = "报废"
    elif after == "出库":
        action = "出库"
    elif before == "出库":
        action = "入库"
    elif pos.device_id and not a["device_id"]:
        action = "领用"
    elif not pos.device_id and a["device_id"]:
        action = "归还"
    elif before == after:
        action = "交接"
    else:
        action = after
    faults = int(after in ("维修中", "待检测") and before not in ("维修中", "待检测"))
    store(
        c,
        "assets",
        dict(
            id=a["id"],
            status=after,
            device_id=pos.device_id,
            location=pos.location,
            keeper=pos.keeper,
            faults=a["faults"] + faults,
            hours=a["hours"] + hours,
        ),
    )
    movement(c, a["id"], action, reason, change, stamp)
    if after in ("遗失", "维修中", "待检测"):
        notify(c, None, f"{a['serial']} {after} · {reason}")


@router.post("/assets/move")
def move(data: Move, c=Depends(ctx)):
    require(c, "assets")
    a = record(c, "assets", data.id)
    relocate(c, a, data, data.reason, hours=data.hours_added)
    return dict(id=data.id)


class Replacement(Record):
    old: str
    new: str
    reason: str = Field(min_length=1)
    destination: str = Field(min_length=1)
    cable: bool = False


def by_serial(c, serial):
    a = one(c, "SELECT * FROM assets WHERE site_id=? AND serial=?", (c.site, serial))
    if not a:
        fail(f"未找到编号 {serial}")
    return a


def replace(c, data, stamp):
    old = by_serial(c, data.old)
    fresh = by_serial(c, data.new)
    did = old["device_id"]
    if (
        not did
        or not old["side"]
        or old["side"] != fresh["side"]
        or fresh["status"] not in ("备用", "可用")
    ):
        fail("须为已配对手套与同侧可用或备用手套")
    relocate(
        c, old, Position(status="待检测", location=data.destination), data.reason, stamp
    )
    relocate(
        c,
        fresh,
        Position(
            status="使用中",
            device_id=did,
            location=old["location"],
            keeper=old["keeper"],
        ),
        data.reason,
        stamp,
    )
    return store(
        c,
        "glove_history",
        dict(
            old_id=old["id"],
            new_id=fresh["id"],
            side=old["side"],
            created_at=stamp,
            actor=c.uid,
            device_id=did,
            reason=data.reason,
            destination=data.destination,
            cable=int(data.cable),
            confirmed_by=c.uid if c.can("manage") else None,
        ),
    )


@router.post("/assets/replace")
def replace_glove(data: Replacement, c=Depends(ctx)):
    require(c, "assets")
    return dict(id=replace(c, data, now()))


@router.post("/assets/confirm")
def confirm(data: Record, c=Depends(ctx)):
    require(c, "assets")
    if not c.can("manage"):
        fail("请由管理员确认", 403)
    if not c.db.execute(
        "UPDATE glove_history SET confirmed_by=? WHERE id=? AND site_id=? AND confirmed_by IS NULL",
        (c.uid, data.id, c.site),
    ).rowcount:
        fail("记录已确认或不存在")
    return dict(ok=True)


@router.get("/assets")
def assets(c=Depends(ctx)):
    require(c, "assets")
    return dict(
        items=listed(c, "assets"),
        devices=listed(c, "devices"),
        history=listed(c, "glove_history"),
    )


@router.get("/assets/{pk}")
def history(pk: int, c=Depends(ctx)):
    require(c, "assets")
    a = record(c, "assets", pk)
    buf = io.BytesIO()
    qrcode.make(a["serial"]).save(buf, format="PNG")
    return dict(
        qr=base64.b64encode(buf.getvalue()).decode(),
        movements=rows(
            c,
            """SELECT m.*, u.name operator FROM asset_movements m
            LEFT JOIN users u ON u.id=m.actor AND u.site_id=m.site_id
            WHERE m.asset_id=? AND m.site_id=? ORDER BY m.id DESC""",
            (pk, c.site),
        ),
    )


class Check(Record):
    category: Category
    scanned: list[str] = Field(default_factory=list, max_length=5000)
    notes: str = ""
    close: bool = False


class Material(Record):
    name: str = Field(min_length=1, max_length=80)
    spec: str = Field(default="", max_length=100)
    location: str = Field(min_length=1, max_length=64)
    unit: str = Field(min_length=1, max_length=12)
    quantity: int = Field(strict=True, ge=0, le=10_000_000)
    keeper: str = ""
    notes: str = ""
    revision: int = Field(default=0, ge=0)
    action: Literal["登记", "更新资料", "盘点"]
    reason: str = Field(min_length=1)


@router.post("/materials")
def save_material(data: Material, c=Depends(ctx)):
    require(c, "assets")
    info = data.model_dump(exclude={"action", "reason", "id", "revision"})
    previous = 0
    if data.id is None:
        if data.action != "登记" or data.revision:
            fail("请先登记物料")
    else:
        old = record(c, "materials", data.id)
        if old["revision"] != data.revision:
            fail("物料已被其他人更新，请刷新后重新核对", 409)
        previous = old["quantity"]
        if data.action == "登记" or data.unit != old["unit"]:
            fail("登记后的计量单位不可修改")
        if data.action == "更新资料" and previous != data.quantity:
            fail("库存变动请通过盘点登记")
        if data.action == "盘点" and any(
            info[k] != old[k] for k in info if k != "quantity"
        ):
            fail("请单独修改物料资料")
    if one(
        c,
        """SELECT id FROM materials WHERE site_id=? AND name=? AND spec=?
              AND unit=? AND location=? AND id<>?""",
        (c.site, data.name, data.spec, data.unit, data.location, data.id or -1),
    ):
        fail("该位置已有相同物料，请直接更新原记录", 409)
    stamp = now()
    pk = store(
        c,
        "materials",
        dict(info, id=data.id, revision=data.revision + 1, updated=stamp),
    )
    store(
        c,
        "material_movements",
        dict(
            material_id=pk,
            actor=c.uid,
            created_at=stamp,
            action=data.action,
            reason=data.reason,
            change=data.quantity - previous,
            quantity=data.quantity,
            snapshot=json.dumps(info, ensure_ascii=False),
        ),
    )
    return dict(id=pk, revision=data.revision + 1)


@router.get("/materials/{pk}")
def material_history(pk: int, c=Depends(ctx)):
    require(c, "assets")
    record(c, "materials", pk)
    movements = rows(
        c,
        """SELECT m.*,u.name operator FROM material_movements m
        LEFT JOIN users u ON u.id=m.actor AND u.site_id=m.site_id
        WHERE m.site_id=? AND m.material_id=? ORDER BY m.id DESC""",
        (c.site, pk),
    )
    for move in movements:
        move["snapshot"] = json.loads(move["snapshot"])
    return dict(movements=movements)


def balance(c, category):
    return rows(
        c,
        """SELECT serial,status,location, SUM(m.change) qty FROM 
         (SELECT a.serial,a.status,a.location,a.id FROM assets a WHERE site_id=? AND a.category=?) a
         JOIN (SELECT asset_id,change FROM asset_movements WHERE site_id=?) m ON a.id=m.asset_id
         GROUP BY a.id HAVING SUM(m.change)>0""",
        (c.site, category, c.site),
    )


@router.post("/inventory")
def check(data: Check, c=Depends(ctx)):
    require(c, "assets")
    if data.id:
        item = record(c, "inventory_checks", data.id)
        if item["closed_at"] or data.category != item["category"]:
            fail("盘点已关闭或类别不符")
        expected = set(json.loads(item["expected"]))
        current = set(json.loads(item["scanned"]))
    else:
        expected = {r["serial"] for r in balance(c, data.category)}
        if not expected:
            fail("该类资产尚未入账")
        current = set()
        item = dict(
            actor=c.uid,
            created_at=now(),
            expected=json.dumps(sorted(expected)),
            category=data.category,
        )
    current.update(x.strip() for x in data.scanned if x.strip())
    result = dict(missing=sorted(expected - current), extra=sorted(current - expected))
    if data.close and (result["missing"] or result["extra"]):
        notify(
            c,
            None,
            f"{data.category} 盘点缺 {len(result['missing'])} 件，多 {len(result['extra'])} 件，请核对",
        )
    item.update(
        scanned=json.dumps(sorted(current)),
        notes=data.notes,
        closed_at=now() if data.close else None,
    )
    item.pop("site_id", None)
    return dict(id=store(c, "inventory_checks", item), **result)


@router.get("/inventory")
def inventory(c=Depends(ctx)):
    require(c, "assets")
    checks = listed(c, "inventory_checks")
    for item in checks:
        for key in ("expected", "scanned"):
            item[key] = json.loads(item[key])
    summary = []
    for cat in rows(
        c, "SELECT DISTINCT category FROM assets WHERE site_id=?", (c.site,)
    ):
        stock = balance(c, cat["category"])
        summary.append(
            dict(
                **cat,
                theory=len(stock),
                locations={
                    place: sum(
                        x["location"] == place and x["status"] != "遗失" for x in stock
                    )
                    for place in {a["location"] for a in stock}
                },
                missing=[x["serial"] for x in stock if x["status"] == "遗失"],
            )
        )
    kits = rows(
        c,
        """SELECT id,name,serial,batch,location,keeper,status,notes
          FROM assets WHERE site_id=? AND category='物料套件'
          AND status NOT IN ('报废','出库') ORDER BY serial""",
        (c.site,),
    )
    return dict(
        checks=checks, balance=summary, materials=listed(c, "materials"), kits=kits
    )


class Task(Record):
    name: str = Field(min_length=1, max_length=80)
    category: str = ""
    description: str = ""
    instructions: str = ""
    target: int = Field(default=1, ge=1)
    target_hours: float = Field(default=0, ge=0)
    recorded_count: int = Field(default=0, ge=0)
    uploaded_count: int = Field(default=0, ge=0)
    accepted: int = Field(default=0, ge=0)
    rework: int = Field(default=0, ge=0)
    priority: int = Field(default=1, ge=1, le=100)
    deadline: str = ""
    devices: str = ""
    skill: str = ""
    material: str = ""
    difficulty: float = Field(default=1, ge=0.1, le=10)
    scenario: str = ""
    status: Literal[
        "待分配", "已分配", "录制中", "已录制", "已上传", "待质检", "已通过", "待返工"
    ] = "待分配"


@router.post("/tasks")
def save_task(data: Task, c=Depends(ctx)):
    require(c, "ops")
    if data.deadline:
        date.fromisoformat(data.deadline)
    if data.devices:
        ids = [int(x) for x in data.devices.replace("，", ",").split(",")]
        for pk in ids:
            record(c, "devices", pk)
        data.devices = ",".join(map(str, ids))
    if data.material and by_serial(c, data.material)["category"] != "物料套件":
        fail("请填写套件编号")
    if not data.recorded_count >= data.uploaded_count >= data.accepted + data.rework:
        fail("请核对录制量、上传量与验收量")
    return dict(id=store(c, "tasks", data.model_dump()))


def suggestions(c):
    available = rows(
        c,
        "SELECT id,name,scenarios FROM devices WHERE site_id=? AND status='运行'",
        (c.site,),
    )
    candidates = rows(
        c,
        "SELECT id,name,skills FROM users WHERE site_id=? AND qualified=1 AND status NOT IN ('暂停参与','退出')",
        (c.site,),
    )
    tasks = rows(
        c,
        """SELECT t.*, target-accepted AS remaining,
      (SELECT SUM(q.strict) FROM quality q WHERE q.site_id=t.site_id AND q.task_id=t.id AND pending=0) AS strict
      FROM tasks t WHERE t.site_id=? ORDER BY priority DESC, remaining DESC""",
        (c.site,),
    )
    for t in tasks:
        kit = by_serial(c, t["material"]) if t["material"] else None
        t["ready"] = not kit or kit["status"] in ("可用", "使用中", "备用")
        t["candidates"] = {
            u["id"]: u["name"]
            for u in candidates
            if not t["skill"] or t["skill"] in u["skills"].split(",")
        }
        t["compatible"] = {
            d["id"]: d["name"]
            for d in available
            if (not t["devices"] or str(d["id"]) in t["devices"].split(","))
            and (
                not t["scenario"]
                or not d["scenarios"]
                or t["scenario"] in d["scenarios"].split(",")
            )
        }
    return tasks


@router.get("/tasks")
def tasks(c=Depends(ctx)):
    require(c, "ops")
    return dict(items=suggestions(c), assignments=listed(c, "task_assignments"))


class Assignment(Record):
    task_id: int
    user_id: int
    device_id: int
    message: str = Field(min_length=1)


@router.post("/tasks/assign")
def assign(data: Assignment, c=Depends(ctx)):
    require(c, "ops")
    t = next((t for t in suggestions(c) if t["id"] == data.task_id), None)
    if (
        not t
        or not t["ready"]
        or data.user_id not in t["candidates"]
        or data.device_id not in t["compatible"]
    ):
        fail("人员、设备或物料不可用")
    pk = store(
        c,
        "task_assignments",
        dict(
            task_id=data.task_id,
            user_id=data.user_id,
            device_id=data.device_id,
            actor=c.uid,
            created_at=now(),
            message=data.message,
        ),
    )
    c.db.execute(
        "UPDATE tasks SET status='已分配' WHERE id=? AND site_id=? AND status='待分配'",
        (data.task_id, c.site),
    )
    notify(
        c,
        data.user_id,
        f"任务 {t['name']} · {t['compatible'][data.device_id]} · {data.message}",
    )
    return dict(id=pk)


def seed(c):
    first = date.fromisoformat(today()) - timedelta(days=14)
    for i in range(1, 7):
        save_device(Device(name=f"主机 {i:02}", status="备用" if i == 6 else "运行"), c)
        create(
            Asset(
                serial=f"PC{i:02}",
                name=f"采集站 {i}",
                category="迷你主机",
                location=f"{i} 号工位",
                device_id=i if i < 6 else None,
                status="使用中" if i < 6 else "备用",
                received=first,
            ),
            c,
        )
    for i, name in enumerate(
        (
            "书本翻页",
            "文具整理",
            "扭盖练习",
            "卡片分拣",
            "折叠织物",
            "封装信件",
            "毛巾收纳",
            "码放餐具",
            "整理抽屉",
            "移动纸盒",
        ),
        1,
    ):
        serial = f"K{i:02}"
        create(
            Asset(
                serial=serial,
                name=name + "套件",
                category="物料套件",
                location="物料架",
                status="可用",
                received=first,
            ),
            c,
        )
        store(
            c,
            "tasks",
            dict(
                name=name,
                category="日常操作",
                scenario=["教室", "宿舍", "办公区", "生活区"][i % 4],
                material=serial,
                target=500,
                target_hours=45,
                priority=1 + i % 3,
                status="录制中",
                recorded_count=120 + i * 10,
                uploaded_count=90 + i * 10,
                accepted=65 + i * 9,
                rework=i,
                deadline=(first + timedelta(days=34)).isoformat(),
            ),
        )
    for i in range(1, 23):
        host = (i + 1) // 2 if i <= 10 else None
        side = "左" if i % 2 else "右"
        create(
            Asset(
                serial=f"G{i:02}",
                name=side + "手套",
                category="触觉手套",
                side=side,
                device_id=host,
                hours=110 - i if host else 0,
                status="使用中" if host else "备用" if i > 20 else "可用",
                location=f"{host} 号工位" if host else "备用点" if i > 20 else "收纳箱",
                received=first,
                batch="D01",
            ),
            c,
        )
    stamp = (first + timedelta(days=11)).isoformat() + "T16:00:00+08:00"
    c.db.execute(
        "UPDATE asset_movements SET created_at=? WHERE site_id=?",
        (first.isoformat() + "T08:00:00+08:00", c.site),
    )
    replace(
        c,
        Replacement(old="G01", new="G11", reason="触觉间歇断连", destination="收纳箱"),
        stamp,
    )
    move(
        Move(
            id=by_serial(c, "G20")["id"],
            status="遗失",
            reason="交接未见",
            location="待核",
        ),
        c,
    )
    check(
        Check(
            category="触觉手套",
            scanned=[f"G{i:02}" for i in range(1, 23) if i != 20],
            notes="交接复核",
            close=True,
        ),
        c,
    )
    store(
        c,
        "maintenance",
        dict(
            day=(first + timedelta(days=8)).isoformat(),
            device_id=1,
            start=480,
            end=510,
            reason="例行检查",
        ),
    )
    # Same chronological index and synthetic upload durations as pay.seed.
    for d in range(1, 15):
        day = (first + timedelta(days=d)).isoformat()
        for host in range(1, 6):
            for slot, h in enumerate((510, 750, 1050)):
                index = (d - 1) * 15 + slot * 5 + host - 1
                if index == 194:
                    continue  # absent
                if index > 194:
                    index -= 1
                sid = f"DEMO-{day}-{host}-{slot}"

                def add(kind, minute, code=None, component=None, **details):
                    stamp = f"{day}T{minute // 60:02}:{minute % 60:02}:00+08:00"
                    persist(
                        c,
                        Event(
                            event_id=f"{sid}-{minute}-{kind}-{component or ''}",
                            event_type=kind,
                            device_id=host,
                            project_id=1,
                            site_id=c.site,
                            user_id=10 + host + slot * 5,
                            session_id=sid,
                            error_code=code,
                            timestamp=stamp,
                            component_id=component,
                            task_id=host,
                            metadata=details,
                        ),
                    )

                end = h + (240 if slot == 0 else 300)
                upload = (18 + index % 16) * 6
                stop = h + 24 + upload
                add("USER_LOGIN", h + (slot * 5 + host - 1) % 6)
                left = (
                    11
                    if host == 1 and (d > 11 or d == 11 and slot == 2)
                    else 2 * host - 1
                )
                add("GLOVE_CONNECTED", h + 5, component=f"G{left:02}")
                add("GLOVE_CONNECTED", h + 5, component=f"G{host * 2:02}")
                add("TASK_SELECTED", h + 6)
                add("RECORD_PAGE_ENTERED", h + 8)
                add("RECORD_STARTED", h + 12)
                add("HEARTBEAT", h + 30)
                add("UPLOAD_STARTED", stop - 8, blocking=True)
                add("RECORD_STOPPED", stop)
                add(
                    "UPLOAD_COMPLETED",
                    stop + 3,
                    duration_seconds=upload * 60,
                    pending_bytes=0,
                )
                if d == 11 and host == 1 and slot == 1:
                    add(
                        "DEVICE_ERROR",
                        stop + 4,
                        "GLOVE_LINK",
                        component="G01",
                        blocking=True,
                    )
                    add("DEVICE_RECOVERED", stop + 13, component="G01")
                if slot < 2:
                    add("SHIFT_HANDOVER", end - 5)
                add("USER_LOGOUT", end)
