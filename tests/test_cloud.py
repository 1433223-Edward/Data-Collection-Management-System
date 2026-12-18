import io, json, zipfile, threading
import httpx
import pytest
from backend import cloud, xdata_archive
from backend.xdata_client import Client, EXAMPLES, SAMPLE, CUTOFF
from tests.conftest import login


@pytest.fixture
def service(monkeypatch, tmp_path):
    yield install_cloud_mock(monkeypatch, tmp_path)
    for k in list(cloud.sessions):
        cloud.disconnect(k)


def install_cloud_mock(monkeypatch, tmp_path):
    calls = []
    logged_out = threading.Event()

    def serve(req):
        assert req.url.host == "kyklos.staging.ixsparkai.com"
        path = req.url.path
        calls.append(req)
        if path.endswith("/login"):
            assert json.loads(req.content) == {
                "username": "reader",
                "password": "local-secret",
            }
            return httpx.Response(
                201,
                headers={
                    "set-cookie": "xdata_session=private; Secure; HttpOnly; Path=/api/v1"
                },
                json=dict(success=True, data={}),
            )
        assert req.headers.get("cookie") == "xdata_session=private"
        if path.endswith("/logout"):
            logged_out.set()
            return httpx.Response(204)
        if path.endswith("/profile"):
            payload = dict(status="active", must_change_password=False)
        elif path.endswith("/permissions"):
            payload = dict(
                permissions=[
                    dict(resource_type="analytics", action="read", scene_id="42")
                ]
            )
        elif path.endswith("/scenes"):
            payload = dict(
                items=[
                    dict(scene_id="43", name="other"),
                    dict(scene_id="42", name="测试"),
                ]
            )
        else:
            assert "/scenes/42/analytics/" in path
            p = req.url.params
            key = path.split("/analytics/")[1].split("/")[0]
            if "by_collector" in p:
                key = "contributions"
            if path.endswith("/options"):
                key += "-options"
            elif path.endswith("/exports"):
                assert (
                    "page_number" not in p
                    and "page_size" not in p
                    and p["grain"] == "day"
                )
                key += "-daily" if p.get("split_by_day") == "true" else "-export"
            elif "collection_task_ids" in p:
                key += "-task-" + p["collection_task_ids"]
            return httpx.Response(
                200, content=(EXAMPLES / (key + ".json")).read_bytes()
            )
        return httpx.Response(200, json=dict(success=True, data=payload))

    def factory(cfg, **kw):
        return Client(cfg, httpx.MockTransport(serve), **kw)

    monkeypatch.setattr(cloud, "Client", factory)
    monkeypatch.setattr(xdata_archive, "DIRECTORY", tmp_path / "archive")
    return calls, logged_out


CREDENTIALS = {"username": "reader", "password": "local-secret"}
DAYS = {"start": SAMPLE[0], "end": SAMPLE[1]}
BASE = "http://127.0.0.1/api/v1/cloud"


def test_site_origin(client, c, monkeypatch):
    from backend.core import save

    monkeypatch.setenv("RAILWAY_PUBLIC_DOMAIN", "dcms.example.org")
    url = "http://dcms.example.org/api/v1/cloud"
    headers = {"Origin": "https://dcms.example.org", "X-Forwarded-Proto": "https"}
    assert client.get(url + "/status", headers=headers).status_code == 403
    save(c, "cloud_scene", "42")
    assert client.get(url + "/status", headers=headers).json() == {"scenes": []}
    assert client.post(url + "/logout", headers=headers).status_code == 200
    assert client.post(url + "/logout", headers={"X-Forwarded-Proto": "https"}).status_code == 403
    assert client.get(BASE + "/status", headers=headers).status_code == 403
    for invalid in [{"Origin": "https://other.example.org"}, {"X-Forwarded-Proto": "http"}]:
        assert client.post(url + "/logout", headers=headers | invalid).status_code == 403
    login(client, "s01")
    assert client.get(url + "/status", headers=headers).status_code == 403


def test_pull_and_export(client, service, c):
    calls, logged_out = service
    assert client.get(BASE + "/status").json() == {"scenes": []}
    assert (
        client.post(
            BASE + "/login",
            json=CREDENTIALS,
            headers={"Origin": "https://example.invalid"},
        ).status_code
        == 403
    )
    got = client.post(BASE + "/login", json=CREDENTIALS)
    assert got.json() == {"scenes": [dict(id="42", name="测试")]}
    assert "private" not in str(got.headers) and not logged_out.is_set()
    assert client.get(BASE + "/42/history").json() == []
    res = client.post(BASE + "/42/sync", json=DAYS)
    assert res.status_code == 200, res.text
    bid = res.json()["id"]
    assert client.post(BASE + "/42/sync", json=DAYS).json()["duplicate"]
    assert client.get(BASE + "/42/history").json()[0]["id"] == bid
    detail = client.get(BASE + f"/42/batch/{bid}").json()
    assert (
        detail["totals"]["tasks"]["passed_duration_ms"] == 6600583
        and "review" not in detail
    )
    assert not c.db.execute("select id from xdata_batches").fetchone()
    for kind in (
        "tasks",
        "collectors",
        "contributions",
        "collection-clients",
        "screeners",
    ):
        query = {**DAYS, "kind": kind, "batch": bid}
        csv = client.post(BASE + "/42/export", json=query)
        assert csv.status_code == 200 and "日期" in csv.content.decode()
        assert calls[-1].url.params["as_of"] == CUTOFF
        if kind in ("collectors", "contributions"):
            zipped = client.post(BASE + "/42/export", json={**query, "daily": True})
            assert len(zipfile.ZipFile(io.BytesIO(zipped.content)).namelist()) == 2
    assert (
        client.post(
            BASE + "/42/export", json={**query, "start": "2026-10-25"}
        ).status_code
        == 400
    )
    assert (
        client.post(BASE + "/42/export", json={**DAYS, "kind": "tasks"}).status_code
        == 200
    )
    assert "as_of" not in calls[-1].url.params
    assert (
        client.post(BASE + "/42/sync", json={**DAYS, "start": "2026-01-01"}).status_code
        == 400
    )
    assert client.post(BASE + "/logout").status_code == 200 and logged_out.wait(2)
    assert client.get(BASE + "/42/history").status_code == 428


def test_scope(client, service):
    calls, out = service
    assert client.post(BASE + "/login", json=CREDENTIALS).status_code == 200
    token = client.headers["Authorization"]
    login(client, "admin")
    assert client.get(BASE + "/42/history").status_code == 428
    client.headers["Authorization"] = token
    assert client.get(BASE + "/43/history").status_code == 428
    assert out.wait(2)
    out.clear()
    assert client.post(BASE + "/login", json=CREDENTIALS).status_code == 200
    assert client.post("/api/v1/auth/logout").status_code == 200 and out.wait(2)
    login(client, "s01")
    assert client.post(BASE + "/login", json=CREDENTIALS).status_code == 403


def test_idle_timeout(client, service, monkeypatch):
    calls, out = service
    monkeypatch.setattr(cloud, "TTL", 0.1)
    assert client.post(BASE + "/login", json=CREDENTIALS).status_code == 200
    assert out.wait(3)
    assert client.get(BASE + "/status").json() == {"scenes": []}
    assert (
        client.post(
            BASE + "/42/export", json={**DAYS, "kind": "collectors"}
        ).status_code
        == 428
    )
    assert not any(r.url.path.endswith("exports") for r in calls)
