import asyncio
from datetime import datetime, timedelta
import json

import pytest

from backend.core import today
from backend.ops_events import merge, partition, duration, pair, TZ
from collector.client import Outbox
from tests.conftest import login


def endpoint(client, url, data=None):
    url = "/api/v1/" + url
    res = client.get(url) if data is None else client.post(url, json=data)
    assert res.status_code == 200, res.text
    return res.json()


def test_glove_repair_chain_inventory(client):
    def glove_balance():
        return next(
            x
            for x in endpoint(client, "inventory")["balance"]
            if x["category"] == "触觉手套"
        )

    b = glove_balance()
    assert (
        b["theory"] == 22
        and sum(b["locations"].values()) == 21
        and b["missing"] == ["G20"]
    )
    login(client, "lead2")

    def current():
        return {x["serial"]: x for x in endpoint(client, "assets")["items"]}

    wrong = dict(old="G11", new="G12", reason="断连", destination="返修架", cable=True)
    assert client.post("/api/v1/assets/replace", json=wrong).status_code == 400
    assert current()["G11"]["device_id"] == 1
    rid = endpoint(client, "assets/replace", {**wrong, "new": "G13"})["id"]
    gloves = current()
    assert gloves["G13"]["device_id"] == 1 and gloves["G11"]["status"] == "待检测"
    assert client.post("/api/v1/assets/confirm", json={"id": rid}).status_code == 403
    pk = gloves["G11"]["id"]
    for state in ["维修中", "可用"]:
        endpoint(
            client,
            "assets/move",
            dict(id=pk, status=state, location="收纳箱", reason="维修测试"),
        )
    assert current()["G11"]["faults"] == 1
    history = endpoint(client, f"assets/{pk}")
    assert history["qr"].startswith("iVBOR") and [
        x["action"] for x in history["movements"][:4]
    ] == ["可用", "维修中", "归还", "领用"]
    login(client, "admin")
    endpoint(client, "assets/confirm", {"id": rid})
    assert endpoint(client, "assets")["history"][-1]["confirmed_by"] == 1
    assert glove_balance()["theory"] == 22
    for state, n in [("出库", 21), ("可用", 22), ("报废", 21)]:
        endpoint(
            client,
            "assets/move",
            dict(id=pk, status=state, location="出库台", reason="测试"),
        )
        assert glove_balance()["theory"] == n


def test_check_lock_and_scan_dedupe(client):
    item = endpoint(
        client, "inventory", dict(category="物料套件", scanned=["K01", "K01", "ERR"])
    )
    assert len(item["missing"]) == 9 and item["extra"] == ["ERR"]
    edit = dict(category="物料套件", id=item["id"], scanned=["K02"], close=True)
    assert len(endpoint(client, "inventory", edit)["missing"]) == 8
    assert client.post("/api/v1/inventory", json=edit).status_code == 400


def test_equipment_parts_inventory(client):
    login(client, "lead2")
    for part, codes in [("EMF", ["E01", "E02"]), ("踏板", ["P01"])]:
        for code in codes:
            endpoint(
                client,
                "assets",
                dict(
                    name=part,
                    serial=code,
                    category=part,
                    location="一号机位",
                    device_id=1,
                    status="使用中",
                    received=today(),
                ),
            )
        item = endpoint(client, "inventory", dict(category=part, scanned=codes, close=True))
        assert not item["missing"] and not item["extra"]


def test_material_catalog_history_and_roles(client):
    stock = endpoint(client, "inventory")
    assert not stock["materials"] and len(stock["kits"]) == 10
    login(client, "lead2")
    draft = dict(
        name="测试纸",
        spec="A4",
        quantity=30,
        unit="张",
        location="物料架",
        reason="首次清点",
        action="登记",
    )
    item = endpoint(client, "materials", draft)
    assert client.post("/api/v1/materials", json=draft).status_code == 409
    count = dict({**draft, **item}, action="盘点", reason="周末盘点", quantity=25)
    assert (
        client.post("/api/v1/materials", json={**count, "quantity": -1}).status_code
        == 422
    )
    assert (
        client.post("/api/v1/materials", json={**count, "unit": "个"}).status_code
        == 400
    )
    updated = endpoint(client, "materials", count)
    assert client.post("/api/v1/materials", json=count).status_code == 409
    edit = {
        **count,
        **updated,
        "location": "二号架",
        "action": "更新资料",
        "reason": "移库",
    }
    assert (
        client.post("/api/v1/materials", json={**edit, "quantity": 0}).status_code
        == 400
    )
    endpoint(client, "materials", edit)
    login(client, "owner")
    assert client.post("/api/v1/materials", json=draft).status_code == 403
    item_id = item["id"]
    history = endpoint(client, f"materials/{item_id}")["movements"]
    assert [m["change"] for m in history] == [0, -5, 30]
    assert history[1]["snapshot"]["location"] == "物料架"
    assert endpoint(client, "inventory")["materials"][0]["location"] == "二号架"
    login(client, "s01")
    assert client.get(f"/api/v1/materials/{item_id}").status_code == 403
    assert client.post("/api/v1/materials", json=draft).status_code == 403


def test_asset_edit_and_kit_retirement(client):
    kit = endpoint(client, "inventory")["kits"][0]
    pk = kit["id"]
    update = dict(id=pk, name="新名称", batch="MK", received=today(), reason="核实名称")
    endpoint(client, "assets/update", update)
    assert endpoint(client, "inventory")["kits"][0]["name"] == "新名称"
    move = endpoint(client, f"assets/{pk}")["movements"][0]
    assert (
        move["change"] == 0
        and move["action"] == "更新资料"
        and kit["name"] in move["reason"]
    )
    endpoint(
        client,
        "assets/move",
        dict(id=pk, status="出库", location="仓库", reason="交还"),
    )
    assert len(endpoint(client, "inventory")["kits"]) == 9
    login(client, "owner")
    assert client.post("/api/v1/assets/update", json=update).status_code == 403


def test_task_assignment_compatibility_and_access(client):
    tid = endpoint(
        client,
        "tasks",
        dict(name="课堂测试", scenario="教室", devices="1,2", material="K03"),
    )["id"]
    request = dict(user_id=11, device_id=2, task_id=tid, message="请检查手套")
    assert (
        client.post(
            "/api/v1/tasks/assign", json={**request, "device_id": 3}
        ).status_code
        == 400
    )
    assert (
        client.post("/api/v1/tasks/assign", json={**request, "user_id": 40}).status_code
        == 400
    )
    endpoint(client, "tasks/assign", request)
    assert endpoint(client, "tasks")["assignments"][-1]["user_id"] == 11
    endpoint(
        client,
        "devices/maintenance",
        dict(device_id=2, day=today(), start=520, end=530, reason="维修"),
    )
    login(client, "s01")
    for route in (
        "assets",
        "inventory",
        "devices",
        "events?device_id=1&day=" + today(),
        "production",
        "tasks",
    ):
        assert client.get("/api/v1/" + route).status_code == 403


def test_intervals_and_incomplete():
    assert merge([(1, 5), (2, 3), (5, 9), (14, 15)]) == [(1, 9), (14, 15)]

    def e(t, k, block=False):
        return dict(event_type=k, metadata={"blocking": block}, sec=t, session_id="s")

    spans, missing = pair(
        [
            e(5, "RECORD_STARTED"),
            e(20, "UPLOAD_STARTED", True),
            e(60, "RECORD_STOPPED"),
            e(70, "UPLOAD_COMPLETED"),
            e(80, "DEVICE_ERROR", True),
            e(90, "RECORD_STARTED"),
        ]
    )
    assert duration(spans["录制"]) == 55 and duration(spans["设备故障"]) == 0
    assert set(missing) == {"设备故障", "录制"}
    assert partition(
        {"录制": spans["录制"], "上传等待": spans["上传等待"]}, 0, 100
    ) == [[0, 5, "未解释"], [5, 60, "录制"], [60, 70, "上传等待"], [70, 100, "未解释"]]


def test_events_idempotency_scope_and_timeline(client):
    login(client, "collector")
    d = (datetime.now(TZ) - timedelta(days=30)).date().isoformat()

    def make(minute, kind, metadata=None):
        return dict(
            event_id="i" + str(minute),
            site_id=1,
            project_id=1,
            device_id=1,
            session_id="s",
            timestamp=f"{d}T10:{minute:02}:00+08:00",
            event_type=kind,
            metadata=metadata or {},
        )

    events = [
        make(2, "RECORD_STARTED"),
        make(10, "UPLOAD_STARTED", {"blocking": True}),
        make(13, "RECORD_STOPPED"),
        make(15, "UPLOAD_COMPLETED", {"duration_seconds": 500}),
        make(19, "DEVICE_ERROR", {"blocking": True}),
    ]
    assert (
        client.post(
            "/api/v1/events", json=[events[0], {**events[1], "site_id": 2}]
        ).status_code
        == 403
    )
    assert endpoint(client, "events", events) == dict(inserted=5, duplicates=0)
    assert endpoint(client, "events", events)["duplicates"] == 5
    assert (
        client.post(
            "/api/v1/events", json=make(21, "HEARTBEAT", {"raw": "forbidden"})
        ).status_code
        == 422
    )
    assert client.get("/api/v1/production").status_code == 403
    login(client, "admin")
    row = endpoint(client, "production?day=" + d)[0]
    assert row["recorded"] == 660 and row["uploaded"] == 500
    assert (
        row["loss"]["上传等待"] == 120 and sum(row["loss"].values()) == row["opening"]
    )
    assert row["fault_seconds"] == 0 and row["incomplete"] == ["设备故障"]


def test_log_recovery_cache_cursor_and_lost_ack(tmp_path, client):
    cfg = dict(
        project_id=1,
        site_id=1,
        device_id=1,
        fields={"event_type": "kind"},
        aliases={"alive": "HEARTBEAT"},
    )
    sample = dict(
        timestamp="2026-01-01T12:10:00+08:00",
        kind="alive",
        session_id="sandbox",
        private="never_send",
        metadata={"raw": "never_send"},
    )
    log = tmp_path / "events.jsonl"
    cache = tmp_path / "outbox.db"
    log.write_text(json.dumps(sample) + '\n{"unfinished"', encoding="utf8")
    box = Outbox(cache)
    box.read(log, cfg)

    def lost_ack(events):
        assert "never_send" not in json.dumps(events)
        assert endpoint(client, "events", events)["inserted"] == 1
        raise ConnectionError("simulated lost acknowledgment")

    with pytest.raises(ConnectionError):
        asyncio.run(box.flush(lost_ack))
    box.db.close()
    box = Outbox(cache)
    box.read(log, cfg)

    def restored(events):
        assert endpoint(client, "events", events)["duplicates"] == 1

    assert asyncio.run(box.flush(restored)) == 1
    assert asyncio.run(box.flush(restored)) == 0
    box.db.close()


def test_stereo_calibrated_and_fallback():
    pytest.importorskip("cv2")
    from pathlib import Path
    from collector.stereo import synthetic_frames, evaluate, Midpoint

    params = json.loads(
        (
            Path(__file__).parents[1] / "collector" / "calibration.example.json"
        ).read_text()
    )
    x, y = next(synthetic_frames(1))
    result, score = Midpoint((480, 270), params).fuse(x, y)
    assert score > 0.5 and result.shape == x.shape and (result != x).any()
    fallback, stats = evaluate([(x, None)], fps=120)
    assert stats["midpoint"] == 0 and (fallback == x).all()
