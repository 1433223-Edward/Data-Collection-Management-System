"""Real authenticated library endpoints, synthetic local objects and no remote writes."""

import pytest

from backend import course_library, media_store
from backend.onboarding_bank import BANK, CLIP_SEQUENCE
from tests.conftest import login
from tests.test_lessons import LESSON, SETTINGS, policy, edit, payload
from tests.test_onboarding import signup, BASE, STATE, post, start, submit, answers


@pytest.fixture(autouse=True)
def library(monkeypatch, tmp_path):
    monkeypatch.setenv("TRAINING_STORAGE_DRIVER", "local")
    monkeypatch.setenv("TRAINING_COURSE", "library2")
    monkeypatch.delenv("TRAINING_FEISHU_URL", raising=False)
    monkeypatch.setattr(media_store, "MEDIA", tmp_path)
    path = tmp_path / "edition2" / "new"
    path.mkdir(parents=True)
    for clip in CLIP_SEQUENCE:
        (path / (clip[1:] + ".mp4")).write_bytes(clip.encode() + b"sample")
    return path


def test_sequence_and_reference():
    clips = course_library.catalog()
    assert len(clips) == 6
    assert len({c["group"] for c in clips}) == 3
    assert [i["offset"] for i in clips] == [0, 55.5, 261.5, 283.7, 334, 364.4]
    assert {q["clip_id"] for q in BANK} == set(CLIP_SEQUENCE)
    for q in BANK:
        assert clips[q["chapter"] - 1]["id"] == q["clip_id"]


def test_feishu_preserves_history_and_exam(client, monkeypatch):
    policy(client)
    url = "https://sample.feishu.cn/wiki/course"
    post(client, SETTINGS, edit(client, backup_url=url))
    signup(client)
    old = post(client, LESSON + "/progress", payload(resource_id="library2"))
    monkeypatch.setenv("TRAINING_STORAGE_DRIVER", "feishu")
    monkeypatch.setenv("TRAINING_FEISHU_URL", url)
    monkeypatch.setenv("TRAINING_FEISHU_ANCHORS", "a,b,c,d,e,f")
    state = client.get(STATE).json()
    assert state["feishu"] and state["internal_lesson"] and not state["lesson_blocked"]
    assert url not in client.get(BASE).text
    lesson = client.get(LESSON).json()
    assert [c["anchor"] for c in lesson["clips"]] == list("abcdef")
    assert lesson["progress"] == old
    assert client.post(LESSON + "/play", json={"clip": "n01"}).status_code == 409
    p = payload(resource_id="library2", position=0, read=True)
    assert client.post(LESSON + "/progress", json=p).status_code == 409
    saved = post(client, LESSON + "/progress", dict(p, intervals=[]))
    assert saved["read"] and saved["coverage"] == old["coverage"]
    assert saved["position"] == old["position"] and not saved["completed"]
    paper = start(client)
    assert submit(client, paper, answers(paper))["passed"]
    login(client, "admin")
    for changes in [dict(backup_url=""), dict(required=True), dict(threshold=50)]:
        assert client.post(SETTINGS, json=edit(client, **changes)).status_code == 400
    post(client, SETTINGS, edit(client, backup_url=url + "two"))
    assert all("anchor" not in c for c in client.get(LESSON).json()["clips"])


def test_grants_for_listed_clips_only(client, library):
    policy(client)
    client.headers.pop("Authorization")
    play = LESSON + "/play"
    assert client.post(play, json={"clip": "n01"}).status_code == 401
    assert client.get(LESSON + "/media/n01/url").status_code == 401
    signup(client)
    lesson = client.get(LESSON).json()
    assert lesson["duration"] == 444.3 and lesson["resource_id"] == "library2"
    assert "url" not in lesson["clips"][0]
    assert client.post(play, json={}).status_code == 409
    assert client.post(play, json={"clip": "n07"}).status_code == 422
    for cid in CLIP_SEQUENCE:
        grant = post(client, play, {"clip": cid})
        response = client.get(grant["url"], headers={"Range": "bytes=0-2"})
        assert response.status_code == 206 and response.content == cid.encode()
    assert client.get(LESSON + "/media/n07/url").status_code == 404
    assert client.get(LESSON + "/media/url").status_code == 404
    (library / "06.mp4").unlink()
    assert client.post(play, json={"clip": "n06"}).status_code == 503
    assert post(client, play, {"clip": "n03"})["url"]


def test_fallback_private_edit_clear_and_progress(client):
    policy(client)
    link = "https://sample.feishu.cn/drive/folder/example"
    data = edit(client, backup_url=link)
    for v in [
        "https://x.feishu.cn.evil.invalid/docx/a",
        "https://name@x.feishu.cn/docx/b",
        "http://sample.feishu.cn/docx/one",
        "https://x.feishu.cn/drive/folder/",
        "https://x.feishu.cn/file/id",
    ]:
        assert client.post(SETTINGS, json={**data, "backup_url": v}).status_code == 400
    assert post(client, SETTINGS, data)["backup_url"] == link
    login(client, "lead")
    assert client.post(SETTINGS, json=edit(client, backup_url="")).status_code == 403
    signup(client)
    assert link not in client.get(BASE).text
    assert client.get(STATE).json()["backup_url"] == link
    assert client.get(LESSON).json()["backup_url"] == link
    p = payload(
        resource_id="library2", intervals=[[0, 1], [55.5, 62], [55.5, 60]], position=62
    )
    assert post(client, LESSON + "/progress", p)["coverage"] == 1.68
    assert client.get(LESSON).json()["progress"]["position"] == 62
    assert client.post(LESSON + "/progress", json=payload()).status_code == 409
    paper = start(client)
    selected = answers(paper)
    first = paper["questions"][0]
    selected[first["id"]] = [
        next(v for v in first["options"] if v not in selected[first["id"]])
    ]
    mistake = submit(client, paper, selected)["exams"][0]["wrong"][0]
    assert CLIP_SEQUENCE[mistake["chapter"] - 1] == mistake["clip_id"]
    login(client, "admin")
    assert post(client, SETTINGS, edit(client, backup_url=""))["backup_url"] == ""
