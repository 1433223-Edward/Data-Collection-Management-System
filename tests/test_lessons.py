"""Real API, disposable SQLite and a stubbed private object store, no cloud I/O."""

import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import median
from threading import Barrier
from time import perf_counter

import pytest
from fastapi import HTTPException

from backend import lessons, media_store
from backend.bootstrap import migrate
from backend.core import Context, issue_session, now, one, setting
from backend.people import create_user
from tests.conftest import login
from tests.test_onboarding import (
    BASE,
    EXAMS,
    POLICY,
    REGISTRATION,
    ROSTER,
    STATE,
    VISIT,
    answers,
    picture,
    post,
    publish,
    signup,
    start,
    submit,
    update,
)

LESSON = BASE + "/lesson"
SETTINGS = LESSON + "/settings"
SYNC = LESSON + "/progress"
RESTORE = LESSON + "/restore"
VIDEO = {"resource_id": "a" * 32, "name": "next.mp4", "size": 8192, "duration": 61.7}


@pytest.fixture(autouse=True)
def storage(monkeypatch):
    monkeypatch.setattr(media_store, "ready", lambda rid="v1": True)
    monkeypatch.setattr(media_store, "upload_enabled", lambda: True)
    monkeypatch.setattr(media_store, "exists", lambda data: True)


def policy(client, **changes):
    return update(client, enabled=True, contact="备用联络", **changes)


def edit(client, **changes):
    settings = client.get(SETTINGS).json()
    return {**{k: settings[k] for k in lessons.Edit.model_fields}, **changes}


def payload(**changes):
    return {
        "version": "1.0",
        "round": 1,
        "resource_id": "v1",
        "position": 20,
        "intervals": [[0, 20]],
        **changes,
    }


def resume(client):
    return login(client, REGISTRATION["username"], REGISTRATION["password"])


def test_private_material_roles_and_policy_compatibility(client, c):
    published = publish(client)
    assert published["internal_lesson"]
    # Hiding fields in the internal UI must preserve backup links.
    del published["video"], published["document"]
    post(client, POLICY, published)
    assert setting(c, "onboarding")["video"].startswith("https:")
    settings = edit(client)
    client.headers.pop("Authorization")
    assert client.get(LESSON).status_code == 401
    assert client.get(SETTINGS).status_code == 401
    assert client.post(SYNC, json=payload()).status_code == 401
    assert "sections" not in client.get(BASE).text
    login(client, "s01")
    assert client.get(LESSON).status_code == 403
    assert client.get(SETTINGS).status_code == 403
    uid = signup(client)
    res = client.get(LESSON)
    assert res.status_code == 200 and res.headers["cache-control"] == "no-store"
    data = res.json()
    assert data["learner"] and not data["exam"]["passed"]
    assert data["exam"]["status"] == "未开始" and "name" not in data
    assert data["threshold"] == 90 and not data["required"]
    assert len(data["chapters"]) == 8 and data["chapters"][2]["seconds"] == 64.533
    assert len(data["sections"]) == 12
    assert "演示目录" in data["sections"][3]["body"]
    assert not {"qr", "contact", "answers", "paper", "history", "url"} & data.keys()
    state = client.get(STATE).json()
    assert state["internal_lesson"] and not state["video"] and not state["document"]
    assert client.get(SETTINGS).status_code == 403
    assert client.post(SETTINGS, json=settings).status_code == 403
    c.db.execute("update users set role='student',qualified=1 where id=?", (uid,))
    assert client.get(LESSON).status_code == 200
    c.db.execute("update users set status='暂停参与' where id=?", (uid,))
    assert client.get(LESSON).status_code == 401
    for login_name in ("owner", "lead", "admin"):
        login(client, login_name)
        assert not client.get(LESSON).json()["learner"]
        assert client.get(SETTINGS).json()["upload_enabled"] == (login_name == "admin")
        assert client.post(SYNC, json=payload()).status_code == 403


def test_intervals_seek_replay_pause_read_and_restore(client, c):
    policy(client)
    uid = signup(client)
    post(client, VISIT, {})
    skipped = post(client, SYNC, payload(position=340, intervals=[]))
    assert not skipped["started"] and not skipped["coverage"]
    data = payload(
        position=357.86667, intervals=[[350, 357.86667], [0, 60], [5, 25], [55, 68]]
    )
    p = post(client, SYNC, data)
    assert p["intervals"] == [[0, 68], [350, 357.867]]
    assert p["started"] and p["last_watched_at"]
    assert p["coverage"] == 21.19 and not p["completed"]
    assert post(client, SYNC, data)["coverage"] == p["coverage"]
    read = post(client, SYNC, payload(position=0, intervals=[], read=True))
    assert read["read"] and read["read_at"] and read["last_watched_at"] != ""
    assert read["intervals"] == p["intervals"]
    done = post(client, SYNC, payload(position=122.456, intervals=[[65, 351]]))
    assert done["coverage"] == 100 and done["completed"] and done["completed_at"]
    assert done["read"] and done["position"] == 122.456
    assert done["intervals"] == [[0, 357.867]]
    migrate(c.db)
    assert client.get(LESSON).json()["progress"] == done
    assert client.get(STATE).json()["progress"] == done
    signup(client, username="other", contact="其他")
    assert not client.get(LESSON).json()["progress"]["started"]
    login(client, "lead")
    roster = {x["id"]: x for x in client.get(ROSTER).json()}
    assert roster[uid]["progress"]["read"] and roster[uid]["progress"]["completed"]
    assert "intervals" not in roster[uid]["progress"]
    assert not roster[uid]["passed"]


def test_lesson_settings_scope_and_input_limits(client):
    policy(client)
    config = edit(client)
    for change in (
        {"threshold": True},
        {"threshold": 101},
        {"required": "false"},
        {"title": " "},
        {"title": "138 0000 0000"},
        {"sections": []},
        {"chapters": [{"title": "A", "seconds": 360}]},
        {"chapters": [{"title": "A", "seconds": 3}, {"title": "B", "seconds": 3}]},
        {"chapters": [{"title": "A", "seconds": 3}, {"title": "B", "seconds": 2}]},
        {"resource_id": "v1"},
    ):
        assert client.post(SETTINGS, json={**config, **change}).status_code in (
            400,
            422,
        )
    login(client, "owner")
    assert client.post(SETTINGS, json=config).status_code == 403
    login(client, "lead")
    for change in ({"threshold": 80}, {"required": True}):
        assert client.post(SETTINGS, json={**config, **change}).status_code == 403
    post(
        client,
        SETTINGS,
        {
            **config,
            "title": "新课程",
            "sections": [{"title": "佩戴", "body": "先检查"}],
        },
    )
    assert client.post(SETTINGS, json=config).status_code == 409
    signup(client)
    assert client.get(LESSON).json()["sections"][0]["body"] == "先检查"
    for change in (
        {"position": -1},
        {"position": 500},
        {"position": True},
        {"position": "3"},
        {"intervals": [[2, 1]]},
        {"intervals": [[2, 2]]},
        {"intervals": [[1, 400]]},
        {"intervals": [[0, 1]] * 257},
        {"intervals": [[-1, 2]]},
        {"intervals": [[1, 2, 3]]},
        {"read": 1},
        {"user_id": 1},
        {"coverage": 100},
        {"duration": 1},
        {"resource_id": "../../secret"},
    ):
        assert client.post(SYNC, json=payload(**change)).status_code in (400, 422)
    assert not client.get(LESSON).json()["progress"]["started"]


def test_gate_checks_both_issued_and_new_exams_and_preserves_qualifications(client, c):
    policy(client, qr=picture(), expires="2099-01-01")
    signup(client)
    paper = start(client)
    assert client.get(LESSON).json()["exam"]["status"] == "待交卷"
    login(client, "admin")
    post(client, SETTINGS, edit(client, required=True))
    resume(client)
    assert not client.get(STATE).json()["pending_exam"]
    assert client.post(EXAMS, json={"watched": True}).status_code == 409
    assert client.post(f"{EXAMS}/{paper['id']}", json=answers(paper)).status_code == 409
    p = post(client, SYNC, payload(intervals=[[0, 325]]))
    assert p["completed"] and not p["read"]
    assert client.post(EXAMS, json={"watched": True}).status_code == 409
    post(client, SYNC, payload(intervals=[], read=True))
    assert start(client) == paper
    state = submit(client, paper)
    assert client.get(LESSON).json()["exam"]["status"] == "已通过"
    assert state["passed"] and state["qr"] and not state["joined"]
    assert "/api/v1/review/" not in str(state)
    login(client, "admin")
    post(client, SETTINGS, edit(client, threshold=100))
    resume(client)
    state = client.get(STATE).json()
    assert not state["progress"]["completed"] and state["passed"] and state["qr"]
    assert submit(client, paper)["passed"]
    assert one(c, "select qualified from users where username='s01'")["qualified"]
    login(client, "admin")
    post(client, SETTINGS, edit(client, threshold=75))
    resume(client)
    assert client.get(STATE).json()["progress"]["completed"]


def test_video_archive_rollback_version_round_and_stale_clients(client, c, monkeypatch):
    policy(client)
    signup(client)
    p = post(client, SYNC, payload(read=True))
    login(client, "admin")
    settings = lessons.publish(c, VIDEO, "v1")
    assert settings["history"][0]["resource_id"] == "v1"
    assert settings["chapters"] == [{"seconds": 0, "title": "完整示范"}]
    with pytest.raises(HTTPException) as error:
        lessons.publish(c, VIDEO, "v1")
    assert error.value.status_code == 409
    resume(client)
    assert client.post(SYNC, json=payload()).status_code == 409
    assert not client.get(LESSON).json()["progress"]["read"]
    post(client, SYNC, payload(resource_id=VIDEO["resource_id"]))
    rollback = {"resource_id": "v1", "revision": settings["revision"]}
    assert client.post(RESTORE, json=rollback).status_code == 403
    login(client, "lead")
    assert client.post(RESTORE, json=rollback).status_code == 403
    login(client, "admin")
    monkeypatch.setattr(media_store, "exists", lambda data: False)
    assert client.post(RESTORE, json=rollback).status_code == 503
    assert client.get(SETTINGS).json()["resource_id"] == VIDEO["resource_id"]
    monkeypatch.setattr(media_store, "exists", lambda data: True)
    assert len(post(client, RESTORE, rollback)["chapters"]) == 8
    resume(client)
    assert client.get(LESSON).json()["progress"] == p
    login(client, "admin")
    update(client, version="2.0")
    resume(client)
    assert client.post(SYNC, json=payload()).status_code == 409
    assert not client.get(STATE).json()["progress"]["started"]
    login(client, "admin")
    update(client, version="1.0", retrain=True)
    resume(client)
    assert client.post(SYNC, json=payload()).status_code == 409
    assert not client.get(STATE).json()["progress"]["started"]
    assert post(client, SYNC, payload(round=2))["started"]


def test_unavailable_media_does_not_bypass_required_learning(client, monkeypatch):
    policy(client)
    post(client, SETTINGS, edit(client, required=True))
    signup(client)
    post(client, VISIT, {})
    monkeypatch.setattr(media_store, "ready", lambda rid="v1": False)
    assert client.get(LESSON).status_code == 503
    assert client.post(SYNC, json=payload()).status_code == 503
    assert client.post(EXAMS, json={"watched": True}).status_code == 503
    assert client.get(STATE).json()["lesson_blocked"]


def test_concurrent_progress_for_fifty_disposable_accounts(client, c):
    policy(client)
    headers = []
    for i in range(50):
        uid = create_user(
            c,
            {"username": f"batch{i}", "name": f"模拟{i}"},
            "disabled",
            role="applicant",
            status="学习中",
        )
        c.db.execute("insert into onboarding_members(user_id) values(?)", (uid,))
        session = issue_session(Context(c.db, uid, 1, "applicant"))
        headers.append({"Authorization": "Bearer " + session["token"]})

    barrier = Barrier(len(headers), timeout=15)

    def sync(pair):
        header, offset = pair
        if offset == 0:
            barrier.wait()
        start = perf_counter()
        response = client.post(
            SYNC,
            headers=header,
            json=payload(position=offset + 15, intervals=[[offset, offset + 15]]),
        )
        return response.status_code, start, perf_counter()

    with ThreadPoolExecutor(max_workers=50) as pool:
        burst = list(pool.map(sync, [(h, 0) for h in headers]))
        parallel = list(
            pool.map(sync, [(headers[0], n * 15) for n in (1, 2, 3, 4, 1, 2)])
        )
    assert all(result[0] == 200 for result in burst + parallel)
    assert one(c, "select count(*) n from lesson_progress")["n"] == 50
    assert client.get(LESSON, headers=headers[0]).json()["progress"]["intervals"] == [
        [0, 75]
    ]
    assert client.get(LESSON, headers=headers[-1]).json()["progress"]["intervals"] == [
        [0, 15]
    ]
    if os.getenv("LESSON_CONCURRENCY_REPORT") == "1":
        timings = sorted(round((end - start) * 1000, 2) for _, start, end in burst)
        report = {
            "result": "PASS",
            "checked_at": now(),
            "endpoint": SYNC,
            "environment": "本机 FastAPI TestClient，独立临时 SQLite，模拟存储可用。未访问云端或播放视频。",
            "concurrent_sessions": len(headers),
            "http_200": len(burst),
            "persisted_progress_rows": 50,
            "elapsed_ms": round(
                (max(x[2] for x in burst) - min(x[1] for x in burst)) * 1000, 2
            ),
            "latency_ms": {
                "p50": round(median(timings), 2),
                "p95": timings[47],
                "max": timings[-1],
            },
            "same_account_retries": {
                "requests": len(parallel),
                "merged_ranges": [[0, 75]],
                "unrelated_account_ranges": [[0, 15]],
            },
            "notes": "50 个临时账号同时各同步一次。随后同一账号并发提交六次，含两次重复。耗时含本机调度，不代表校园网或 Railway 端的延迟。",
        }
        path = (
            Path(__file__).resolve().parents[1]
            / "training-delivery/test-results/concurrency.json"
        )
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
