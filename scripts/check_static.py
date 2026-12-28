"""Offline acceptance test. Set DCMS_BROWSER to a Chromium-compatible binary if needed."""

import os
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

root = Path(__file__).resolve().parents[1]
temporary = tempfile.TemporaryDirectory(dir=root)
for key in ("TEMP", "TMP", "TMPDIR"):
    os.environ[key] = temporary.name
edge = Path("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe")
executable = os.getenv("DCMS_BROWSER", str(edge) if edge.is_file() else None)
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=executable)
    context = browser.new_context(offline=True)
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.on(
        "request",
        lambda req: errors.append(req.url) if req.url.startswith("http") else None,
    )
    for w, h in (
        (360, 740),
        (375, 812),
        (390, 844),
        (414, 896),
        (430, 932),
        (1440, 900),
        (1920, 1080),
    ):
        page.set_viewport_size(dict(width=w, height=h))
        page.goto((root / "examples" / "training.html").as_uri())
        expect(page.locator("#salary strong")).to_have_text("¥80.00")
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        print(f"{w} x {h}: OK")
    for rate, amount in [
        (30, "50.50"),
        (50, "64.50"),
        (70, "80.00"),
        (90, "98.00"),
        (100, "107.00"),
    ]:
        page.locator("[name=rate]").fill(str(rate))
        expect(page.locator("#salary strong")).to_have_text("¥" + amount)
    for kind, amount in [("多整班", "131.00"), ("整班＋临时", "122.00")]:
        page.locator("[name=kind]").select_option(value=kind)
        expect(page.locator("#salary strong")).to_have_text("¥" + amount)
    page.locator("[data-gap] summary").click()
    page.locator("[name=gap]").fill("1")
    expect(page.locator("#salary [aria-live]")).to_contain_text("不能超过")
    page.locator("#theme").click()
    expect(page.locator("html")).to_have_class("dark")
    page.locator('#exercise [value="1"]').first.check()
    page.locator('#exercise [value="1"]').last.check()
    page.get_by_text("检查答案").click()
    expect(page.locator("output")).to_contain_text("2 / 2")
    page.get_by_text("重新练习").click()
    expect(page.locator("output")).to_have_text("")
    assert not errors, errors
    print("Offline payroll, theme, quiz, zero HTTP requests: OK")
    browser.close()
