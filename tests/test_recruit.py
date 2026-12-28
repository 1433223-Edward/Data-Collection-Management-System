import base64
import io
from contextlib import closing

from PIL import Image

from backend.core import connect
from tests.conftest import login

BASE = "/api/v1/recruit"
CONFIG = BASE + "/config"


def test_student_intro_does_not_request_staff_branding(client):
    client.headers.pop("Authorization", None)
    info = client.get("/api/v1/applications/public?student=true").json()
    assert set(info) == {"demo"}
    assert isinstance(info["demo"], bool)
    assert "brand" in client.get("/api/v1/applications/public").json()


def publish(client, **extras):
    data = client.get(CONFIG).json()
    data.update(
        enabled=True, video="https://example.org/training", contact="demo-shift-leader"
    )
    data.update(extras)
    r = client.post(CONFIG, json=data)
    assert r.status_code == 200, r.text
    return r.json()


def begin(client):
    video = client.post(BASE + "/start").json()
    assert video["video"] == "https://example.org/training" and "contact" not in video
    assert (
        client.post(
            BASE + "/questions", json=dict(token=video["token"], watched=False)
        ).status_code
        == 400
    )
    assert (
        client.post(
            BASE + "/quiz", json=dict(token=video["token"], answers=[0, 1, 0])
        ).status_code
        == 409
    )
    questions = client.post(
        BASE + "/questions", json=dict(token=video["token"], watched=True)
    ).json()
    assert set(questions) == {"questions", "token"}
    assert all(set(q) == {"prompt", "choices"} for q in questions["questions"])
    return questions["token"]


def test_contacts_require_passing_quiz_without_signing_up(client):
    assert client.get(BASE).json()["available"] is False
    assert client.post(BASE + "/start").status_code == 409
    publish(client)
    client.headers.pop("Authorization")
    assert client.get(CONFIG).status_code == 401
    public = client.get(BASE).json()
    assert set(public) == {"intro", "available", "examples"} and public["available"]
    estimate = client.post(
        "/api/v1/payroll/simulate",
        json=dict(holiday=False, kind="中班", uploaded=3, rate=70),
    )
    assert public["examples"][0] == estimate.json()
    with closing(connect()) as db:
        count = db.execute("select count(*) from users").fetchone()[0]
        token = begin(client)
        for answers in ([0, 1, 1], [0, 1], [0, 1, 0, 1]):
            assert client.post(
                BASE + "/quiz", json=dict(token=token, answers=answers)
            ).json() == {"passed": False}
        result = client.post(
            BASE + "/quiz", json=dict(token=token, answers=[0, 1, 0])
        ).json()
        assert result["passed"] and result["contact"] == "demo-shift-leader"
        assert count == db.execute("select count(*) from users").fetchone()[0]


def test_recruit_rotation_and_access(client):
    current = publish(client)
    token = begin(client)
    assert client.post(
        CONFIG, json={**current, "video": "javascript:alert(1)"}
    ).status_code in (400, 422)
    assert client.post(CONFIG, json={**current, "contact": ""}).status_code == 400
    assert (
        client.post(
            CONFIG, json={**current, "qr": "data:image/png;base64,fake"}
        ).status_code
        == 400
    )
    publish(client, questions=[dict(prompt="示例", choices=["正确", "错误"], answer=1)])
    assert (
        client.post(
            BASE + "/quiz", json=dict(token=token, answers=[0, 1, 0])
        ).status_code
        == 409
    )
    token = begin(client)
    assert client.post(BASE + "/quiz", json=dict(token=token, answers=[1])).json()[
        "passed"
    ]
    login(client, "s01")
    assert client.get(CONFIG).status_code == 403
    assert client.post(CONFIG, json=current).status_code == 403


def test_expired_qr_hidden_keep_contact(client, monkeypatch):
    buf = io.BytesIO()
    Image.new("RGB", (60, 60)).save(buf, format="PNG")
    img = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    monkeypatch.setattr("backend.recruit.today", lambda: "2026-12-17")
    publish(client, qr=img, expires="2026-12-17")
    token = begin(client)
    payload = dict(token=token, answers=[0, 1, 0])
    assert (
        client.post(BASE + "/quiz", json=payload)
        .json()["qr"]
        .startswith("data:image/jpeg;base64,")
    )
    monkeypatch.setattr("backend.recruit.today", lambda: "2026-12-18")
    result = client.post(BASE + "/quiz", json=payload).json()
    assert not result["qr"] and result["contact"] == "demo-shift-leader"
