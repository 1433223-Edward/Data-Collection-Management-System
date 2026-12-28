"""Real API, disposable SQLite and synthetic PNGs. No live credentials or user data."""

import base64
import io

import qrcode

from backend.analytics import funnel
from backend.bootstrap import migrate
from backend.core import Context, one, save, setting
from backend.onboarding_bank import BANK, CORE, draw
from backend.training import CHECKS
from tests.conftest import login

BASE = "/api/v1/recruit"
POLICY = BASE + "/onboarding"
EXAMS = BASE + "/exams"
REGISTER = BASE + "/register"
STATE = BASE + "/state"
VISIT = BASE + "/visit"
ROSTER = BASE + "/roster"
ME = "/api/v1/auth/me"
REGISTRATION = {
    "name": "测试同学",
    "contact": "虚拟联系方式",
    "username": "learner",
    "password": "Example1234",
}
KEYS = {q["id"]: q["answer"] for q in BANK}


def post(client, path, payload):
    res = client.post(path, json=payload)
    assert res.status_code == 200, (path, res.text)
    return res.json()


def picture(label="training"):
    out = io.BytesIO()
    qrcode.make(label).save(out, format="PNG")
    return "data:image/png;base64," + base64.b64encode(out.getvalue()).decode()


def update(client, **changes):
    return post(client, POLICY, {**client.get(POLICY).json(), **changes})


def publish(client, **changes):
    return update(
        client,
        enabled=True,
        video="https://example.org/video",
        document="https://example.org/guide",
        contact="联系模拟领班",
        **changes,
    )


def signup(client, **changes):
    client.headers.pop("Authorization", None)
    result = post(client, REGISTER, {**REGISTRATION, **changes})
    client.headers["Authorization"] = "Bearer " + result["token"]
    return client.get(ME).json()["id"]


def start(client):
    post(client, VISIT, {})
    return post(client, EXAMS, {"watched": True})


def answers(paper):
    return {q["id"]: KEYS[q["id"]] for q in paper["questions"]}


def introduce_error(data, question):
    data[question["id"]] = [
        next(x for x in question["options"] if x not in data[question["id"]])
    ]


def submit(client, paper, data=None):
    return post(
        client, f"{EXAMS}/{paper['id']}", answers(paper) if data is None else data
    )


def test_public_dates_for_existing_site_and_lead_edits(client, c):
    defaults = {
        "phase1_start": "2026-12-07",
        "phase1_end": "2026-12-20",
        "phase2_end": "2027-01-31",
    }
    assert defaults.items() <= client.get(POLICY).json().items()
    assert set(client.get(BASE).json()) == {"intro", "available", "examples"}
    publish(client, qr=picture(), expires="2099-01-01")
    old = setting(c, "onboarding")
    for field in defaults:
        del old[field]
    save(c, "onboarding", old)
    client.headers.pop("Authorization")
    public = client.get(BASE).json()
    assert set(public) == {"intro", "available", "examples", "onboarding", *defaults}
    assert defaults.items() <= public.items()
    assert setting(c, "onboarding") == old
    assert client.get(POLICY).status_code == 401
    login(client, "lead")
    assert defaults.items() <= client.get(POLICY).json().items()
    dates = {
        "phase1_start": "2020-12-01",
        "phase1_end": "2020-12-18",
        "phase2_end": "2021-01-12",
    }
    revised = update(client, **dates)
    assert revised["enabled"] and revised["version"] == old["version"]
    assert revised["qr_updated_at"] == old["qr_updated_at"]
    assert dates.items() <= client.get(POLICY).json().items()
    for field in dates:
        del revised[field]
    assert dates.items() <= post(client, POLICY, revised).items()
    client.headers.pop("Authorization")
    assert client.get(BASE).json() == {**public, **dates}
    signup(client)
    assert client.post(POLICY, json=revised).status_code == 403


def test_project_dates_validation(client):
    original = publish(client)
    for patch in (
        {"phase1_start": "2026-12-21"},
        {"phase1_end": "2026-12-06"},
        {"phase2_end": "2026-12-20"},
        {"phase2_end": "2026-12-19"},
        {"phase2_end": "2027-02-29"},
        {"phase1_start": ""},
    ):
        response = client.post(POLICY, json={**original, **patch})
        assert response.status_code in {400, 422}
    assert client.get(POLICY).json() == original


def test_registration_privacy_and_duplicate(client):
    assert client.post(REGISTER, json=REGISTRATION).status_code == 409
    assert not client.get(POLICY).json()["onboarding"]
    publish(client, qr=picture(), expires="2099-01-01")
    client.headers.pop("Authorization")
    public = client.get(BASE).json()
    assert public["onboarding"] and public["available"]
    assert not {"contact", "video", "document", "qr"} & public.keys()
    assert client.post(BASE + "/start").status_code == 409
    assert (
        client.post(
            BASE + "/quiz", json={"token": "invalid", "answers": [0, 1, 0]}
        ).status_code
        == 409
    )
    assert client.get(STATE).status_code == 401
    assert (
        client.post(REGISTER, json={**REGISTRATION, "role": "admin"}).status_code == 422
    )
    assert client.post(REGISTER + "?site_id=991", json=REGISTRATION).status_code == 404
    uid = signup(client)
    me = client.get(ME).json()
    assert (
        me["role"] == "applicant"
        and not me["permissions"]
        and me["onboarding"]
        and not me["qualified"]
    )
    assert client.post(REGISTER, json=REGISTRATION).status_code == 409
    assert (
        client.post(REGISTER, json={**REGISTRATION, "username": "other"}).status_code
        == 409
    )
    assert (
        client.post(
            REGISTER, json={**REGISTRATION, "username": "LEARNER", "contact": "另一项"}
        ).status_code
        == 409
    )
    state = client.get(STATE).json()
    assert (
        state["status"] == "已报名"
        and not state["visited"]
        and "qr" not in state
        and "contact" not in state
    )
    for path in (
        POLICY,
        ROSTER,
        BASE + "/config",
        "/api/v1/users",
        "/api/v1/settings",
        "/api/v1/training",
        "/api/v1/field/day",
        "/api/v1/work/devices",
    ):
        assert client.get(path).status_code == 403, path
    assert client.post(EXAMS, json={"watched": True}).status_code == 400
    assert client.post("/api/v1/exams").status_code == 403
    assert (
        client.post(f"{ROSTER}/{uid}", json={"action": "确认入群"}).status_code == 403
    )
    post(client, "/api/v1/auth/logout", {})
    assert client.get(STATE).status_code == 401
    login(client, "admin")
    assert (
        client.post(f"/api/v1/users/{uid}", json={"role": "student"}).status_code == 409
    )
    assert (
        client.post(f"{ROSTER}/{uid}", json={"action": "安排实操"}).status_code == 409
    )
    assert len(client.get(ROSTER).json()) == 1
    update(client, enabled=False)
    assert not client.get(BASE).json()["available"]
    assert client.post(REGISTER, json=REGISTRATION).status_code == 409
    login(client, "learner", REGISTRATION["password"])
    assert client.get(STATE).json()["status"] == "已报名"


def test_draw_covers_every_core_group():
    assert len(KEYS) == len(BANK) >= 20
    seen = set()
    for count in (8, 10, 15, len(BANK)):
        for _ in range(40):
            paper = draw(count)
            assert len({q["id"] for q in paper}) == count
            assert {q["category"] for q in paper if q["critical"]} == set(CORE)
            assert all(
                q["analysis"] and q["priority"] and 1 <= q["chapter"] <= 12
                for q in paper
            )
            seen.add(tuple(sorted(q["id"] for q in paper)))
    assert len(seen) > 20


def test_graded_snapshot_retries_and_idempotence(client, c):
    publish(client)
    uid = signup(client)
    visit = post(client, VISIT, {})
    assert visit["status"] == "学习中" and visit["visited"] and not visit["exams"]
    assert client.post(EXAMS, json={"watched": False}).status_code == 400
    paper = start(client)
    assert paper == client.get(STATE).json()["pending_exam"] == start(client)
    assert all("answer" not in q and "analysis" not in q for q in paper["questions"])
    assert len(paper["questions"]) == 10
    assert sum(q["critical"] for q in paper["questions"]) == 8
    url = f"{EXAMS}/{paper['id']}"
    assert client.post(url, json={}).status_code == 400
    assert client.post(url, json={**answers(paper), "passed": True}).status_code == 422
    assert (
        client.post(
            url, json={**answers(paper), paper["questions"][0]["id"]: ["无效"]}
        ).status_code
        == 400
    )
    data = answers(paper)
    question = next(q for q in paper["questions"] if q["critical"])
    introduce_error(data, question)
    login(client, "admin")
    update(client, threshold=80, version="1.1", critical_required=False)
    login(client, "learner", REGISTRATION["password"])
    failed = submit(client, paper, data)
    exam = failed["exams"][0]
    assert (
        exam["threshold"] == 90
        and exam["critical_required"]
        and exam["version"] == "1.0"
    )
    assert exam["score"] == 90 and not exam["passed"] and "qr" not in failed
    assert (
        exam["wrong"][0]["analysis"]
        and exam["wrong"][0]["answer"] == KEYS[question["id"]]
    )
    assert failed == submit(client, paper)
    second = start(client)
    assert second["id"] != paper["id"] and second["version"] == "1.1"
    passed = submit(client, second)
    assert passed["status"] == "已通过" and passed["exams"][0]["score"] == 100
    assert len(passed["exams"]) == 2 and not passed["qr"] and passed["contact"]
    assert client.post(EXAMS, json={"watched": True}).status_code == 409
    assert submit(client, paper, data) == passed
    migrate(c.db)
    assert client.get(STATE).json() == passed
    assert not one(c, "select qualified from users where id=?", (uid,))["qualified"]
    signup(client, username="student2", contact="学员乙")
    assert client.post(url, json=data).status_code == 404


def test_manual_onsite_gate_and_group_independence(client):
    publish(client, qr=picture(), expires="2099-01-01")
    uid = signup(client)
    paper = start(client)
    data = answers(paper)
    introduce_error(data, next(q for q in paper["questions"] if not q["critical"]))
    state = submit(client, paper, data)
    assert state["passed"] and state["exams"][0]["score"] == 90
    assert state["qr"] and not state["joined"]
    assert not client.get(ME).json()["qualified"]
    login(client, "lead")
    row = client.get(ROSTER).json()[0]
    assert (
        row["score"] == 90
        and row["passed"]
        and row["stamp"]
        and row["version"] == "1.0"
    )
    assert row["exam_count"] == 1 and row["status"] == "已通过" and row["visited"]
    path = f"{ROSTER}/{uid}"
    post(client, path, {"action": "确认入群"})
    post(client, path, {"action": "安排实操"})
    assert client.get(ROSTER).json()[0]["joined"]
    assert client.get(ROSTER).json()[0]["status"] == "待实操"
    audit = {"action": "实操通过", "checks": CHECKS}
    assert client.post(path, json=audit).status_code == 403
    login(client, "admin")
    assert (
        client.post(
            path, json={"action": "实操通过", "checks": CHECKS[:-1]}
        ).status_code
        == 400
    )
    post(client, path, audit)
    assert client.post(path, json=audit).status_code == 409
    login(client, "learner", REGISTRATION["password"])
    me = client.get(ME).json()
    assert me["role"] == "student" and me["qualified"] and me["onboarding"]
    assert client.get(STATE).json()["joined"]
    login(client, "admin")
    update(client, version="2", retrain=True)
    login(client, "learner", REGISTRATION["password"])
    assert (
        client.get(ME).json()["qualified"]
        and client.get(STATE).json()["needs_retraining"]
    )
    assert submit(client, start(client))["status"] == "正式采集"


def test_qr_expiration_replacement_and_permissions(client, monkeypatch):
    monkeypatch.setattr("backend.onboarding.now", lambda: "2026-12-24T23:59:59+08:00")
    original = publish(client, qr=picture(), expires="2026-12-26")
    assert original["qr_status"] == "正常" and original["remaining_seconds"] == 86401
    signup(client)
    state = submit(client, start(client))
    assert state["qr"] == original["qr"]
    monkeypatch.setattr("backend.onboarding.now", lambda: "2026-12-25T00:00:00+08:00")
    login(client, "lead")
    assert client.get(POLICY).json()["qr_status"] == "即将到期"
    for patch in (
        {"threshold": 40},
        {"count": 20},
        {"enabled": False},
        {"version": "2", "retrain": True},
    ):
        assert client.post(POLICY, json={**original, **patch}).status_code == 403
    replaced = update(client, qr=picture("second"), contact="备用联系")
    assert (
        replaced["qr"] != original["qr"]
        and replaced["qr_updated_by"] == replaced["updated_by"]
    )
    assert client.post(POLICY, json=original).status_code == 409
    login(client, "learner", REGISTRATION["password"])
    assert client.get(STATE).json()["qr"] == replaced["qr"]
    monkeypatch.setattr("backend.onboarding.now", lambda: "2026-12-26T00:00:00+08:00")
    response = client.get(STATE)
    assert response.headers["Cache-Control"] == "no-store"
    assert not response.json()["qr"] and response.json()["contact"] == "备用联系"
    assert response.json()["qr_status"] == "已过期"
    login(client, "owner")
    assert client.get(POLICY).json()["qr"] == replaced["qr"]
    assert client.post(POLICY, json=replaced).status_code == 403
    login(client, "lead")
    assert update(client, qr="")["qr_status"] == "未上传"


def test_policy_invalid_inputs_and_retraining(client, c):
    initial = publish(client)
    for patch in (
        {"count": 7},
        {"count": len(BANK) + 1},
        {"threshold": 0},
        {"video": ""},
        {"document": "javascript:1"},
        {"video": "https://name:pw@example.test/"},
        {"contact": ""},
        {"qr": picture()},
        {"qr": picture().replace("png", "jpeg"), "expires": "2030-01-01"},
        {"qr": "data:image/png;base64,broken", "expires": "2030-01-01"},
        {"retrain": True},
    ):
        assert client.post(POLICY, json={**initial, **patch}).status_code in {
            400,
            422,
        }, patch.keys()
    signup(client)
    first = submit(client, start(client))
    signup(client, username="other", contact="学员乙")
    pending = start(client)
    login(client, "admin")
    update(client, version="1.1")
    login(client, "learner", REGISTRATION["password"])
    assert client.get(STATE).json()["passed"]
    login(client, "admin")
    update(client, version="2", retrain=True)
    login(client, "other", REGISTRATION["password"])
    assert client.get(STATE).json()["pending_exam"] is None
    assert (
        client.post(f"{EXAMS}/{pending['id']}", json=answers(pending)).status_code
        == 409
    )
    login(client, "learner", REGISTRATION["password"])
    state = client.get(STATE).json()
    assert not state["visited"] and not state["passed"] and "qr" not in state
    assert state["exams"] == first["exams"] and state["needs_retraining"]
    assert not submit(client, start(client))["needs_retraining"]
    assert one(c, "select qualified from users where username='s01'")["qualified"]


def test_failed_bank_and_cross_site(client, c, monkeypatch):
    publish(client)
    uid = signup(client)
    post(client, VISIT, {})
    monkeypatch.setattr("backend.onboarding_bank.BANK", [])
    assert client.post(EXAMS, json={"watched": True}).status_code == 409
    assert not client.get(STATE).json()["pending_exam"]
    c.db.execute("insert into sites values(2,1,'演示二')")
    save(Context(c.db, site=2), "onboarding", setting(c, "onboarding"))
    c.db.execute("update users set site_id=2 where id=?", (uid,))
    login(client, "lead")
    assert not client.get(ROSTER).json()
    assert (
        client.post(f"{ROSTER}/{uid}", json={"action": "确认入群"}).status_code == 403
    )


def test_roster_and_latest_result_only_use_current_training_round(client):
    publish(client)
    passed_id = signup(client)
    submit(client, start(client))
    failed_id = signup(client, username="another", contact="学员乙")
    paper = start(client)
    data = answers(paper)
    introduce_error(data, next(q for q in paper["questions"] if q["critical"]))
    failed = submit(client, paper, data)
    assert failed["current_exam_id"] == paper["id"] and not failed["passed"]
    login(client, "admin")
    update(client, version="1.1")
    assert all(row["exam_count"] == 1 for row in client.get(ROSTER).json())
    update(client, version="2.0", retrain=True)
    roster = {row["id"]: row for row in client.get(ROSTER).json()}
    assert (
        roster[passed_id]["needs_retraining"]
        and not roster[failed_id]["needs_retraining"]
    )
    for row in roster.values():
        assert row["exam_count"] == 0 and not row["passed"]
        assert row["version"] == "2.0" and row["score"] is None and row["stamp"] is None
    login(client, "another", REGISTRATION["password"])
    reading = post(client, VISIT, {})
    assert reading["current_exam_id"] is None and reading["exams"] == failed["exams"]
    new_paper = start(client)
    passed = submit(client, new_paper)
    assert passed["current_exam_id"] == new_paper["id"]
    assert len(passed["exams"]) == 2 and passed["passed"]
    login(client, "lead")
    current = next(row for row in client.get(ROSTER).json() if row["id"] == failed_id)
    assert current["exam_count"] == 1 and current["score"] == 100
    assert current["version"] == "2.0" and current["stamp"] and current["passed"]


def test_funnel_counts_confirmation_separately_from_material_click(client, c):
    publish(client)
    baseline = funnel(c)["funnel"]
    uid = signup(client)
    assert funnel(c)["funnel"]["报名"] == baseline["报名"] + 1
    post(client, VISIT, {})
    reading = funnel(c)["funnel"]
    assert reading["开始学习"] == baseline["开始学习"] + 1
    assert (
        reading["完成课程"] == baseline["完成课程"]
        and reading["审核"] == baseline["审核"]
    )
    paper = start(client)
    confirmed = funnel(c)["funnel"]
    assert confirmed["完成课程"] == baseline["完成课程"] + 1
    assert confirmed["考试通过"] == baseline["考试通过"]
    submit(client, paper)
    assert funnel(c)["funnel"]["考试通过"] == baseline["考试通过"] + 1
    login(client, "lead")
    post(client, f"{ROSTER}/{uid}", {"action": "安排实操"})
    assert funnel(c)["funnel"]["审核"] == baseline["审核"] + 1


def test_only_registered_applicants_can_login(client, c):
    publish(client)
    c.db.execute(
        "update users set role='applicant', status='已报名' where username='s26'"
    )
    assert (
        client.post(
            "/api/v1/auth/login", json={"username": "s26", "password": "Demo12345"}
        ).status_code
        == 401
    )
    signup(client)
    assert (
        not {"cloudScene", "fieldSite", "code", "site"} & client.get(ME).json().keys()
    )
    login(client, "admin")
    members = {
        p["username"]: p["onboarding"] for p in client.get("/api/v1/users").json()
    }
    assert not members["s26"] and not members["s01"] and members["learner"]


def test_public_intro_excludes_contact_details(client, c):
    initial = publish(client)
    for unsafe in (
        "联系人 138 0000 0000",
        "微信号：test_student01",
        "邮箱 test@example.invalid",
        "私有链接 https://example.invalid/private",
        "000000" + "20000101" + "0000",
    ):
        assert client.post(POLICY, json={**initial, "intro": unsafe}).status_code == 400
    safe = "每天 08:30 至 22:30 分三个班，按确认时间参加。"
    update(client, intro=safe)
    assert client.get(BASE).json()["intro"] == safe
    stored = setting(c, "onboarding")
    save(c, "onboarding", {**stored, "intro": "旧资料 test@example.invalid"})
    c.db.commit()
    assert "example.invalid" not in client.get(BASE).json()["intro"]


def test_internal_lesson_without_external_links(client, monkeypatch):
    from backend import media_store

    monkeypatch.setattr(media_store, "ready", lambda resource_id="v1": True)
    policy = update(client, enabled=True, contact="模拟联络", count=len(BANK))
    assert policy["internal_lesson"] and not policy["video"]
    signup(client)
    paper = start(client)
    assert all("image" not in q for q in paper["questions"])
    assert "/api/v1/review" not in str(paper)
    assert "answer" not in str(paper)
    assert submit(client, paper)["exams"][0]["score"] == 100
