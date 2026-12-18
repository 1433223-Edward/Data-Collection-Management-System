from tests.conftest import login
from backend.core import rows, one, today, save
from backend.people import reward_check
from backend.training import CHECKS
from backend.integrations import Feishu
from backend.insights import tick
from datetime import date, timedelta
import pytest

path = "/api/v1/"


def test_event_to_settlement(client, c):
    day = (date.fromisoformat(today()) - timedelta(days=1)).isoformat()
    uid = 32
    sid = c.db.execute(
        "insert into shifts(site_id,user_id,day,device_id,task_id,start,end,status,kind) values(1,?,?,6,1,750,1050,'已发布','中班')",
        (uid, day),
    ).lastrowid
    post(client, "attendance", dict(id=sid, start=750, end=1050))
    login(client, "collector")
    events = [
        dict(
            project_id=1,
            site_id=1,
            user_id=uid,
            device_id=6,
            task_id=1,
            session_id="new",
            event_id="flow" + str(i),
            event_type=k,
            timestamp=day + "T" + t + ":00+08:00",
            metadata=meta,
        )
        for i, (k, t, meta) in enumerate(
            [
                ("RECORD_STARTED", "12:30", {}),
                ("RECORD_STOPPED", "15:30", {}),
                ("UPLOAD_COMPLETED", "15:35", {"duration_seconds": 10800}),
            ]
        )
    ]
    assert post(client, "events", events)["inserted"] == 3
    login(client, "admin")
    host = next(
        x
        for x in client.get(path + "production?day=" + day).json()
        if x["device_id"] == 6
    )
    assert host["recorded"] == host["uploaded"] == 10800

    def upload(e, pending):
        content = f"统计对象,日期,上传时长小时,通过时长小时,不考虑触觉问题的通过时长小时,未筛选条数\ns22,{day},3,{e},2,{pending}"
        response = client.post(
            path + "imports",
            files={"file": ("quality.csv", content.encode())},
            data={"commit": True},
        )
        assert response.status_code == 200, response.text
        return one(c, "select * from payroll where user_id=? and day=?", (uid, day))

    pre = upload(1, 3)
    assert pre["status"] == "暂算待审"
    final = upload(2, 0)
    assert final["status"] == "已计入" and float(final["total"]) > float(pre["total"])
    for action in ("confirm", "settle"):
        post(client, "payroll/action", dict(ids=[final["id"]], action=action))
    assert one(
        c, "select * from payroll_settlements where payroll_id=?", (final["id"],)
    )


def test_fresh_production(tmp_path, monkeypatch):
    from backend.main import app
    from fastapi.testclient import TestClient
    from backend.bootstrap import initialize
    import secrets

    raw = secrets.token_hex(16)
    for k, v in dict(
        DCMS_DEMO="0",
        DCMS_DB=str(tmp_path / "live.db"),
        ADMIN_USER="production",
        ADMIN_PASSWORD=raw,
        INVITE_CODE="",
    ).items():
        monkeypatch.setenv(k, v)
    with TestClient(app) as cl:
        assert (
            cl.post(
                path + "auth/login", json=dict(username="admin", password="Demo12345")
            ).status_code
            == 401
        )
        login(cl, "production", raw)
        post(cl, "settings", dict(brand={"name": "持久化"}))
        assert len(cl.get(path + "users").json()) == 1
        token = cl.headers["Authorization"]
    with TestClient(app) as cl:
        cl.headers["Authorization"] = token
        assert cl.get(path + "auth/me").json()["brand"]["name"] == "持久化"
        t = cl.get(
            path + "analytics", params={"start": today(), "end": today()}
        ).json()["totals"]
        assert t["strict"] is None and t["cost"] is None
        post(cl, "auth/logout", {})
        assert cl.get(path + "auth/me").status_code == 401
    with pytest.raises(RuntimeError):
        initialize(True)


def post(client, route, data):
    r = client.post(path + route, json=data)
    assert r.status_code == 200, (r.status_code, r.text)
    return r.json()


def test_training_and_referrals(client, c):
    ref = one(c, "select code from users where id=30")["code"]
    d = dict(
        username="new_user",
        name="新人",
        password="Test12345",
        invite="LY2026",
        contact="虚构",
        ref=ref,
    )
    assert client.post(path + "applications", json=d).status_code == 410
    uid = post(client, "users", {**d, "role": "student", "reason": "管理员核实"})["id"]
    post(
        client,
        "users/" + str(uid),
        {"mentor": 30, "referrer": 30, "reason": "跟进推荐"},
    )
    post(client, "users/" + str(uid), {"status": "待培训"})
    login(client, "new_user", "Test12345")
    ts = client.get(path + "training").json()
    assert not ts["questions"]
    for t in ts["courses"]:
        post(
            client,
            f"training/{t['id']}/progress",
            dict(version=t["version"], done=True),
        )
    test = post(client, "exams", {})
    assert "answer" not in str(test)
    assert client.get(path + "exams/" + str(test["id"])).status_code == 400
    assert not post(client, "exams/" + str(test["id"]), {})["passed"]
    test = post(client, "exams", {})
    answers = {
        str(q["id"]): q["answer"].split("|") for q in rows(c, "select * from questions")
    }
    assert post(client, "exams/" + str(test["id"]), answers)["passed"]
    assert (
        client.post(path + "exams/" + str(test["id"]), json=answers).status_code == 400
    )
    login(client, "s01")
    checks = {k: True for k in CHECKS}
    checks["user_id"] = uid
    assert client.post(path + "training/practical", json=checks).status_code == 403
    login(client, "s20")
    assert post(client, "training/practical", checks)["passed"]
    assert one(c, "select qualified from users where id=?", (uid,))["qualified"]
    login(client, "admin")
    earlier = (date.fromisoformat(today()) - timedelta(days=4)).isoformat()
    c.db.execute("update practical set stamp=? where user_id=?", (earlier, uid))
    for i in range(3):
        day = (date.fromisoformat(today()) - timedelta(days=i)).isoformat()
        sid = c.db.execute(
            "insert into shifts(site_id,user_id,day,device_id,start,end,status,kind,scarce) values(1,?,?,6,510,750,'已发布','早班',1)",
            (uid, day),
        ).lastrowid
        post(client, "attendance", dict(id=sid, start=510, end=750))
    reward_check(c, uid)
    rewards = rows(c, "select * from rewards where newcomer=?", (uid,))
    assert len(rewards) == 4
    for r in rewards:
        post(client, "referrals/" + str(r["id"]), {"status": "已确认"})
    post(client, "payroll/recalculate", dict(start=today(), end=today()))
    p = one(c, "select * from payroll where user_id=30 and day=?", (today(),))
    assert p["total"] == "30.00"
    for action in ["confirm", "settle"]:
        post(client, "payroll/action", dict(ids=[p["id"]], action=action))
    assert (
        len(rows(c, "select * from rewards where user_id=30 and status='已结算'")) == 3
    )


def test_dashboard_reports(client, c, monkeypatch):
    monkeypatch.delenv("FEISHU_LIVE", raising=False)
    monkeypatch.delenv("LLM_ENDPOINT", raising=False)
    for kind in ("日报", "周报"):
        d = dict(end=today(), kind=kind)
        rid = post(client, "reports", d)
        assert rid == post(client, "reports", d)
        assert post(client, "reports/" + str(rid["id"]), {"publish": True})["mock"]
        assert post(client, "reports/" + str(rid["id"]), {"explain": True})["text"]
    assert len(client.get(path + "reports").json()) == 2
    save(c, "brand", dict(auto=True))
    tick()
    tick()
    assert len(client.get(path + "reports").json()) >= 3
    r = client.get(path + "analytics", params={"start": today(), "end": today()})
    assert r.status_code == 200, r.text
    m = r.json()["totals"]
    assert m["costB"] == pytest.approx(m["plan_b"] / m["strict"])
    assert m["rate"] == pytest.approx(m["strict"] / m["uploaded"])
    assert m["pending"] > 0
    link = "https://example.feishu.cn/wiki/test"
    assert Feishu().read(link, True)
    assert not Feishu().notify("test")
    assert Feishu().logs([(today(), link)], today(), today())
    assert post(client, "knowledge/sync", dict(link=link))["mock"]


def test_permissions_docs_files_feedback(client, c):
    d = dict(
        title="内部知识", body="test", category="01", public=True, visibility="lead"
    )
    post(client, "knowledge", d)
    f = client.post(path + "files", files={"file": ("a.txt", b"media")}).json()["url"]
    assert client.get(f).content == b"media"
    assert (
        client.post(path + "files", files={"file": ("a.exe", b"bad")}).status_code
        == 400
    )
    login(client, "collector")
    assert client.get(f).status_code == 403
    login(client, "lead")
    assert client.get(path + "knowledge").json()["documents"]
    assert client.get(path + "payroll?user_id=11").status_code == 403
    assert (
        client.get(path + "analytics?start=" + today() + "&end=" + today()).status_code
        == 403
    )
    login(client, "s01")
    assert not client.get(path + "knowledge").json()["documents"]
    assert client.get(path + "users/12").status_code == 403
    assert client.post(path + "settings", json={}).status_code == 403
    post(client, "feedback", dict(category="设备", body="提交", anonymous=True))
    login(client, "admin")
    t = client.get(path + "feedback").json()[0]
    assert t["user_id"] is None
    for state in ["处理中", "待确认", "已解决", "已归档"]:
        post(client, "feedback", dict(id=t["id"], result="记录"))
        assert client.get(path + "feedback").json()[0]["status"] == state
    c.db.execute("insert into sites values(2,1,'异地')")
    c.db.execute(
        "insert into users(site_id,username,name,role,status,password,created) select 2,'foreign','异地','admin',status,password,created from users where id=1"
    )
    login(client, "foreign")
    assert not client.get(path + "payroll").json()
    assert client.get(f).status_code == 403
    assert not client.get(path + "feedback").json()
    assert client.get(path + "users/12").status_code == 404
    assert len(client.get(path + "users").json()) == 1
