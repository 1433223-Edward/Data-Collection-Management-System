"""Interactive, one-day XData staging check. No DCMS database or server startup."""

import sys
import getpass
import warnings
from datetime import datetime, date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.core import TZ
from backend.xdata import window
from backend.xdata_check import fetch, UP, PASS
from backend.xdata_client import Client, Problem, check, STAGING


def printable(value):
    return "".join(c for c in str(value) if c.isprintable())


def choose_scene(items):
    print("可读场景")
    for i, scene in enumerate(items, 1):
        print(
            f"  {i}. {printable(scene['name'])}  ID {scene['scene_id']}  {printable(scene.get('status', ''))}"
        )
    while True:
        raw = input("选择序号（回车选第 1 项，q 退出） ").strip() or "1"
        if raw.lower() == "q":
            raise KeyboardInterrupt
        if raw.isdecimal() and len(raw) <= 9 and 1 <= int(raw) <= len(items):
            return items[int(raw) - 1]["scene_id"]
        print("请填写列表左侧的序号。")


def inspect_day(
    day, credentials, transport=None, *, persist=None, status=lambda step: None
):
    cfg = dict(mode="live", source=STAGING, scene=None)
    params = window(day, day, "captured", "")

    def select(items):
        status("等待选择场景")
        return choose_scene(items)

    status("登录及检查场景授权")
    with Client(cfg, transport, credentials=credentials, choose_scene=select) as api:
        status("读取报表并对账")
        print(f"正在对账 {printable(api.name)} · {day}（上海采集日）…")
        result = fetch(api, params)
        totals = result["totals"]["tasks"]
        scene = api.scene
    print(
        f"数据核对通过，临时会话已注销。场景 ID {scene}，截止 {printable(params['as_of'])}"
    )
    if not totals["uploaded_count"]:
        print("该日没有上传记录，可换一个有采集的日期再试。")
    else:
        print(
            f"上传 {totals['uploaded_count']} 条，严格通过 {totals['passed_count']} 条，待筛 {totals['uploaded_count'] - totals['screened_count']} 条。"
        )
        for label, field in (("上传", UP), ("严格通过", PASS)):
            value = totals[field]
            missing = totals[field[:-2] + "missing_count"]
            amount = (
                "暂无时长"
                if value is None
                else f"{value:,} ms（{value / 3600000:.4f} 小时）"
            )
            print(f"{label}  {amount}，缺时长 {missing} 条")
    if persist:
        status("保存独立批次")
        persist(scene, params, result, api.logs)
        status("已完成")
    else:
        print(f"以后如需接入 DCMS 场地 1，映射配置为 XDATA_BINDINGS=1:{scene}")
        print("本次未保存报表，未写入 DCMS。")


def main(persist=None, status=lambda step: None):
    print("DCMS · XData 预发布单次拉取" if persist else "DCMS · XData 预发布只读测试")
    if persist:
        print(
            "保存当日统计明细及对账快照到 data/xdata-staging 独立库，不写入演示库或工资。"
        )
    print(STAGING)
    print("仅使用该预发布环境的 XData 账号。不会保存凭据或导入成绩。按 Ctrl+C 取消。")
    if not sys.stdin.isatty():
        print("请双击 test-xdata.cmd 在本机终端中运行。")
        return 1
    try:
        status("等待输入日期")
        default = (datetime.now(TZ).date() - timedelta(days=1)).isoformat()
        while True:
            raw = (
                input(f"采集日期 YYYY-MM-DD（回车默认 {default}） ").strip() or default
            )
            try:
                day = date.fromisoformat(raw)
                if raw == day.isoformat():
                    break
            except ValueError:
                pass
            print("请按 YYYY-MM-DD 输入有效日期。")
        status("等待本机登录")
        user = input("XData 预发布账号 ").strip()
        check(user, "账号不能为空")
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            password = getpass.getpass("XData 预发布密码（输入时不显示） ")
        check(password, "密码不能为空")
        inspect_day(
            raw, dict(username=user, password=password), persist=persist, status=status
        )
        return 0
    except (EOFError, KeyboardInterrupt):
        status("已取消")
        print("已取消。")
    except getpass.GetPassWarning:
        status("终端无法隐藏输入")
        print("当前终端无法隐藏输入，请改用本机终端。")
    except Problem as exc:
        import re

        code = re.search(r"HTTP [0-9]{3} · [A-Z_]+", str(exc))
        status(code.group() if code else "校验失败，请查看终端")
        print("测试未通过。", printable(exc))
    except (
        KeyError,
        ValueError,
        AttributeError,
        TypeError,
        OverflowError,
        OSError,
    ) as exc:
        status(type(exc).__name__)
        print("测试中断，请检查网络及云端返回格式。")
    return 1


if __name__ == "__main__":
    sys.exit(main())
