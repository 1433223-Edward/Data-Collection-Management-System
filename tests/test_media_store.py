"""No external requests: real SigV4 with dummy keys, in-memory S3, isolated SQLite."""

import io
import logging
from urllib.parse import parse_qs, urlsplit

import pytest

from backend import lessons, media_api
from backend import media_store as store
from backend.core import setting
from tests.conftest import login
from tests.test_onboarding import publish, signup

BASE = "/api/v1/recruit/lesson"
PLAY = BASE + "/play"
UPLOAD = BASE + "/upload"
PUBLISH = BASE + "/publish"
LOCAL_VIDEO = BASE + "/media/url"


def box(tag, data):
    return (len(data) + 8).to_bytes(4, "big") + tag + data


def mp4(track=b"vide"):
    # Movie header after a large mdat to exercise a bounded non-contiguous read.
    mvhd = box(
        b"mvhd", bytes(12) + (1000).to_bytes(4, "big") + (12500).to_bytes(4, "big")
    )
    trak = box(b"trak", box(b"mdia", box(b"hdlr", bytes(8) + track)))
    return (
        box(b"ftyp", b"isom" + bytes(4))
        + box(b"mdat", bytes(200000))
        + box(b"moov", mvhd + trak)
    )


FILE = {"name": "训练.mp4", "duration": 12.5, "size": len(mp4())}


@pytest.fixture(autouse=True)
def local_files(monkeypatch, tmp_path):
    for var in (
        "RAILWAY_ENVIRONMENT_ID",
        "RAILWAY_SERVICE_ID",
        "RAILWAY_PUBLIC_DOMAIN",
    ):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("TRAINING_STORAGE_DRIVER", "local")
    for key, value in {
        "ENDPOINT": "https://storage.example.test",
        "REGION": "auto",
        "BUCKET": "private-training",
        "ACCESS_KEY_ID": "mock-" + "a" * 16,
        "SECRET_ACCESS_KEY": "mock-" + "x" * 32,
        "ADDRESSING_STYLE": "virtual",
    }.items():
        monkeypatch.setenv("TRAINING_S3_" + key, value)
    monkeypatch.setattr(store, "MEDIA", tmp_path.resolve())
    for kind, (name, _, _) in store.ASSETS.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(
            {"url": mp4(), "poster": b"image", "subtitles": b"WEBVTT\n"}[kind]
        )


@pytest.fixture
def bucket(monkeypatch):
    monkeypatch.setenv("TRAINING_STORAGE_DRIVER", "railway_bucket")
    yield store.bucket_client()
    store._client.cache_clear()


def test_local_authorization_range_expiration_and_logout(client, monkeypatch):
    publish(client)
    client.headers.pop("Authorization")
    assert client.post(PLAY, json={}).status_code == 401
    assert client.get(LOCAL_VIDEO).status_code == 401
    login(client, "s01")
    assert client.post(PLAY, json={}).status_code == 403
    signup(client)
    assert client.post(PLAY, json={"key": "../other.mp4"}).status_code == 422
    assert client.post(UPLOAD, json=FILE).status_code == 403
    play = client.post(PLAY, json={})
    assert play.status_code == 200 and "no-store" in play.headers["Cache-Control"]
    cookie = play.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    links = play.json()
    assert links["url"] == LOCAL_VIDEO and links["expires_in"] == 1200
    assert client.get(links["subtitles"]).content == b"WEBVTT\n"
    assert client.get(links["poster"]).content == b"image"
    assert client.get(BASE + "/media/live.db").status_code == 404
    assert client.head(LOCAL_VIDEO).headers["accept-ranges"] == "bytes"
    r = client.get(LOCAL_VIDEO, headers={"Range": "bytes=4-7"})
    assert r.status_code == 206 and r.content == b"ftyp"
    assert "no-store" in r.headers["Cache-Control"]
    assert r.headers["content-range"] == f"bytes 4-7/{FILE['size']}"
    assert (
        client.get(LOCAL_VIDEO, headers={"Range": "bytes=900000-"}).status_code == 416
    )
    with monkeypatch.context() as m:
        expired = (0, "expired")
        m.setitem(media_api._tickets, client.cookies.get(media_api.COOKIE), expired)
        assert client.get(LOCAL_VIDEO).status_code == 401
    assert client.post(PLAY, json={}).status_code == 200
    assert client.get(LOCAL_VIDEO, headers={"Range": "bytes=0-1"}).status_code == 206
    client.post("/api/v1/auth/logout")
    assert client.get(LOCAL_VIDEO).status_code == 401


def test_local_cannot_run_on_railway_or_fall_back(client, monkeypatch):
    assert store.ready() and not store.upload_enabled()
    assert client.post(UPLOAD, json=FILE).status_code == 503
    assert store.local_path("../.env") is None
    assert not store.ready("../v1")
    with monkeypatch.context() as local:
        local.delenv("TRAINING_STORAGE_DRIVER")
        assert not store.ready() and not store.local()
    monkeypatch.setenv("RAILWAY_SERVICE_ID", "offline-test")
    assert not store.ready() and client.get(LOCAL_VIDEO).status_code == 404
    monkeypatch.setenv("TRAINING_STORAGE_DRIVER", "railway_bucket")
    monkeypatch.delenv("TRAINING_S3_SECRET_ACCESS_KEY")
    assert not store.ready() and not store.bucket_origin()
    assert client.post(PLAY, json={}).status_code == 503
    assert client.get(LOCAL_VIDEO).status_code == 404


def test_bucket_signatures_and_origin(client, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    monkeypatch.setenv("TRAINING_STORAGE_DRIVER", "railway_bucket")
    login(client, "lead")
    assert client.post(UPLOAD, json=FILE).status_code == 403
    assert client.get(LOCAL_VIDEO).status_code == 404
    response = client.post(PLAY, json={})
    assert response.status_code == 200
    assert "set-cookie" not in response.headers
    assert "no-store" in response.headers["Cache-Control"]
    for kind, (_, key, _) in store.ASSETS.items():
        p = urlsplit(response.json()[kind])
        assert (
            p.scheme == "https" and p.netloc == "private-training.storage.example.test"
        )
        assert p.path == "/" + key.format("v1")
        assert parse_qs(p.query)["X-Amz-Expires"] == ["1200"]
    assert store.bucket_origin() in client.get("/").headers["Content-Security-Policy"]
    assert "not-a-credential" not in response.text
    assert "offline-example" not in caplog.text and "X-Amz-Signature" not in caplog.text
    assert not store.ready("../../admin")
    monkeypatch.setenv("TRAINING_S3_ADDRESSING_STYLE", "path")
    assert store.bucket_origin() == "https://storage.example.test"
    link = urlsplit(store.playback("a" * 32)["url"])
    assert (
        link.path == "/private-training/training/videos/" + "a" * 32 + "/training.mp4"
    )
    for bad in ("http://plain.test", "https://a.test/; *", "https://user@bad.test"):
        monkeypatch.setenv("TRAINING_S3_ENDPOINT", bad)
        assert not store.ready() and not store.bucket_origin()


def test_upload_validation(client, bucket):
    for edit in (
        {"name": "../video.mp4"},
        {"name": "movie.mov"},
        {"size": 0},
        {"duration": 3601},
        {"size": 201 * 1024**2},
        {"key": "other/video.mp4"},
    ):
        assert client.post(UPLOAD, json={**FILE, **edit}).status_code == 422
    a = client.post(UPLOAD, json=FILE).json()
    b = client.post(UPLOAD, json=FILE).json()
    assert a["upload_id"] != b["upload_id"]
    p = urlsplit(a["url"])
    assert p.path == "/training/uploads/" + a["upload_id"] + "/training.mp4"
    assert parse_qs(p.query)["X-Amz-SignedHeaders"] == [
        "content-length;content-type;host"
    ]
    assert parse_qs(p.query)["X-Amz-Expires"] == ["900"]
    assert client.post(PUBLISH, json={"upload_id": a["upload_id"]}).status_code == 409
    assert client.post(PUBLISH, json={"upload_id": "../video.mp4"}).status_code == 422


def simulate_s3(monkeypatch, bucket, payload, mime="video/mp4"):
    reads, copies = [], []

    def head(**args):
        old = args["Key"] == "training/videos/v1/training.mp4"
        size = lessons.DEFAULT["size"] if old else len(payload)
        return {"ContentType": mime, "ContentLength": size, "ETag": '"dummy"'}

    def get(**args):
        assert args["IfMatch"] == '"dummy"'
        start, end = map(int, args["Range"].removeprefix("bytes=").split("-"))
        reads.append((start, end))
        return {
            "Body": io.BytesIO(payload[start : end + 1]),
            "ContentRange": f"bytes {start}-{end}/{len(payload)}",
        }

    monkeypatch.setattr(bucket, "get_object", get)
    monkeypatch.setattr(bucket, "head_object", head)
    monkeypatch.setattr(bucket, "copy_object", lambda **kwargs: copies.append(kwargs))
    return reads, copies


def test_verified_publish_play_and_restore(client, bucket, c, monkeypatch):
    reads, copies = simulate_s3(monkeypatch, bucket, mp4())
    body = {"upload_id": client.post(UPLOAD, json=FILE).json()["upload_id"]}
    assert "X-Amz" not in str(setting(c, "lesson_upload:1"))
    r = client.post(PUBLISH, json=body)
    assert r.status_code == 200
    video = r.json()
    rid = video["resource_id"]
    assert FILE.items() <= video.items() and rid != "v1" and rid != body["upload_id"]
    assert video["history"][0]["resource_id"] == "v1"
    assert len(reads) == 2 and all(end - start < 16384 for start, end in reads)
    assert copies[0]["CopySourceIfMatch"] == '"dummy"'
    assert copies[0]["Key"] == f"training/videos/{rid}/training.mp4"
    assert copies[0]["CopySource"]["Key"].startswith("training/uploads/")
    assert copies[0]["CacheControl"] == "private, no-store"
    assert client.post(PUBLISH, json=body).status_code == 409
    play = client.post(PLAY, json={}).json()
    assert play["resource_id"] == rid and not play["subtitles"] and not play["poster"]
    restored = client.post(
        BASE + "/restore", json={"resource_id": "v1", "revision": video["revision"]}
    )
    assert restored.status_code == 200 and restored.json()["resource_id"] == "v1"
    assert restored.json()["history"][0]["resource_id"] == rid


def test_invalid_upload_never_published(client, bucket, monkeypatch):
    body = {"upload_id": client.post(UPLOAD, json=FILE).json()["upload_id"]}
    for payload, mime in (
        (mp4(), "text/html"),
        (mp4()[:-1], "video/mp4"),
        (bytes(FILE["size"]), "video/mp4"),
        (mp4(b"soun"), "video/mp4"),
        (
            mp4().replace((12500).to_bytes(4, "big"), (30000).to_bytes(4, "big")),
            "video/mp4",
        ),
    ):
        _, copies = simulate_s3(monkeypatch, bucket, payload, mime)
        assert client.post(PUBLISH, json=body).status_code == 422
        assert not copies

    def broken(**kwargs):
        raise OSError("redacted-placeholder")

    monkeypatch.setattr(bucket, "head_object", broken)
    r = client.post(PUBLISH, json=body)
    assert r.status_code == 503 and "redacted-placeholder" not in r.text
    assert client.get(BASE + "/settings").json()["resource_id"] == "v1"


def test_publish_rechecks_session_after_remote_work(client, bucket, c, monkeypatch):
    simulate_s3(monkeypatch, bucket, mp4())
    body = {"upload_id": client.post(UPLOAD, json=FILE).json()["upload_id"]}

    def sign_out(**kwargs):
        # An unrelated writer can run while the copy is in progress.
        c.db.execute("delete from sessions where user_id=?", (c.uid,))

    monkeypatch.setattr(bucket, "copy_object", sign_out)
    assert client.post(PUBLISH, json=body).status_code == 401
    assert lessons.current(c)["resource_id"] == "v1"
