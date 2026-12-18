"""Kit health, field scheduling and the outage ledger use the same stations."""

from contextlib import closing
from datetime import date, timedelta

from backend import downtime, equipment
from backend.core import Context, connect, save, today
from tests.conftest import login
from tests.test_access import PASS, create
from tests.test_field import site as site  # noqa: PLC0414 - expose pytest fixture
from tests.test_operations import ops as ops  # noqa: PLC0414 - dependency of site

URL = "/api/v1/work/equipment"
DOWNTIME = "/api/v1/work/downtime"


def device(data, did="host-a"):
    return next(row for row in data["devices"] if row["id"] == did)


def save_part(site, revision, **fields):
    return site.post(URL, json={"device": "host-a", "revision": revision, **fields})


def test_kit_unchecked_until_inspected_and_revision_controlled(site):
    data = site.get(URL).json()
    assert len(data["components"]) == 12
    assert data["statuses"] == ["待检查", "正常", "异常", "故障"]
    assert not data["entries"]
    assert data["available"] == site.get(DOWNTIME).json()["available"]
    unit = device(data)
    assert not unit["configured"] and unit["revision"] == 0 and not unit["version"]
    assert unit["parts"] == {
        k: {"status": "待检查", "asset": "", "note": ""} for k in data["components"]
    }
    assert save_part(
        site,
        0,
        version="1.2.3",
        parts={"gloveL": {"asset": "L-001", "note": "左手", "status": "正常"}},
    ).json() == {"id": "host-a", "revision": 1}
    assert save_part(site, 0, version="stale").status_code == 409
    data = site.get(URL).json()
    unit = device(data)
    assert unit["configured"] and unit["updated"] and unit["health"] == "待检查"
    assert unit["version"] == unit["parts"]["software"]["asset"] == "1.2.3"
    assert {e["component"] for e in data["entries"]} == {"software", "gloveL"}
    assert save_part(
        site, 1, parts={k: {"status": "正常"} for k in data["components"]}
    ).is_success
    unit = device(site.get(URL).json())
    assert unit["health"] == "正常"
    assert unit["parts"]["gloveL"] == {
        "asset": "L-001",
        "note": "左手",
        "status": "正常",
    }
    assert (
        save_part(site, 2, parts={"gloveL": {"status": "正常"}}).json()["revision"] == 2
    )


def test_cloud_kit_creates_one_asset_host_without_changing_capacity(site):
    count = site.get(URL).json()["available"]
    before = site.get("/api/v1/assets").json()
    assert not before["devices"]
    assert save_part(site, 0, parts={"host": {"status": "正常"}}).is_success
    assert save_part(site, 1, version="2.0").is_success
    inventory = site.get("/api/v1/assets").json()
    assert len(inventory["devices"]) == 1 and not inventory["items"]
    assert inventory["devices"][0]["name"] == device(site.get(URL).json())["name"]
    assert site.get(URL).json()["available"] == count


def test_replacement_recovery_and_downtime_are_distinct(site):
    initial = site.get(URL).json()["available"]
    assert save_part(
        site,
        0,
        parts={"gloveR": {"asset": "R-1", "status": "异常", "note": "右手抖动"}},
    ).is_success
    assert device(site.get(URL).json())["health"] == "异常"
    assert save_part(
        site, 1, parts={"gloveR": {"status": "故障"}}, reason="检测失败"
    ).is_success
    data = site.get(URL).json()
    assert device(data)["health"] == "故障"
    assert data["available"] == initial
    assert site.post(
        DOWNTIME,
        json={
            "device": "host-a",
            "action": "停机",
            "start": today() + "T00:00",
            "reason": "严重抖动",
        },
    ).is_success
    assert save_part(
        site,
        2,
        parts={"gloveR": {"status": "正常", "asset": "R-2", "note": ""}},
        reason="已换新",
    ).is_success
    data = site.get(URL).json()
    assert data["available"] == initial - 1 and device(data)["status"] == "停机"
    log = data["entries"][0]
    assert log["component"] == "gloveR" and log["device"] == "host-a"
    assert log["before"] == {"asset": "R-1", "note": "右手抖动", "status": "故障"}
    assert log["after"] == {"asset": "R-2", "note": "", "status": "正常"}
    assert log["actor"] and log["stamp"] and log["reason"] == "已换新"
    assert log["action"] == "恢复正常"


def test_new_station_reserve_then_commission_without_retroactive_capacity(
    site, monkeypatch
):
    clock = "2026-12-15T14:00:30+08:00"
    monkeypatch.setattr(equipment, "now", lambda: clock)
    monkeypatch.setattr(downtime, "now", lambda: clock)
    initial = site.get(URL).json()["available"]
    result = site.post(URL, json={"name": "HNS07", "revision": 0, "version": "2.0"})
    assert result.is_success, result.text
    did = result.json()["id"]
    data = site.get(URL).json()
    new = device(data, did)
    assert new["name"] == "HNS07" and new["status"] == "备用" and new["current"]
    assert data["available"] == initial
    assert site.post(URL, json={"name": " hns07 ", "revision": 0}).status_code == 409
    assert site.post(
        DOWNTIME,
        json={
            "action": "恢复",
            "id": new["current"],
            "reason": "验收完毕",
            "end": "2026-12-15T10:00",
        },
    ).is_success
    assert site.get(URL).json()["available"] == initial + 1
    result = site.post(URL, json={"name": "HNS08", "revision": 0, "active": True})
    did2 = result.json()["id"]
    assert site.get(URL).json()["available"] == initial + 2
    assert {d["name"] for d in site.get("/api/v1/devices").json()["items"]} == {
        "HNS07",
        "HNS08",
    }

    def windows(day):
        return site.get("/api/v1/field/resources?day=" + day).json()["unavailable"]

    prior = windows("2026-12-14")
    assert prior[did] == prior[did2] == [[0, 1440]]
    current = windows("2026-12-15")
    assert current[did] == [[0, 600]] and current[did2] == []
    after = windows("2026-12-16")
    assert after[did] == after[did2] == []


def test_corrupt_or_incomplete_commands_roll_back(site):
    before = site.get(URL).json()
    for payload in (
        {"device": "outside"},
        {"device": "host-a", "name": "NEW"},
        {"device": "host-a", "parts": {"unknown": {"status": "正常"}}},
        {"device": "host-a", "parts": {"host": {"status": "invalid"}}},
        {"name": "HNS07", "parts": {"host": {"status": "故障"}}},
        {"name": "host-a"},
        {"name": "UNASSIGNED"},
    ):
        assert site.post(URL, json={"revision": 0, **payload}).status_code in (
            400,
            409,
            422,
        )
    assert site.get(URL).json() == before
    assert not site.get(DOWNTIME).json()["entries"]
    assert not site.get("/api/v1/devices").json()["items"]


def test_retired_numbers_excluded_and_cloud_id_changes_keep_kit(site, monkeypatch):
    yesterday = (date.fromisoformat(today()) - timedelta(days=1)).isoformat()
    with closing(connect()) as db:
        save(
            Context(db),
            "station_replacements",
            {"42": [{"old": "host-a", "new": "host-b", "day": yesterday}]},
        )
    devices = site.get(URL).json()["devices"]
    assert [d["id"] for d in devices] == ["host-b"]
    assert save_part(site, 0, version="wrong").status_code == 400
    result = site.post(URL, json={"name": "HNS07", "revision": 0, "version": "1.0"})
    did = result.json()["id"]
    catalog = downtime._catalog

    def updated_catalog(c):
        records = catalog(c)
        records["cloud-7"] = {**records.pop(did), "id": "cloud-7", "name": "hns07"}
        return records

    monkeypatch.setattr(downtime, "_catalog", updated_catalog)
    data = site.get(URL).json()
    unit = device(data, "cloud-7")
    assert unit["status"] == "备用" and unit["version"] == "1.0"
    assert data["entries"][0]["device"] == "cloud-7"


def test_kit_permissions(site):
    for role in ("lead", "admin", "student"):
        create(site, role, "kit-" + role)
    login(site, "kit-lead", PASS)
    assert site.get(URL).json()["editable"]
    assert save_part(site, 0, version="1.1").is_success
    assert site.post(URL, json={"name": "extra", "revision": 0}).is_success
    login(site, "kit-admin", PASS)
    data = site.get(URL).json()
    assert not data["editable"] and data["entries"][0]["actor"] == "kit-lead"
    assert save_part(site, 1, version="1.2").status_code == 403
    login(site, "kit-student", PASS)
    assert site.get(URL).status_code == 403
    assert save_part(site, 1, version="1.2").status_code == 403
