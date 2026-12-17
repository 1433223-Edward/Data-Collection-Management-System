"""排班约束、场景 B 和实际到场验证。"""

from datetime import date, timedelta

from backend.core import today
from tests.conftest import login


def future(days=30):
    return (date.fromisoformat(today()) + timedelta(days=days)).isoformat()


def post(client, path, **body):
    r = client.post("/api/v1/" + path, json=body)
    assert r.status_code == 200, r.text
    return r.json()


def view(client, d):
    r = client.get("/api/v1/schedules?day=" + d)
    assert r.status_code == 200, r.text
    return r.json()


def assign(c, d, uid, a=510, b=750, temporary=False, double=False):
    c.db.execute(
        "insert into availability values(null,1,?,?,?,?,?,0,?)",
        (uid, d, a, b, temporary, double),
    )


def test_B_replacement(client):
    d = future()
    intent = dict(day=d, slots=[dict(day=d, start=510, end=750, preferred=True)])
    for name in ["s01", "s02"]:
        login(client, name)
        post(client, "availability", **intent)
        assert client.get("/api/v1/schedules?day=" + d).status_code == 403
    login(client, "admin")
    post(
        client,
        "schedules/config",
        day=d,
        start=510,
        end=750,
        templates=[dict(kind="早班", start=510, end=750, count=1)],
    )
    actual = post(client, "schedules/generate", day=d)
    assert actual["whole"] == 1 and actual["minutes"] == 240
    s = view(client, d)["shifts"][0]
    assert post(client, "schedules/publish", day=d)["count"] == 1
    login(client, "s01" if s["user_id"] == 12 else "s02")
    assert client.post("/api/v1/schedules/confirm/" + str(s["id"])).status_code == 403
    login(client, "s01" if s["user_id"] == 11 else "s02")
    post(client, "schedules/confirm/" + str(s["id"]))
    assert (
        client.post("/api/v1/availability", json=dict(day=d, slots=[])).status_code
        == 400
    )
    login(client, "admin")
    post(client, "schedules/action", ids=[s["id"]], action="缺席")
    gap = view(client, d)["gaps"][0]
    candidates = client.get(
        "/api/v1/schedules/recommend", params=dict(gap, day=d)
    ).json()
    assert len(candidates) == 1 and candidates[0]["user_id"] != s["user_id"]
    post(client, "schedules/manual", day=d, **candidates[0])
    assert post(client, "schedules/publish", day=d)["count"] == 1
    assert view(client, d)["gaps"][0]["reason"] == "等待确认"


def test_minute_gaps_and_maintenance(client, c):
    d = future()
    assign(c, d, 11, 780, 870, True)
    c.db.execute('insert into maintenance values(null,1,1,?,750,780,"检查")', (d,))
    result = post(client, "schedules/generate", day=d, device_id=1)
    assert result["minutes"] == 90 and result["whole"] == 0
    gaps = {
        (r["start"], r["end"], r["reason"])
        for r in view(client, d)["gaps"]
        if r["device_id"] == 1
    }
    assert (870, 1050, "缺少人员") in gaps and (750, 780, "设备故障") in gaps
    c.db.execute('insert into maintenance values(null,1,1,?,900,1050,"维护")', (d,))
    assert (870, 900, "缺少人员") in {
        (r["start"], r["end"], r["reason"])
        for r in view(client, d)["gaps"]
        if r["device_id"] == 1
    }


def test_conflicts_double_and_locks(client, c):
    d = future()
    for uid in [11, 12, 40]:
        assign(c, d, uid, 510, 1350, True, True)
    data = dict(
        day=d, user_id=11, start=510, end=750, task_id=1, device_id=1, double_ok=True
    )
    sid = post(client, "schedules/manual", **data)["id"]

    def rejected(msg, **changes):
        r = client.post("/api/v1/schedules/manual", json={**data, **changes})
        assert r.status_code == 400 and msg in r.json()["detail"]

    rejected("人员冲突", device_id=2, task_id=2)
    rejected("设备冲突", task_id=2, user_id=12)
    rejected("物料", device_id=2, user_id=12)
    rejected("资格", device_id=3, user_id=40)
    rejected("人员冲突", start=750, end=1050)
    rejected("人员冲突", start=1050, end=1350, double_ok=False)
    post(client, "schedules/manual", **{**data, "start": 1050, "end": 1350})
    post(client, "schedules/action", ids=[sid], action="锁定")
    post(client, "schedules/generate", day=d)
    assert any(s["id"] == sid and s["locked"] for s in view(client, d)["shifts"])
    assert (
        client.post(
            "/api/v1/schedules/generate", json=dict(day=d, mode="成本优先", floor=100)
        ).status_code
        == 400
    )


def test_supply_and_absence(client, c):
    d = future()
    assign(c, d, 11)
    r = post(client, "schedules/generate", day=d, mode="成本优先", floor=0.1)
    assert r["minutes"] == 240
    post(client, "schedules/publish", day=d)
    s = view(client, d)["shifts"][0]
    assert s["scarce"] == 1
    login(client, "s01")
    post(
        client, "schedules/request", day=d, shift_id=s["id"], kind="请假", reason="考试"
    )
    login(client, "admin")
    req = view(client, d)["requests"][0]
    post(client, "schedules/decide/" + str(req["id"]), accept=True, response="通过")
    assert view(client, d)["shifts"][0]["status"] == "请假"


def test_attend(client, c):
    d = future(-20)
    assign(c, d, 11)
    sid = post(
        client,
        "schedules/manual",
        day=d,
        user_id=11,
        device_id=1,
        task_id=1,
        start=510,
        end=750,
    )["id"]
    post(client, "schedules/publish", day=d)
    post(client, "attendance", id=sid, start=520, end=750)
    assert view(client, d)["shifts"][0]["arrived"] == 520
    assert (
        client.post(
            "/api/v1/attendance", json=dict(id=sid, start=520, end=750)
        ).status_code
        == 400
    )


def test_empty_pool(client):
    assert post(client, "schedules/generate", day=future())["minutes"] == 0


def test_deadline_and_offer(client):
    d = future(2)
    post(
        client,
        "schedules/config",
        day=d,
        start=510,
        end=750,
        deadline=96,
        templates=[dict(kind="早班", start=510, end=750, count=1)],
    )
    login(client, "s24")
    assert (
        client.post(
            "/api/v1/availability",
            json=dict(day=d, slots=[dict(day=d, start=510, end=660)]),
        ).status_code
        == 400
    )
    post(
        client,
        "schedules/request",
        day=d,
        kind="补位",
        reason="课程变更",
        offer=dict(start=510, end=660),
    )
    login(client, "admin")
    req = view(client, d)["requests"][0]
    post(client, "schedules/decide/" + str(req["id"]), accept=True, response="待安排")
    result = post(
        client,
        "schedules/manual",
        day=d,
        user_id=34,
        start=510,
        end=660,
        device_id=1,
        task_id=1,
    )
    assert result["id"]
    assert view(client, d)["shifts"][0]["kind"] == "临时班"


def test_difficulty_skill_and_device_scope(client, c):
    d = future()
    assign(c, d, 11)
    c.db.execute("update tasks set skill='new' where id=1")
    c.db.execute("update tasks set devices='2' where id=2")
    c.db.execute("update devices set scenarios='授权区域' where id=3")
    for dev, task in ((1, 1), (1, 2), (3, 3)):
        assert (
            client.post(
                "/api/v1/schedules/manual",
                json=dict(
                    day=d, start=510, end=750, user_id=11, device_id=dev, task_id=task
                ),
            ).status_code
            == 400
        )
    c.db.execute("update users set skills='new' where id=11")
    assert post(
        client,
        "schedules/manual",
        day=d,
        user_id=11,
        device_id=1,
        task_id=1,
        start=510,
        end=750,
    )["id"]
