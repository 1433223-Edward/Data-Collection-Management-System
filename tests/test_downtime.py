"""A physical workstation, including its aliases, is counted only while available."""

from contextlib import closing

from backend import downtime
from backend.core import Context, connect, save
from tests.conftest import login
from tests.test_field import site as site
from tests.test_operations import ops as ops

URL = "/api/v1/work/downtime"


def test_week_uses_replacement_mapping_from_site_configuration(site):
    with closing(connect()) as db:
        save(
            Context(db),
            "station_replacements",
            {"42": [dict(old="host-a", new="host-b", day="2026-12-08")]},
        )
    url = "/api/v1/field/day?day=2026-12-08&include_week=true&include_capacity=true"
    week = site.get(url).json()["week"]
    assert [len(d["coverage"]["bands"]) for d in week] == [2, 2, 3, 3, 3, 3, 3]
    assert all(s["capacity"] == 1 for d in week for s in d["coverage"]["spans"])
    assert create(
        site, device="host-a", start="2026-12-08T12:05", end="2026-12-08T12:35"
    ).is_success
    day = site.get(url).json()["week"][1]
    assert [
        (s["start"], s["end"], s["capacity"]) for s in day["coverage"]["spans"]
    ] == [(510, 725, 1), (725, 755, 0), (755, 930, 1), (930, 1350, 1)]
    choices = site.get("/api/v1/field/resources?day=2026-12-08").json()
    assert (
        choices["unavailable"]["host-a"]
        == choices["unavailable"]["host-b"]
        == [[725, 755]]
    )


def test_replacement_uses_one_station(site, monkeypatch):
    devices = {
        "old": {"name": "old", "station": "new", "activeUntil": "2026-12-08"},
        "new": {"name": "new", "station": "new", "activeFrom": "2026-12-08"},
        **{str(i): {"name": str(i)} for i in range(4)},
    }
    monkeypatch.setattr(downtime, "_catalog", lambda c: devices)
    monkeypatch.setattr(downtime, "now", lambda: "2026-12-08T12:00:00+08:00")
    assert site.get(URL).json()["available"] == 5
    assert create(site, device="old", start="2026-12-09T12:40").status_code == 400
    assert create(site, device="new", start="2026-12-07T12:40").status_code == 400
    assert create(site, device="old", start="2026-12-08T09:00").is_success
    assert create(site, device="new", start="2026-12-08T12:40").status_code == 409
    assert site.get(URL).json()["available"] == 4
    with closing(connect()) as db:
        windows = downtime.device_windows(
            Context(db), devices, ["2026-12-07", "2026-12-08", "2026-12-09"]
        )
    assert windows["2026-12-07"]["new"] == [[0, 1440]]
    assert windows["2026-12-07"]["old"] == []
    assert windows["2026-12-08"]["new"] == windows["2026-12-08"]["old"] == [[540, 1440]]
    assert windows["2026-12-09"]["old"] == [[0, 1440]]
    assert windows["2026-12-09"]["new"] == []
    monkeypatch.setattr(downtime, "now", lambda: "2026-12-09T11:00:00+08:00")
    result = site.get(URL).json()
    assert result["available"] == len(result["devices"]) == 5
    current = next(x for x in result["devices"] if x["id"] == "new")
    assert current["previous"] == [{"id": "old", "name": "old", "until": "2026-12-08"}]
    assert create(site, device="new", start="2026-12-09T00:00").is_success


def create(site, **fields):
    data = dict(
        action="停机",
        device="host-a",
        start="2026-10-26T15:35",
        reason="严重异常，停止采集",
    )
    return site.post(URL, json={**data, **fields})


def update(site, rid, action="恢复", **fields):
    return site.post(URL, json=dict(action=action, id=rid, reason="已核实", **fields))


def test_capacity_blocks_new_assignments_and_preserves_existing_slots(site):
    d = "2026-12-29"
    url = f"/api/v1/field/day?day={d}&include_week=true&include_capacity=true"

    def spans():
        days = site.get(url).json()["week"]
        return next(day["coverage"]["spans"] for day in days if day["day"] == d)

    employee = site.get(url).json()["people"][0]
    devices = site.get("/api/v1/field/resources").json()
    task = next(
        t["id"] for t in devices["tasks"].values() if not (t["capped"] or t["missing"])
    )
    initial = spans()[0]["capacity"]
    assert create(site, start=d + "T10:10", end=d + "T10:15").is_success
    assert [(s["start"], s["end"], s["capacity"]) for s in spans()[:3]] == [
        (510, 610, initial),
        (610, 615, initial - 1),
        (615, 750, initial),
    ]

    def assign(planned):
        slot = dict(
            shift="早班",
            action="临时班",
            planned=planned,
            device_id="host-a",
            task_id=task,
        )
        return site.post(
            "/api/v1/field/day",
            json=dict(
                day=d, account=employee["account"], rev=employee["rev"], slots=[slot]
            ),
        )

    assert assign("08:30-10:11").status_code == 409
    assert assign("08:30-10:10").is_success
    assert create(site, start=d + "T08:45", end=d + "T09:05").is_success
    conflict = next(s for s in spans() if s["conflict"])
    assert (conflict["start"], conflict["end"], conflict["count"]) == (525, 545, 1)


def test_cross_midnight_recovery_and_stale_edits(site, monkeypatch):
    monkeypatch.setattr(downtime, "now", lambda: "2026-10-27T08:30:30+08:00")
    info = site.get(URL).json()
    assert info["available"] > 0 and info["correct"]
    assert create(site, device="outside-site").status_code == 400
    assert create(site, start="2026-02-29T10:00").status_code == 400
    assert create(site, end="2026-10-26T15:35").status_code == 400
    rid = create(site).json()["id"]
    assert create(site, start="2026-10-27T07:15", action="备用").status_code == 409
    assert site.get(URL).json()["available"] == info["available"] - 1
    assert update(site, rid, end="2026-10-26T15:00").status_code == 400

    def windows(day):
        return site.get("/api/v1/field/resources?day=" + day).json()["unavailable"][
            "host-a"
        ]

    assert windows("2026-10-25") == []
    assert windows("2026-10-26") == [[935, 1440]]
    assert windows("2026-10-27") == [[0, 1440]]
    assert update(site, rid, end="2026-10-27T08:30", revision=1).is_success
    state = site.get(URL).json()
    assert state["available"] == info["available"]
    assert state["entries"][0]["restored_by"]
    assert windows("2026-10-27") == [[0, 510]]
    assert windows("2026-10-28") == []
    assert update(site, rid, end="2026-10-27T08:35").status_code == 409
    assert update(site, rid, "作废", revision=1).status_code == 409
    assert update(site, rid, "作废", revision=2).is_success
    assert site.get(URL).json()["entries"][0]["void_at"]
    assert windows("2026-10-26") == []


def test_reserve_and_interval_boundaries(site):
    assert create(site, action="备用", end="2026-10-27T00:00").is_success
    assert create(site, start="2026-10-27T00:00", end="2026-10-27T00:05").is_success
    assert create(site, start="2026-10-26T07:30", end="2026-10-26T15:35").is_success
    assert (
        create(site, start="2026-10-26T07:30", end="2026-10-26T15:36").status_code
        == 409
    )
    with closing(connect()) as db:
        c = Context(db)
        devices = {
            "host-a": {"name": "Host-A"},
            "mirror": {"name": " host-A "},
            "B": {"name": "B", "status": "备用"},
            "C": {"name": "C", "fault": True},
            "D": {"name": "D"},
        }
        windows = downtime.device_windows(c, devices, ["2026-10-26", "2026-10-27"])
        assert windows["2026-10-26"] == {
            "host-a": [[450, 1440]],
            "mirror": [[450, 1440]],
            "B": [[0, 1440]],
            "C": [[0, 1440]],
            "D": [],
        }
        assert windows["2026-10-27"]["host-a"] == [[0, 5]]
        save(c, "cloud_scene", "other")
        assert (
            downtime.device_windows(c, devices, ["2026-10-26"])["2026-10-26"]["host-a"]
            == []
        )


def test_maintenance_and_downtime_union(site):
    did = site.post("/api/v1/devices", json=dict(name="host-a", status="运行")).json()[
        "id"
    ]
    day = "2026-10-26"
    with closing(connect()) as db:
        db.execute(
            "insert into maintenance(site_id,device_id,day,start,end,reason) values(1,?,?,920,940,'检测')",
            (did, day),
        )
    assert create(site, end=day + "T16:30").is_success
    assert site.get("/api/v1/field/resources?day=" + day).json()["unavailable"][
        "host-a"
    ] == [[920, 990]]


def test_permissions(site):
    pw = "test-devices-123"
    for role in ("student", "lead", "admin"):
        assert site.post(
            "/api/v1/users",
            json=dict(
                username="test-" + role,
                name=role,
                role=role,
                password=pw,
                reason="测试",
            ),
        ).is_success
    login(site, "test-lead", pw)
    assert site.get(URL).json()["editable"]
    rid = create(site).json()["id"]
    assert update(site, rid, "作废").status_code == 403
    assert update(site, rid, end="2026-10-28T12:30").is_success
    login(site, "test-admin", pw)
    assert not site.get(URL).json()["editable"]
    assert create(site).status_code == 403
    assert update(site, rid, "作废").status_code == 403
    login(site, "test-student", pw)
    assert site.get(URL).status_code == 403
    assert create(site).status_code == 403
