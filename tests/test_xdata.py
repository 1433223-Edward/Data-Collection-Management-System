import io, json, zipfile, hashlib
import httpx, pytest
from backend.core import rows, one, save
from backend.xdata_client import Client, CUTOFF, EXAMPLES, SAMPLE, Problem, config
from backend import xdata
from backend.xdata_check import UP, PASS, fetch
from tests.conftest import login

ROOT = "/api/v1/xdata"
range1 = dict(start=SAMPLE[0], end=SAMPLE[1])
mock = dict(mode="sample", scene="42")


def post(client, path, data):
    r = client.post(ROOT + path, json=data)
    assert r.status_code == 200, r.text
    return r.json()


def sync(client):
    data = post(client, "/sync", range1)
    assert not data.get("error"), data
    return data["id"]


def detail(client, bid):
    r = client.get(ROOT + "/" + str(bid))
    assert r.status_code == 200, r.text
    return r.json()


def test_archive(tmp_path, monkeypatch):
    import sqlite3
    from contextlib import closing
    from scripts import pull_xdata

    monkeypatch.setattr(pull_xdata, "DIRECTORY", tmp_path.resolve())
    params = xdata.window(*SAMPLE, "captured", "")
    with Client(mock) as api:
        result = fetch(api, params)
    params["date_to"] = params["date_from"]
    # Simulate a daily report using only day one's task/collector/client rows.
    from backend.xdata_check import FIELDS, sum_rows

    for kind, items in result["reports"].items():
        result["reports"][kind] = [
            row for row in items if row["period_start"] == SAMPLE[0]
        ]
    result["split"] = [
        row for row in result["split"] if row["period_start"] == SAMPLE[0]
    ]
    result["totals"]["tasks"] = sum_rows(result["reports"]["tasks"], FIELDS)
    path, bid = pull_xdata.persist("42", params, result, api.logs)
    assert pull_xdata.persist("42", params, result, api.logs) == (path, bid)
    with closing(sqlite3.connect(path)) as db:
        for table in ("quality", "payroll", "import_batches"):
            assert not db.execute("select 1 from " + table).fetchone()
    report = next(tmp_path.glob("*.html")).read_text(encoding="utf-8")
    assert "时长对账" in report and "host-a" not in report


def test_sample(client, c):
    assert client.get(ROOT).json()["mode"] == "sample"
    b = sync(client)
    assert b == sync(client)
    d = detail(client, b)
    assert (
        len(d["pages"]) == 12
        and len(d["reports"]["contributions"]) == 9
        and len(d["split"]) == 10
    )
    assert (
        d["totals"]["tasks"][UP] == 11251693
        and d["totals"]["collectors"][PASS] == 6600583
    )
    assert d["review"]["orphan"] == 1 and d["review"]["blocks"]
    assert d["totals"]["screeners"]["screened_duration_missing_count"] == 1
    for p in rows(c, "select * from xdata_pages"):
        assert hashlib.sha256(p["payload"]).hexdigest() == p["digest"]
        assert json.loads(p["params"]).get("as_of") == (
            None if p["seq"] == 1 or "options" in p["path"] else CUTOFF
        )
    trial = post(client, f"/{b}/trial", {"61": 3000, "62": 4500})
    assert next(r["cents"] for r in trial if r["identity"] == "51") == 2500
    assert any(r["errors"] for r in post(client, f"/{b}/trial", {"61": 3000}))
    for kind in d["reports"]:
        csv = client.post(f"{ROOT}/{b}/export/{kind}")
        assert csv.status_code == 200 and "日期" in csv.content.decode()
    for kind in ("collectors", "contributions"):
        zipped = client.post(f"{ROOT}/{b}/export/{kind}?daily=true")
        assert len(zipfile.ZipFile(io.BytesIO(zipped.content)).namelist()) == 2
    login(client, "manager")
    assert "targets" not in detail(client, b)
    assert client.post(f"{ROOT}/{b}/trial", json={}).status_code == 403
    login(client, "s01")
    for url in (ROOT, f"{ROOT}/{b}"):
        assert client.get(url).status_code == 403
    assert client.post(ROOT + "/sync", json=range1).status_code == 403
    assert client.post(f"{ROOT}/{b}/export/collectors").status_code == 403


def test_apply(client, c):
    b = sync(client)
    for uid in (11, 12):
        c.db.execute(
            "insert into shifts(site_id,user_id,day,start,end,kind,status) values(1,?,?,750,1050,'中班','已确认')",
            (uid, SAMPLE[1]),
        )
    for kind, pairs in [
        ("collectors", {"51": 11, "52": 12, "53": 13}),
        ("collection-clients", {"host-a": 1, "host-b": 2}),
        ("tasks", {"61": 1, "62": 2}),
    ]:
        for key, value in pairs.items():
            body = dict(kind=kind, external=key, local_id=value, **range1)
            post(client, f"/{b}/links", body)
            assert client.post(f"{ROOT}/{b}/links", json=body).status_code == 400
    review = detail(client, b)["review"]
    assert not review["blocks"] and review["days"] == 6
    data = dict(confirm=True, token=review["token"])
    assert client.post(f"{ROOT}/{b}/import", json=data).status_code == 400
    data["exclude_orphans"] = True
    r = post(client, f"/{b}/import", data)
    assert client.post(f"{ROOT}/{b}/import", json=data).status_code == 409
    quality = rows(c, "select * from quality where batch_id=?", (r["id"],))
    assert (
        len(quality) == 9
        and sum(json.loads(x["precise"])["ms"]["uploaded"] for x in quality)
        == 11251693 - 300074
    )
    assert all(q["recorded"] is None for q in quality)
    assert (
        one(c, "select status from payroll where day=? and user_id=11", (SAMPLE[0],))[
            "status"
        ]
        == "待核缺排班"
    )
    assert (
        one(c, "select status from payroll where day=? and user_id=12", (SAMPLE[1],))[
            "status"
        ]
        == "暂算待审"
    )
    salary = one(c, "select * from payroll where day=? and user_id=11", (SAMPLE[1],))
    assert salary["status"] == "已计入" and salary["version"] == "V1"
    metric = client.get("/api/v1/analytics", params=range1).json()["totals"]
    assert metric["strict"] == pytest.approx(6600583 / 3600000)
    assert client.post(f"/api/v1/imports/{r['id']}/revoke").status_code == 200
    assert not rows(c, "select * from quality where batch_id=?", (r["id"],))
    b2 = sync(client)
    assert b2 != b
    data["token"] = detail(client, b2)["review"]["token"]
    post(client, f"/{b2}/import", data)
    for action in ("confirm", "settle"):
        assert (
            client.post(
                "/api/v1/payroll/action", json=dict(action=action, ids=[salary["id"]])
            ).status_code
            == 200
        )
    c.db.execute(
        "update xdata_batches set cutoff='2026-10-28T00:00:00Z' where id=?", (b2,)
    )
    b3 = sync(client)
    assert "已结算" in str(detail(client, b3)["review"]["blocks"])
    assert client.post(f"{ROOT}/{b3}/import", json=data).status_code == 400


def test_invalid_batch(client, c, monkeypatch):
    original = Client.get

    def mismatch(self, kind, params, action=""):
        d = original(self, kind, params, action)
        if params.get("page_number") == 2:
            d["as_of"] = "2020-12-09T00:00:00Z"
        return d

    monkeypatch.setattr(Client, "get", mismatch)
    r = post(client, "/sync", range1)
    assert "变化" in r["error"] and detail(client, r["id"])["error"]
    assert not rows(c, "select * from quality where day=?", (SAMPLE[0],))
    assert client.post(f"{ROOT}/{r['id']}/import", json={}).status_code >= 400
    assert (
        client.post(
            ROOT + "/sync", json=dict(start="2026-01-01", end="2026-12-01")
        ).status_code
        == 400
    )
    assert (
        client.post(ROOT + "/sync", json=dict(**range1, cutoff="oops")).status_code
        == 400
    )


def test_live_transport_mocked(c, monkeypatch):
    monkeypatch.delenv("XDATA_SESSION", raising=False)
    for name, value in dict(
        XDATA_ORIGIN="https://test.invalid",
        XDATA_BINDINGS="1:42",
        XDATA_LIVE="1",
        XDATA_USERNAME="service",
        XDATA_PASSWORD="mock-key",
    ).items():
        monkeypatch.setenv(name, value)
    assert config(c)["mode"] == "sample"
    save(c, "demo", False)
    cfg = config(c)
    calls = []
    allowed = ["42"]

    def handler(req):
        path = req.url.path
        assert path.startswith("/api/v1/") and req.url.host == "test.invalid"
        if "/auth/" in path:
            assert req.headers["Origin"] == cfg["source"]
        calls.append(path)
        if path.endswith("login"):
            return httpx.Response(
                201,
                headers={
                    "Set-Cookie": "xdata_session=test; Secure; HttpOnly; Path=/api/v1"
                },
                json={"success": True, "data": {}},
            )
        assert req.headers.get("cookie") == "xdata_session=test"
        if path.endswith("logout"):
            return httpx.Response(204)
        if path.endswith("profile"):
            d = dict(status="active", must_change_password=False)
        elif path.endswith("permissions"):
            d = {
                "permissions": [
                    dict(resource_type="analytics", action="read", scene_id=x)
                    for x in allowed
                ]
            }
        elif path.endswith("scenes"):
            d = dict(items=[dict(name="场地", scene_id="42")])
        else:
            if calls.count(path) == 1 and path.endswith("/tasks"):
                return httpx.Response(401, json={"error": {"code": "SESSION_INVALID"}})
            if "/options" not in path and not path.endswith("/tasks"):
                assert req.url.params["as_of"] == CUTOFF
            if "screeners" in path:
                assert "date_basis" not in req.url.params
            k = path.split("analytics/")[1].replace("/options", "-options")
            if "by_collector" in req.url.params:
                k = "contributions"
            if "collection_task_ids" in req.url.params:
                k += "-task-" + req.url.params["collection_task_ids"]
            return httpx.Response(200, content=(EXAMPLES / (k + ".json")).read_bytes())
        return httpx.Response(200, json={"success": True, "data": d})

    with Client(cfg, httpx.MockTransport(handler)) as api:
        r = fetch(api, xdata.window(*SAMPLE, "captured", ""))
        assert r["totals"]["collectors"][PASS] == 6600583
        assert "mock-key" not in str(api.logs) and "xdata_session" not in str(api.logs)
    assert calls[-1].endswith("/logout") and calls.count("/api/v1/auth/login") == 2
    allowed.clear()
    with pytest.raises(Problem), Client(cfg, httpx.MockTransport(handler)):
        pass
    assert calls[-1].endswith("/logout")


def test_staging_helper(monkeypatch, capsys):
    from scripts import check_xdata

    calls = []
    credentials = dict(username="test-name", password="test-secret")
    monkeypatch.setenv("XDATA_SESSION", "unused")
    monkeypatch.setattr("builtins.input", lambda prompt: "1")

    def handler(req):
        assert req.url.host == "kyklos.staging.ixsparkai.com"
        path = req.url.path.split("/")[-1]
        calls.append(path)
        if path == "login":
            assert json.loads(req.content) == credentials
            return httpx.Response(
                201,
                headers={"set-cookie": "xdata_session=temporary; Secure; Path=/api/v1"},
                json=dict(success=True, data={}),
            )
        assert req.headers["Cookie"] == "xdata_session=temporary"
        if path == "logout":
            return httpx.Response(204)
        if path == "profile":
            payload = dict(status="active", must_change_password=False)
        elif path == "permissions":
            payload = dict(
                permissions=[
                    dict(resource_type="analytics", action="read", scene_id="42")
                ]
            )
        elif path == "scenes":
            payload = dict(
                items=[
                    dict(scene_id="43", name="不应显示"),
                    dict(scene_id="42", name="测试场景"),
                ]
            )
        else:
            assert "/scenes/42/analytics/" in req.url.path
            if path == "options":
                payload = dict(items=[])
            else:
                assert (
                    req.url.params["date_from"]
                    == req.url.params["date_to"]
                    == SAMPLE[0]
                )
                data = json.loads((EXAMPLES / (path + ".json")).read_bytes())["data"]
                payload = dict(
                    items=[],
                    totals={k: 0 for k in data["totals"]},
                    total_count=0,
                    page_number=1,
                    as_of=CUTOFF,
                )
        return httpx.Response(200, json=dict(success=True, data=payload))

    check_xdata.inspect_day(SAMPLE[0], credentials, httpx.MockTransport(handler))
    output = capsys.readouterr().out
    assert calls[-1] == "logout" and "1:42" in output and "该日没有上传记录" in output
    assert not any(
        k in output for k in ("不应显示", "test-secret", "test-name", "temporary")
    )


def test_shared_session_and_scope(c, monkeypatch):
    save(c, "demo", False)
    monkeypatch.delenv("XDATA_USERNAME", raising=False)
    monkeypatch.delenv("XDATA_PASSWORD", raising=False)
    scene = "9223372036854775807"
    for key, value in dict(
        XDATA_LIVE="1",
        XDATA_SESSION="held",
        XDATA_ORIGIN="https://test.invalid/api/v1",
        XDATA_BINDINGS="1:" + scene,
    ).items():
        monkeypatch.setenv(key, value)

    def handler(req):
        assert req.method == "GET" and req.headers["cookie"] == "xdata_session=held"
        data = {
            "profile": dict(status="active", must_change_password=False),
            "permissions": dict(
                permissions=[dict(resource_type="analytics", action="read")]
            ),
            "scenes": dict(items=[dict(scene_id=scene, name="授权场景")]),
        }
        return httpx.Response(
            200, json={"success": True, "data": data[req.url.path.split("/")[-1]]}
        )

    with Client(config(c), httpx.MockTransport(handler)) as api:
        assert api.scene == scene and api.name == "授权场景"
    monkeypatch.setenv("XDATA_BINDINGS", "2:" + scene)
    assert config(c) is None
    for binding in ("1:42,2:42", "1:42,1:43", "1:9223372036854775808"):
        monkeypatch.setenv("XDATA_BINDINGS", binding)
        with pytest.raises(Problem):
            config(c)
    monkeypatch.setenv("XDATA_BINDINGS", "1:42")
    for origin in [
        "https://[",
        "http://test.invalid",
        "https://test.invalid:65536",
        "https://test.invalid/another",
        "https://u:p@test.invalid",
    ]:
        monkeypatch.setenv("XDATA_ORIGIN", origin)
        with pytest.raises(Problem):
            config(c)


@pytest.mark.parametrize("issue", ["duplicate", "denominator", "missing"])
def test_reject_unreconciled(client, monkeypatch, issue):
    original = Client.get

    def broken(self, kind, params, action=""):
        data = original(self, kind, params, action)
        if kind == "contributions" and not action:
            items = data["items"]
            if issue == "duplicate":
                items[1] = items[0]
            elif issue == "denominator":
                items[0]["contribution"]["client_" + UP] = 1
            else:
                del items[0][PASS]
        return data

    monkeypatch.setattr(Client, "get", broken)
    failed = post(client, "/sync", range1)
    assert failed["error"] and "reports" not in detail(client, failed["id"])
