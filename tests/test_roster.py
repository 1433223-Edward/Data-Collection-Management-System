from contextlib import closing
from openpyxl import Workbook
from backend.core import connect
from backend.xdata_client import SAMPLE
from backend.field_roster import attendance, matches
import pytest
from scripts.connect_roster import bind
from tests.test_operations import ops as ops


def synthetic_roster(folder):
    path = folder / "roster.xlsx"
    book = Workbook()
    sheet = book.active
    sheet.title = "人员对照"
    sheet["B5"] = "示例"
    sheet.append(
        [
            None,
            "CSV 原始账号",
            "标准姓名",
            "标准拼音",
            "人员身份",
            "参与状态",
            "工资核算",
        ]
    )
    sheet.append([None, "数采员甲", "测试甲", "ceshijia", "采集学生", "在岗", "计入"])
    sheet.append(
        [
            None,
            "离职账号",
            "测试乙",
            "ceshiyi",
            "采集学生",
            "仅来一次后退出",
            "private-pay",
        ]
    )
    sheet.append([None, "管理账号", "测试丙", "ceshibing", "项目组管理人员", "在岗"])
    plan = book.create_sheet("标准排班")
    plan["B5"] = "示例"
    plan.append(
        [
            None,
            "日期",
            "统计对象",
            "姓名",
            "班次",
            "到场时间段",
            "仅时长(分钟)",
            "计薪日",
            "手选班型",
        ]
    )
    for shift, period in (("早班", "08:30-09:30"), ("晚班", "17:30-18:30")):
        plan.append(
            [None, SAMPLE[0], "数采员甲", "测试甲", shift, period, None, None, "临时班"]
        )
    plan.append(
        [None, SAMPLE[1], "数采员甲", "测试甲", "原班", None, None, None, "排除"]
    )
    book.save(path)
    with closing(connect()) as db:
        bind(db, path, "河南现场")
    return path


def test_roster_scope(ops, tmp_path):
    client, _ = ops
    path = synthetic_roster(tmp_path)
    r = client.get("/api/v1/roster")
    assert (
        r.status_code == 200
        and "private-pay" not in r.text
        and str(tmp_path) not in r.text
    )
    p, q, m = r.json()["members"]
    assert [p["group"], q["group"], m["group"]] == ["active", "left", "management"]
    assert p["scheduledDays"] == 1 and len(p["plan"][SAMPLE[0]]) == 2
    assert p["attendanceDays"] == p["pairedDays"] == 1
    assert p["attendanceMinutes"] == 120
    assert p["efficiency"] == pytest.approx(p["daily"][0]["uploaded"] / 2)
    assert p["daily"][1]["efficiency"] is None
    assert q["attendanceMinutes"] is None and q["efficiency"] is None
    assert q["strict"] == 0 and not q["tasks"]
    result = client.get("/api/v1/analytics").json()
    assert result["fieldSite"] == "河南现场"
    assert result["totals"]["strictMs"] == 2400322
    assert p["strict"] == result["totals"]["strict"]
    assert {r["user_id"] for r in result["lines"]} == {"51"}
    for key in result["choices"]:
        assert {r["id"] for r in result["choices"][key]} == {
            r[key] for r in result["lines"]
        }
    assert "数采员乙" not in str(result)
    assert not client.get("/api/v1/analytics?user_id=52").json()["matchedRows"]
    assert (
        client.get("/api/v1/roster?start=2026-01-01&end=2026-01-02").json()["members"][
            0
        ]["strict"]
        is None
    )
    report = client.post(
        "/api/v1/reports", json=dict(kind="周报", end=SAMPLE[1])
    ).json()
    assert "河南现场" in report["body"] and "0.67 h" in report["body"]
    path.rename(tmp_path / "moved.xlsx")
    for route in ("analytics", "roster"):
        assert client.get("/api/v1/" + route).status_code == 503


def test_attendance():
    def slot(period="", minutes="", action="整班"):
        return dict(period=period, minutes=minutes, action=action)

    assert attendance([slot("10:00-12:00"), slot("15:30-22:30")]) == (540, "")
    assert attendance([slot("08：30–12:30")]) == (240, "")
    assert attendance([slot(minutes="90")]) == (90, "")
    for slots in (
        [],
        [slot()],
        [slot("9:00-10:00"), slot()],
        [slot(minutes="60", action="排除")],
        [slot("09:00-11:00"), slot("10:30-12:30")],
        [slot("12:00-08:00")],
        [slot("9:00-10:00", "30")],
    ):
        assert attendance(slots)[0] is None


def test_unique_raw_accounts_only():
    people = {"pinyin1": {}}
    one = dict(identity_id="a", display_name="PinYin1")
    assert matches([one, one], people) == {"a": "pinyin1"}
    assert matches([one, dict(one, identity_id="b")], people) == {}
    assert matches([one, dict(one, display_name="pinyin")], people) == {}
    assert matches([dict(one, display_name="pinyin")], people) == {}
