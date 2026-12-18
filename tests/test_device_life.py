from backend import device_life as life
from tests.conftest import login
from tests.test_field import site as site
from tests.test_operations import ops as ops

URL = "/api/v1/work/life"


def change(site, **fields):
    payload = dict(
        version=site.get(URL).json()["version"],
        device="host-a",
        part="左手套",
        day="2026-10-26",
        phase="录制前",
        serial="GL-L1",
        reason="日常检查",
        action="安装",
    )
    return site.post(URL, json={**payload, **fields})


def test_device_periods(site, monkeypatch):
    monkeypatch.setattr(life, "today", lambda: "2026-10-27")
    days = site.get("/api/v1/work/devices").json()["entries"]
    upload = {r["day"]: r["uploadedMs"] for r in days if r["device"] == "host-a"}
    result = site.get(URL).json()
    assert result["correct"] and not result["entries"]
    assert change(site, device="another-scene").status_code == 400
    assert change(site, day="2026-10-28").status_code == 400
    assert change(site, action="拆下", serial="").status_code == 409
    assert change(site).status_code == 200
    assert change(site, version=0, part="右手套", serial="GL-R").status_code == 409
    assert change(site, part="右手套").status_code == 409
    assert change(site, serial="GL-L3").status_code == 409
    updated = change(site, day="2026-10-27", serial="GL-L2")
    assert updated.status_code == 200
    second, first = site.get(URL).json()["entries"]
    assert first["usage"]["uploadedMs"] == upload["2026-10-26"]
    assert second["usage"]["uploadedMs"] == upload.get("2026-10-27")
    assert second["old"] == "GL-L1"
    uid = updated.json()["id"]
    assert (
        change(
            site, id=uid, day="2026-10-27", phase="录制中", serial="GL-L2"
        ).status_code
        == 200
    )
    second, first = site.get(URL).json()["entries"]
    assert first["usage"]["splitDays"] == ["2026-10-27"]
    assert second["usage"]["uploadedMs"] is None
    assert (
        change(
            site, id=uid, day="2026-10-27", phase="录制后", serial="GL-L2"
        ).status_code
        == 200
    )
    second, first = site.get(URL).json()["entries"]
    assert first["usage"]["uploadedMs"] == sum(upload.values())
    assert second["usage"]["calendarDays"] == 0
    assert change(site, id=uid, action="撤销").status_code == 200
    (remaining,) = site.get(URL).json()["entries"]
    assert "until" not in remaining and remaining["usage"]["uploadedMs"] == sum(
        upload.values()
    )


def test_device_permissions(site):
    for role in ("student", "lead", "admin"):
        assert (
            site.post(
                "/api/v1/users",
                json=dict(
                    username="unit-" + role,
                    name=role,
                    role=role,
                    password="test-devices-123",
                    reason="测试",
                ),
            ).status_code
            == 200
        )
    login(site, "unit-lead", "test-devices-123")
    assert site.get(URL).json()["editable"] and not site.get(URL).json()["correct"]
    item = change(site).json()["id"]
    assert change(site, id=item, serial="GL-C").status_code == 403
    people = site.get("/api/v1/work/devices").json()["entries"][0]["people"]
    assert people and all("rate" not in s for p in people for s in p["slots"])
    login(site, "unit-admin", "test-devices-123")
    assert not site.get(URL).json()["editable"]
    assert change(site, id=item, action="撤销").status_code == 403
    login(site, "unit-student", "test-devices-123")
    assert site.get(URL).status_code == 403
    assert (
        site.post(
            URL,
            json=dict(
                version=1,
                device="host-a",
                part="左手套",
                day="2026-10-27",
                phase="录制前",
                serial="GL-L2",
                action="安装",
                reason="拒绝未授权更换",
            ),
        ).status_code
        == 403
    )


def test_device_coverage():
    u = life.usage(
        {"day": "2026-10-01", "phase": "录制前"},
        {"2026-10-01": [4300, True]},
        {"2026-10-01", "2026-10-02"},
        {"2026-10-03"},
        "2026-10-04",
    )
    assert (u["unsynced"], u["absent"], u["partial"], u["reported"]) == (1, 1, 1, 1)
    assert u["provisional"] and u["uploadedMs"] == 4300


def test_device_moving_and_missing(monkeypatch, site):
    monkeypatch.setattr(life, "today", lambda: "2026-10-29")

    def snapshots(*_):
        days = ["2026-10-26", "2026-10-27", "2026-10-28", "2026-10-29"]
        records = [
            dict(device_id="host-a", day=day, uploadedMs=ms, missing=int(ms is None))
            for day, ms in zip(days, [1000, 2000, 3000, None], strict=True)
        ]
        records.append(
            dict(device_id="host-b", day=days[1], uploadedMs=4000, missing=0)
        )
        return days, {"device_id": {"host-a": "A", "host-b": "B"}}, records

    monkeypatch.setattr(life, "facts", snapshots)
    assert change(site).status_code == 200
    assert change(site, day="2026-10-27", action="拆下", serial="").status_code == 200
    assert change(site, device="host-b", day="2026-10-27").status_code == 200
    assert (
        change(
            site,
            device="host-b",
            day="2026-10-27",
            phase="录制后",
            action="拆下",
            serial="",
        ).status_code
        == 200
    )
    assert change(site, day="2026-10-28", phase="录制中").status_code == 200
    data = site.get(URL).json()
    assert data["totals"]["GL-L1"] == {"count": 3, "total": 5000, "pending": True}
    last = data["entries"][0]["usage"]
    assert last["uploadedMs"] is None and last["partial"] == 1
    assert last["splitUploads"] == {"2026-10-28": 3000}
