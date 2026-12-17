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
