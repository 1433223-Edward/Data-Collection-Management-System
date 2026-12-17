"""Local service launcher. Demo/live never share a database by default."""

import argparse, os, sys, sqlite3
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))


def main():
    os.chdir(root)
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--demo", action="store_true", help="显式启动隔离的演示库")
    parser.add_argument("--clear-demo", action="store_true")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    options = parser.parse_args()
    if not options.live and options.host != "127.0.0.1":
        parser.error("演示库仅供本机使用")
    file = root / "data" / "demo.db"
    if options.clear_demo:
        if options.live or file.is_symlink() or file.parent.resolve() != root / "data":
            parser.error("拒绝清除非本机演示库")
        if file.exists():
            db = sqlite3.connect(file.as_uri() + "?mode=ro", uri=True)
            try:
                flag = db.execute(
                    "select value from settings where site_id=1 and key='demo'"
                ).fetchone()
            finally:
                db.close()
            if flag != ("true",):
                parser.error("未找到演示库标记")
            file.unlink()
            print("演示库已清除")
        return
    operations = root / "data" / "operations.db"
    if not options.live and not options.demo and operations.is_file():
        os.environ.update(
            DCMS_DEMO="0",
            DCMS_DB=str(operations),
            FEISHU_LIVE="0",
            LLM_ENDPOINT="",
            XDATA_LIVE="0",
        )
    elif not options.live:
        os.environ.update(
            DCMS_DEMO="1", DCMS_DB=str(file), FEISHU_LIVE="0", LLM_ENDPOINT=""
        )
    else:
        os.environ["DCMS_DEMO"] = "0"
    import uvicorn

    uvicorn.run(
        "backend.main:app",
        host=options.host,
        port=options.port,
        workers=1,
        access_log=False,
    )


if __name__ == "__main__":
    main()
