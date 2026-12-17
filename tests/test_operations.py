from contextlib import closing
import sqlite3
import pytest
from fastapi.testclient import TestClient
from backend import xdata_archive
from backend.xdata import window
from backend.xdata_client import Client, SAMPLE
from backend.xdata_check import fetch
from backend.core import connect, Context, save, password
from backend.main import app
from scripts.activate_cloud import activate


def sample():
    params = window(*SAMPLE, "captured", "")
    with Client(dict(scene="42", mode="sample")) as client:
        result = fetch(client, params)
    xdata_archive.persist("42", params, result, client.logs)
    return params, result, client.logs


def working(tmp_path, monkeypatch):
    monkeypatch.setattr(xdata_archive, "DIRECTORY", tmp_path / "xdata-staging")
    args = sample()
    path = activate(tmp_path, "42")
    monkeypatch.setenv("DCMS_DB", str(path))
    monkeypatch.setenv("DCMS_DEMO", "0")
    with closing(connect()) as db:
        db.execute(
            "update users set password=? where id=1", (password("test-operator"),)
        )
        save(Context(db), "setup_password", False)
    return args


@pytest.fixture
def ops(tmp_path, monkeypatch):
    args = working(tmp_path, monkeypatch)
    with TestClient(app, base_url="http://127.0.0.1") as client:
        from tests.conftest import login

        login(client, "admin", "test-operator")
        yield client, args


def test_cloud_only(ops):
    c, (p, data, logs) = ops
    assert xdata_archive.persist("42", p, data, logs[:-1])["duplicate"]
    assert c.get("/api/v1/auth/me").json()["cloudScene"] == "42"
    assert not c.get("/api/v1/applications/public").json()["demo"]
    result = c.get("/api/v1/analytics").json()
    assert (
        result["totals"]["strictMs"] == 6600583
        and result["totals"]["uploadedMs"] == 11251693
    )
    assert result["totals"]["people"] == 3 and result["totals"]["cost"] is None
    assert sum(i["strictMs"] for i in result["daily"]) == 6600583
    assert len(result["lines"]) == 10 and result["daysCovered"] == 2
    assert c.get("/api/v1/analytics?user_id=51").json()["totals"]["strictMs"] == 2400322
    assert (
        c.get("/api/v1/analytics?task_id=62").json()["totals"]["uploadedMs"] == 4651305
    )
    none = c.get("/api/v1/analytics?start=2026-01-01&end=2026-01-01").json()
    assert none["totals"]["strict"] is None and not none["daysCovered"]
    report = c.post("/api/v1/reports", json=dict(kind="周报", end=SAMPLE[1])).json()
    assert "XData" in report["body"] and "1.83 h" in report["body"]
    assert (
        c.post(
            "/api/v1/cloud/42/export",
            json=dict(start=SAMPLE[0], end=SAMPLE[1], kind="tasks"),
        ).status_code
        == 403
    )
    with closing(connect()) as db:
        for t in (
            "quality",
            "payroll",
            "attendance",
            "events",
            "tasks",
            "devices",
            "shifts",
            "courses",
            "assets",
            "xdata_batches",
        ):
            assert db.execute("select count(*) from " + t).fetchone()[0] == 0
        assert db.execute("select count(*) from users").fetchone()[0] == 1


def test_latest_whole_day_and_basis(ops):
    c, (p, data, logs) = ops
    report = dict(kind="日报", end=SAMPLE[1])
    first = c.post("/api/v1/reports", json=report).json()
    new = {**p, "date_from": SAMPLE[1], "as_of": "2026-11-10T04:00:00.000000002Z"}
    empty = {**data, "split": [], "reports": {k: [] for k in data["reports"]}}
    xdata_archive.persist("42", new, empty, logs)
    xdata_archive.persist(
        "42", {**new, "as_of": "2026-11-10T04:00:00.000000001Z"}, data, logs
    )
    xdata_archive.persist(
        "42",
        {**p, "date_basis": "uploaded", "as_of": "2026-12-01T00:00:00Z"},
        data,
        logs,
    )
    r = c.get("/api/v1/analytics").json()
    assert [v["batch"] for v in r["daily"]] == [1, 2]
    assert r["daily"][1]["strictMs"] == 0
    updated = c.post("/api/v1/reports", json=report).json()
    assert updated["id"] == first["id"] and updated["body"] != first["body"]
    assert r["totals"]["strictMs"] == r["daily"][0]["strictMs"]


def test_cloud_multiselect(ops):
    client, _ = ops
    url = "/api/v1/analytics/filter"
    base = dict(start="2026-10-25", end="2026-10-28")
    selected = dict(
        task_id=["61", "62", "61"],
        device_id=["host-a"],
        day=["2026-10-26"],
        user_id=["51", "52"],
    )
    res = client.post(url, json={**base, **selected})
    assert res.status_code == 200, res.text
    r = res.json()
    assert r["daysCovered"] == r["daysRequested"] == 1
    assert len(r["choices"]["device_id"]) == 2 and len(r["devices"]) == 1
    assert len(r["lines"]) == r["matchedRows"] == 3
    assert r["totals"]["strictMs"] == 1200123 + 900107 + 600111
    for group in ("daily", "tasks", "persons", "devices", "lines"):
        assert sum(x["strictMs"] for x in r[group]) == r["totals"]["strictMs"]
    mixed = client.post(
        url,
        json={
            **base,
            "day": ["2026-10-25", "2026-10-27"],
            "device_id": ["host-a", "host-b"],
        },
    ).json()
    assert [d["day"] for d in mixed["daily"]] == ["2026-10-25", "2026-10-27"]
    assert mixed["daily"][0]["uploadedMs"] is None and mixed["daysCovered"] == 1
    assert mixed["totals"]["strictMs"] == 1800031 + 1500123
    assert client.post(url, json={**base, "day": ["2026-10-29"]}).status_code == 400
    no = client.post(
        url, json={**base, **selected, "user_id": ["53"], "task_id": ["61"]}
    ).json()
    assert not no["lines"] and not no["matchedRows"] and no["totals"]["rate"] is None
    assert (
        client.post(url, json={**base, "task_id": []}).json()["totals"]["strictMs"]
        == 6600583
    )


def test_continue_only_operator(tmp_path, monkeypatch, database):
    from backend.core import audit, digest
    import time

    monkeypatch.setattr(xdata_archive, "DIRECTORY", tmp_path / "xdata-staging")
    sample()
    with closing(connect()) as db:
        audit(Context(db), "预发布数据拉取", "42/1")
        db.execute(
            "insert into sessions values(?,?,?)",
            (digest("operator"), 1, time.time() + 3600),
        )
        with closing(sqlite3.connect(tmp_path / "demo.db")) as demo:
            db.backup(demo)
    path = activate(tmp_path, "42", True)
    with pytest.raises(ValueError):
        activate(tmp_path, "42", True)
    monkeypatch.setenv("DCMS_DB", str(path))
    monkeypatch.setenv("DCMS_DEMO", "0")
    with TestClient(app) as c:
        assert (
            c.post(
                "/api/v1/auth/login", json=dict(username="admin", password="Demo12345")
            ).status_code
            == 401
        )
        c.headers["Authorization"] = "Bearer operator"
        assert c.get("/api/v1/auth/me").json()["setupPassword"]
        assert (
            c.post("/api/v1/auth/password", json={"new": "local-Pass-test"}).status_code
            == 200
        )
        assert not c.get("/api/v1/auth/me").json()["setupPassword"]
        assert (
            c.post(
                "/api/v1/auth/password", json={"new": "local-Pass-other"}
            ).status_code
            >= 400
        )
