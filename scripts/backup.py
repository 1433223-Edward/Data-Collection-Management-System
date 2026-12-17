"""Create an online SQLite snapshot, or restore it to a fresh offline path."""

import argparse
import os
import sqlite3
from contextlib import closing
from pathlib import Path


def verify(db):
    if db.execute("pragma integrity_check").fetchall() != [("ok",)]:
        raise ValueError("数据库完整性校验失败")
    if db.execute("pragma foreign_key_check").fetchone():
        raise ValueError("外键校验失败")
    if db.execute("pragma user_version").fetchone()[0] != 1:
        raise ValueError("无法识别的 DCMS 库版本")
    for table in ("projects", "sites", "users", "shifts", "payroll"):
        db.execute(f"select id from {table} limit 1")


def transfer(source: Path, destination: Path):
    uri = source.resolve(strict=True).as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, timeout=10)) as src:
        destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if any(
            Path(str(destination) + suffix).exists()
            for suffix in ("-journal", "-wal", "-shm")
        ):
            raise FileExistsError("目标存在旧的日志文件，请另选文件名")
        os.close(os.open(destination, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        try:
            with closing(sqlite3.connect(destination)) as dest:
                src.backup(dest, pages=256)
                dest.execute("pragma journal_mode=delete")
                verify(dest)
        except BaseException:
            destination.unlink(missing_ok=True)
            raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="DCMS 数据快照和恢复。目标须是不存在的新文件。"
    )
    parser.add_argument("operation", choices=["backup", "restore"])
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    transfer(args.source, args.destination)
    print(args.operation, args.destination, "OK")
