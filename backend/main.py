import asyncio, os, sqlite3, io, qrcode
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from fastapi.responses import JSONResponse, Response
from fastapi.exceptions import RequestValidationError
from . import core, people, training, ops, pay, plan, insights, xdata, cloud
from .bootstrap import initialize
from . import field, workbench, recruit, downtime, equipment, onboarding
from . import lessons, media_api, media_store


@asynccontextmanager
async def lifespan(app):
    if os.getenv("DCMS_DEMO") == "1":
        if os.getenv("RAILWAY_ENVIRONMENT_ID"):
            raise RuntimeError("线上服务禁止启动演示账号")
        os.environ.setdefault("DCMS_DB", "data/demo.db")
    initialize(os.getenv("DCMS_DEMO") == "1")
    app.state.lesson_writers = asyncio.Semaphore(6)
    task = asyncio.create_task(insights.scheduler())
    try:
        yield
    finally:
        task.cancel()


app = FastAPI(title="DCMS · 运营管理", version="1.0", lifespan=lifespan)


class LessonWriteQueue:
    """Bound SQLite contenders before they occupy FastAPI's sync worker pool."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if (
            scope["type"] == "http"
            and scope["method"] == "POST"
            and scope["path"].startswith("/api/v1/recruit/lesson/")
            and hasattr(scope["app"].state, "lesson_writers")
        ):
            async with scope["app"].state.lesson_writers:
                await self.app(scope, receive, send)
        else:
            await self.app(scope, receive, send)


app.add_middleware(LessonWriteQueue)

for module in (
    core,
    people,
    training,
    plan,
    ops,
    pay,
    insights,
    xdata,
    cloud,
    field,
    workbench,
    recruit,
    onboarding,
    lessons,
    media_api,
    downtime,
    equipment,
):
    app.include_router(
        module.router, prefix="/api/v1", tags=[module.__name__.split(".")[-1]]
    )


@app.exception_handler(sqlite3.IntegrityError)
async def integrity(request, exc):
    return JSONResponse({"detail": "记录已存在或关联数据冲突，请检查后再提交"}, 409)


async def invalid(request, exc):
    return JSONResponse({"detail": "字段缺失或格式有误，请检查输入"}, 422)


for error in (RequestValidationError, ValueError, KeyError, TypeError):
    app.add_exception_handler(error, invalid)


@app.middleware("http")
async def headers(request: Request, call_next):
    if int(request.headers.get("content-length", 0)) > 68 * 1024**2:
        return JSONResponse({"detail": "请求超过限制"}, 413)
    res = await call_next(request)
    res.headers["X-Content-Type-Options"] = "nosniff"
    res.headers["X-Frame-Options"] = "DENY"
    res.headers["Referrer-Policy"] = "no-referrer"
    res.headers["Cache-Control"] = "no-store"
    if request.url.path in ("/", "/index.html"):
        origin = media_store.bucket_origin()
        res.headers["Content-Security-Policy"] = (
            "default-src 'self'; object-src 'none'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob: https:; media-src 'self' https: blob:"
            "; connect-src 'self'" + (" " + origin if origin else "")
        )
    return res


@app.get("/api/v1/qr")
def qr(text: str):
    if len(text) > 600:
        core.fail("链接过长")
    out = io.BytesIO()
    qrcode.make(text).save(out, format="PNG")
    return Response(out.getvalue(), media_type="image/png")


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return Response(status_code=204)


app.mount("/", StaticFiles(directory=core.ROOT.parent / "frontend", html=True))
