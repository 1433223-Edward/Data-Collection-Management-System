"""XData workbench for loopback or the deployed site's own HTTPS origin."""

import os, threading, time
from dataclasses import dataclass, field
from fastapi import APIRouter, Depends, Request, Response, HTTPException
from pydantic import BaseModel, Field, SecretStr
from .core import ctx, require, setting, fail, rows, audit
from .xdata import upstream, window, Window, scope, COLUMNS, JOIN, find, payload, safe
from .xdata_archive import archive, persist
from .xdata_client import Client, STAGING, Problem, REPORTS, valid_id, check
from .xdata_check import fetch, export, diff

router = APIRouter(prefix="/cloud")
TTL = 30 * 60
lock = threading.RLock()
sessions = {}


@dataclass
class Grant:
    cookie: str = field(repr=False)
    deadline: float = 0
    timer: threading.Timer | None = None


def config(scene=None):
    return dict(mode="live", scene=scene, source=STAGING)


def local(request: Request, c=Depends(ctx)):
    require(c, "xdata")
    scene = setting(c, "cloud_scene")
    origin = request.headers.get("origin")
    domain = os.getenv("RAILWAY_PUBLIC_DOMAIN", "").lower()
    if domain:
        # Railway terminates TLS before forwarding to the application.
        secure = request.headers.get("x-forwarded-proto", request.url.scheme) == "https"
        if not scene or request.url.hostname != domain or not secure:
            fail("请使用本站 HTTPS 地址访问云平台", 403)
        if (origin is not None or request.method != "GET") and origin != f"https://{domain}":
            fail("请从本站 DCMS 页面操作", 403)
    else:
        if not (scene or setting(c, "demo", False)) or request.url.hostname not in (
            "127.0.0.1", "localhost", "::1",
        ):
            fail("该入口仅供本机演示环境使用", 403)
        if origin and origin != str(request.base_url).rstrip("/"):
            fail("请从本机 DCMS 页面操作", 403)
    return c


def revoke(grant):
    try:
        api = Client(config())
        api.shared = None
        api.http.cookies.set("xdata_session", grant.cookie, path="/api/v1")
        api.__exit__(None, None, None)
    except (Problem, ValueError):
        pass


def disconnect(key, expected=None):
    with lock:
        g = sessions.get(key)
        if not g or expected is not None and expected is not g:
            return
        sessions.pop(key)
        if g.timer:
            g.timer.cancel()
    threading.Thread(target=revoke, args=(g,), daemon=True).start()


def remember(key, g):
    with lock:
        if g.timer:
            g.timer.cancel()
        g.deadline = time.monotonic() + TTL

        def expire():
            with lock:
                # Only the most recent timer may revoke the session. Timed waits
                # on Windows can wake slightly before the monotonic deadline.
                if g.timer is threading.current_thread():
                    disconnect(key, g)

        g.timer = threading.Timer(TTL, expire)
        g.timer.daemon = True
        sessions[key] = g
        g.timer.start()


def authorized(c, scene, operation):
    bound = setting(c, "cloud_scene")
    if bound and scene and scene != bound:
        fail("当前工作库未关联此场景", 403)
    if scene is not None and not valid_id(scene):
        fail("场景 ID 无效")
    with lock:
        g = sessions.get(c.token)
        if not g or g.deadline <= time.monotonic():
            disconnect(c.token, g)
            fail("请重新登录 XData", 428)

    def factory(cfg):
        api = Client(cfg, choose_scene=lambda items: items[0]["scene_id"])
        api.shared = g.cookie
        return api

    try:
        result, api = upstream(c, config(scene or bound), operation, factory=factory)
    except HTTPException as e:
        if any(
            k in str(e.detail)
            for k in ("HTTP 401", "HTTP 403", "权限", "授权场景", "激活", "没有可读取")
        ):
            disconnect(c.token, g)
            fail("云端会话失效或授权有变，请重新登录 XData", 428)
        raise
    with lock:
        if sessions.get(c.token) is not g:
            fail("云端会话已切换，请刷新", 428)
        remember(c.token, g)
    return result


class Login(BaseModel):
    username: str = Field(min_length=1, max_length=256)
    password: SecretStr = Field(min_length=1, max_length=1024)


@router.post("/login")
def login(body: Login, c=Depends(local)):
    if not body.username.strip():
        fail("请填写账号")

    def factory(cfg):
        return Client(
            cfg,
            credentials=dict(
                username=body.username.strip(),
                password=body.password.get_secret_value(),
            ),
            choose_scene=lambda items: items[0]["scene_id"],
        )

    grant = None

    def claim(api):
        nonlocal grant
        cookie = api.http.cookies.get("xdata_session")
        check(cookie, "上游未返回有效会话")
        api.shared = cookie
        api.credentials = None
        grant = Grant(cookie)
        return grant

    try:
        grant, api = upstream(
            c, config(setting(c, "cloud_scene")), claim, factory=factory
        )
    except Exception:
        # The local session may have been revoked while the cloud login was in flight.
        if grant:
            revoke(grant)
        raise
    with lock:
        disconnect(c.token)
        remember(c.token, grant)
    audit(c, "登录 XData 预发布")
    return dict(scenes=visible(c, api.scenes))


def visible(c, scenes):
    scene = setting(c, "cloud_scene")
    return [s for s in scenes if s["id"] == scene] if scene else scenes


@router.post("/logout")
def logout(c=Depends(local)):
    disconnect(c.token)
    return {"ok": True}


@router.get("/status")
def status(c=Depends(local)):
    with lock:
        if c.token not in sessions:
            return dict(scenes=[])
    return dict(scenes=visible(c, authorized(c, None, lambda api: api.scenes)))


@router.get("/{scene}/history")
def history(scene: str, c=Depends(local)):
    authorized(c, scene, lambda api: None)
    with archive(scene) as a:
        if not a:
            return []
        return rows(
            a,
            "select " + COLUMNS + JOIN + "order by b.id desc limit 100",
            scope(a, config(scene)),
        )


@router.get("/{scene}/batch/{bid}")
def detail(scene: str, bid: int, c=Depends(local)):
    authorized(c, scene, lambda api: None)
    with archive(scene) as a:
        if not a:
            fail("没有本地快照", 404)
        cfg = config(scene)
        b = find(a, cfg, bid)
        data = payload(b)
        if setting(c, "field_roster"):
            from .field_roster import matches, directory
            from .xdata_check import UP, PASS

            from .newcomers import Newcomers, permitted

            members = directory(c)
            allowed = matches(data["reports"]["collectors"], members)
            extra = {}
            if (permitted(c) and b["basis"] == "captured"
                    and b["status"] == "已对账" and not b["error"]):
                newcomers = Newcomers(c, members)
                newcomers.collect(data, None)
                extra["newcomers"] = newcomers.result()
            items = [
                r for r in data["split"] if r["contribution"]["identity_id"] in allowed
            ]

            def hours(k):
                if all(r[k] is not None for r in items):
                    return sum(r[k] for r in items) / 3600000

            return dict(
                fieldSite=setting(c, "field_roster")["site"],
                uploaded=hours(UP),
                strict=hours(PASS),
                people=len({r["contribution"]["identity_id"] for r in items}),
                pending=sum(r["uploaded_count"] - r["screened_count"] for r in items),
                **extra,
            )
        data["pages"] = rows(
            a,
            "select seq,path,params,digest from xdata_pages where batch_id=? order by seq",
            (bid,),
        )
        data["changes"] = (
            diff(payload(find(a, cfg, b["previous"])), data) if b["previous"] else []
        )
        return safe(data)


def params_for(q, limit):
    if not 0 <= (q.end - q.start).days < limit:
        fail(f"请选择 1 至 {limit} 天")
    return window(q.start.isoformat(), q.end.isoformat(), q.basis, q.cutoff)


@router.post("/{scene}/sync")
def sync(scene: str, q: Window, c=Depends(local)):
    params = params_for(q, 31)
    data, logs = authorized(c, scene, lambda api: (fetch(api, params), api.logs))
    try:
        result = persist(scene, params, data, logs)
    except Problem as exc:
        fail(str(exc), 502)
    audit(c, "预发布数据拉取", f"{scene}/{result['id']}")
    return result


class Download(Window):
    kind: str
    daily: bool = False
    batch: int | None = None


@router.post("/{scene}/export")
def download(scene: str, q: Download, c=Depends(local)):
    if setting(c, "cloud_scene"):
        fail("请在 XData 平台导出原表", 403)
    if q.kind not in REPORTS:
        fail("未知报表")
    params = params_for(q, 3660)

    def run(api):
        if q.batch is not None:
            with archive(scene) as a:
                if not a:
                    fail("没有本地快照", 404)
                b = find(a, config(scene), q.batch)
                if (
                    not b["start"]
                    <= params["date_from"]
                    <= params["date_to"]
                    <= b["end"]
                    or q.basis != b["basis"]
                ):
                    fail("导出范围须在所选批次内")
                params["as_of"] = b["cutoff"]
        return export(api, q.kind, params, q.daily)

    name, content = authorized(c, scene, run)
    audit(c, "预发布报表导出", f"{scene}/{name}/{q.batch or 'latest'}")
    return Response(
        content,
        media_type="application/zip" if q.daily else "text/csv",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )
