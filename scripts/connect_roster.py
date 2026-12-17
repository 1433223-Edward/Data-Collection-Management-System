"""Bind a local schedule workbook to the current operations workspace."""

import argparse
import sys
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.core import Context, audit, connect, save, setting
from backend.cloud_metrics import profiles


def bind(db, path, site):
    c = Context(db)
    scene = setting(c, "cloud_scene")
    if not scene or not site.strip():
        raise ValueError("需使用云端工作库和有效现场名称")
    db.execute("begin immediate")
    with db:
        save(
            c,
            "field_roster",
            dict(path=str(path.resolve(strict=True)), site=site.strip(), scene=scene),
        )
        roster = profiles(c, None, None)
        members = roster["members"]
        matched = sum(bool(m["tasks"]) for m in members)
        if not matched:
            raise ValueError("近期批次未匹配任何账号，未更改现场设置")
        audit(c, "关联现场名单", site)
    print(site, len(members), "人，最近同步范围内有记录", matched, "人")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("file", type=Path)
    parser.add_argument("--site", required=True)
    args = parser.parse_args()
    path = ROOT / "data/operations.db"
    with closing(connect(path.resolve(strict=True))) as db:
        bind(db, args.file, args.site)
