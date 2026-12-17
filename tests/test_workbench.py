from backend import workbench as work
from backend.core import Context, connect, save
from tests.test_field import site as site
from tests.test_operations import ops as ops
from tests.conftest import login
from contextlib import closing


def test_scene_rules(site, monkeypatch):
    def record(upload, strict, missing=0):
        return {
            work.UP: upload,
            work.PASS: strict,
            "passed_duration_missing_count": missing,
            "uploaded_duration_missing_count": 0,
            "uploaded_count": 2,
            "screened_count": 1,
        }

    records = {
        "a": [record(24000000, 21000000)],
        "b": [record(30000000, 15000000)],
        "c": [record(42000000, 35999999)],
        "d": [record(200, 0, 1)],
    }
    names = dict(
        a="T00034", b="HNT00034", c="HNT00035", d="T00036", e="TT00034", f="123T00034"
    )
    monkeypatch.setattr(
        work, "task_data", lambda scene: ({"2026-10-26": {}}, names, records)
    )
    with closing(connect()) as db:
        save(
            Context(db),
            "task_sop:42",
            dict(
                url="https://example.org/doc",
                guidance="说明",
                records={
                    "T00034": dict(
                        anchor="example",
                        title="任务甲",
                        tags=["标签甲"],
                        scenario="工具操作",
                        action="测试",
                        materials="材料",
                    )
                },
            ),
        )
    result = site.get("/api/v1/work/tasks").json()
    groups = {g["key"]: g for g in result["groups"]}
    assert len(groups) == 5
    g = groups["T00034"]
    assert (
        g["title"] == "任务甲"
        and g["scenario"] == "工具操作"
        and g["sop"]["url"].endswith("#example")
    )
    assert g["strictMs"] == work.CAP and g["capped"] and g["remainingMs"] == 0
    assert [v["rate"] for v in g["variants"]] == [0.875, 0.5]
    assert groups["T00035"]["remainingMs"] == 1 and not groups["T00035"]["capped"]
    assert work.family("T123", "x") == work.family("HNT123", "y")
    assert work.family("HNT00034a", "x") != "T00034"
    url = "/api/v1/work/assign"

    def post(uid):
        return site.post(
            url,
            json=dict(account="数采员甲", task_id=uid, day="2026-10-26", shift="早班"),
        )

    for uid in ["a", "b", "d"]:
        assert post(uid).status_code == 409
    assert (
        site.post(
            "/api/v1/field/binding",
            json={"account": "数采员甲", "password": "test-collector"},
        ).status_code
        == 200
    )
    assigned = post("c")
    assert assigned.status_code == 200
    assert post("c").status_code == 409
    records["c"][0][work.PASS] += 1
    assert post("c").status_code == 409
    login(site, "数采员甲", "test-collector")
    assert site.get("/api/v1/work/mine").json()[0]["blocked"]
    assert site.get("/api/v1/work/tasks").status_code == 403
    assert site.get("/api/v1/work/devices").status_code == 403
    assert post("e").status_code == 403
    login(site, "admin", "test-operator")
    close = url + "/" + str(assigned.json()["id"])
    assert site.post(close, json=dict(state="已撤回")).status_code == 200
    assert site.get("/api/v1/work/tasks").json()["assignments"] == []


def test_task_scope_and_devices(site):
    tasks = site.get("/api/v1/work/tasks").json()
    assert sum(g["strictMs"] for g in tasks["groups"]) == 6600583
    r = site.get("/api/v1/work/devices").json()
    assert sum(i["strictMs"] for i in r["entries"]) == 2400322
    for row in r["entries"]:
        assert sum(p["uploadedMs"] for p in row["people"]) == row["uploadedMs"]
        assert sum(p["pending"] for p in row["people"]) == row["pending"]
        assert {p["name"] for p in row["people"]} == {"测试甲"}
    assert site.get("/api/v1/work/devices?start=2026-10-26").status_code == 400
