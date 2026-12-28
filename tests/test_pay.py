"""All business samples are fictional, ISO times in Asia/Shanghai."""

import base64
from io import BytesIO

import pytest
from openpyxl import Workbook, load_workbook

from backend.pay_import import parse
from backend.pay_rules import DEFAULT, LEGACY, calculate, shift_kind
from tests.conftest import login


@pytest.mark.parametrize(
    "strict,total",
    [
        ("0", "37.00"),
        (".9", "50.50"),
        ("1", "52.00"),
        ("1.5", "64.50"),
        ("2", "77.00"),
        ("2.1", "80.00"),
        ("2.7", "98.00"),
        ("3", "107.00"),
    ],
)
def test_strict(strict, total):
    assert calculate(DEFAULT, "晚班", False, "3", strict, strict)["total"] == total


def test_boundaries():
    assert calculate(DEFAULT, "早班", False, "0", "0", "0")["total"] == "24.00"
    assert calculate(DEFAULT, "早班", False, "2", "0", "0")["bonus"] == "4.00"
    assert calculate(DEFAULT, "早班", True, "3", "3", "3")["total"] == "122.00"
    assert calculate(DEFAULT, "临时班", True, "3", "2", "2")["total"] == "70.00"
    assert (
        calculate(DEFAULT, "临时班", False, "3", "2.0005", "2.0005")["total"] == "60.02"
    )
    pay = calculate(DEFAULT, "中班", False, "3", "1", "2")
    assert (pay["plan_a"], pay["plan_b"]) == ("52.00", "72.00")
    assert calculate(LEGACY, "原班", False, "3", "3", "3")["total"] == "95.00"
    assert calculate(LEGACY, "原班", True, "7", "7", "7")["total"] == "280.00"
    assert shift_kind(["早班", "临时班"]) == "整班＋临时"
    assert shift_kind(["早班", "晚班"]) == "多整班"
    assert shift_kind(["早班", "早班"]) is None
    with pytest.raises(ValueError):
        calculate(DEFAULT, "早班", False, "2", "3", "3")


@pytest.mark.parametrize(
    "kind,minutes,holiday,base,bonus,performance,total",
    [
        ("多整班", 540, False, "54.00", "10.00", "70.00", "134.00"),
        ("整班＋临时", 450, False, "45.00", "10.00", "70.00", "125.00"),
        ("整班＋临时", 451, True, "60.13", "14.00", "80.00", "154.13"),
    ],
)
def test_daily_tiers(kind, minutes, holiday, base, bonus, performance, total):
    pay = calculate(DEFAULT, kind, holiday, 4, 2, "3.25", allowance_minutes=minutes)
    assert [pay[k] for k in ("base", "bonus", "performance", "total")] == [
        base,
        bonus,
        performance,
        total,
    ]
    with pytest.raises(ValueError):
        calculate(DEFAULT, kind, holiday, 4, 2, 3)


def test_files():
    w = Workbook()
    s = w.active
    s.title = "标准排班"
    s.append(["统计对象", "日期", "手选班型", "班次", "到场时间段"])
    s.append(["s01", "2026-12-09", "整班", "早班", "8:30-12:30"])
    b = BytesIO()
    w.save(b)
    assert parse("手动排班.xlsx", b.getvalue(), {})[0]["period"] == [510, 750]
    text = "统计对象,上传时长小时,通过时长小时,不考虑触觉问题的通过时长小时,未筛选条数\ns01,3,1,2,1\n合计,3,1,2,1"
    assert len(parse("collectors-2026-12-08.csv", text.encode("gb18030"), {})) == 1


path = "/api/v1/"
simulation = path + "payroll/simulate"
curve = path + "payroll/curve"


def test_public_minute_salary(client):
    client.headers.pop("Authorization")
    shift = {"kind": "中班", "holiday": False}
    proposed = dict(**shift, uploaded_minutes=180, passed_minutes=126, gap_minutes=30)
    result = client.post(simulation, json=proposed).json()
    percent = dict(**shift, uploaded_minutes=180, rate="70.00", gap_minutes=30)
    assert result == client.post(simulation, json=percent).json()
    assert result["total"] == result["plan_b"] == "92.00"
    assert result["plan_a"] == "80.00"
    assert (result["strict"], result["effective"]) == ("2.1", "2.5")
    assert "curve" not in result
    assert client.post(curve, json=proposed).status_code == 401
    hours = client.post(
        simulation, json=dict(**shift, uploaded=3, rate=70, gap=".5")
    ).json()
    for key in ("total", "base", "bonus", "performance", "plan_a", "plan_b"):
        assert result[key] == hours[key]
    full_gap = {**percent, "gap_minutes": 54}
    assert client.post(simulation, json=full_gap).json()["total"] == "101.60"


def test_minute_rounding_and_limits(client):
    # Exact totals include half-cent ties that disappear when hours are rounded first.
    for kind, holiday, minutes, rate, total in (
        ("临时班", False, 5, 1, "0.03"),
        ("临时班", True, 2, 3, "0.04"),
        ("临时班", False, 150, "80.02", "60.02"),
        ("中班", True, 2, 1, "40.11"),
        ("中班", False, 62, 97, "47.13"),
        ("整班＋临时", True, 125, 98, "112.93"),
        ("早班", False, 0, 0, "24.00"),
        ("临时班", False, 1440, 100, "720.00"),
    ):
        data = {
            "kind": kind,
            "holiday": holiday,
            "uploaded_minutes": minutes,
            "rate": rate,
        }
        if kind == "整班＋临时":
            data["minutes"] = 451
        result = client.post(simulation, json=data).json()
        assert result["total"] == total, data


def test_minute_curve(client):
    fields = {"kind": "多整班", "holiday": False, "minutes": 540}
    minutes = dict(**fields, uploaded_minutes=240, passed_minutes=120, gap_minutes=75)
    hours = dict(**fields, uploaded=4, rate=50, gap="1.25")
    sample = client.post(curve, json=minutes).json()
    costs = sample.pop("curve")
    assert len(costs) == 10 and costs == client.post(curve, json=hours).json()["curve"]
    assert sample == client.post(simulation, json=minutes).json()
    assert sample["total"] == "134.00"
    short = {"kind": "临时班", "holiday": False, "uploaded_minutes": 5, "rate": 1}
    sample = client.post(curve, json=short).json()
    assert sample["total"] == "0.03" and sample["curve"] == ["30.00"] * 10
    short["uploaded_minutes"] = 0
    assert client.post(curve, json=short).json()["curve"] == []
    login(client, "s01")
    assert client.post(curve, json=minutes).status_code == 403


def test_invalid_minutes(client):
    valid = {"kind": "早班", "holiday": False, "uploaded_minutes": 180, "rate": 70}
    for patch in (
        {"uploaded_minutes": -1},
        {"uploaded_minutes": 1441},
        {"uploaded_minutes": True},
        {"uploaded_minutes": 150.5},
        {"passed_minutes": 126},
        {"rate": 70.001},
        {"rate": 101},
        {"rate": -1},
        {"rate": None},
        {"uploaded": 3},
        {"gap": 0},
        {"gap_minutes": 55},
        {"gap_minutes": 0.5},
        {"gap_minutes": -1},
        {"gap_minutes": True},
        {"holiday": 1},
        {"kind": "多整班"},
        {"kind": "整班＋临时", "minutes": 450.5},
    ):
        response = client.post(simulation, json={**valid, **patch})
        assert response.status_code in (400, 422), patch
    omitted = {k: v for k, v in valid.items() if k != "rate"}
    for patch in (
        {},
        {"passed_minutes": 181},
        {"passed_minutes": 1.5},
        {"passed_minutes": False},
    ):
        assert client.post(simulation, json={**omitted, **patch}).status_code in (
            400,
            422,
        )
    assert client.post(curve, json=omitted).status_code in (400, 422)
    mixed = {
        "kind": "早班",
        "holiday": True,
        "uploaded": 3,
        "rate": 60,
        "gap_minutes": 2,
    }
    assert client.post(simulation, json=mixed).status_code in (400, 422)


def test_student_rates_and_other_policies(client, monkeypatch):
    policy = dict(DEFAULT, basis="A", holidays=["2026-12-21"], workdays=["2026-12-26"])
    monkeypatch.setattr("backend.pay.rule_for", lambda c, day: ("管理用名称", policy))
    public = path + "payroll/public"
    assert client.get(public).json() == {"version": "管理用名称", "rule": policy}
    client.headers.pop("Authorization")
    assert client.get(public + "?student=true").json() == {
        "rule": {k: v for k, v in policy.items() if k not in ("holidays", "workdays")}
    }
    request = {
        "kind": "中班",
        "holiday": False,
        "uploaded_minutes": 180,
        "rate": 70,
        "gap_minutes": 30,
    }
    result = client.post(simulation, json=request).json()
    assert result["total"] == "80.00" and result["plan_b"] == "92.00"
    policy.update(LEGACY)
    result = client.post(simulation, json=request).json()
    assert result["model"] == "V1" and result["total"] == "81.25"


def submit(client, content, commit=True):
    return client.post(
        path + "imports",
        files={"file": ("data.csv", content.encode())},
        data={"commit": commit},
    )


def test_closed_loop(client, c):
    day = "2026-12-09"
    uid = 40
    c.db.execute(
        "insert into shifts(site_id,user_id,day,start,end,kind,status) values(1,?,?,750,1050,'中班','已确认')",
        (uid, day),
    )
    query = "?user_id=40&start=" + day + "&end=" + day

    def current():
        return client.get(path + "payroll" + query).json()[0]

    client.post(path + "payroll/recalculate", json=dict(start=day, end=day))
    assert current()["status"] == "待核缺CSV" and current()["total"] is None
    csv = "统计对象,日期,上传时长小时,通过时长小时,不考虑触觉问题的通过时长小时,未筛选条数\ns30,2026-12-09,3,1,2,1"
    assert submit(client, csv, False).json()["people_days"] == 1
    assert submit(client, csv).status_code == 200
    assert submit(client, csv).json()["duplicate"]
    assert len(client.get(path + "quality" + query).json()) == 1
    assert current()["status"] == "暂算待审"
    pid = current()["id"]

    def act(action):
        return client.post(path + "payroll/action", json=dict(ids=[pid], action=action))

    assert act("confirm").status_code == 400
    updated = csv.replace("3,1,2,1", "3,2,2,0")
    batch = submit(client, updated).json()["id"]
    assert current()["total"] == "77.00"
    assert client.post(path + f"imports/{batch}/revoke").status_code == 200
    assert current()["total"] == "72.00"
    batch = submit(client, updated).json()["id"]
    assert act("confirm").status_code == 200 and act("settle").status_code == 200
    assert act("settle").status_code == 400
    assert client.post(path + f"imports/{batch}/revoke").status_code == 400
    assert submit(client, updated.replace("3,2", "4,2")).status_code == 400
    cfg = dict(DEFAULT, base=[9, 10])
    assert (
        client.post(
            path + "payroll/rules", json=dict(rule=cfg, version="V3", since=day)
        ).status_code
        == 200
    )
    result = client.post(
        path + "payroll/replay", json=dict(rule=cfg, start=day, end=day, user_id=uid)
    ).json()
    assert result["delta"] == "15.00"
    client.post(path + "payroll/recalculate", json={})
    assert current()["total"] == "77.00" and current()["version"] == "V2"
    changes = dict(delta="2.01", stamp="q1", reason="设备补偿")
    assert client.post(path + f"payroll/adjust/{pid}", json=changes).status_code == 200
    assert client.post(path + f"payroll/adjust/{pid}", json=changes).status_code == 400
    assert current()["total"] == "77.00"
    assert (
        load_workbook(
            BytesIO(
                base64.b64decode(
                    client.get(path + "payroll/export" + query).json()["content"]
                )
            )
        )
        .active["K2"]
        .value
        == 77
    )
    login(client, "s01")
    for route in (
        "payroll" + query,
        "payroll/export" + query,
        "payroll/history/" + str(pid),
        "quality" + query,
        "imports",
    ):
        assert client.get(path + route).status_code == 403
    assert act("confirm").status_code == 403
    assert submit(client, csv).status_code == 403


def test_multisegment(client):
    text = "日期,统计对象,上传时长,严格通过时长,未筛选条数,段号\n2026-12-10,s29,1,1,0,a\n2026-12-10,s29,2,1,0,b"
    assert submit(client, text.replace(",b", ",a")).status_code == 400
    assert submit(client, text).status_code == 200
    assert (
        submit(
            client,
            "日期,统计对象,手选班型,班次,到场时间段\n2026-12-10,s29,整班,中班,12:30-17:30",
        ).status_code
        == 400
    )
    w = Workbook()
    s = w.active
    s.title = "标准排班"
    s.append(["统计对象", "日期", "手选班型", "班次", "到场时间段"])
    s.append(["s29", "2026-12-10", "整班", "早班", "8:30-12:30"])
    s.append(["s29", "2026-12-10", "临时班", "中班", "13:30-14:30"])
    b = BytesIO()
    w.save(b)
    r = client.post(
        path + "imports",
        files={"file": ("book.xlsx", b.getvalue())},
        data={"commit": True},
    )
    assert r.status_code == 200, r.text
    first = client.get(
        path + "payroll?user_id=39&start=2026-12-10&end=2026-12-10"
    ).json()[0]
    assert first["base"] == "30.00"
    assert first["bonus"] == "7.00"
    assert first["total"] == "77.00"
    s["C3"], s["D3"], s["E3"] = "整班", "晚班", "17:30-22:30"
    b = BytesIO()
    w.save(b)
    response = client.post(
        path + "imports",
        files={"file": ("book.xlsx", b.getvalue())},
        data={"commit": True},
    )
    assert response.status_code == 200, response.text
    double = client.get(
        path + "payroll?user_id=39&start=2026-12-10&end=2026-12-10"
    ).json()[0]
    assert double["base"] == "54.00"
    assert double["bonus"] == "7.00"
    assert double["total"] == "101.00"
