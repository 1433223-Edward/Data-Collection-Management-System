"""Opt-in enrolment, theory and on-site approval for a single DCMS site."""

import base64
import binascii
import io
import json
import re
import unicodedata
from datetime import date, datetime, time
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, StrictBool, StrictInt

from . import lessons
from .core import (
    TZ,
    Context,
    audit,
    ctx,
    fail,
    issue_session,
    now,
    one,
    password,
    public_ctx,
    rows,
    save,
    setting,
    throttle,
)
from .onboarding_bank import BANK, CORE, draw
from .people import create_user, history, person
from .training import CHECKS

router = APIRouter(prefix="/recruit")
KEY = "onboarding"
User = Annotated[Context, Depends(ctx)]
Site = Annotated[Context, Depends(public_ctx)]


class Config(BaseModel):
    # GET also carries computed metadata. Never accept it as part of the policy.
    model_config = ConfigDict(str_strip_whitespace=True, extra="ignore")
    enabled: StrictBool = False
    intro: str = Field(
        default="戴上触觉手套，按任务要求操作物料，配合摄像头记录手部动作和触觉数据。完成报名、线上培训与现场实操验收后，由领班安排参与。",
        min_length=1,
        max_length=800,
    )
    phase1_start: date = date(2026, 12, 7)
    phase1_end: date = date(2026, 12, 20)
    phase2_end: date = date(2027, 1, 31)
    version: str = Field(default="1.0", min_length=1, max_length=40)
    document: str = Field(default="", max_length=2048)
    video: str = Field(default="", max_length=2048)
    contact: str = Field(default="", max_length=300)
    qr: str = Field(default="", max_length=1_400_000)
    expires: date | None = None
    count: StrictInt = Field(default=10, ge=len(CORE), le=len(BANK))
    threshold: StrictInt = Field(default=90, ge=1, le=100)
    critical_required: StrictBool = True
    revision: StrictInt = 0
    retrain: StrictBool = False


# These three display-only dates are public. Never return the rest of the policy.
PHASE_DEFAULTS = Config().model_dump(
    mode="json", include={"phase1_start", "phase1_end", "phase2_end"}
)


def public_dates(data):
    return {key: data.get(key, default) for key, default in PHASE_DEFAULTS.items()}


def public_intro(text):
    """Keep obvious contact details out of both new and previously saved copy."""
    folded = unicodedata.normalize("NFKC", text)
    compact = re.sub(r"[\s\u200b\u200c\u200d]", "", folded)
    if re.search(
        r"https?://|www\.|[\w.+-]+@[\w.-]+\.[a-z]{2,}|"
        r"1[3-9]\d[-.]?\d{4}[-.]?\d{4}|\d{15,}|"
        r"(?:微信号?|手机|电话|QQ|群号)[:：]?[a-z0-9_-]{5,}",
        compact,
        re.IGNORECASE,
    ):
        return ""
    return text


def check_manager(c):
    if c.role not in ("admin", "lead"):
        fail("仅领班或管理员可查看入项管理", 403)


def image_data(raw):
    # Store a single, normalized image in the same site database as the policy.
    # No public path, stale file URL, image metadata or external object storage.
    prefix, _, body = raw.partition(",")
    fmt = {"data:image/png;base64": "PNG", "data:image/jpeg;base64": "JPEG"}.get(prefix)
    if not fmt:
        fail("请上传 PNG 或 JPG 二维码")
    try:
        source = base64.b64decode(body, validate=True)
        if len(source) > 1_048_576:
            fail("图片请控制在 1 MB 以内")
        with Image.open(io.BytesIO(source), formats=[fmt]) as im:
            if (
                min(im.size) < 120
                or max(im.size) > 4096
                or getattr(im, "n_frames", 1) != 1
            ):
                fail("请使用边长为 120 至 4096 像素的单张清晰图片")
            rgba = im.convert("RGBA")
            clean = Image.new("RGB", im.size, "white")
            clean.paste(rgba, mask=rgba.getchannel("A"))
            clean.thumbnail((1600, 1600))
            out = io.BytesIO()
            clean.save(out, format=fmt, quality=95)
    except (binascii.Error, OSError, Image.DecompressionBombError, ValueError):
        fail("二维码图片无法读取，请重新上传")
    if out.tell() > 1_048_576:
        fail("处理后的图片超过 1 MB，请裁剪后上传")
    return prefix + "," + base64.b64encode(out.getvalue()).decode()


def qr_info(data):
    if not data["qr"] or not data["expires"]:
        return {"qr_status": "未上传", "remaining_seconds": 0}
    end = datetime.combine(date.fromisoformat(data["expires"]), time.min, tzinfo=TZ)
    remaining = max(0, int((end - datetime.fromisoformat(now())).total_seconds()))
    status = "已过期" if not remaining else "即将到期" if remaining <= 86400 else "正常"
    return {"qr_status": status, "remaining_seconds": remaining}


@router.get("/onboarding")
def config(request: Request, c: User):
    check_manager(c)
    stored = setting(c, KEY)
    data = Config().model_dump(mode="json", exclude={"retrain"})
    data.update(stored or {})
    data.pop("round", None)
    course = lessons.current(c, stored or {})
    return dict(
        data,
        **qr_info(data),
        onboarding=bool(stored),
        checks=CHECKS,
        bank_size=len(BANK),
        internal_lesson=lessons.ready(course),
        feishu=course.get("feishu", False),
    )


@router.post("/onboarding")
def configure(body: Config, request: Request, c: User):
    check_manager(c)
    prev = setting(c, KEY, {})
    data = body.model_dump(mode="json", exclude={"retrain"})
    if not c.can("manage") and (
        c.role != "lead"
        or not prev
        or body.retrain
        or any(
            data[k] != prev[k]
            for k in ("enabled", "count", "threshold", "critical_required")
        )
    ):
        fail("仅最高管理员可启用报名或修改考核规则", 403)
    if body.revision != prev.get("revision", 0):
        fail("设置已被修改，请刷新后再保存", 409)
    if body.intro != prev.get("intro") and not public_intro(body.intro):
        fail("项目介绍对所有人可见，请删除个人联系方式、证件号码或链接。")
    # A previously opened settings page may submit without these new fields.
    for key, value in public_dates(prev).items():
        if key not in body.model_fields_set:
            data[key] = value
    if data["phase1_start"] > data["phase1_end"]:
        fail("第一期截止日不能早于开始日")
    if data["phase2_end"] <= data["phase1_end"]:
        fail("第二期截止日应晚于第一期截止日")
    internal = lessons.ready(lessons.current(c, prev))
    for field in ("video", "document"):
        if internal and field not in body.model_fields_set:
            data[field] = prev.get(field, "")
        if data[field]:
            url = HttpUrl(data[field])
            if (
                url.scheme != "https"
                or url.username
                or url.password
                or "\\" in data[field]
            ):
                fail("请使用不含账号密码的 HTTPS 链接")
            data[field] = str(url)
    if body.enabled or one(
        c,
        """select 1 from onboarding_members m join users u on u.id=m.user_id
                             where u.site_id=? limit 1""",
        (c.site,),
    ):
        if not body.contact:
            fail("请保留二维码失效后的备用联系方式")
        if not (internal or (body.document and body.video)):
            fail("请填写培训文档和视频链接")
    if body.qr and not body.expires:
        fail("请根据原图确认二维码失效日期")
    if not body.qr:
        data["expires"] = None
    if body.qr and body.qr != prev.get("qr"):
        data["qr"] = image_data(body.qr)
    name = person(c, c.uid)["name"]
    stamp = now()
    changed = any(data[k] != prev.get(k) for k in ("qr", "expires"))
    data.update(
        revision=body.revision + 1,
        updated_at=stamp,
        updated_by=name,
        qr_updated_at=stamp
        if changed and (prev or body.qr)
        else prev.get("qr_updated_at"),
        qr_updated_by=name
        if changed and (prev or body.qr)
        else prev.get("qr_updated_by"),
        round=prev.get("round", 1),
    )
    if body.retrain:
        if not prev or prev["version"] == body.version:
            fail("要求重新培训时请设置新的版本号")
        # New attempts and visits are required. Old scores, group membership,
        # staff roles and scheduling eligibility remain intact.
        data["round"] += 1
        c.db.execute(
            """update onboarding_members set visited=null where user_id in
                        (select id from users where site_id=?)""",
            (c.site,),
        )
        c.db.execute(
            """update users set status='已报名' where site_id=? and role='applicant'
                        and status not in ('暂停参与','退出') and id in (select user_id from onboarding_members)""",
            (c.site,),
        )
        audit(c, "要求重新培训", body.version)
    save(c, KEY, data)
    if prev.get("version") != data["version"]:
        lessons.reconcile_completion(c, lessons.current(c, data))
    audit(c, "入项设置", f"版本 {body.version} 修订 {data['revision']}")
    return config(request, c)


class Registration(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=2, max_length=50)
    password: str = Field(min_length=8, max_length=128)
    name: str = Field(min_length=1, max_length=40)
    contact: str = Field(min_length=1, max_length=80)
    school: str = Field(default="", max_length=80)
    availability: str = Field(default="", max_length=160)


def enroll(body, c):
    if not setting(c, KEY, {}).get("enabled"):
        fail("当前未开放新报名", 409)
    username = body.username.strip()
    if not re.fullmatch(r"[a-zA-Z0-9\u4e00-\u9fff._-]{2,50}", username):
        fail("账号请使用 2 至 50 个汉字、字母、数字、点、下划线或短横线")
    name, contact = body.name.strip(), body.contact.strip()
    if not name or not contact or not body.password.strip():
        fail("请完整填写姓名、密码和联系方式")
    if one(c, "select id from users where username=?", (username,)) or one(
        c,
        """select a.user_id from applications a join users u on a.user_id=u.id
              where u.site_id=? and a.contact=? collate nocase""",
        (c.site, contact),
    ):
        fail("账号或联系方式已登记，请登录或联系领班核实", 409)
    uid = create_user(
        c,
        {"username": username, "name": name},
        password(body.password),
        role="applicant",
        status="已报名",
    )
    c.db.execute(
        "insert into applications values(?,?,?,?,0,'','{}','')",
        (uid, contact, body.school.strip(), body.availability.strip()),
    )
    c.db.execute("insert into onboarding_members(user_id) values(?)", (uid,))
    history(Context(c.db, uid, c.site, "applicant"), uid, "已报名", "新人自助报名")
    return uid


@router.post("/register")
def register(body: Registration, request: Request, c: Site):
    throttle(c.db, request)
    uid = enroll(body, c)
    c.db.execute(
        "delete from attempts where rowid=(select max(rowid) from attempts where ip=?)",
        (request.client.host if request.client else "local",),
    )
    return issue_session(Context(c.db, uid, c.site, "applicant"))


def member(c, uid):
    row = one(
        c,
        """select u.id,u.name,u.status,u.role,m.visited,m.joined
                 from users u join onboarding_members m on m.user_id=u.id
                 where u.site_id=? and u.id=?""",
        (c.site, uid),
    )
    if (
        not row
        or row["role"] not in ("applicant", "student")
        or row["status"] in ("退出", "暂停参与")
    ):
        fail("没有此报名记录或当前不可操作", 403)
    return row


def update_status(c, uid, status):
    # Retraining never demotes staff.
    if c.db.execute(
        "update users set status=? where id=? and site_id=? and role='applicant' and status<>?",
        (status, uid, c.site, status),
    ).rowcount:
        history(c, uid, status, "新人入项")


def summary(c, uid, data):
    row = one(
        c,
        """select max(round) passed_round from onboarding_exams
                     where user_id=? and passed=1""",
        (uid,),
    )
    return {
        "passed": row["passed_round"] == data["round"],
        "needs_retraining": row["passed_round"] is not None
        and row["passed_round"] < data["round"],
    }


def present(exam, request):
    questions = []
    for q in json.loads(exam["paper"]):
        visible = {k: q[k] for k in ("id", "title", "type", "options", "critical")}
        questions.append(visible)
    return {
        "id": exam["id"],
        "questions": questions,
        "version": exam["version"],
        "threshold": exam["threshold"],
        "critical_required": bool(exam["critical_required"]),
    }


def result(exam, request):
    answers = json.loads(exam["answers"])
    wrong = []
    for q in json.loads(exam["paper"]):
        if set(q["answer"]) != set(answers[q["id"]]):
            detail = dict(q, selected=answers[q["id"]])
            detail.pop("image", None)
            wrong.append(detail)
    return {
        "id": exam["id"],
        "version": exam["version"],
        "score": exam["score"],
        "stamp": exam["stamp"],
        "threshold": exam["threshold"],
        "critical_required": bool(exam["critical_required"]),
        "passed": bool(exam["passed"]),
        "wrong": wrong,
    }


@router.get("/state")
def state(request: Request, c: User):
    user = member(c, c.uid)
    data = setting(c, KEY)
    if not data:
        fail("请联系领班检查培训配置", 409)
    out = {
        k: data[k]
        for k in (
            "version",
            "video",
            "document",
            "count",
            "threshold",
            "critical_required",
        )
    }
    out.update(
        summary(c, c.uid, data),
        **lessons.learner_state(c, data),
        name=user["name"],
        status=user["status"],
        visited=user["visited"],
        joined=bool(user["joined"]),
        pending_exam=None,
        current_exam_id=None,
        exams=[],
    )
    if out["internal_lesson"]:
        # External backup materials remain in the manager's settings only.
        out.update(video="", document="")
    for exam in rows(
        c,
        """select * from onboarding_exams where user_id=? and (stamp is not null or round=?)
                              order by id desc""",
        (c.uid, data["round"]),
    ):
        if exam["stamp"]:
            if exam["round"] == data["round"] and out["current_exam_id"] is None:
                out["current_exam_id"] = exam["id"]
            out["exams"].append(result(exam, request))
        elif not out["lesson_blocked"]:
            out["pending_exam"] = present(exam, request)
    if out["passed"]:
        qr = qr_info(data)
        out.update(
            qr,
            contact=data["contact"],
            expires=data["expires"],
            qr=data["qr"] if qr["remaining_seconds"] else "",
        )
    return out


@router.post("/visit")
def visit(request: Request, c: User):
    user = member(c, c.uid)
    if not user["visited"]:
        c.db.execute(
            "update onboarding_members set visited=? where user_id=?", (now(), c.uid)
        )
        update_status(c, c.uid, "学习中")
    return state(request, c)


class Watch(BaseModel):
    watched: StrictBool


@router.post("/exams")
def start(body: Watch, request: Request, c: User):
    user = member(c, c.uid)
    data = setting(c, KEY)
    if not user["visited"] or not body.watched:
        fail("请先访问资料并确认已完成学习")
    if summary(c, c.uid, data)["passed"]:
        fail("本次培训已通过，无需重复考试", 409)
    lessons.check_exam(c, data)
    params = (c.uid, data["round"])
    query = (
        "select * from onboarding_exams where user_id=? and round=? and stamp is null"
    )
    attempt = one(c, query, params)
    if not attempt:
        paper = draw(data["count"])
        c.db.execute(
            """insert into onboarding_exams(user_id,round,version,confirmed,threshold,critical_required,paper)
                        values(?,?,?,?,?,?,?)""",
            (
                *params,
                data["version"],
                now(),
                data["threshold"],
                data["critical_required"],
                json.dumps(paper, ensure_ascii=False),
            ),
        )
        update_status(c, c.uid, "待考试")
        attempt = one(c, query, params)
    return present(attempt, request)


@router.post("/exams/{eid}")
def submit(eid: int, body: dict[str, list[str]], request: Request, c: User):
    member(c, c.uid)
    data = setting(c, KEY)
    attempt = one(
        c, "select * from onboarding_exams where id=? and user_id=?", (eid, c.uid)
    )
    if not attempt:
        fail("未找到本人的试卷", 404)
    if attempt["round"] != data["round"]:
        fail("培训要求已更新，请重新学习", 409)
    if attempt["stamp"]:
        return state(request, c)
    lessons.check_exam(c, data)
    paper = json.loads(attempt["paper"])
    if set(body) != {q["id"] for q in paper}:
        fail("请答完所有题目后交卷")
    hits, core_ok = 0, True
    for q in paper:
        selected = body[q["id"]]
        if (
            not selected
            or len(set(selected)) != len(selected)
            or (q["type"] != "多选" and len(selected) != 1)
            or not set(selected) <= set(q["options"])
        ):
            fail("请检查漏答、重复或无效选项")
        if set(selected) == set(q["answer"]):
            hits += 1
        elif q["critical"]:
            core_ok = False
    score = round(100 * hits / len(paper), 2)
    passed = score >= attempt["threshold"] and (
        core_ok or not attempt["critical_required"]
    )
    c.db.execute(
        """update onboarding_exams set stamp=?,score=?,passed=?,answers=?
                    where id=? and stamp is null""",
        (now(), score, passed, json.dumps(body, ensure_ascii=False), eid),
    )
    update_status(c, c.uid, "已通过" if passed else "未通过")
    return state(request, c)


@router.get("/roster")
def roster(c: User):
    check_manager(c)
    data = setting(c, KEY)
    if not data:
        return []
    members = rows(
        c,
        """select u.id,u.username,u.name,u.status,u.created,a.contact,a.school,a.availability,
                 m.visited, m.joined is not null joined, coalesce(e.version,:version) version, e.score,e.stamp,
                 coalesce(stats.exam_count,0) exam_count, coalesce(stats.passed_round=:round,0) passed,
                 coalesce(stats.passed_round<:round,0) needs_retraining
                 from users u join onboarding_members m on m.user_id=u.id join applications a on a.user_id=u.id
                 left join (select user_id,count(*) filter (where round=:round) exam_count,
                         max(id) filter (where round=:round) latest,
                         max(case when passed then round end) passed_round from onboarding_exams
                         where stamp is not null group by user_id) stats on stats.user_id=u.id
                 left join onboarding_exams e on e.id=stats.latest
                 where u.site_id=:site order by u.id desc""",
        {"version": data["version"], "round": data["round"], "site": c.site},
    )
    return lessons.add_roster(c, data, members)


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["确认入群", "安排实操", "实操通过"]
    checks: list[str] = Field(default_factory=list, max_length=len(CHECKS))


@router.post("/roster/{uid}")
def review(uid: int, body: Review, c: User):
    check_manager(c)
    user = member(c, uid)
    if not summary(c, uid, setting(c, KEY))["passed"]:
        fail("请先完成当前要求的线上考核", 409)
    if body.action == "确认入群":
        c.db.execute(
            "update onboarding_members set joined=?,joined_by=? where user_id=? and joined is null",
            (now(), c.uid, uid),
        )
    elif body.action == "安排实操":
        if user["status"] != "已通过":
            fail("请核对当前实操状态", 409)
        update_status(c, uid, "待实操")
    else:
        if not c.can("manage"):
            fail("须由最高管理员核验身份并开通", 403)
        if user["status"] != "待实操" or user["role"] != "applicant":
            fail("请先安排现场实操", 409)
        if set(body.checks) != set(CHECKS):
            fail("请逐项核验并确认所有实操要求")
        c.db.execute(
            "insert into practical values(null,?,?,?,?,1,?)",
            (
                uid,
                c.uid,
                now(),
                json.dumps(dict.fromkeys(CHECKS, True), ensure_ascii=False),
                "入项实操验收",
            ),
        )
        c.db.execute(
            "update users set role='student',status='正式采集',qualified=1 where id=?",
            (uid,),
        )
        history(c, uid, "正式采集", "管理员核验身份与实操后开通")
    audit(c, body.action, uid)
    return {"ok": True}
