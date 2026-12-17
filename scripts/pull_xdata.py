"""Fetch once from staging. Keep DCMS snapshots separate from demo and payroll."""

import sys, sqlite3

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.check_xdata import main
from backend.xdata_archive import DIRECTORY, persist as save_archive


def persist(scene, params, result, logs):
    bid = save_archive(scene, params, result, logs, DIRECTORY)["id"]
    path = DIRECTORY / f"scene-{scene}.db"
    print(f"已保存并校验批次 #{bid}，共 {len(logs)} 份响应。")
    print(path)
    from scripts.xdata_summary import report

    print("本地汇总日报", report(path, bid))
    return path, bid


def status(step):
    from backend.core import now

    DIRECTORY.mkdir(exist_ok=True, parents=True)
    with (DIRECTORY / "pull-status.log").open("a", encoding="utf-8") as stream:
        print(now(), step, file=stream)


if __name__ == "__main__":
    try:
        sys.exit(main(persist, status))
    except sqlite3.Error as exc:
        status(type(exc).__name__)
        sys.exit("保存失败，请检查归档目录权限与可用空间。")
