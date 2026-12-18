"""Real HTTP smoke test. Uses only the local demo created in an isolated temp directory."""

from pathlib import Path
import sys, os, tempfile, socket, threading, time
import uvicorn
from playwright.sync_api import sync_playwright

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))


def run(browser, base):
    errors = []
    p = browser.new_page(viewport={"width": 1440, "height": 900})
    p.set_default_timeout(6500)
    p.on("pageerror", lambda error: errors.append(str(error)))
    p.on(
        "console",
        lambda msg: print("console", msg.text) if msg.type == "error" else None,
    )

    def go(route):
        p.goto(base + "/#" + route)
        p.wait_for_timeout(300)
        p.wait_for_load_state("networkidle")
        p.wait_for_selector("#page > :not(style)")
        assert "加载未完成" not in p.locator("body").inner_text(), (
            route,
            p.locator("body").inner_text()[-250:],
        )
        excess = p.evaluate("document.documentElement.scrollWidth-innerWidth")
        if excess > 0:
            errors.append((route, p.viewport_size, excess))
        p.evaluate("window.scrollTo(0,document.body.scrollHeight)")
        p.evaluate("window.scrollTo(0,0)")

    def login(name):
        p.locator("[name=username]").fill(name)
        p.locator("[name=password]").fill("Demo12345")
        p.locator("form button").first.click()
        p.locator("#out").wait_for()

    p.goto(base)
    login("admin")
    p.locator(".chart").first.wait_for()
    p.screenshot(path="data/overview.png")
    # Use a finalized container. Headless MediaRecorder can emit header-only clips.
    import base64, cv2, numpy as np

    path = Path(os.environ["TEMP"]) / "course.webm"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"VP80"), 10, (128, 128))
    assert writer.isOpened()
    for i in range(25):
        writer.write(np.full((128, 128, 3), i * 8, dtype=np.uint8))
    writer.release()
    p.evaluate(
        """async encoded => {
      const chunks=[Uint8Array.from(atob(encoded),c=>c.charCodeAt(0))];
      const {api}=await import('/ui.js');
      let data=new FormData();data.append('file',new Blob(chunks,{type:'video/webm'}),'course.webm');
      let {url}=await api('/files',data);
      await api('/training',{position:0,title:'视频验收',media:url,body:'合成媒体'});
    }""",
        base64.b64encode(path.read_bytes()).decode(),
    )
    p.reload()
    p.locator(".chart").first.wait_for()
    go("xdata")
    p.get_by_text("同步样例", exact=True).click()
    p.locator("#groups").wait_for()
    p.get_by_text("48.00%", exact=False).first.wait_for()
    p.screenshot(path="data/xdata.png")
    p.locator("[data-tab=trial]").click()
    p.get_by_text("模拟试算", exact=True).click()
    p.get_by_text("25.00", exact=True).first.wait_for()
    p.locator("[data-tab=review]").click()
    p.locator("#links [data-act=add]").first.click()
    p.locator("dialog select").select_option(index=1)
    p.locator("dialog form button").click()
    p.locator("#links [data-act=remove]").first.wait_for()
    p.locator("[data-tab=screeners]").click()
    with p.expect_download() as download:
        p.locator("[data-raw]").click()
    assert download.value.suggested_filename.endswith(".csv")
    p.set_viewport_size(dict(width=375, height=812))
    p.locator("[data-tab=contributions]").click()
    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
    import pytest, zipfile
    from tests.test_cloud import install_cloud_mock

    with pytest.MonkeyPatch.context() as env:
        _, out = install_cloud_mock(env, Path(os.environ["TEMP"]))
        go("xdata?cloud")
        p.locator("#cloud-login [name=username]").fill("reader")
        p.locator("#cloud-login [name=password]").fill("local-secret")
        p.locator("#cloud-login button").click()
        p.locator("#sync-cloud:enabled").wait_for()
        p.get_by_text("近 7 天", exact=True).click()
        assert "共 7 天" in p.locator("#range-note").inner_text()
        p.locator("#cloud-span [name=start]").fill("2026-10-26")
        p.locator("#cloud-span [name=end]").fill("2026-10-27")
        p.locator("#sync-cloud").click()
        p.locator("#report .meters").wait_for()
        assert p.locator("#report tbody tr").count() == 2
        assert not p.locator("#report tbody input").count()
        with p.expect_download() as daily:
            p.get_by_text("导出每日汇总 CSV", exact=True).click()
        day_csv = Path(daily.value.path()).read_text(encoding="utf-8-sig")
        assert "2026-10-26" in day_csv and "2026-10-27" in day_csv
        p.locator("[data-tab=collectors]").click()
        assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
        p.set_viewport_size(dict(width=1440, height=900))
        p.screenshot(path="data/cloud.png")
        for kind in ("csv", "zip"):
            p.locator("#cloud-span [name=format]").select_option(kind)
            with p.expect_download() as dl:
                p.locator("#cloud-download").click()
            assert dl.value.suggested_filename.endswith("." + kind)
            if kind == "zip":
                with zipfile.ZipFile(dl.value.path()) as z:
                    assert len(z.namelist()) == 2
        p.reload()
        p.locator("#report .meters").wait_for()
        p.locator("#disconnect").click()
        p.locator("#cloud-login").wait_for()
        assert out.wait(2)
    p.set_viewport_size(dict(width=1440, height=900))
    for route in "production users training referrals tasks assets inventory devices quality payroll analytics reports knowledge feedback notifications settings schedules".split():
        go(route)
    p.locator("[data-tracks]").wait_for()
    p.locator("[data-plan=手动安排]").click()
    p.locator("dialog[open]").wait_for()
    p.keyboard.press("Escape")
    p.locator("[aria-label=排班日期]").fill("2026-12-20")
    p.wait_for_timeout(500)
    p.set_viewport_size(dict(width=1920, height=1080))
    go("analytics")
    assert p.locator(".chart").count() >= 5
    go("reports")
    p.locator("#page form button").click()
    p.locator("[data-act=preview]").first.click()
    p.get_by_text("Markdown", exact=True).click()
    p.keyboard.press("Escape")
    p.locator("#out").click()
    login("s01")
    for w, h in [(390, 844), (375, 812), (360, 740), (414, 896), (430, 932)]:
        p.set_viewport_size(dict(width=w, height=h))
        for k in ("home", "availability", "learn", "mine", "payroll"):
            go(k)
            if w == 390 and k == "home":
                p.screenshot(path="data/student.png")
        print(w, h, "OK", flush=True)
    go("learn")
    p.locator("[data-open]").first.click()
    p.locator("dialog[open]").wait_for()
    p.locator("video").wait_for()
    for _ in range(120):
        if p.locator("video").evaluate("el=>el.currentSrc || el.src"):
            break
        p.wait_for_timeout(100)
    media = p.locator("video").evaluate("""async v=>{
      v.muted=true;
      const status=await Promise.race([v.play().then(()=>'playing').catch(e=>String(e)),new Promise(r=>setTimeout(()=>r('timeout'),10000))]);
      return [status,v.readyState,v.error?.message,v.networkState,v.currentSrc];
    }""")
    assert media[0] == "playing" and media[1] >= 2, media
    p.keyboard.press("Escape")
    go("settings")
    assert "系统设置" not in p.title()
    go("feedback")
    p.locator("#page header button").click()
    p.locator("textarea").fill("浏览器测试")
    p.locator("dialog form button").click()
    p.get_by_text("浏览器测试", exact=True).wait_for()
    p.route("**/api/v1/feedback", lambda r: r.abort())
    p.reload()
    p.locator("#retry").wait_for()
    p.unroute("**/api/v1/feedback")
    p.locator("#retry").click()
    p.get_by_text("浏览器测试", exact=True).wait_for()
    assert not errors, errors
    print("Desktop, mobile, routes, charts, forms, reload, network retry passed.")


def check_accounts(browser, p, base):
    p.goto(base + "/#recruit")
    p.locator("[name=video]").wait_for()
    assert not p.locator("[name=enabled]").is_checked()
    assert p.locator("[name=contact]").is_editable()
    assert p.locator("[data-questions] > *").count() == 3
    assert p.locator(".rec-share input").input_value().endswith("#apply?site=1")
    p.screenshot(path="data/portal-recruit.png", full_page=True)
    p.locator('.rail a[href="#accounts"]').click()
    p.locator(".account-roles summary").click()
    assert p.locator(".account-roles .rowitem").count() == 3
    p.screenshot(path="data/accounts-check.png")
    p.locator('[data-group="active"]').click()
    assert p.locator("dialog [data-member-id]").count() == 1
    p.locator("dialog [data-member-id]").click()
    p.get_by_text("已绑定 数采员甲", exact=True).wait_for()
    p.locator("dialog [aria-label=关闭]").click()
    p.locator('[data-group="management"]').click()
    p.locator("dialog [data-member-id]").click()
    assert p.locator("dialog [name=username]").input_value() == "管理账号"
    assert p.locator("dialog [name=role]").input_value() == ""
    p.locator("dialog [name=role]").select_option("lead")
    assert "工资" not in p.locator("dialog .field-note").inner_text()
    p.locator("dialog [name=password]").fill("test-lead-456")
    p.locator("dialog .primary").click()
    p.locator("tbody").get_by_text("管理账号", exact=True).wait_for()
    p.screenshot(path="data/portal-accounts.png")
    actor = browser.new_page(viewport=dict(width=375, height=812))
    actor.set_default_timeout(8000)
    actor.goto(base)
    actor.locator("input[name=username]").fill("管理账号")
    actor.locator("input[name=password]").fill("test-lead-456")
    actor.locator("form button").first.click()
    actor.locator('.rail a[href="#schedules"]').wait_for(state="attached")
    assert not actor.locator(
        '.rail a[href="#accounts"],.rail a[href="#payroll"]'
    ).count()
    actor.locator(".desk-hero").wait_for()
    actor.screenshot(path="data/portal-lead.png")
    actor.goto(base + "/#xdata")
    actor.locator("#cloud-login").wait_for()
    assert actor.locator('#page a[href="#tasks"]').count()
    assert not actor.locator('#page a[href="#overview"]').count()
    actor.goto(base + "/#users")
    actor.locator("[data-member]").first.click()
    assert not actor.locator("[data-salary],[data-profile-note]").count()
    actor.locator("dialog [aria-label=关闭]").click()
    actor.goto(base + "/#schedules")
    actor.locator("[data-board]").wait_for()
    actor.locator("[data-cell]").first.wait_for()
    assert not actor.locator("[data-adjust],[data-pick-day]").count()
    actor.locator("[data-cell]").first.click()
    actor.locator(".tt-inspect").wait_for()
    assert not actor.locator("[data-pick]").count()
    actor.locator("dialog [aria-label=关闭]").click()
    p.locator("[data-planner] select").select_option(label="测试丙")
    p.locator("[data-planner] button").click()
    p.get_by_text("排班授权 · 测试丙", exact=True).wait_for()
    p.screenshot(path="data/portal-delegate.png")
    actor.reload()
    actor.locator("[data-adjust]").first.wait_for()
    actor.locator("#out").click()
    actor.locator('.sign a[href="#apply"]').click()
    actor.locator(".rec-progress").wait_for()
    assert not actor.locator("[name=password]").count()
    manager = p.locator("tbody tr").filter(has_text="管理账号")
    manager.locator("[data-act=role]").click()
    p.locator("dialog [name=role]").select_option("admin")
    p.locator("dialog .primary").click()
    manager.get_by_text("系统管理员", exact=True).wait_for()
    actor.goto(base + "/#login")
    actor.locator(".sign input[name=username]").fill("管理账号")
    actor.locator(".sign input[name=password]").fill("test-lead-456")
    actor.locator(".sign form button").click()
    actor.locator(".access-badge").wait_for()
    actor.goto(base + "/#users")
    actor.locator("[data-member]").first.click()
    actor.locator("[data-salary]").wait_for()
    assert actor.locator("[data-profile-note] textarea").is_editable() is False
    actor.goto(base + "/#accounts")
    actor.locator(".account-roles").wait_for()
    assert not actor.locator("[data-create],[data-planner],[data-act=role]").count()
    actor.screenshot(path="data/portal-readonly.png")
    actor.goto(base + "/#recruit")
    actor.locator("[name=video]").wait_for()
    assert not actor.locator("[name=video]").is_editable()
    assert not actor.locator("#page form button[type=submit]").count()
    actor.close()
    print(
        "Account creation, exclusive scheduling, public entry and read-only access passed."
    )


def run_cloud_workspace(browser, base):
    import pytest
    from tests.test_cloud import install_cloud_mock

    p = browser.new_page(viewport={"width": 1440, "height": 900})
    p.set_default_timeout(8000)
    problems = []
    p.on("pageerror", lambda e: problems.append(str(e)))
    p.on(
        "response",
        lambda r: (
            problems.append(str(r.status) + " " + r.url) if r.status >= 400 else None
        ),
    )
    p.goto(base + "/#recruit")
    p.locator("input[name=username]").fill("admin")
    p.locator("input[name=password]").fill("test-operator")
    p.locator("form button").first.click()
    p.locator("[name=video]").wait_for()
    p.goto(base + "/#overview")
    p.locator("#dimensions").wait_for()
    assert "1.83 h" in p.locator(".meters").inner_text()
    assert not p.get_by_text("演示", exact=True).count()
    p.screenshot(path="data/operating-check.png")

    def choose(key, values):
        p.locator(f"[data-pick={key}]").click()
        for value in values:
            p.locator("dialog input[type=search]").fill(value)
            assert p.locator(".pick-rows input").count() == 1
            p.locator(".pick-rows input").check()
        with p.expect_response("**/analytics/filter") as result:
            p.locator("dialog [data-ok]").click()
        assert result.value.ok
        p.locator(f"[data-remove={key}]").wait_for()

    choose("task_id", ["61", "62"])
    choose("user_id", ["51", "52"])
    choose("device_id", ["host-a"])
    choose("day", ["10-26"])
    assert "0.75 h" in p.locator(".meters").inner_text()
    assert p.locator("#facts tbody tr").count() == 1
    p.locator("[data-dimension=lines]").click()
    assert p.locator("#facts tbody tr").count() == 3
    p.locator("a[href='#analytics']").last.click()
    p.locator("[data-remove=day]").wait_for()
    assert "0.75 h" in p.locator(".meters").inner_text()
    p.set_viewport_size(dict(width=375, height=812))
    p.locator("[data-pick=task_id]").click()
    assert p.locator(".pick-rows input:checked").count() == 2
    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
    p.locator("dialog [data-cancel]").click()
    p.locator("#clear-cloud").click()
    p.locator("[data-remove=day]").wait_for(state="detached")
    assert "1.83 h" in p.locator(".meters").inner_text()
    p.set_viewport_size(dict(width=1440, height=900))
    p.goto(base + "/#overview")
    p.wait_for_timeout(350)
    for route in (
        "analytics",
        "production",
        "users",
        "tasks",
        "devices",
        "quality",
        "payroll",
        "schedules",
        "assets",
        "inventory",
        "reports",
        "overview",
    ):
        print("route", route, flush=True)
        p.goto(base + "/#" + route)
        p.wait_for_timeout(350)
        p.wait_for_load_state("networkidle")
        p.wait_for_selector("#page > :not(style)", state="attached")
        assert "加载未完成" not in p.locator("body").inner_text(), route
        if route == "analytics":
            p.locator(".wb-share").first.wait_for()
            assert not p.locator(
                "#facts table input[type=checkbox], #facts input[type=search]"
            ).count()
            p.locator("[data-dimension=persons]").click()
            assert p.locator("#facts tbody tr").count() == 4
        if route == "production":
            p.locator("#latest-cloud").click()
            p.locator(".meters").wait_for()
        if route == "quality":
            assert p.locator("#facts tbody tr").count() == 10
        if route == "reports":
            p.locator("#page form button").click()
            p.get_by_text("2026-10-27 · 运营日报").first.wait_for()
        if route == "overview":
            p.set_viewport_size(dict(width=375, height=812))
            assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
    from tests.test_roster import synthetic_roster

    synthetic_roster(Path(os.environ["TEMP"]))
    # Trigger navigation before the browser has dispatched its deferred scroll event.
    p.set_viewport_size(dict(width=820, height=630))
    p.locator("#menu").click()
    rail = p.locator(".rail")
    pos = rail.evaluate("""el=>{
      el.scrollTop=el.scrollHeight-40
      const y=el.scrollTop
      el.querySelector('a[href="#feedback"]').click()
      return y
    }""")
    p.get_by_text("问题记录", exact=True).wait_for()
    p.locator("#menu").click()
    assert pos > 0 and rail.evaluate("el=>el.scrollTop") == pos, (
        pos,
        rail.evaluate("el=>el.scrollTop"),
    )
    p.locator("#menu").evaluate("el=>el.click()")
    p.set_viewport_size(dict(width=1200, height=570))
    rail = p.locator(".rail")
    pos = rail.evaluate("el=>{el.scrollTop=el.scrollHeight;return el.scrollTop}")
    assert pos > 0
    old_rail = rail.element_handle()
    rail.locator('a[href="#settings"]').click()
    p.locator('#page a[href="#accounts"]').wait_for()
    assert rail.evaluate("el=>el.scrollTop") == pos
    with p.expect_response("**/api/v1/settings"):
        p.evaluate('window.dispatchEvent(new Event("reloadpage"))')
    assert old_rail.evaluate(
        "el=>el.isConnected && el===document.querySelector('.rail')"
    )
    assert rail.evaluate("el=>el.scrollTop") == pos
    p.reload()
    p.locator('#page a[href="#accounts"]').wait_for()
    assert rail.evaluate("el=>el.scrollTop") == pos
    p.goto(base + "/#users")
    p.locator("[data-member]").first.wait_for()
    assert p.locator("[data-member]").count() == 1
    assert not p.locator(".roster-stats").count()
    assert "数采员甲" not in p.locator("[data-member]").inner_text()
    p.locator("[data-group=all]").click()
    assert p.locator("[data-member]").count() == 3
    p.locator(".roster input[type=search]").fill("ceshijia")
    p.locator("[data-member]").click()
    assert "1 次" in p.locator(".dossier .roster-stats").first.inner_text()
    assert "平均时薪" in p.locator("[data-salary]").inner_text()
    assert "综合效率" in p.locator(".dossier-ratios").inner_text()
    p.locator("[data-profile-note] textarea").fill("换班前核对 <现场>")
    with p.expect_response("**/field/note") as response:
        p.locator("[data-profile-note] button").click()
    assert response.value.ok
    p.locator("dialog [aria-label=关闭]").click()
    p.reload()
    p.locator("[data-member]").first.click()
    assert (
        p.locator("[data-profile-note] textarea").input_value() == "换班前核对 <现场>"
    )
    p.locator("dialog [data-day]").last.click()
    assert "排班已排除" in p.locator("[data-readout]").inner_text()
    p.locator("dialog [data-day]").first.click()
    assert "早班" in p.locator("[data-readout]").inner_text()
    assert "2小时" in p.locator("[data-readout]").inner_text()
    assert "¥" in p.locator("[data-day-pay]").inner_text()
    p.set_viewport_size(dict(width=1200, height=935))
    p.locator("dialog").evaluate("el=>el.scrollTop=0")
    assert not p.locator("dialog [data-export]").count()
    p.screenshot(path="data/profile-check.png")
    p.set_viewport_size(dict(width=375, height=812))
    assert p.locator("dialog").evaluate("el=>el.scrollWidth<=el.clientWidth")
    p.locator("dialog [aria-label=关闭]").click()
    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
    p.goto(base + "/#overview")
    p.locator("#dimensions").wait_for()
    assert "0.67 h" in p.locator(".meters").inner_text()
    p.goto(base + "/#payroll")
    p.locator(".field-group summary").first.click()
    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
    assert not p.locator("[data-view=efficiency]").count()
    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
    p.locator("[data-view=weekly]").click()
    p.locator(".field-report #period").wait_for()
    p.locator(".field-report #approved").click()
    p.locator(".field-report #approved[aria-current=page]").wait_for()
    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
    p.locator(".field-report #all").click()
    p.locator(".field-report [data-mode='0']").click()
    p.locator(".field-report #period").select_option(index=0)
    p.locator(".field-report #machines").wait_for()
    p.locator("[data-view=costs]").click()
    p.locator(".field-report #scope").select_option("all")
    p.locator(".field-report #whatif").wait_for()
    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
    p.set_viewport_size(dict(width=1280, height=900))
    p.screenshot(path="data/costs-check.png")
    p.goto(base + "/#schedules?devices")
    p.locator("[data-pick-day]").select_option("2026-10-26")
    p.locator('[data-personnel] a[href="#schedules?day=2026-10-26"]').wait_for()
    assert "已排 1 人" in p.locator("[data-personnel]").inner_text()
    assert "临时班 2 段" in p.locator("[data-personnel]").inner_text()
    p.locator("[data-personnel] [data-change]").first.click()
    p.locator("dialog .field-part").first.wait_for()
    assert p.locator("dialog .field-part").count() == 2
    p.locator("dialog [aria-label=关闭]").click()
    p.screenshot(path="data/field-devices-check.png")
    p.locator('[data-personnel] a[href="#schedules?history"]').click()
    p.locator('.rail a.active[href="#schedules"]').wait_for()
    assert not p.locator('.rail a[href="#schedules?history"]').count()
    p.locator(".cv-archive[open] [data-dates]").wait_for()
    assert "已排 0 人" in p.locator('[data-pick="2026-10-27"]').inner_text()
    p.locator('[data-pick="2026-10-26"]').click()
    assert (
        p.locator('[data-pick][aria-pressed="true"]').get_attribute("data-pick")
        == "2026-10-26"
    )
    assert p.locator("[data-history] details[open]").count() == 1
    assert "测试甲" in p.locator("[data-history]").inner_text()
    p.screenshot(path="data/field-history-check.png")
    p.set_viewport_size(dict(width=375, height=812))
    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
    p.set_viewport_size(dict(width=1280, height=900))
    p.locator("[data-change]").first.click()
    p.locator("dialog .field-part").first.wait_for()
    p.locator("dialog [aria-label=关闭]").click()
    p.locator('.rail a[href="#schedules"]').click()
    p.locator("[data-board]").wait_for()
    p.locator(".cv-archive:not([open]) > summary").click()
    p.locator("[data-history] details[open]").first.wait_for()
    p.goto(base + "/#payroll")
    p.locator("[data-view=daily]").click()
    p.locator(".field-slip summary").last.click()
    p.screenshot(path="data/field-pay-check.png")
    p.locator(".field-slip[open] a").click()
    p.locator("[data-adjust]").first.click()
    p.locator("dialog .field-part").nth(1).wait_for()
    assert p.locator(".field-part").count() == 2
    p.locator("[data-remove]").last.click()
    p.locator("[name=action]").select_option("整班")
    p.locator("dialog .primary").click()
    p.get_by_text("现场修改", exact=False).first.wait_for()
    p.locator("[data-bind]").first.click()
    p.locator("dialog [name=password]").fill("test-worker-456")
    p.locator("dialog input[type=checkbox]").check()
    p.locator("dialog .primary").click()
    p.get_by_text("已绑定 · 管理").first.wait_for()
    p.goto(base + "/#payroll")
    p.locator(".field-group summary").first.wait_for()
    assert "¥" in p.locator(".field-kpi").first.inner_text()
    worker = browser.new_page(viewport=dict(width=375, height=812))
    worker.set_default_timeout(8000)
    worker.goto(base)
    worker.locator("input[name=username]").fill("数采员甲")
    worker.locator("input[name=password]").fill("test-worker-456")
    worker.locator("form button").first.click()
    worker.locator('a[href="#payroll"]').first.wait_for()
    from backend.core import connect, Context, save
    from backend.workbench import catalog
    from contextlib import closing

    with closing(connect()) as db:
        c = Context(db)
        code = next(iter(catalog(c)[1]))
        save(
            c,
            "task_sop:42",
            dict(
                url="https://example.org/doc",
                guidance="示例要求",
                records={
                    code: dict(
                        title="叠放保鲜盒",
                        scenario="日常操作",
                        action="扣合并叠放",
                        materials="保鲜盒",
                        anchor="test",
                        tags=["物料"],
                    )
                },
            ),
        )
    p.goto(base + "/#tasks")
    p.locator("[data-section]").first.click()
    assert p.locator("[data-task]").count() == 1
    p.locator("[data-section]").first.click()
    p.set_viewport_size(dict(width=375, height=812))
    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
    p.locator("[data-task]").first.click()
    p.locator("dialog .wb-sop summary").click()
    assert "扣合并叠放" in p.locator("dialog .wb-sop").inner_text()
    assert p.locator("dialog").evaluate("el=>el.scrollWidth<=el.clientWidth")
    p.set_viewport_size(dict(width=1280, height=900))
    p.locator("dialog [data-meta] summary").click()
    p.locator("dialog [name=scenario]").fill("测试场景")
    p.locator("dialog [name=tags]").fill("工具，收纳")
    p.locator("dialog [data-meta] button").click()
    p.locator('[data-tag] option[value="工具"]').wait_for(state="attached")
    p.locator("[data-tag]").select_option("工具")
    assert p.locator("[data-task]").count() == 1
    p.locator("[data-task]").click()
    p.screenshot(path="data/task-library-check.png")
    p.locator("dialog [data-dispatch]").first.click()
    p.locator("[data-preferred]").wait_for()
    assert "?task=" in p.url
    worker.goto(base + "/#instructions")
    worker.locator("[data-cards] summary").first.click()
    worker.get_by_text("扣合并叠放", exact=True).wait_for()
    worker.goto(base + "/#home")

    p.goto(base + "/#devices")
    p.locator(".kit-fleet [data-kit]").first.wait_for()
    assert p.locator("[data-component]").count() == 12
    assert not p.locator(".device-matrix").count()
    p.locator("[data-kit-edit]").click()
    p.locator('dialog [data-key="software"] [name=asset]').fill("v2.0")
    p.locator('dialog [data-key="gloveR"] [name=status]').select_option("正常")
    p.locator("dialog [data-kit-save]").click()
    p.locator("[data-unit]").get_by_text("v2.0").first.wait_for()
    p.locator("[data-kit-issue]").click()
    p.locator("dialog [name=component]").select_option("gloveL")
    p.locator("dialog [name=note]").fill("左手食指弯曲读数漂移")
    p.locator("[data-kit-save]").click()
    p.locator("[data-component=gloveL] [data-state=异常]").wait_for()
    p.screenshot(path="data/equipment-check.png")
    p.locator(".kit-output summary").click()
    p.locator(".kit-output form").wait_for()
    p.reload()
    p.locator("[data-component=gloveL] [data-state=异常]").wait_for()
    p.locator("[data-kind]").filter(
        has=p.locator('option[value="异常与故障"]')
    ).select_option("异常与故障")
    assert p.locator(".kit-event").count() == 1
    p.set_viewport_size(dict(width=375, height=812))
    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
    p.locator("[data-component=gloveL]").click()
    p.locator("dialog [name=status]").select_option("正常")
    p.locator("dialog [name=reason]").fill("重新校准")
    p.locator("[data-kit-save]").click()
    p.locator("[data-component=gloveL] [data-state=正常]").wait_for()
    p.locator(".kit-event").get_by_text("重新校准").first.wait_for()
    p.set_viewport_size(dict(width=1280, height=900))
    worker.goto(base + "/#mine")
    worker.get_by_text("查看个人档案", exact=True).click()
    worker.locator(".dossier [data-salary]").wait_for()
    assert not worker.locator("[data-profile-note]").count()
    assert worker.locator("dialog").evaluate("el=>el.scrollWidth<=el.clientWidth")
    worker.locator("dialog [aria-label=关闭]").click()
    worker.goto(base + "/#payroll")
    worker.locator(".personal .field-slip").first.wait_for()
    assert not worker.locator('a[href="#ledger"]').count()
    assert worker.evaluate("document.documentElement.scrollWidth<=innerWidth")
    worker.goto(base + "/#availability")
    worker.locator(".field-shifts").wait_for()
    worker.locator('[data-request-day="1"][data-add-slot="0"]').click()
    assert worker.locator('[data-k="0"]').get_attribute("aria-pressed") == "true"
    worker.locator('[data-request-day="1"].draft').click()
    assert not worker.locator("[data-submit-day]").is_enabled()
    worker.locator('[data-k="0"]').click()
    with worker.expect_response("**/availability") as result:
        worker.locator("[data-submit-day]").click()
    assert result.value.ok
    chosen = result.value.json()["slots"][0]["day"]
    p.goto(base + "/#schedules?day=" + chosen)
    p.locator("[data-grid] .tt-date").first.wait_for()
    assert p.locator("[data-grid] .tt-date").count() == 7
    cell = p.locator(f'[data-cell="{chosen}"][data-kind="早班"]')
    assert "待排" in cell.inner_text()
    assert "台" in cell.locator("strong").text_content()
    p.locator("[data-pick-day]").click()
    p.locator("dialog [name=start]").fill("10:30")
    p.locator("dialog [name=end]").fill("20:00")
    p.locator("dialog form .primary").click()
    p.locator("dialog .tt-inspect").wait_for()
    assert "10:30–20:00" in p.locator("dialog .tt-focus").inner_text()
    p.locator("dialog [aria-label=关闭]").click()
    cell.click()
    p.locator("[data-existing] [data-pick]").first.click()
    assert p.locator("dialog [name=planned]").input_value() == "08:30-12:30"
    p.locator("dialog [aria-label=关闭]").click()
    p.locator('[data-step="7"]').click()
    cell.wait_for(state="detached")
    p.locator('[data-step="-7"]').click()
    cell.wait_for()
    p.locator("[data-adjust]").first.click()
    p.locator("[data-use]").first.click()
    assert p.locator("[name=action]").input_value() == "整班"
    p.locator("[name=action]").select_option("临时班")
    p.locator("dialog [name=device_id]").select_option(index=1)
    p.locator("dialog [name=task_id]").select_option(index=1)
    p.locator("dialog .primary").click()
    p.get_by_text("现场修改", exact=False).first.wait_for()
    p.locator(f'[data-cell="{chosen}"].filled').first.wait_for()
    p.locator("[data-timeline] .cv-bar").first.click()
    p.locator("dialog [data-modify]").wait_for()
    p.locator("dialog [aria-label=关闭]").click()
    worker.reload()
    worker.locator(".field-shifts").get_by_text("临时班", exact=False).wait_for()
    worker.goto(base + "/#home")
    worker.locator(".desk-hero").wait_for()
    worker.get_by_text("我的采集任务", exact=True).wait_for()
    worker.screenshot(path="data/portal-home.png")
    worker.goto(base + "/#instructions")
    worker.locator("[data-cards]").wait_for()
    assert "叠放保鲜盒" in worker.locator("[data-cards]").inner_text()
    worker.screenshot(path="data/portal-tasks.png")
    worker.goto(base + "/#records")
    worker.locator("[data-record]").first.wait_for()
    worker.screenshot(path="data/portal-records.png")
    worker.set_viewport_size(dict(width=375, height=1250))
    worker.goto(base + "/#payroll")
    worker.get_by_text("我的工资条", exact=True).first.wait_for()
    worker.screenshot(path="data/portal-wage.png", full_page=True)
    worker.close()
    # Use an empty day in the test roster, outside the worker's application window.
    p.goto(base + "/#schedules?day=2026-12-08")
    old = p.locator('[data-cell="2026-12-08"]')
    old.first.wait_for()
    assert old.count() == 2
    old.first.click()
    p.locator("dialog [data-candidates] [data-pick]").first.click()
    assert p.locator("dialog [name=planned]").input_value() == "08:30-15:30"
    assert p.locator("dialog [name=action]").input_value() == "整班"
    p.locator("dialog [aria-label=关闭]").click()
    p.goto(base + "/#schedules?day=2026-12-10")
    p.locator("[data-day-label]").filter(has_text="12月10日").wait_for()
    p.locator("[data-pick-day]").click()
    p.locator("dialog [name=start]").fill("10:30")
    p.locator("dialog [name=end]").fill("20:00")
    p.locator("dialog form .primary").click()
    p.locator("dialog [data-candidates] [data-pick]").first.click()
    assert p.locator("dialog [name=planned]").input_value() == "10:30-20:00"
    assert p.locator("dialog [name=action]").input_value() == "临时班"
    assert p.locator("dialog [name=shift]").input_value() == ""
    p.locator("dialog [name=device_id]").select_option(index=1)
    p.locator("dialog [name=task_id]").select_option(index=1)
    with p.expect_response("**/field/day") as custom:
        p.locator("dialog .primary").click()
    assert custom.value.ok, custom.value.text()
    custom_bar = p.locator(".cv-bar.cv-灵活")
    custom_bar.wait_for()
    assert "10:30–20:00" in custom_bar.inner_text()
    assert p.locator('[data-cell="2026-12-10"].filled').count() == 3
    p.locator(".cv-actions [data-start='510']").click()
    assert "08:30–10:30" in p.locator("dialog .tt-focus").inner_text()
    p.locator("dialog [aria-label=关闭]").click()
    p.goto(base + "/#schedules?day=2026-12-11")
    p.locator("[data-day-label]").filter(has_text="12月11日").wait_for()
    p.locator("[data-class]").click()
    p.locator("dialog [name=participants]").first.check()
    p.locator("dialog select[name=device_id]").select_option(index=1)
    p.locator("[data-save-training]").click()
    p.locator("[data-join-training]").wait_for()
    assert "同机培训" in p.locator(".cv-training-group").inner_text()
    p.goto(base + "/#schedules?day=2026-12-04")
    p.locator(".cv-empty").filter(has_text="试运行").wait_for()
    assert not p.locator("[data-pick-day]").is_enabled()
    assert p.locator("[data-board]").is_hidden()
    with pytest.MonkeyPatch.context() as env:
        _, out = install_cloud_mock(env, Path(os.environ["TEMP"]))
        from backend import xdata_archive

        env.setattr(
            xdata_archive,
            "DIRECTORY",
            Path(os.environ["TEMP"]).resolve() / "xdata-staging",
        )
        p.goto(base + "/#xdata")
        p.locator("#cloud-login [name=username]").fill("reader")
        p.locator("#cloud-login [name=password]").fill("local-secret")
        p.locator("#cloud-login button").click()
        p.locator("#report .meters").wait_for()
        assert "河南现场" in p.locator("#report").inner_text()
        assert (
            not p.locator("#cloud-download").count()
            and not p.locator("[data-export]:visible").count()
        )
        with p.expect_response("**/cloud/42/sync") as result:
            p.locator("#sync-cloud").click()
        assert result.value.ok, result.value.text()
        print("sync response", result.value.text(), flush=True)
        p.locator("#sync-cloud:enabled").wait_for()
        assert any(
            k in p.locator(".cloud-ops [role=status]").inner_text()
            for k in ("数据未变", "已核对并保存")
        ), problems
        p.locator("#disconnect").click()
        assert out.wait(3)
    check_accounts(browser, p, base)
    assert not problems, problems
    print("Cloud-backed workspace passed.")


def run_mobile(browser, base):
    """Check phone layouts using only an isolated, synthetic field roster."""
    from tests.test_roster import synthetic_roster
    from backend.core import connect, Context
    from backend.field import bind, Binding
    from contextlib import closing

    synthetic_roster(Path(os.environ["TEMP"]))
    with closing(connect()) as db:
        bind(Binding(account="数采员甲", password="test-field-123"), Context(db))
    errors = []
    for username, password in [
        ("admin", "test-operator"),
        ("数采员甲", "test-field-123"),
    ]:
        phone = browser.new_context(
            viewport=dict(width=375, height=667),
            device_scale_factor=2,
            is_mobile=True,
            has_touch=True,
            locale="zh-CN",
        )
        p = phone.new_page()
        p.set_default_timeout(8000)
        p.on("pageerror", lambda e: errors.append(str(e)))

        def check(route):
            issues = p.evaluate("""() => {
                const issues = []
                if (document.documentElement.scrollWidth > innerWidth + 1)
                    issues.push('page width ' + document.documentElement.scrollWidth)
                for (const el of document.querySelectorAll('dialog[open],input,select,textarea')) {
                    if (!el.clientWidth || ['radio','checkbox','hidden'].includes(el.type)) continue
                    if (el.matches('dialog')) {
                        if (el.scrollWidth > el.clientWidth+1) issues.push('dialog overflow')
                    } else if (parseFloat(getComputedStyle(el).fontSize)<16) issues.push('small '+el.type)
                }
                if (document.body.innerText.includes('加载未完成')) issues.push('load failed')
                return [...new Set(issues)]
            }""")
            if issues:
                errors.append((username, route, p.viewport_size, issues))

        p.goto(base)
        p.locator("[name=username]").fill(username)
        p.locator("[name=password]").fill(password)
        check("login")
        p.locator("form button").first.tap()
        p.locator("#out").wait_for()
        staff = username == "admin"
        if staff:
            p.locator("#menu").tap()
            p.locator(".rail.open").wait_for()
            p.screenshot(path="data/mobile-menu.png", scale="css")
            p.touchscreen.tap(350, 32)
            p.locator(".rail").wait_for(state="hidden")
            assert p.locator("#menu").get_attribute("aria-expanded") == "false"
            p.locator("#menu").tap()
            p.locator('.rail a[href="#mine"]').tap()
            p.get_by_text("修改个人密码", exact=True).wait_for()
            p.locator("#menu").tap()
            p.locator("[aria-label=关闭菜单]").tap()
            p.locator(".rail").wait_for(state="hidden")
        else:
            p.locator('.bottom a[href="#availability"]').tap()
            p.locator(".bottom .active[href='#availability']").wait_for()
        routes = p.locator(".rail a" if staff else ".bottom a").evaluate_all(
            "els => els.map(a=>a.hash)"
        )
        if not staff:
            routes.extend(["#instructions", "#records"])
        for route in dict.fromkeys(routes):
            p.goto(base + "/" + route)
            if not staff and route in ("#instructions", "#records"):
                p.locator(
                    "[data-cards]" if route == "#instructions" else ".desk form"
                ).wait_for()
            elif not staff and route == "#payroll":
                p.locator(".field-top").wait_for()
            else:
                p.wait_for_function(
                    "hash => document.querySelector('.rail a.active,.bottom a.active')?.hash === hash",
                    arg=route,
                )
            p.wait_for_load_state("networkidle")
            p.locator("#page > :not(style,.loading)").first.wait_for(state="attached")
            for w, h in [(375, 667), (844, 390), (390, 844), (956, 440), (320, 568)]:
                p.set_viewport_size(dict(width=w, height=h))
                p.wait_for_function("w => innerWidth === w", arg=w)
                check(route)
            p.set_viewport_size(dict(width=375, height=667))
            if route in (
                "#payroll",
                "#schedules",
                "#home",
                "#overview",
                "#availability",
            ):
                p.screenshot(
                    path=f"data/mobile-{username}-{route[1:]}.png", scale="css"
                )
            if route == "#users":
                p.locator("[data-member]").first.tap()
                p.locator("[data-salary]").wait_for()
                check("profile")
                p.set_viewport_size(dict(width=844, height=390))
                p.locator("[data-profile-note] textarea").fill("手机端演示")
                check("profile landscape")
                p.locator("dialog [aria-label=关闭]").first.tap()
                p.set_viewport_size(dict(width=375, height=667))
            if route == "#schedules":
                p.locator('[data-cell][data-kind="中班"]').first.tap()
                p.locator("dialog .tt-inspect").wait_for()
                check("week timetable")
                p.locator("dialog [aria-label=关闭]").first.tap()
                axis = p.locator(".cv-scroll")
                assert axis.evaluate("el=>el.scrollWidth<=el.clientWidth")
                p.locator("[data-zoom]").tap()
                assert axis.evaluate("el=>el.scrollWidth>el.clientWidth")
                check("zoomed timetable")
                p.locator("[data-zoom]").tap()
                p.locator("[data-adjust]").first.tap()
                p.locator(".field-part").first.wait_for()
                check("shift editor")
                p.locator("dialog [aria-label=关闭]").first.tap()
            if route == "#payroll":
                with p.expect_response("**/field/wages?*"):
                    p.locator(".field-top form button").first.tap()
                p.locator(".field-kpi").first.wait_for()
            if route == "#availability":
                p.locator('[data-apply-day="1"]').tap()
                p.locator("[data-add-time]").tap()
                p.locator("dialog [name=start]").fill("13:20")
                check("shift request")
                p.locator("dialog [aria-label=关闭]").first.tap()
            if route == "#devices":
                p.locator("[data-component=host]").tap()
                p.locator("dialog .kit-form").wait_for()
                check("device detail")
                p.locator("dialog [aria-label=关闭]").first.tap()
                p.locator("[data-kit-edit]").tap()
                p.locator("dialog [data-key=software]").wait_for()
                check("equipment editor")
                p.locator("dialog [aria-label=关闭]").first.tap()
        print(username, routes, errors, flush=True)
        phone.close()
    assert not errors, errors


if __name__ == "__main__":
    (root / "data").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root / "data") as t:
        os.environ.update(
            TEMP=t, TMP=t, TMPDIR=t, DCMS_DB=t + "/demo.db", DCMS_DEMO="1"
        )
        mobile = "--mobile" in sys.argv
        if "--operations" in sys.argv or mobile:
            from tests.test_operations import working
            import pytest

            env = pytest.MonkeyPatch()
            working(Path(t).resolve(), env)
            run = run_mobile if mobile else run_cloud_workspace
        edge = Path("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe")
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        server = uvicorn.Server(
            uvicorn.Config(
                "backend.main:app", host="127.0.0.1", port=port, log_level="warning"
            )
        )
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        for i in range(200):
            if server.started:
                break
            time.sleep(0.1)
        with sync_playwright() as p:
            b = (
                p.webkit.launch()
                if mobile
                else p.chromium.launch(
                    executable_path=os.getenv(
                        "DCMS_BROWSER", str(edge) if edge.is_file() else None
                    )
                )
            )
            try:
                run(b, f"http://127.0.0.1:{port}")
            finally:
                b.close()
                server.should_exit = True
                thread.join(timeout=5)
