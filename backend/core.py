import hashlib, hmac, json, os, secrets, sqlite3, time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from fastapi import HTTPException, Request, Depends, APIRouter, UploadFile
from fastapi.responses import Response
from fastapi.security import HTTPBearer
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent
TZ = ZoneInfo("Asia/Shanghai")
router = APIRouter()
ALL = "pay plan plan_read ops assets roster people teach analytics reports settings xdata events manage".split()
ROLES = {
    "admin": [p for p in ALL if p not in ("manage", "plan")],
    "lead": ["ops", "assets", "xdata", "roster", "plan_read"],
    "student": [],
}

# Device ingestion is a separate technical account, never a selectable staff identity.
SESSION_ROLES = {*ROLES, "collector", "applicant"}
READ_POSTS = {
    "/api/v1/recruit/lesson/play",
    "/api/v1/auth/logout",
    "/api/v1/auth/password",
    "/api/v1/analytics/filter",
    "/api/v1/knowledge/preview",
    "/api/v1/cloud/login",
    "/api/v1/cloud/logout",
}


def root_id(c):
    # The bootstrap account is always created first, before any site members.
    row = c.db.execute(
        "select min(id) from users where site_id=?", (c.site,)
    ).fetchone()
    return row[0] if row[0] is not None else 1


def now():
    return datetime.now(TZ).isoformat(timespec="seconds")


def today():
    return now()[:10]


def fail(msg, status=400):
    raise HTTPException(status, str(msg))


def connect(path=None):
    file = Path(path or os.getenv("DCMS_DB", "data/live.db"))
    file.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(
        file, timeout=20, check_same_thread=False, isolation_level=None
    )
    db.row_factory = sqlite3.Row
    db.execute("pragma foreign_keys=on")
    return db


def rows(c, sql, params=()):
    return [dict(x) for x in c.db.execute(sql, params)]


def one(c, sql, params=()):
    r = c.db.execute(sql, params).fetchone()
    return dict(r) if r else None


def setting(c, key, default=None):
    r = one(c, "select value from settings where site_id=? and key=?", (c.site, key))
    return json.loads(r["value"]) if r else default


def save(c, key, value):
    c.db.execute(
        "insert or replace into settings values(?,?,?)",
        (c.site, key, json.dumps(value, ensure_ascii=False)),
    )


def manager_ids(c):
    """Site administrators. This setting is not writable through the public API."""
    extra = setting(c, "site_manager_ids", [])
    ids = {root_id(c)}
    if isinstance(extra, list):
        ids.update(uid for uid in extra if type(uid) is int and uid > 0)
    return ids


class Context:
    def __init__(self, db, uid=1, site=1, role="admin"):
        self.db, self.uid, self.site, self.role = db, uid, site, role
        self.permissions = list(ROLES.get(role, []))
        if role == "admin" and uid is not None and (uid == 1 or uid in manager_ids(self)):
            self.permissions = ALL.copy()
        if role == "lead" and uid and setting(self, "schedule_lead_uid") == uid:
            self.permissions.append("plan")
        if role == "collector":
            self.permissions = ["events"]
        self.read_only = role == "admin" and "manage" not in self.permissions
        if self.read_only and uid:
            scene = setting(self, "cloud_scene")
            if scene and uid in setting(self, "field_operators:" + str(scene), []):
                self.permissions.extend(("cloud_sync", "newcomers"))

    def can(self, permission):
        return permission in self.permissions


def require(c, *permissions):
    if not any(c.can(x) for x in permissions):
        fail("无此操作权限", 403)


def notify(c, uid, text):
    c.db.execute(
        """insert into notifications(site_id,user_id,stamp,text)
        select site_id,id,?,? from users where site_id=? and (id=? or (? is null and role='admin'))""",
        (now(), text, c.site, uid, uid),
    )


def password(raw, salt=None):
    if not 8 <= len(raw) <= 128:
        fail("密码长度为 8–128 位")
    salt = salt or secrets.token_hex(16)
    return (
        salt
        + ":"
        + hashlib.scrypt(raw.encode(), salt=salt.encode(), n=16384, r=8, p=1).hex()
    )


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def dbctx(request: Request):
    db = connect()
    try:
        db.execute("begin immediate" if request.method != "GET" else "begin")
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def public_ctx(site_id: int = 1, db=Depends(dbctx)):
    if not db.execute("select id from sites where id=?", (site_id,)).fetchone():
        fail("场地不存在", 404)
    return Context(db, None, site_id, "applicant")


def audit(c, action, obj=""):
    c.db.execute(
        "insert into audit(site_id,user_id,stamp,action,object) values(?,?,?,?,?)",
        (c.site, c.uid, now(), action, str(obj)[:500]),
    )


def active_session_user(db, row):
    if not row or row["status"] in ("退出", "暂停参与") or row["role"] not in SESSION_ROLES:
        return False
    # Do not activate historical, unprovisioned applicant rows on migration.
    return row["role"] != "applicant" or bool(
        db.execute("select 1 from onboarding_members where user_id=?", (row["id"],)).fetchone()
    )


def ctx(
    request: Request,
    db=Depends(dbctx),
    credentials=Depends(HTTPBearer(auto_error=False)),
):
    token = digest(credentials.credentials if credentials else "")
    r = db.execute(
        "select u.* from sessions s join users u on u.id=s.user_id where s.token=? and expires>?",
        (token, time.time()),
    ).fetchone()
    if not active_session_user(db, r):
        fail("请重新登录", 401)
    # A self-registered account has no access to internal staff functions.
    if r["role"] == "applicant" and not (
        request.url.path.startswith("/api/v1/recruit/")
        or request.url.path in ("/api/v1/auth/me", "/api/v1/auth/logout", "/api/v1/auth/password")
    ):
        fail("新人账号仅可访问入项培训", 403)
    if r["role"] == "collector" and request.url.path not in (
        "/api/v1/events",
        "/api/v1/auth/me",
        "/api/v1/auth/password",
        "/api/v1/auth/logout",
    ):
        fail("采集账号仅允许上报事件", 403)
    c = Context(db, r["id"], r["site_id"], r["role"])
    c.token = token
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        path = request.url.path
        if c.read_only and path not in READ_POSTS:
            allowed = (
                c.can("cloud_sync")
                and path == f"/api/v1/cloud/{setting(c, 'cloud_scene')}/sync"
            ) or (c.can("newcomers") and path == "/api/v1/roster/newcomer")
            if request.method != "POST" or not allowed:
                fail("当前账号无权修改此项数据", 403)
        if c.role == "lead" and path in (
            "/api/v1/tasks",
            "/api/v1/tasks/assign",
            "/api/v1/events",
        ):
            fail("请使用现场排班分配设备和任务", 403)
    if request.method != "GET" and request.url.path != "/api/v1/recruit/lesson/progress":
        audit(c, request.url.path)
    return c


def throttle(db, request):
    t = int(time.time())
    ip = request.client.host if request.client else "local"
    db.execute("delete from attempts where stamp<?", (t - 300,))
    if (
        db.execute("select count(*) from attempts where ip=?", (ip,)).fetchone()[0]
        >= 15
    ):
        fail("操作过于频繁，请稍后再试", 429)
    db.execute("insert into attempts values(?,?)", (ip, t))
    db.commit()
    db.execute("begin immediate")


@router.post("/auth/login")
def login(data: dict, request: Request, db=Depends(dbctx)):
    throttle(db, request)
    r = db.execute(
        "select * from users where username=?", (data["username"].strip(),)
    ).fetchone()
    raw = data["password"]
    if (
        not active_session_user(db, r)
        or not hmac.compare_digest(
            r["password"], password(raw, r["password"].split(":")[0])
        )
    ):
        fail("账号或密码不正确", 401)
    db.execute(
        "delete from attempts where rowid=(select max(rowid) from attempts where ip=?)",
        (request.client.host,),
    )
    return issue_session(Context(db, r["id"], r["site_id"], r["role"]))


def issue_session(c):
    t = secrets.token_urlsafe(36)
    db = c.db
    db.execute("delete from sessions where expires<=?", (time.time(),))
    db.execute(
        "insert into sessions values(?,?,?)",
        (digest(t), c.uid, int(time.time()) + 604800),
    )
    audit(c, "登录")
    return {"token": t}


@router.post("/auth/logout")
def logout(c=Depends(ctx)):
    from .cloud import disconnect

    disconnect(c.token)
    c.db.execute("delete from sessions where token=?", (c.token,))
    return {"ok": True}


@router.post("/auth/password")
def change(data: dict, c=Depends(ctx)):
    old = one(c, "select password from users where id=?", (c.uid,))["password"]
    first = (
        c.uid == 1
        and c.role == "admin"
        and setting(c, "setup_password", False)
        and setting(c, "cloud_scene")
    )
    if first:
        if len(data["new"]) < 12 or data["new"].startswith("Demo12345"):
            fail("请设置至少 12 位的独立密码")
        save(c, "setup_password", False)
    elif not hmac.compare_digest(password(data["old"], old.split(":")[0]), old):
        fail("原密码错误")
    c.db.execute(
        "update users set password=? where id=?", (password(data["new"]), c.uid)
    )
    c.db.execute("delete from sessions where user_id=? and token!=?", (c.uid, c.token))
    return {"ok": True}


@router.get("/auth/me")
def me(c=Depends(ctx)):
    if c.role == "applicant":
        return dict(
            one(c, "select id,name,username,role,qualified,status,site_id from users where id=?", (c.uid,)),
            permissions=[], onboarding=True, readOnly=False,
            demo=setting(c,"demo",False),
            brand={k:v for k,v in setting(c,"brand",{}).items() if k in ("name","logo")},
        )
    return dict(
        one(
            c,
            "select id,name,username,role,qualified,skills,status,code,site_id from users where id=?",
            (c.uid,),
        ),
        permissions=c.permissions,
        onboarding=bool(one(c, "select user_id from onboarding_members where user_id=?", (c.uid,))),
        readOnly=c.read_only,
        demo=setting(c, "demo", False),
        cloudScene=setting(c, "cloud_scene"),
        fieldSite=setting(c, "field_roster", {}).get("site"),
        setupPassword=c.uid == 1
        and c.role == "admin"
        and setting(c, "setup_password", False),
        site=one(
            c,
            "select s.name,p.name project from sites s join projects p on p.id=s.project_id where s.id=?",
            (c.site,),
        ),
        brand=setting(c, "brand", {}),
        unread=one(
            c,
            "select count(*) n from notifications where user_id=? and seen=0",
            (c.uid,),
        )["n"],
    )


@router.get("/settings")
def settings(c=Depends(ctx)):
    require(c, "settings")
    return dict(
        roles=ROLES,
        scheduleLead=setting(c, "schedule_lead_uid"),
        rootId=root_id(c),
        managerIds=sorted(manager_ids(c)),
        brand=setting(c, "brand", {}),
        rules=setting(c, "rules", {}),
        audit=rows(
            c,
            "select * from audit where site_id=? order by id desc limit 500",
            (c.site,),
        ),
    )


@router.post("/settings")
def config(data: dict, c=Depends(ctx)):
    require(c, "manage")
    for k, v in data.items():
        if k in ("roles", "site_manager_ids"):
            fail("人员权限固定，排班授权请在账号管理中单独指定", 403)
        elif k == "rules":
            for key, val in v.items():
                if not 0 <= float(val) <= 100000 or (
                    key in ["pass", "ratio"] and float(val) > 100
                ):
                    fail("参数超出范围")
        elif k != "brand":
            fail("未知设置")
        save(c, k, v)
    return {"ok": True}


@router.post("/files")
def upload(file: UploadFile, scope: str = "training", c=Depends(ctx)):
    if scope != "private":
        require(c, "teach")
    ext = Path(file.filename).suffix.lower()
    if ext not in (".mp4", ".webm", ".vtt", ".png", ".jpg", ".jpeg", ".pdf", ".txt"):
        fail("不支持该格式")
    b = file.file.read(64 * 1024**2 + 1)
    if len(b) > 64 * 1024**2:
        fail("文件超过64MB，请使用托管地址")
    signatures = {
        ".webm": b"\x1a\x45\xdf\xa3",
        ".png": b"\x89PNG\r\n\x1a\n",
        ".jpg": b"\xff\xd8\xff",
        ".jpeg": b"\xff\xd8\xff",
        ".pdf": b"%PDF-",
    }
    if (
        not b
        or not b.startswith(signatures.get(ext, b""))
        or (ext == ".mp4" and b[4:8] != b"ftyp")
    ):
        fail("格式与扩展名不匹配")
    if ext in (".vtt", ".txt"):
        txt = b.decode("utf-8-sig")
        if ext == ".vtt" and not txt.startswith("WEBVTT"):
            fail("字幕格式有误")
    key = secrets.token_hex(16) + ext
    c.db.execute(
        "insert into files values (?,?,?,?,?,?)",
        (key, c.site, c.uid, scope, file.filename, b),
    )
    return {"url": "/api/v1/files/" + key}


@router.get("/files/{key}")
def download(key: str, c=Depends(ctx)):
    f = one(c, "select * from files where id=? and site_id=?", (key, c.site))
    if (
        not f
        or (f["scope"] == "private" and c.uid != f["user_id"] and not c.can("people"))
        or (
            f["scope"] != "private"
            and (
                c.role == "applicant"
                or one(c, "select status from users where id=?", (c.uid,))["status"]
                == "暂停参与"
            )
        )
    ):
        fail("没有资料权限", 403)
    if f["scope"] == "knowledge" and not c.can("teach"):
        docs = rows(
            c,
            "select visibility from documents where site_id=? and public=1 and attachment=?",
            (c.site, "/api/v1/files/" + key),
        )
        if not any(
            not d["visibility"] or c.role in d["visibility"].split(",") for d in docs
        ):
            fail("文档未授权", 403)
    import mimetypes

    return Response(
        f["content"],
        media_type=mimetypes.guess_type(key)[0] or "application/octet-stream",
        headers={
            "Content-Disposition": "inline; filename*=UTF-8''" + quote(f["name"]),
            "Content-Security-Policy": "sandbox",
        },
    )
