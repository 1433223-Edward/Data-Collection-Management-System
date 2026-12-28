"""Public orientation and a site-specific, administrator-managed contact gate."""

import base64
import binascii
import hmac
import io
import secrets
import time
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, StrictInt

from .core import ctx, fail, public_ctx, save, setting, today
from .onboarding import public_dates, public_intro
from .pay import simulate

router = APIRouter(prefix="/recruit")
KEY = "recruitment"
Text = Annotated[str, Field(min_length=1, max_length=160)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Question(Input):
    prompt: Text
    choices: list[Text] = Field(min_length=2, max_length=4)
    answer: StrictInt


class Config(Input):
    enabled: bool = False
    intro: str = Field(
        default="在指定场地，按任务说明完成日常操作，记录触觉数据。入组后可申请未来一周的班次，领班确认后再到场。",
        min_length=1,
        max_length=800,
    )
    video: str = Field(default="", max_length=2048)
    contact: str = Field(default="", max_length=300)
    qr: str = Field(default="", max_length=1_500_000)
    expires: date | None = None
    questions: list[Question] = Field(min_length=1, max_length=8)


def defaults():
    return Config(
        questions=[
            Question(
                prompt="提交选班意愿后，需要等领班确认再到场。",
                choices=["正确", "错误"],
                answer=0,
            ),
            Question(
                prompt="数据还在审核中，页面显示的试算工资就是最终工资。",
                choices=["正确", "错误"],
                answer=1,
            ),
            Question(
                prompt="不清楚任务要求时，你会怎么做？",
                choices=["请领班说明后再开始", "先自行猜测并录制"],
                answer=0,
            ),
        ]
    ).model_dump(mode="json")


def config(c):
    return setting(c, KEY, defaults())


def contact_info(data):
    valid = not data["expires"] or data["expires"] >= today()
    return dict(
        contact=data["contact"],
        qr=data["qr"] if valid else "",
        expires=data["expires"] if valid else None,
    )


def available(data):
    info = contact_info(data)
    return bool(data["enabled"] and data["video"] and (info["qr"] or info["contact"]))


def clean_image(value):
    prefix, _, body = value.partition(",")
    if prefix not in {"data:image/png;base64", "data:image/jpeg;base64"}:
        fail("二维码请使用 PNG 或 JPG 图片")
    try:
        with Image.open(
            io.BytesIO(base64.b64decode(body, validate=True)), formats=["PNG", "JPEG"]
        ) as source:
            if max(source.size) > 4096:
                fail("请将二维码缩小到 4096 像素以内")
            source.thumbnail((1000, 1000))
            out = io.BytesIO()
            source.convert("RGB").save(out, format="JPEG", quality=95)
    except (binascii.Error, OSError, Image.DecompressionBombError, ValueError):
        fail("二维码图片无法读取")
    if out.tell() > 1_000_000:
        fail("请裁剪图片，仅保留二维码")
    return "data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode()


@router.get("/config")
def view_config(c=Depends(ctx)):
    if c.role != "admin":
        fail("仅系统管理员可查看招募设置", 403)
    return config(c)


@router.post("/config")
def configure(body: Config, c=Depends(ctx)):
    if c.role != "admin" or not c.can("manage"):
        fail("仅主管理账号可修改招募设置", 403)
    if setting(c, "onboarding"):
        fail("已切换到新人入项培训，请刷新后维护", 409)
    data = body.model_dump(mode="json")
    if body.video:
        url = HttpUrl(body.video)
        if url.scheme != "https" or url.username or url.password or "\\" in body.video:
            fail("请使用不含账号密码的 HTTPS 视频链接")
        data["video"] = str(url)
    for q in body.questions:
        if len(set(q.choices)) != len(q.choices) or not 0 <= q.answer < len(q.choices):
            fail("请检查重复选项和正确答案")
    if body.qr and body.qr != config(c)["qr"]:
        data["qr"] = clean_image(body.qr)
    if body.enabled and not available(data):
        fail("开放报名需提供培训链接，以及领班联系方式或有效二维码")
    save(c, KEY, data)
    # Rotate on every update so stale questions cannot unlock a new contact.
    save(c, KEY + "_secret", secrets.token_hex(32))
    return data


@router.get("")
def introduction(c=Depends(public_ctx)):
    onboarding = setting(c, "onboarding")
    data = onboarding or config(c)
    example = dict(kind="中班", uploaded=3, rate=70)
    return dict(
        intro=public_intro(data["intro"]) or "现场按任务示范采集手部动作和受力信息。",
        available=data["enabled"] if onboarding else available(data),
        **({"onboarding": True, **public_dates(data)} if onboarding else {}),
        examples=[
            simulate({**example, "holiday": holiday}, c) for holiday in (False, True)
        ],
    )


class Ticket(Input):
    token: str = Field(min_length=1, max_length=128)


class Watch(Ticket):
    watched: bool


class Submission(Ticket):
    answers: list[StrictInt] = Field(min_length=1, max_length=8)


def stage(c, name, supplied=None):
    if setting(c, "onboarding"):
        fail("本场地已改为报名后登录学习，请刷新页面", 409)
    data = config(c)
    key = setting(c, KEY + "_secret")
    if not key or not available(data):
        fail("报名暂未开放，请稍后再试", 409)
    timestamp = str(int(time.time())) if supplied is None else supplied.split(".")[0]
    msg = f"{c.site}:{name}:{timestamp}".encode()
    expected = timestamp + "." + hmac.digest(key.encode(), msg, "sha256").hex()
    if supplied is not None and (
        not hmac.compare_digest(expected.encode(), supplied.encode())
        or not 0 <= time.time() - int(timestamp) <= 7200
    ):
        fail("培训内容有更新或本次学习已过期，请重新开始", 409)
    return data, expected


@router.post("/start")
def start(c=Depends(public_ctx)):
    data, token = stage(c, "video")
    return dict(video=data["video"], token=token)


@router.post("/questions")
def questions(body: Watch, c=Depends(public_ctx)):
    if not body.watched:
        fail("请先看完培训视频")
    stage(c, "video", body.token)
    data, token = stage(c, "quiz")
    return dict(
        token=token,
        questions=[
            dict(prompt=q["prompt"], choices=q["choices"]) for q in data["questions"]
        ],
    )


@router.post("/quiz")
def submit(body: Submission, c=Depends(public_ctx)):
    data, _ = stage(c, "quiz", body.token)
    answers = [q["answer"] for q in data["questions"]]
    if body.answers != answers:
        return dict(passed=False)
    return dict(passed=True, **contact_info(data))
