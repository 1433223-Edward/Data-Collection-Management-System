from datetime import date, timedelta
from contextlib import closing
from openpyxl import load_workbook
import pytest
from backend.core import today, connect
from backend.xdata_client import SAMPLE
from tests.conftest import login
from tests.test_operations import ops as ops
from tests.test_roster import synthetic_roster


@pytest.fixture
def site(ops, tmp_path):
    client, _ = ops
    path = synthetic_roster(tmp_path)
    book = load_workbook(path)
    book["人员对照"]["G7"] = "计入"
    book["人员对照"]["G8"] = "计入"
    book["标准排班"].append(
        [None, SAMPLE[0], "离职账号", "测试乙", "原班", None, 60, None, "整班"]
    )
    book.save(path)
    return client


def day(client, d):
    return client.get("/api/v1/field/day?day=" + d).json()["people"][0]


def wages(client):
    return client.get("/api/v1/field/wages").json()["entries"]


def test_timetable_week(site):
    from backend.core import Context, save, setting

    url = "/api/v1/field/day?day="
    account = "数采员甲"
    assert site.post(
        "/api/v1/field/binding", json=dict(account=account, password="test-field-123")
    ).is_success
    uid = day(site, SAMPLE[0])["link"]["id"]
    with closing(connect()) as db:
        c = Context(db)
        save(c, "field_roster", dict(setting(c, "field_roster"), stops=["2026-10-31"]))
        db.execute(
            "insert into shifts(site_id,user_id,day,start,end,kind,status) values(1,?,'2026-10-28',510,750,'早班','已发布')",
            (uid,),
        )
        db.executemany(
            "insert into availability(site_id,user_id,day,start,end) values(1,?,?,510,750)",
            [(uid, d) for d in ("2026-10-25", SAMPLE[0], "2026-11-01", "2026-11-02")],
        )

    plain = site.get(url + SAMPLE[0]).json()
    assert "week" not in plain
    board = site.get(url + SAMPLE[0] + "&include_week=true").json()
    week = board.pop("week")
    assert plain == board
    assert [d["day"] for d in week] == [
        (date(2026, 10, 26) + timedelta(days=i)).isoformat() for i in range(7)
    ]
    assert week == site.get(url + "2026-11-01&include_week=true").json()["week"]
    assert week[5] == dict(day="2026-10-31", stopped=True, entries=[])
    assert week[1]["entries"][0]["slots"][0]["action"] == "排除"
    assert week[2]["entries"][0]["slots"][0]["action"] == "待核"
    assert len(week[0]["entries"][0]["slots"]) == 2
    assert len(week[-1]["entries"]) == 1
    assert not week[-1]["entries"][0]["slots"]
    assert week[-1]["entries"][0]["intents"][0]["start"] == 510
    for item in week:
        daily = site.get(url + item["day"]).json()
        assert item["stopped"] == daily["stopped"]
        assert item["entries"] == [
            {k: p[k] for k in ("account", "slots", "intents")}
            for p in daily["people"]
            if p["slots"] or p["intents"]
        ]
    login(site, account, "test-field-123")
    assert site.get(url + SAMPLE[0] + "&include_week=true").status_code == 403


def test_profile_totals_and_private_notes(site):
    from decimal import Decimal
    from backend.pay_rules import amount

    def member():
        return site.get("/api/v1/roster").json()["members"][0]

    p = member()
    expected = next(e for e in wages(site) if e["account"] == p["account"] and e["pay"])
    total = expected["pay"]["total"]
    assert p["salary"]["total"] == total == p["daily"][0]["salary"]["total"]
    assert p["salary"]["hourly"] == amount(Decimal(total) / 2)
    assert p["salary"]["timedMinutes"] == 120
    assert p["strictEfficiency"] == pytest.approx(p["daily"][0]["strict"] / 2)
    assert p["daily"][1]["strictEfficiency"] is None
    assert p["daily"][1]["salary"]["total"] is None
    empty = site.get("/api/v1/roster?start=2026-10-28&end=2026-10-28").json()[
        "members"
    ][0]
    assert empty["salary"]["total"] is None and empty["salary"]["hourly"] is None
    note = dict(account=p["account"], name=p["name"], body="换班前先核实", revision=0)
    url = "/api/v1/field/note"
    assert site.post(url, json=note).status_code == 200
    assert site.post(url, json=note).status_code == 409
    assert (
        site.post(url, json=dict(note, revision=1, body="a" * 1001)).status_code == 422
    )
    assert site.post("/api/v1/field/sync").status_code == 200
    assert member()["note"]["body"] == note["body"]
    assert site.post(url, json=dict(note, revision=1, body="")).status_code == 200
    assert member()["note"]["body"] == ""
    assert site.post(url, json=dict(note, revision=2)).status_code == 200
    site.post(
        "/api/v1/field/binding",
        json=dict(account=p["account"], password="test-worker-123"),
    )
    login(site, p["account"], "test-worker-123")
    uid = site.get("/api/v1/auth/me").json()["id"]
    own = site.get(f"/api/v1/field/profile/{uid}").json()["members"]
    assert len(own) == 1 and "note" not in own[0] and own[0]["salary"] == p["salary"]
    assert site.get("/api/v1/field/profile/1").status_code == 403
    assert site.post(url, json=note).status_code == 403
    assert site.get("/api/v1/roster").status_code == 403


def test_multishift_price(monkeypatch):
    from backend import field
    from backend.pay_rules import DEFAULT

    monkeypatch.setattr(field, "rule_for", lambda *_: ("V2", DEFAULT))
    item = dict(
        day="2026-12-17",
        batch=1,
        user_id=1,
        device_id=2,
        task_id=3,
        uploadedMs=7200000,
        strictMs=5400000,
        ignoredMs=5400000,
        passed=1,
        screened=1,
        uploadedCount=1,
        missing=0,
        pending=0,
    )
    slots = [
        dict(shift="早班", action="整班", period="08:30-12:30", rate="", minutes=""),
        dict(shift="晚班", action="临时班", period="19:00-22:30", rate="", minutes=""),
    ]

    def get():
        return field.price(
            None,
            item["day"],
            dict(name="甲", account="a", payScope="计入"),
            slots,
            [item, item],
            True,
        )

    pay = get()["pay"]
    assert (pay["base"], pay["bonus"], pay["performance"]) == (
        "45.00",
        "10.00",
        "70.00",
    )
    slots[1].update(action="整班", period="17:30-22:30")
    assert get()["pay"]["total"] == "134.00"
    for period in ("", "12:00-17:00"):
        slots[1]["period"] = period
        assert get()["pay"] is None


def test_revision_and_reprice(site):
    before = wages(site)
    checked = next(i for i in before if i["name"] == "测试甲" and i["day"] == SAMPLE[0])
    assert checked["pay"]["kind"] == "临时班"
    assert any(i["status"] == "名单不计薪" for i in before)
    p = day(site, SAMPLE[0])
    body = dict(
        day=SAMPLE[0],
        account=p["account"],
        rev=p["rev"],
        slots=[dict(shift="原班", action="整班", rate="工作日", period="08:30-15:30")],
    )
    assert site.post("/api/v1/field/day", json=body).status_code == 200
    assert site.post("/api/v1/field/day", json=body).status_code == 409
    assert site.get("/api/v1/roster").json()["members"][0]["attendanceMinutes"] == 420
    updated = next(i for i in wages(site) if i["pay"])
    assert (
        updated["pay"]["base"] == "35.00"
        and updated["pay"]["total"] != checked["pay"]["total"]
    )
    assert (
        site.post(
            "/api/v1/field/day",
            json=dict(body, restore=True, rev=day(site, SAMPLE[0])["rev"]),
        ).status_code
        == 200
    )
    assert wages(site) == before


def test_railway_roster_upload(site, tmp_path, monkeypatch):
    from backend.core import Context, save, setting, password
    from backend.people import create_user

    url = "/api/v1/field/sync"
    with closing(connect()) as db:
        c = Context(db)
        create_user(c, dict(username="lead", name="领班"), password("test-lead"), role="lead", status="在职")
        save(c, "field_roster", dict(setting(c, "field_roster"), stops=["2026-10-31"]))
    path = tmp_path / "roster.xlsx"
    files = {"file": (path.name, path.read_bytes())}
    path.rename(tmp_path / "archived.xlsx")
    monkeypatch.setenv("RAILWAY_PUBLIC_DOMAIN", "dcms.example.org")
    assert site.post(url).status_code == 400
    r = site.post(url, files=files)
    assert r.status_code == 200 and r.json()["people"] == 3
    assert site.post(url, files={"file": ("bad.xlsx", b"invalid")}).status_code == 400
    result = site.get("/api/v1/field/history").json()
    assert result["uploadRequired"] and result["stops"] == ["2026-10-31"]
    assert result["version"] == r.json()["version"] and len(result["items"]) == 3
    login(site, "lead", "test-lead")
    assert site.post(url, files=files).status_code == 403


def test_local_snapshot_reports_and_history(site, tmp_path):
    snapshot = site.post("/api/v1/field/sync")
    assert snapshot.status_code == 200 and snapshot.json()["people"] == 3
    assert (
        site.post("/api/v1/field/sync").json()["version"] == snapshot.json()["version"]
    )
    assert len(site.get("/api/v1/field/history").json()["items"]) == 3
    p = day(site, SAMPLE[0])
    body = dict(
        day=SAMPLE[0],
        account=p["account"],
        rev=p["rev"],
        slots=[dict(shift="原班", action="整班", period="08:30-15:30")],
    )
    assert site.post("/api/v1/field/day", json=body).status_code == 200
    assert site.post("/api/v1/field/sync").status_code == 200
    assert day(site, SAMPLE[0])["manual"]
    (tmp_path / "roster.xlsx").rename(tmp_path / "old.xlsx")
    assert site.post("/api/v1/field/sync").status_code == 503
    result = site.get("/api/v1/field/wages?reports=true").json()
    report = result["reports"]
    assert report["weekly"]["periods"][-1]["count"] == 1
    pay = next(i["pay"] for i in result["entries"] if i["pay"])
    assert report["weekly"]["periods"][-1]["total"] == [
        float(pay[k]) for k in ("plan_a", "plan_b")
    ]
    assert report["efficiency"]["rows"][0]["time"] == 420
    assert len(report["efficiency"]["rows"][0]["sims"]) == 3
    assert "离职账号" not in str(report)
    assert day(site, SAMPLE[0])["manual"]


def test_device_fallback_and_precedence(site):
    account = "数采员甲"
    assert (
        site.post(
            "/api/v1/field/binding",
            json=dict(account=account, password="test-field-123"),
        ).status_code
        == 200
    )
    d = "2026-12-10"
    uid = day(site, d)["link"]["id"]
    with closing(connect()) as db:
        for day_value in [SAMPLE[0], d]:
            db.execute(
                "insert into shifts(site_id,user_id,day,start,end,kind,status) values(1,?,?,510,750,'早班','已发布')",
                (uid, day_value),
            )
        assert len(day(site, SAMPLE[0])["slots"]) == 2
        assert day(site, d)["slots"][0]["action"] == "待核"
        db.execute("update shifts set status='已确认' where day=?", (d,))
        assert day(site, d)["slots"][0]["action"] == "整班"
        s = day(site, d)
        assert (
            site.post(
                "/api/v1/field/day",
                json=dict(
                    account=account, day=d, slots=[dict(action="临时班")], rev=s["rev"]
                ),
            ).status_code
            == 200
        )
        assert day(site, d)["slots"][0]["action"] == "临时班"
        assert (
            site.post(
                "/api/v1/field/day",
                json=dict(
                    account=account, day=d, restore=True, rev=day(site, d)["rev"]
                ),
            ).status_code
            == 200
        )
        assert day(site, d)["slots"][0]["origin"] == "设备排班"


def test_intent_bound_account_and_isolation(site):
    d = (date.fromisoformat(today()) + timedelta(days=3)).isoformat()
    account = "数采员甲"
    url = "/api/v1/field/binding"
    assert (
        site.post(
            url, json=dict(account=account, password="test-field-123")
        ).status_code
        == 200
    )
    login(site, account, "test-field-123")
    for path in ["history", "wages?reports=true"]:
        assert site.get("/api/v1/field/" + path).status_code == 403
    assert site.post("/api/v1/field/sync").status_code == 403
    result = site.get("/api/v1/field/wages?account=离职账号").json()
    assert result["mode"] == "personal" and {
        r["account"] for r in result["entries"]
    } == {account}
    assert site.get("/api/v1/field/day?day=" + d).status_code == 403
    assert site.post(url, json=dict(account=account, unlink=True)).status_code == 403
    assert (
        site.post(
            "/api/v1/availability",
            json=dict(day=d, slots=[dict(day=d, start=510, end=750)]),
        ).status_code
        == 200
    )
    login(site, "admin", "test-operator")
    member = day(site, d)
    assert member["intents"][0]["start"] == 510 and not member["slots"]
    data = dict(
        day=d,
        account=account,
        rev=member["rev"],
        slots=[dict(shift="早班", action="整班", planned="08:30-12:30")],
    )
    assert site.post("/api/v1/field/day", json=data).status_code == 400
    choices = site.get("/api/v1/field/resources").json()
    data["slots"][0].update(
        device_id=next(iter(choices["devices"])),
        task_id=next(
            t["id"]
            for t in choices["tasks"].values()
            if not (t["capped"] or t["missing"])
        ),
    )
    assert site.post("/api/v1/field/day", json=data).status_code == 200
    assert day(site, d)["slots"][0]["period"] == ""
    login(site, account, "test-field-123")
    jobs = site.get("/api/v1/work/mine").json()
    assert jobs[0]["task_id"] == data["slots"][0]["task_id"]
    assert "08:30-12:30" in jobs[0]["note"]
    assert (
        site.get("/api/v1/availability?day=" + d).json()["fieldShifts"][0]["slots"][0][
            "shift"
        ]
        == "早班"
    )
    assert site.post("/api/v1/field/day", json=data).status_code == 403
    login(site, "admin", "test-operator")
    site.post(url, json=dict(account=account, uid=member["link"]["id"], unlink=True))
    login(site, account, "test-field-123")
    assert site.get("/api/v1/field/wages").json() == {"mode": "unbound"}


@pytest.mark.parametrize(
    "role,mode,can_edit",
    [
        ("admin", "finance", False),
        ("lead", None, False),
    ],
)
def test_field_rights(site, role, mode, can_edit):
    assert (
        site.post(
            "/api/v1/users",
            json=dict(
                username="observer-" + role,
                name="现场",
                role=role,
                password="test-field-234",
                reason="测试",
            ),
        ).status_code
        == 200
    )
    login(site, "observer-" + role, "test-field-234")
    overview = site.get(
        "/api/v1/field/day?day=" + SAMPLE[0] + "&include_week=true"
    ).json()
    assert overview["week"][0]["entries"] and not overview["canEdit"]
    if role == "lead":
        r = site.get("/api/v1/roster")
        assert r.status_code == 200 and '"salary"' not in r.text
        p = r.json()["members"][0]
        note = dict(account=p["account"], name=p["name"], body="管理端备注", revision=0)
        assert site.post("/api/v1/field/note", json=note).status_code == 403
    assert site.get("/api/v1/field/wages?reports=true").status_code == (
        200 if mode == "finance" else 403
    )
    assert site.post("/api/v1/field/sync").status_code == 403
    wage = site.get("/api/v1/field/wages")
    if not mode:
        assert wage.status_code == 403
    else:
        assert wage.json()["mode"] == mode
    p = day(site, "2026-12-10")
    assert p["editable"] == can_edit
    data = dict(
        day="2026-12-10",
        account=p["account"],
        rev=p["rev"],
        slots=[dict(action="整班", shift="早班", period="12:00-14:00")],
    )
    assert site.post("/api/v1/field/day", json=data).status_code in (400, 403)
    data["slots"][0]["period"] = "08:30-12:30"
    assert site.post("/api/v1/field/day", json=data).status_code == (
        200 if can_edit else 403
    )


def test_seven_day_application(site):
    account = "数采员甲"
    assert site.post(
        "/api/v1/field/binding", json=dict(account=account, password="test-field-123")
    ).is_success
    login(site, account, "test-field-123")
    path = "/api/v1/availability"
    first = date.fromisoformat(today())

    def submit(offset, clear=False, rev=None):
        d = (first + timedelta(days=offset)).isoformat()
        return site.post(
            path,
            json=dict(
                day=d, slots=[] if clear else [dict(day=d, start=510, end=750)], rev=rev
            ),
        )

    assert submit(7).status_code == 400 and submit(-1).status_code == 400
    assert submit(6).is_success
    result = submit(1).json()
    assert len(result["slots"]) == 2 and len(result["week"]) == 7
    assert submit(1, True).status_code == 409
    assert len(submit(1, True, result["week"][1]["rev"]).json()["slots"]) == 1
    login(site, "admin", "test-operator")
    assert (
        site.post("/api/v1/schedules/generate", json=dict(day=today())).status_code
        == 403
    )
    assert (
        site.post("/api/v1/attendance", json=dict(id=1, start=1, end=60)).status_code
        == 403
    )


def test_resource_collision_and_plan_writer(site):
    from backend.core import Context, save

    d = (date.fromisoformat(today()) + timedelta(days=2)).isoformat()
    assert site.post(
        "/api/v1/users",
        json=dict(
            username="planner",
            name="排班领班",
            role="lead",
            password="test-field-234",
            reason="排班",
        ),
    ).is_success
    with closing(connect()) as db:
        save(
            Context(db),
            "schedule_lead_uid",
            db.execute("select id from users where username='planner'").fetchone()[0],
        )
    login(site, "planner", "test-field-234")
    board = site.get("/api/v1/field/day?day=" + d).json()
    assert board["canEdit"] and not board["canBind"]
    a, _, b = board["people"]
    r = site.get("/api/v1/field/resources").json()
    segment = dict(
        shift="早班",
        action="整班",
        planned="08:30-12:30",
        device_id=next(iter(r["devices"])),
        task_id=next(
            t["id"] for t in r["tasks"].values() if not (t["capped"] or t["missing"])
        ),
    )

    def write(p, **overrides):
        return site.post(
            "/api/v1/field/day",
            json=dict(
                account=p["account"],
                day=d,
                rev=p["rev"],
                slots=[dict(segment, **overrides)],
            ),
        )

    assert write(a, task_id="missing").status_code == 400
    assert write(a).is_success
    assert write(a).status_code == 409
    assert write(b).status_code == 409
    assert write(b, shift="中班", planned="12:30-17:30").is_success
