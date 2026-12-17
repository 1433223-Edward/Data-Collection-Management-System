"""Scene archives shared by the local XData pull tool and the demo's authorized workspace."""

from contextlib import contextmanager, closing
import secrets
from .bootstrap import initialize
from .core import ROOT, Context, connect, setting
from .xdata import save_batch, find, payload
from .xdata_client import check, valid_id, sha, STAGING

DIRECTORY = ROOT.parent / "data" / "xdata-staging"


@contextmanager
def archive(scene, directory=None, *, create=False):
    check(valid_id(scene), "场景 ID 无效")
    directory = directory or DIRECTORY
    path = directory / f"scene-{scene}.db"
    check(path.resolve() == path and not path.is_symlink(), "保存路径无效")
    if not path.exists():
        if not create:
            yield None
            return
        initialize(
            config=dict(
                DCMS_DB=str(path),
                PROJECT_NAME="XData 预发布核对",
                SITE_NAME="场景 " + scene,
                ADMIN_USER="staging-archive",
                ADMIN_PASSWORD=secrets.token_urlsafe(32),
            )
        )
    with closing(connect(path)) as db, db:
        db.execute("begin immediate" if create else "begin")
        c = Context(db)
        owner = db.execute("select username from users where id=1").fetchone()
        check(
            owner and owner[0] == "staging-archive" and setting(c, "demo") is False,
            "归档库标识不匹配",
        )
        yield c


def persist(scene, params, result, logs, directory=None):
    cfg = dict(source=STAGING, scene=scene, mode="live")
    with archive(scene, directory, create=True) as c:
        batch = save_batch(c, cfg, params, result, None, logs)
        bid = batch["id"]
        row = find(c, cfg, bid)
        check(payload(row) == result and row["import_id"] is None, "快照回读失败")
        pages = c.db.execute(
            "select digest,payload from xdata_pages where batch_id=? order by seq",
            (bid,),
        )
        count = 0
        for digest, raw in pages:
            check(sha(raw) == digest, "原始页校验失败")
            count += 1
        # Replaying an identical snapshot with a different page size keeps the
        # previous raw pages. Only new snapshots must match the new page count.
        check(
            count > 0 and (batch.get("duplicate") or count == len(logs)), "响应页数不符"
        )
        check(
            c.db.execute("pragma foreign_key_check").fetchone() is None,
            "关联完整性校验失败",
        )
        return batch
