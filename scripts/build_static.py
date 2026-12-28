"""Generate a local-only, single-file introduction. No credentials or exam data."""

import argparse
import json
import re
import sys
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.pay_rules import DEFAULT


def build(apply_url):
    link = urlsplit(apply_url)
    if (
        link.scheme not in ("http", "https")
        or not link.hostname
        or link.username
        or link.password
    ):
        raise ValueError("请指定有效的 HTTP 或 HTTPS 报名地址，不能包含账号或口令")

    def read(path):
        return (ROOT / "frontend" / path).read_text(encoding="utf8")

    page = (ROOT / "scripts" / "training-template.html").read_text(encoding="utf8")
    return (
        page.replace("<!--style-->", read("style.css") + "\n" + read("student-pay.css"))
        .replace(
            "/*simulator*/",
            read("student-pay.js").replace("export ", "")
            + "\n" + re.sub(r"^import\s*\{[^}]*\}\s*from\s*['\"]\./student-pay\.js['\"];?", "", read("pay-public.js")).replace(
                "export function payPublic", "function payPublic"
            ),
        )
        .replace("/*rules*/", json.dumps(DEFAULT, ensure_ascii=False))
        .replace("__APPLY__", escape(apply_url))
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--apply-url", default="http://127.0.0.1:8000/#apply")
    p.add_argument("--output", type=Path, default=ROOT / "examples" / "training.html")
    args = p.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(build(args.apply_url), encoding="utf8")
    print(args.output)
