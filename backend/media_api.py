"""Authorised lesson playback and direct-to-bucket video replacement."""

import secrets
import time
from collections import OrderedDict
from contextlib import closing
from threading import Lock

from fastapi import APIRouter, Request, Response
from fastapi.responses import FileResponse
from pydantic import Field, StrictInt

from . import course_library, lessons
from . import media_store as store
from .core import Context, active_session_user, connect, fail, save, setting
from .lessons import Input, User

router = APIRouter(prefix="/recruit/lesson")
LOCAL_PATH = "/api/v1/recruit/lesson/media/"
COOKIE = "lesson_playback"
_tickets = OrderedDict()
_lock = Lock()


class Upload(Input):
    name: str = Field(
        min_length=5, max_length=120, pattern=r"(?i)^[^/\\\x00-\x1f]+\.mp4$"
    )
    size: StrictInt = Field(ge=32, le=200 * 1024**2)
    duration: float = Field(strict=True, allow_inf_nan=False, ge=1, le=3600)


class Publish(Input):
    upload_id: str = Field(pattern=r"^[0-9a-f]{32}$")


class Play(Input):
    clip: str | None = Field(default=None, pattern=r"^n0[1-6]$")


def _local_links(c, request, response, clip=None):
    # Keep the ticket out of access logs and referrers. It is useful only with
    # an unexpired session in the same local database. Restarts invalidate it.
    ticket = secrets.token_urlsafe(32)
    with _lock:
        now = time.monotonic()
        while _tickets and (
            len(_tickets) >= 512 or next(iter(_tickets.values()))[0] <= now
        ):
            _tickets.popitem(last=False)
        _tickets[ticket] = (now + store.PLAY_TTL, c.token)
    response.set_cookie(
        COOKIE,
        ticket,
        max_age=store.PLAY_TTL,
        httponly=True,
        secure=request.url.scheme == "https",
        samesite="strict",
        path=LOCAL_PATH,
    )
    if clip:
        if not store.local_path("url", clip):
            fail("这段视频暂时无法播放，请切换其他视频或使用备用入口", 503)
        return {
            kind: LOCAL_PATH + clip + "/" + kind if store.local_path(kind, clip) else ""
            for kind in store.ASSETS
        }
    return {
        kind: LOCAL_PATH + kind if store.local_path(kind) else ""
        for kind in store.ASSETS
    }


@router.post("/play")
def play(body: Play, request: Request, response: Response, c: User):
    resource = lessons.playable(c)
    if (resource["resource_id"] == course_library.ID) != (body.clip is not None):
        fail("课程已切换，请刷新后选择视频", 409)
    response.headers["Cache-Control"] = "private, no-store"
    try:
        if store.local():
            links = _local_links(c, request, response, body.clip)
        elif body.clip:
            links = store.clip_playback(body.clip)
        else:
            links = store.playback(resource["resource_id"])
    except store.STORAGE_ERRORS:
        fail("暂时无法获取视频，请稍后重试或联系领班", 503)
    return dict(links, expires_in=store.PLAY_TTL, resource_id=resource["resource_id"])


def session_user(db, token):
    row = db.execute(
        """select u.id,u.site_id,u.role,u.status from sessions s join users u on u.id=s.user_id
           where s.token=? and s.expires>?""",
        (token, time.time()),
    ).fetchone()
    if not active_session_user(db, row):
        fail("请重新登录", 401)
    return row


@router.api_route("/media/{kind}", methods=["GET", "HEAD"], include_in_schema=False)
def local_media(kind: str, request: Request):
    return _stream(kind, request, None)


@router.api_route(
    "/media/{clip}/{kind}", methods=["GET", "HEAD"], include_in_schema=False
)
def local_clip(clip: str, kind: str, request: Request):
    return _stream(kind, request, clip)


def _stream(kind, request, clip):
    if course_library.active() != (clip is not None) or (
        clip and clip not in course_library.CLIP_SEQUENCE
    ):
        fail("媒体资源不存在", 404)
    if not store.local() or kind not in store.ASSETS:
        fail("媒体资源不存在", 404)
    with _lock:
        grant = _tickets.get(request.cookies.get(COOKIE))
    if not grant or grant[0] <= time.monotonic():
        fail("播放授权已失效，请重新打开视频", 401)
    with closing(connect()) as db:
        row = session_user(db, grant[1])
        lessons.authorize(Context(db, row["id"], row["site_id"], row["role"]))
    path = store.local_path(kind, clip) if clip else store.local_path(kind)
    if not path:
        fail("媒体资源不存在", 404)
    return FileResponse(
        path,
        media_type=store.ASSETS[kind][2],
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/upload")
def upload(body: Upload, response: Response, c: User):
    current = lessons.require_editor(c)
    if not store.upload_enabled():
        fail("当前环境未启用云端视频上传", 503)
    upload_id = secrets.token_hex(16)
    try:
        result = store.prepare_upload(upload_id, body.size)
    except store.STORAGE_ERRORS:
        fail("暂时无法上传视频，请稍后重试", 503)
    # Only one pending replacement per editor and site. No signed URLs in SQLite.
    save(
        c,
        f"lesson_upload:{c.uid}",
        {
            "upload_id": upload_id,
            "previous_id": current["resource_id"],
            "expires": time.time() + store.UPLOAD_TTL + 300,
            "resource": body.model_dump(),
        },
    )
    response.headers["Cache-Control"] = "private, no-store"
    return result


def _pending(c, body):
    current = lessons.require_editor(c)
    pending = setting(c, f"lesson_upload:{c.uid}")
    if (
        not pending
        or pending["upload_id"] != body.upload_id
        or pending["expires"] <= time.time()
        or pending["previous_id"] != current["resource_id"]
    ):
        fail("上传已过期或视频已更换，请刷新后重新上传", 409)
    return pending


@router.post("/publish")
def publish(body: Publish, c: User):
    pending = _pending(c, body)
    # Do not hold SQLite's writer lock during remote HEAD, Range and CopyObject.
    c.db.commit()
    try:
        video = store.finish_upload(body.upload_id, pending["resource"])
    except store.InvalidVideo:
        fail("文件与上传信息不符，请确认是完整、可播放的 MP4 视频", 422)
    except store.STORAGE_ERRORS:
        fail("暂时无法核实上传结果，已保留原视频，请稍后重试", 503)
    c.db.execute("begin immediate")
    row = session_user(c.db, c.token)
    editor = Context(c.db, row["id"], row["site_id"], row["role"])
    if (
        editor.uid != c.uid
        or editor.site != c.site
        or _pending(editor, body) != pending
    ):
        fail("上传信息已变更，请刷新后重试", 409)
    save(editor, f"lesson_upload:{editor.uid}", None)
    return lessons.publish(editor, video, pending["previous_id"])
