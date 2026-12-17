"""Fixed-origin XData API v1. No credentials or authentication replies in snapshots."""

import os, re, json, time, hashlib, uuid
from datetime import date, datetime
from urllib.parse import urlsplit
import httpx
from .core import ROOT, setting

EXAMPLES = ROOT.parent / "analytic-site" / "XData-Analytics" / "examples"
STAGING = "https://kyklos.staging.ixsparkai.com"
REPORTS = ("tasks", "collectors", "collection-clients", "contributions", "screeners")
SAMPLE = ("2026-10-26", "2026-10-27")
CUTOFF = "2026-10-29T00:00:00Z"
KEYS = {
    "tasks": "collection_task_id",
    "collectors": "identity_id",
    "collection-clients": "client_id",
    "screeners": "identity_id",
    "contributions": "client_id",
}


class Problem(Exception):
    pass


def check(ok, message):
    if not ok:
        raise Problem(message)


def valid_id(value):
    return (
        isinstance(value, str)
        and re.fullmatch("[1-9][0-9]{0,18}", value)
        and int(value) < 2**63
    )


def config(c):
    if setting(c, "demo", False):
        return dict(source="sample", scene="42", mode="sample")
    if os.getenv("XDATA_LIVE") != "1":
        return None
    origin = (
        (os.getenv("XDATA_ORIGIN") or os.getenv("XDATA_ENDPOINT", ""))
        .rstrip("/")
        .removesuffix("/api/v1")
    )
    try:
        url = urlsplit(origin)
        check(url.port != 0, "XDATA_ORIGIN 端口无效")
    except ValueError:
        raise Problem("XDATA_ORIGIN 格式无效") from None
    check(
        url.scheme == "https"
        and url.hostname
        and url.netloc
        and not (url.username or url.password or url.path or url.query or url.fragment)
        and re.fullmatch(r"https://[a-zA-Z0-9.-]+(:[0-9]{1,5})?", origin),
        "XDATA_ORIGIN 必须为独立 HTTPS 源地址，不含路径、用户或参数",
    )
    pairs = [
        item.strip().split(":")
        for item in os.getenv("XDATA_BINDINGS", "").split(",")
        if item.strip()
    ]
    check(
        all(len(x) == 2 and all(valid_id(i) for i in x) for x in pairs)
        and len(dict(pairs)) == len(pairs) == len({x[1] for x in pairs}),
        "XDATA_BINDINGS 需配置不重复的 场地ID:场景ID",
    )
    scene = dict(pairs).get(str(c.site))
    if not scene:
        return None
    check(
        os.getenv("XDATA_SESSION")
        or (os.getenv("XDATA_USERNAME") and os.getenv("XDATA_PASSWORD")),
        "缺少 XData 服务账号配置",
    )
    check(
        not (
            os.getenv("XDATA_SESSION")
            and (os.getenv("XDATA_USERNAME") or os.getenv("XDATA_PASSWORD"))
        ),
        "外部会话与本地账号请选择一种",
    )
    return dict(source=origin, scene=scene, mode="live")


def sha(b):
    return hashlib.sha256(b).hexdigest()


def file_stub(kind, params, action):
    # Only the supplied, successful requests have a simulated counterpart.
    suffix = "-options" if action == "options" else ""
    if action == "exports":
        suffix = "-daily" if params.get("split_by_day") else "-export"
    elif params.get("collection_task_ids"):
        suffix = "-task-" + params["collection_task_ids"]
    elif kind == "contributions" and params.get("page_size") == 5:
        suffix = "-page-" + str(params["page_number"])
    file = EXAMPLES / (kind + suffix + ".json")
    check(file.is_file(), "交付包没有这一组合的模拟响应")
    return file.read_bytes()


class Client:
    def __init__(self, cfg, transport=None, *, credentials=None, choose_scene=None):
        self.cfg = cfg
        self.scene = cfg["scene"]
        self.mock = cfg["mode"] == "sample"
        self.credentials = credentials
        self.choose_scene = choose_scene
        self.shared = (
            None if self.mock or credentials is not None else os.getenv("XDATA_SESSION")
        )
        self.logs = []
        self.relogged = False
        self.size = 0
        self.http = (
            None
            if self.mock
            else httpx.Client(
                base_url=cfg["source"] + "/api/v1/",
                timeout=httpx.Timeout(25, connect=5),
                trust_env=False,
                follow_redirects=False,
                transport=transport,
            )
        )

    def __enter__(self):
        try:
            if not self.mock:
                self.login()
            else:
                self.name = "离线样例"
            return self
        except Exception:
            self.__exit__(None, None, None)
            raise

    def __exit__(self, *exc):
        if self.http:
            try:
                if self.http.cookies and not self.shared:
                    response = self.http.post(
                        "auth/logout", headers={"Origin": self.cfg["source"]}
                    )
                    if not any(exc):
                        check(
                            response.status_code == 204,
                            "云端临时会话注销失败，请检查服务配置",
                        )
            except httpx.HTTPError:
                if not any(exc):
                    raise Problem("云端临时会话注销失败，请检查网络") from None
            finally:
                self.http.close()

    def login(self):
        self.http.cookies.clear()
        if self.shared:
            check(
                not re.search(r"[;\s]", self.shared), "XDATA_SESSION 仅填写 Cookie 值"
            )
            self.http.cookies.set("xdata_session", self.shared, path="/api/v1")
        else:
            self.send(
                "auth/login",
                body=self.credentials
                or {
                    "username": os.environ["XDATA_USERNAME"],
                    "password": os.environ["XDATA_PASSWORD"],
                },
            )
        check("xdata_session" in self.http.cookies, "XData 未返回会话")
        profile = self.send("me/profile")
        check(
            profile.get("status") == "active"
            and profile.get("must_change_password") is False,
            "请先完成 XData 账号激活与改密",
        )
        permissions = self.send("me/permissions")["permissions"]

        def allowed(scene):
            return any(
                p.get("resource_type") == "analytics"
                and p.get("action") == "read"
                and ("scene_id" not in p or p["scene_id"] == scene)
                for p in permissions
            )

        if self.scene:
            check(allowed(self.scene), "账号无该场景统计权限")
        scenes = self.send("scenes")["items"]
        visible = [
            s for s in scenes if valid_id(s["scene_id"]) and allowed(s["scene_id"])
        ]
        self.scenes = [{"id": s["scene_id"], "name": s["name"]} for s in visible]
        if not self.scene and self.choose_scene:
            check(visible, "没有可读取统计的场景，请核对 analytics.read 授权")
            self.scene = self.choose_scene(visible)
        found = next((s for s in visible if s["scene_id"] == self.scene), None)
        check(found, "授权场景不在目录中")
        self.name = found["name"]

    def send(self, path, params=None, body=None, report=False):
        trace = uuid.uuid4().hex
        headers = {"X-Correlation-ID": trace, "Accept": "application/json"}
        if body is not None:
            headers["Origin"] = self.cfg["source"]
        for attempt in range(3):
            try:
                with self.http.stream(
                    "POST" if body is not None else "GET",
                    path,
                    params=params,
                    headers=headers,
                    json=body,
                ) as response:
                    raw = bytearray()
                    for chunk in response.iter_bytes():
                        raw.extend(chunk)
                        check(len(raw) <= 32 * 1024**2, "上游响应过大，请缩短日期范围")
                    status = response.status_code
                data = json.loads(raw)
                check(isinstance(data, dict), "XData 响应结构异常")
            except httpx.HTTPError:
                if body is None and attempt < 2:
                    time.sleep(0.2 * 2**attempt)
                    continue
                raise Problem("无法连接 XData，请检查源地址和网络 · " + trace) from None
            except ValueError:
                raise Problem("XData 返回非 JSON 数据 · " + trace) from None
            if (
                status == (201 if body else 200)
                and data.get("success") is True
                and isinstance(data.get("data"), dict)
            ):
                return bytes(raw) if report else data["data"]
            err = data.get("error") or {}
            code = err.get("code", "INVALID_RESPONSE")
            if (
                status == 401
                and report
                and code == "SESSION_INVALID"
                and not self.shared
                and not self.relogged
            ):
                self.relogged = True
                self.login()
                continue
            if (
                body is None
                and status in (500, 503)
                and err.get("retryable") is True
                and attempt < 2
            ):
                time.sleep(0.2 * 2**attempt)
                continue
            if not isinstance(code, str) or not re.fullmatch("[A-Z_]{1,64}", code):
                code = "INVALID_RESPONSE"
            raise Problem(f"上游 HTTP {status} · {code} · 追踪 {trace}")
        raise Problem("读取重试次数已用尽")

    def get(self, kind, params, action=""):
        check(kind in REPORTS and action in ("", "options", "exports"), "未知报表")
        params = dict(params)
        route = kind
        if kind == "contributions":
            route = "collection-clients"
            params["by_collector"] = "true"
        path = f"scenes/{self.scene}/analytics/{route}" + (
            "/" + action if action else ""
        )
        raw = (
            file_stub(kind, params, action)
            if self.mock
            else self.send(path, params, report=True)
        )
        self.size += len(raw)
        check(self.size <= 96 * 1024**2, "单批超过 96 MiB，请分段拉取")
        data = json.loads(raw)
        check(
            data.get("success") is True and isinstance(data["data"], dict),
            "统计响应异常",
        )
        self.logs.append((path, params, sha(raw), raw))
        return data["data"]

    def pages(self, kind, window, task=None):
        opts = dict(window)
        if kind == "screeners":
            opts.pop("date_basis", None)
        if task:
            opts["collection_task_ids"] = task
        page = 1
        size = 5 if self.mock and kind == "contributions" and not task else 100
        records = []
        seen = set()
        while True:
            d = self.get(kind, dict(opts, page_number=page, page_size=size))
            if page == 1:
                count = d["total_count"]
                totals = d["totals"]
                check(
                    type(count) is int
                    and 0 <= count <= 100000
                    and isinstance(totals, dict),
                    "行数或合计格式异常",
                )
                if "as_of" not in window:
                    cutoff = d["as_of"]
                    check(
                        datetime.fromisoformat(cutoff).tzinfo is not None,
                        "缺少截止时区",
                    )
                    window["as_of"] = opts["as_of"] = cutoff
            check(
                d["page_number"] == page
                and d["as_of"] == window["as_of"]
                and d["total_count"] == count
                and d["totals"] == totals,
                f"{kind} 第 {page} 页的截止时间、页码或合计发生变化",
            )
            items = d["items"]
            check(
                isinstance(items, list)
                and len(items) == min(size, count - len(records)),
                f"{kind} 第 {page} 页长度异常",
            )
            for row in items:
                day = row["period_start"]
                key = row[KEYS[kind]]
                check(
                    isinstance(day, str)
                    and date.fromisoformat(day).isoformat() == day
                    and window["date_from"] <= day <= window["date_to"],
                    "报表日期越界",
                )
                if kind in ("collection-clients", "contributions"):
                    check(isinstance(key, str) and key.strip(), "客户端 ID 无效")
                else:
                    check(key is None or valid_id(key), "身份或任务 ID 无效")
                identity = (
                    row["contribution"]["identity_id"]
                    if kind == "contributions"
                    else None
                )
                check(identity is None or valid_id(identity), "贡献身份无效")
                marker = (day, key, identity)
                check(marker not in seen, f"{kind} 重复业务键 {marker}")
                seen.add(marker)
                records.append(row)
            if len(records) == count:
                return records, totals
            page += 1
