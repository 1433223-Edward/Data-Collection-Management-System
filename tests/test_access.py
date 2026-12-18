"""A field site has three login identities and one active scheduling delegation."""

from tests.test_operations import ops as ops
from tests.test_field import site as site
from tests.conftest import login
from backend.core import today

BASE = "/api/v1/"
PASS = "example-only-234"


def create(site, role, username, **kw):
    r = site.post(
        BASE + "users",
        json=dict(
            role=role,
            username=username,
            name=username,
            password=PASS,
            reason="已确认",
            **kw,
        ),
    )
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_permissions(site):
    observer = create(site, "admin", "view")
    a, b = [create(site, "lead", n) for n in ["first", "second"]]
    assert site.post(BASE + "applications", json={}).status_code == 410
    assert site.post(BASE + "users", json={"role": "manager"}).status_code == 400
    assert (
        site.post(BASE + "settings", json={"roles": {"student": ["pay"]}}).status_code
        == 403
    )
    assert (
        site.post(
            BASE + "schedule-lead", json={"uid": observer, "previous": None}
        ).status_code
        == 400
    )
    assert (
        site.post(BASE + "schedule-lead", json={"uid": a, "previous": None}).status_code
        == 200
    )
    assert (
        site.post(BASE + "schedule-lead", json={"uid": b, "previous": None}).status_code
        == 409
    )
    login(site, "view", PASS)
    assert site.get(BASE + "auth/me").json()["readOnly"]
    assert "salary" in site.get(BASE + "roster").json()["members"][0]
    assert site.get(BASE + "field/wages?reports=true").status_code == 200
    assert not site.get(BASE + "work/tasks").json()["editable"]
    for path in (
        "users",
        "settings",
        "field/day",
        "field/binding",
        "work/assign",
        "cloud/42/sync",
        "inventory",
        "assets",
        "schedule-lead",
        "payroll/action",
        "recruit/config",
    ):
        assert site.post(BASE + path, json={}).status_code == 403, path
    current = None
    for name, write in [("first", True), ("second", False)]:
        login(site, name, PASS)
        me = site.get(BASE + "auth/me").json()
        assert ("plan" in me["permissions"]) == write
        assert site.get(BASE + "field/day?day=" + today()).json()["canEdit"] == write
        assert site.get(BASE + "work/tasks").json()["editable"] == write
        assert site.get(BASE + "work/devices").status_code == 200
        p = site.get(BASE + "roster").json()["members"][0]
        assert "salary" not in p and "note" not in p
        for path in ("field/wages", "settings", "users/1"):
            assert site.get(BASE + path).status_code == 403
        assert site.post(BASE + "tasks/assign", json={}).status_code == 403
        if write:
            current = site.headers["Authorization"]
    login(site, "admin", "test-operator")
    assert (
        site.post(BASE + "schedule-lead", json={"uid": b, "previous": a}).status_code
        == 200
    )
    site.headers["Authorization"] = current
    assert "plan" not in site.get(BASE + "auth/me").json()["permissions"]


def test_manual_registration(site):
    uid = create(site, "student", "new-hire", cloudAccount="new-cloud")
    login(site, "new-hire", PASS)
    assert "salary" in site.get(BASE + f"field/profile/{uid}").json()["members"][0]
    assert site.get(BASE + "field/wages").json()["mode"] == "personal"
    assert site.get(BASE + "work/instructions").status_code == 200
    for path in (
        "work/devices",
        "roster",
        "field/profile/1",
        "field/day?day=" + today(),
    ):
        assert site.get(BASE + path).status_code == 403
