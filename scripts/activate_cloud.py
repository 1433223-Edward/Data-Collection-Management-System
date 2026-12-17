"""Create a clean local workspace for one verified staging scene. Never overwrite an existing database."""

from pathlib import Path
import sys, sqlite3, secrets, time
from datetime import datetime
from contextlib import closing

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.bootstrap import initialize
from backend.core import Context, connect, setting, audit
from backend.xdata_archive import archive
from backend.xdata_client import sha, valid_id, STAGING
from backend.cloud_metrics import facts, metrics


def snapshot(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        raise ValueError("备份已存在")
    with closing(sqlite3.connect(target)) as dest:
        source.backup(dest)
        if dest.execute("pragma integrity_check").fetchone()[0] != "ok":
            raise ValueError("备份校验失败")


def activate(folder, scene, carry=False):
    if not valid_id(scene):
        raise ValueError("场景无效")
    target = folder / "operations.db"
    if target.exists() or target.is_symlink():
        raise ValueError("工作库已存在，拒绝覆盖")
    backup = folder / "backups" / datetime.now().strftime("before-cloud-%Y%m%d-%H%M%S")
    saved = None
    with archive(scene) as arc:
        if arc is None:
            raise ValueError("请先拉取场景快照")
        batches = arc.db.execute(
            "select id,start,end,digest,snapshot from xdata_batches where scene=? and source=? and basis='captured' and status='已对账' and error is null order by id desc",
            (scene, STAGING),
        ).fetchall()
        if not batches:
            raise ValueError("没有已对账的采集日")
        for b in batches:
            if sha(b["snapshot"].encode()) != b["digest"]:
                raise ValueError("批次摘要不一致")
            pages = arc.db.execute(
                "select payload,digest from xdata_pages where batch_id=?", (b["id"],)
            ).fetchall()
            if not pages or not all(sha(p[0]) == p[1] for p in pages):
                raise ValueError("响应页校验失败")
        snapshot(arc.db, backup / f"scene-{scene}.db")
    latest = batches[0]
    days, _, items = facts(scene, latest["start"], latest["end"])
    print(
        "核对成功",
        len(days),
        "天",
        len(items),
        "行，严格通过毫秒",
        metrics(items)["strictMs"],
    )
    demo = folder / "demo.db"
    if demo.exists():
        with closing(
            sqlite3.connect(demo.resolve().as_uri() + "?mode=ro", uri=True)
        ) as old:
            if old.execute(
                "select value from settings where site_id=1 and key='demo'"
            ).fetchone() != ("true",):
                raise ValueError("原库并非演示库")
            snapshot(old, backup / "demo.db")
            if carry:
                # Only continue the sole operator session on the same workstation.
                sessions = old.execute(
                    "select s.token,s.user_id,s.expires from sessions s join users u on u.id=s.user_id where u.role='admin' and u.id=1 and s.expires>?",
                    (time.time(),),
                ).fetchall()
                recent = old.execute(
                    "select stamp from audit where user_id=1 and action='预发布数据拉取' and object=? order by id desc limit 1",
                    (f"{scene}/{latest['id']}",),
                ).fetchone()
                if (
                    len(sessions) == 1
                    and recent
                    and 0
                    <= time.time() - datetime.fromisoformat(recent[0]).timestamp()
                    < 86400
                ):
                    saved = sessions[0]
    folder.mkdir(exist_ok=True, parents=True)
    draft = backup / "initialized.db"
    initialize(
        config=dict(
            DCMS_DB=str(draft),
            ADMIN_PASSWORD=secrets.token_urlsafe(32),
            PROJECT_NAME="触觉数据采集",
            SITE_NAME="采集场景 " + scene,
        ),
        cloud_scene=scene,
    )
    with closing(connect(draft)) as db, db:
        db.execute("begin immediate")
        c = Context(db)
        if setting(c, "cloud_scene") != scene:
            raise ValueError("场景关联失败")
        if saved:
            db.execute("insert into sessions values(?,?,?)", saved)
        audit(c, "启用云端采集日口径", scene)
        if db.execute("pragma foreign_key_check").fetchone():
            raise ValueError("外键校验失败")
    draft.rename(target)
    print("已切换", target, "原库备份", backup, "保留当前操作员会话", bool(saved))
    return target


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("scene")
    parser.add_argument("--continue-operator", action="store_true")
    args = parser.parse_args()
    activate(ROOT / "data", args.scene, args.continue_operator)
