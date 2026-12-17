"""Independent module harness using an ephemeral test DB and no network."""

from playwright.sync_api import sync_playwright
from backend.main import app
from fastapi.testclient import TestClient
from tempfile import TemporaryDirectory
import os
from pathlib import Path


def smoke():
    cache = Path(".cache").resolve()
    cache.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=cache) as t:
        os.environ.update(
            DCMS_DB=t + "/demo.db", DCMS_DEMO="1", TEMP=t, TMP=t, TMPDIR=t
        )
        with TestClient(app) as cl, sync_playwright() as pw:
            token = cl.post(
                "/api/v1/auth/login", json=dict(username="admin", password="Demo12345")
            ).json()["token"]
            b = pw.chromium.launch(
                channel=os.getenv("BROWSER_CHANNEL", "msedge"), headless=True
            )
            for w in [375, 1440]:
                p = b.new_page(viewport={"width": w, "height": 900})
                p.set_default_timeout(4000)
                errors = []
                p.on("pageerror", lambda e: errors.append(str(e)))

                def route(r):
                    if not r.request.url.startswith("http://local.test/"):
                        r.abort()
                        return
                    path = r.request.url.split("local.test")[1]
                    if path == "/shell":
                        r.fulfill(
                            content_type="text/html",
                            body=f"""<link rel=stylesheet href=/style.css><div id=page></div>
                        <script type=module>
                        import {{user,api}} from '/ui.js';import {{render}} from '/ops.js';localStorage.token='{token}';Object.assign(user,await api('/auth/me'));
                        window.ready=async k=>{{await render(k,document.querySelector('#page'));}}
                        </script>""",
                        )
                    else:
                        x = cl.request(
                            r.request.method,
                            path,
                            content=r.request.post_data_buffer,
                            headers=r.request.headers,
                        )
                        r.fulfill(
                            status=x.status_code,
                            content_type=x.headers.get("content-type", "text/plain"),
                            body=x.content,
                        )

                p.route("**/*", route)
                p.goto("http://local.test/shell")
                p.wait_for_function("!!window.ready")
                for k in ["assets", "devices", "inventory", "tasks", "production"]:
                    p.evaluate("k=>window.ready(k)", k)
                    assert p.locator("table").count() > 0
                    p.locator(
                        "[data-idx]" if k == "production" else "[data-act]"
                    ).first.click()
                    p.locator("dialog[open]").first.wait_for()
                    p.keyboard.press("Escape")
                    print(
                        k,
                        w,
                        "overflow",
                        p.evaluate("document.body.scrollWidth-window.innerWidth"),
                    )
                    assert p.evaluate("document.body.scrollWidth<=window.innerWidth")
                assert not errors, errors
                p.close()
            b.close()


if __name__ == "__main__":
    smoke()
