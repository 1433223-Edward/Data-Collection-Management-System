"""Private training material and progress, independent of exam and staff status."""

import json
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt

from . import media_store, course_library
from .core import Context, audit, ctx, fail, now, one, require, rows, save, setting
from .lesson_content import CHAPTERS, SECTIONS

router = APIRouter(prefix="/recruit/lesson")
User = Annotated[Context, Depends(ctx)]
KEY = "lesson"
LIBRARY_KEY = "lesson_library2"
DEFAULT = {
    "title": "【演示】星桥图书馆入门",
    "description": "虚构的图书馆课程示例，仅用于验证学习与测验流程。",
    "resource_id": "v1",
    "name": "training.mp4",
    "size": 26_662_845,
    "duration": 357.867,
    "chapters": CHAPTERS,
    "sections": SECTIONS,
    "threshold": 90,
    "required": False,
    "revision": 0,
}

Title = Annotated[str, Field(min_length=1, max_length=80)]
Seconds = Annotated[float, Field(strict=True, allow_inf_nan=False, ge=0, le=3601)]
ResourceId = Annotated[str, Field(pattern=r"^(?:v1|library2|[0-9a-f]{32})$")]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Video(Input):
    resource_id: ResourceId
    duration: Seconds = Field(ge=1, le=3600)
    size: StrictInt = Field(ge=32, le=200 * 1024**2)
    name: str = Field(
        min_length=5, max_length=120, pattern=r"(?i)^[^/\\\x00-\x1f]+\.mp4$"
    )


class Chapter(Input):
    seconds: Seconds
    title: Title


class Section(Input):
    title: Title
    body: str = Field(min_length=1, max_length=2000)


class Edit(Input):
    revision: StrictInt
    backup_url: str | None = Field(default=None, max_length=2048)
    title: Title
    description: str = Field(min_length=1, max_length=500)
    chapters: list[Chapter] = Field(min_length=1, max_length=32)
    sections: list[Section] = Field(min_length=1, max_length=32)
    threshold: StrictInt = Field(ge=1, le=100)
    required: StrictBool


class Restore(Input):
    revision: StrictInt
    resource_id: ResourceId


class Sync(Input):
    resource_id: ResourceId
    version: str = Field(min_length=1, max_length=40)
    round: StrictInt = Field(ge=1)
    position: Seconds
    intervals: list[tuple[Seconds, Seconds]] = Field(max_length=256)
    read: StrictBool = False


def current(c, policy=None):
    if policy is None:
        # The rest of the onboarding policy includes a potentially large, gated
        # QR image. Progress updates need only this pair of identifiers.
        policy = (
            one(
                c,
                """select json_extract(value,'$.version') version, json_extract(value,'$.round') round
               from settings where site_id=? and key='onboarding'""",
                (c.site,),
            )
            or {}
        )
    if course_library.active():
        data = course_library.course(50_696_571)
        data.update(setting(c, LIBRARY_KEY, {}))
        data["backup_url"] = course_library.backup(data.get("backup_url"))
        if course_library.feishu():
            data.update(feishu=True, required=False)
            course_library.bind_chapters(data)
    else:
        data = setting(c, KEY, DEFAULT)
    return dict(
        data,
        version=policy.get("version", "1.0"),
        round=policy.get("round", 1),
    )


def ready(data):
    if data.get("feishu"):
        return bool(data["backup_url"])
    return media_store.ready(data["resource_id"])


def ensure_ready(data):
    if not ready(data):
        fail("培训视频暂时无法访问，请稍后重试或联系领班", 503)


def video(data):
    # Keep storage paths, credentials and signed URLs out of course metadata.
    return {key: data[key] for key in Video.model_fields}


def authorize(c):
    from .onboarding import member

    if c.role not in ("admin", "lead"):
        member(c, c.uid)
        return True
    return False


def playable(c):
    authorize(c)
    data = current(c)
    ensure_ready(data)
    if data.get("feishu"):
        fail("视频已移至飞书，请刷新后打开课程目录", 409)
    return video(data)


def require_editor(c):
    require(c, "manage")
    if course_library.active():
        fail("分段课程不支持用单个视频覆盖", 409)
    return playable(c)


def scope(c, data):
    return c.site, data["version"], data["round"], data["resource_id"]


SCOPE = "site_id=? and version=? and round=? and resource_id=?"


def record(c, data):
    return one(
        c,
        f"select * from lesson_progress where {SCOPE} and user_id=?",
        (*scope(c, data), c.uid),
    )


def progress(row, *, detail=True):
    row = row or {}
    result = {
        "position": row.get("position", 0),
        "coverage": row.get("coverage", 0),
        "started": bool(row.get("last_watched_at")),
        "last_watched_at": row.get("last_watched_at"),
        "completed": bool(row.get("completed_at")),
        "completed_at": row.get("completed_at"),
        "read": bool(row.get("read_at")),
        "read_at": row.get("read_at"),
    }
    if detail:
        result["intervals"] = json.loads(row.get("intervals", "[]"))
    return result


def learner_state(c, policy):
    data = current(c, policy)
    enabled = ready(data)
    status = progress(record(c, data)) if enabled else None
    return {
        "internal_lesson": enabled,
        "progress": status,
        "lesson_required": data["required"],
        "feishu": data.get("feishu", False),
        "lesson_threshold": data["threshold"],
        **({"backup_url": data["backup_url"]} if "clips" in data else {}),
        "lesson_blocked": data["required"]
        and not (status and status["completed"] and status["read"]),
    }


def check_exam(c, policy):
    # An unavailable store must not silently disable an enforced policy.
    data = current(c, policy)
    if data["required"]:
        ensure_ready(data)
        row = record(c, data)
        if not row or not (row["completed_at"] and row["read_at"]):
            fail(f"请先看完至少 {data['threshold']}% 的视频并确认已阅读培训要点", 409)


def add_roster(c, policy, members):
    data = current(c, policy)
    enabled = ready(data)
    saved = {}
    if enabled:
        saved = {
            row["user_id"]: row
            for row in rows(
                c,
                f"""select user_id,position,coverage,last_watched_at,completed_at,read_at
                    from lesson_progress where {SCOPE}""",
                scope(c, data),
            )
        }
    for item in members:
        item["internal_lesson"] = enabled
        item["feishu"] = data.get("feishu", False)
        item["progress"] = (
            progress(saved.get(item["id"]), detail=False) if enabled else None
        )
    return members


@router.get("")
def lesson(c: User):
    from .onboarding import summary

    learner = authorize(c)
    data = current(c)
    ensure_ready(data)
    exam = None
    if learner:
        # Never expose the uploaded origin filename to candidates. A manager
        # can still see it in the protected video settings and history.
        data.pop("name", None)
        exam = summary(c, c.uid, data)
        latest = one(
            c,
            """select stamp from onboarding_exams where user_id=? and round=?
               order by id desc limit 1""",
            (c.uid, data["round"]),
        )
        if exam["passed"]:
            exam["status"] = "已通过"
        elif latest:
            exam["status"] = "未通过" if latest["stamp"] else "待交卷"
        else:
            exam["status"] = "待重新培训" if exam["needs_retraining"] else "未开始"
    return dict(
        data,
        allowed=True,
        learner=learner,
        progress=progress(record(c, data) if learner else None),
        exam=exam,
    )


def merge(previous, body, duration):
    # Round to milliseconds so a fractional final frame can count at 100%.
    # The browser sends played ranges only. A seek updates the resume position
    # but the gap before that position is never added to the watched ranges.
    def normalize(seconds):
        if seconds > duration + 0.25:
            fail("播放位置超出视频时长")
        return min(round(seconds, 3), duration)

    ranges = list(previous)
    for start, end in body.intervals:
        if end <= start or start >= duration:
            fail("观看区间无效，请重新加载视频")
        left, right = normalize(start), normalize(end)
        if left < right:
            ranges.append([left, right])
    result = []
    for left, right in sorted(ranges):
        if result and left <= result[-1][1]:
            result[-1][1] = max(result[-1][1], right)
        else:
            result.append([left, right])
    if len(result) > 1024:
        fail("跳转次数过多，请连续观看一段后再保存")
    covered = sum(round((end - start) * 1000) for start, end in result)
    # Truncate instead of rounding 89.999% up to a 90% pass.
    coverage = min(100, covered * 10_000 // round(duration * 1000) / 100)
    return normalize(body.position), result, coverage


@router.post("/progress")
def sync(body: Sync, c: User):
    from .onboarding import member

    member(c, c.uid)
    data = current(c)
    ensure_ready(data)
    if any(data[k] != getattr(body, k) for k in ("version", "round", "resource_id")):
        fail("培训资料已更新，请刷新后继续学习", 409)
    old = progress(record(c, data))
    if data.get("feishu"):
        if body.intervals:
            fail("视频已移至飞书，请刷新后继续学习", 409)
        # Confirm reading only. Keep the last in-app playhead and coverage intact.
        body = body.model_copy(update={"position": old["position"]})
    position, intervals, coverage = merge(old["intervals"], body, data["duration"])
    stamp = now()
    watched = stamp if body.intervals and intervals else old["last_watched_at"]
    read = old["read_at"] or (stamp if body.read else None)
    completed = old["completed_at"] or (
        stamp if coverage >= data["threshold"] else None
    )
    if (position, intervals, read, watched) == (
        old["position"],
        old["intervals"],
        old["read_at"],
        old["last_watched_at"],
    ):
        return old
    # dbctx starts BEGIN IMMEDIATE for POSTs, serializing read/merge/write
    # across tabs without needing a per-user lock in the application.
    c.db.execute(
        """insert into lesson_progress
           (site_id,version,round,resource_id,user_id,duration,position,intervals,
            coverage,last_watched_at,completed_at,read_at) values(?,?,?,?,?,?,?,?,?,?,?,?)
           on conflict(site_id,version,round,resource_id,user_id) do update set
            position=excluded.position, intervals=excluded.intervals,
            coverage=excluded.coverage, last_watched_at=excluded.last_watched_at,
            completed_at=excluded.completed_at, read_at=excluded.read_at""",
        (
            *scope(c, data),
            c.uid,
            data["duration"],
            position,
            json.dumps(intervals, separators=(",", ":")),
            coverage,
            watched,
            completed,
            read,
        ),
    )
    return progress(record(c, data))


@router.get("/settings")
def settings(c: User):
    from .onboarding import check_manager

    check_manager(c)
    data = current(c)
    data.setdefault("backup_url", "")
    history = rows(
        c,
        """select resource_id, archived_at, json_extract(snapshot,'$.name') name,
           json_extract(snapshot,'$.size') size, json_extract(snapshot,'$.duration') duration
           from lesson_versions where site_id=? and resource_id<>? order by archived_at desc""",
        (c.site, data["resource_id"]),
    )
    return dict(
        data,
        history=[] if "clips" in data else history,
        internal_lesson=ready(data),
        upload_enabled="clips" not in data
        and c.can("manage")
        and media_store.upload_enabled(),
    )


def reconcile_completion(c, data):
    # Apply a changed threshold to saved ranges immediately, including on
    # restoration. Neither passed exams nor onboarding qualifications change.
    c.db.execute(
        f"""update lesson_progress set completed_at=
           case when coverage>=? then coalesce(completed_at,?) end
           where {SCOPE} and (coverage>=?)<>(completed_at is not null)""",
        (data["threshold"], now(), *scope(c, data), data["threshold"]),
    )


def commit(c, data, action):
    data["revision"] += 1
    save(c, KEY, {k: v for k, v in data.items() if k not in ("round", "version")})
    reconcile_completion(c, data)
    audit(c, action, f"{data['resource_id']} 修订 {data['revision']}")
    return settings(c)


@router.post("/settings")
def edit(body: Edit, c: User):
    from .onboarding import check_manager, public_intro

    check_manager(c)
    data = current(c)
    if not c.can("manage") and (
        c.role != "lead"
        or body.threshold != data["threshold"]
        or body.required != data["required"]
    ):
        fail("仅最高管理员可修改学习完成条件", 403)
    if body.revision != data["revision"]:
        fail("设置已被修改，请刷新后再保存", 409)
    if body.required:
        ensure_ready(data)
    if "clips" in data:
        if not c.can("manage"):
            fail("仅最高管理员可修改学习完成条件", 403)
        link = data["backup_url"] if body.backup_url is None else body.backup_url
        if data.get("feishu") and (
            not link or body.required or body.threshold != data["threshold"]
        ):
            fail("请保留飞书课程地址。飞书无法回传播放比例，不能设置观看比例要求")
        if link and not course_library.backup(link):
            fail("请填写飞书文档或文件夹的 HTTPS 分享链接")
        values = dict(
            revision=body.revision + 1,
            threshold=body.threshold,
            required=body.required,
            backup_url=link,
        )
        save(c, LIBRARY_KEY, values)
        if not data.get("feishu"):
            reconcile_completion(c, {**data, **values})
        audit(c, "更新飞书课程地址" if data.get("feishu") else "修改分段课程完成条件")
        return settings(c)
    previous = -1
    for chapter in body.chapters:
        if not previous < chapter.seconds < data["duration"]:
            fail("章节时间须依次递增，且小于视频总时长")
        previous = chapter.seconds
    texts = [body.title, body.description, *(x.title for x in body.chapters)]
    texts.extend(value for x in body.sections for value in (x.title, x.body))
    if any(not public_intro(text) for text in texts):
        fail("培训文字中请勿包含个人联系方式、证件号码或链接")
    data.update(body.model_dump(exclude={"backup_url"}))
    return commit(c, data, "修改站内培训")


def switch(c, data, replacement, action):
    snapshot = dict(
        video(data),
        chapters=data["chapters"],
        sections=data["sections"],
        title=data["title"],
        description=data["description"],
    )
    c.db.execute(
        """insert into lesson_versions values(?,?,?,?)
           on conflict(site_id,resource_id) do update set
           snapshot=excluded.snapshot, archived_at=excluded.archived_at""",
        (c.site, data["resource_id"], json.dumps(snapshot, ensure_ascii=False), now()),
    )
    data.update(replacement)
    return commit(c, data, action)


def publish(c, resource, previous_id):
    """Called only after the storage service verifies the uploaded MP4."""
    require(c, "manage")
    data = current(c)
    if data["resource_id"] != previous_id:
        fail("当前视频已更换，请刷新后重新上传", 409)
    replacement = Video.model_validate(resource).model_dump()
    rid = replacement["resource_id"]
    if rid == previous_id or one(
        c,
        "select 1 from lesson_versions where site_id=? and resource_id=?",
        (c.site, rid),
    ):
        fail("请使用新的培训视频版本", 409)
    ensure_ready(replacement)
    replacement["duration"] = round(replacement["duration"], 3)
    replacement["chapters"] = [{"seconds": 0, "title": "完整示范"}]
    return switch(c, data, replacement, "发布培训视频")


@router.post("/restore")
def restore(body: Restore, c: User):
    if course_library.active():
        fail("分段课程不支持恢复单片版本", 409)
    from .media_api import session_user

    require(c, "manage")
    data = current(c)
    if data["revision"] != body.revision or data["resource_id"] == body.resource_id:
        fail("培训视频已变更，请刷新", 409)
    row = one(
        c,
        "select snapshot from lesson_versions where site_id=? and resource_id=?",
        (c.site, body.resource_id),
    )
    if not row:
        fail("此视频不在本站历史记录中", 404)
    replacement = json.loads(row["snapshot"])
    ensure_ready(replacement)
    # Release SQLite's write transaction during the remote object check.
    c.db.commit()
    if not media_store.exists(video(replacement)):
        fail("未能核实历史视频，已保留当前版本，请稍后重试", 503)
    c.db.execute("begin immediate")
    row = session_user(c.db, c.token)
    editor = Context(c.db, row["id"], row["site_id"], row["role"])
    require(editor, "manage")
    if editor.uid != c.uid or editor.site != c.site:
        fail("账号已变更，请重新登录", 403)
    active = current(editor)
    if active["revision"] != body.revision:
        fail("培训视频已变更，请刷新", 409)
    return switch(editor, active, replacement, "恢复培训视频")
