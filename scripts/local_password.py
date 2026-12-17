"""Local-only initialization of the cloud workspace administrator password."""

from contextlib import closing
from pathlib import Path
import sys, getpass

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from backend.core import Context, connect, setting, save, password, audit


def setup():
    path = root / "data" / "operations.db"
    if not path.is_file() or path.is_symlink() or not sys.stdin.isatty():
        sys.exit("请在本机初始化工作库后使用。")
    with closing(connect(path)) as db, db:
        c = Context(db)
        if not setting(c, "cloud_scene") or not setting(c, "setup_password"):
            sys.exit("已设置密码，请在个人中心修改。")
        raw = getpass.getpass("为本机 admin 设置新密码（12 至 128 位，输入不显示） ")
        if (
            len(raw) < 12
            or len(raw) > 128
            or raw.startswith("Demo12345")
            or raw != getpass.getpass("再输入一次 ")
        ):
            sys.exit("密码不符合要求或两次输入不一致。")
        db.execute("begin immediate")
        if not setting(c, "setup_password"):
            sys.exit("已经初始化。")
        db.execute("update users set password=? where id=1", (password(raw),))
        db.execute("delete from sessions where user_id=1")
        save(c, "setup_password", False)
        audit(c, "初始化本机管理员密码")
    print("设置成功。打开 http://127.0.0.1:8000 使用 admin 和刚设置的密码登录。")


if __name__ == "__main__":
    setup()
