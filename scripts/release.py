"""Build a source-only archive, then smoke-test a clean extraction."""

from pathlib import Path
import os, subprocess, sys, sqlite3, tempfile, zipfile

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from backend.bootstrap import migrate


def schema():
    db = sqlite3.connect(":memory:")
    migrate(db)
    output = [
        "# Schema v1 · SQLite 字段清单",
        "",
        "由 scripts/release.py 在独立内存库生成。带 * 为主键成员。",
        "",
    ]
    for (name,) in db.execute(
        "select name from sqlite_master where type='table' and name not like 'sqlite_%' order by name"
    ):
        output.extend(
            ["## " + name, "", "|字段|类型|非空约束|默认值|", "|---|---|---|---|"]
        )
        for _, key, typ, needed, default, pk in db.execute(
            f"pragma table_info({name})"
        ):
            output.append(
                f"|`{key}` {'*' if pk else ''}|{typ}|{'是' if needed else '—'}|{default if default is not None else '—'}|"
            )
        output.append("")
    db.close()
    (root / "docs" / "schema.md").write_text("\n".join(output), encoding="utf-8")


def build():
    schema()
    files = "README.md TASKS.md .gitignore .gitattributes .dockerignore .env.example requirements.txt requirements-dev.txt start.cmd test-xdata.cmd start.sh Dockerfile docker-compose.yml".split()
    for folder, exts in {
        "backend": "py sql",
        "frontend": "js css html svg",
        "docs": "md",
        "tests": "py",
        "collector": "py",
        "deployment": "conf",
        "scripts": "py",
    }.items():
        for ext in exts.split():
            files.extend(
                p.relative_to(root).as_posix() for p in (root / folder).glob("*." + ext)
            )
    files.extend(["pull-xdata.cmd", "set-local-password.cmd"])
    files.extend(
        "examples/training.html examples/quality.csv scripts/training-template.html collector/config.example.json collector/calibration.example.json collector/example.jsonl collector/.gitignore".split()
    )
    package = Path("analytic-site/XData-Analytics")
    files.extend(
        (package / name).as_posix()
        for name in (
            "verify_examples.py",
            "openapi.json",
        )
    )
    index = package / "examples/requests.json"
    import json

    names = json.loads((root / index).read_text(encoding="utf-8"))
    if not all(Path(n).name == n and n.endswith(".json") for n in names):
        raise ValueError("不合法的示例文件名")
    files.append(index.as_posix())
    files.extend((index.parent / n).as_posix() for n in names)
    out = root / "DCMS-source.zip"
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for name in sorted(files):
            path = root / name
            assert not path.is_symlink() and path.resolve().is_relative_to(root)
            z.write(path, name)
    print(out, len(files), out.stat().st_size)
    with (
        tempfile.TemporaryDirectory(dir=root / "data") as temp,
        zipfile.ZipFile(out) as z,
    ):
        assert z.testzip() is None
        z.extractall(temp)
        env = dict(
            os.environ,
            DCMS_DEMO="1",
            DCMS_DB="data/demo.db",
            FEISHU_LIVE="0",
            LLM_ENDPOINT="",
            PYTHONPATH=temp,
        )
        subprocess.run(
            [sys.executable, "-X", "utf8", "-c", CHECK], cwd=temp, env=env, check=True
        )
        subprocess.run(
            [sys.executable, "scripts/start.py", "--clear-demo"],
            cwd=temp,
            env=env,
            check=True,
        )
        assert not (Path(temp) / "data/demo.db").exists()


CHECK = """
from fastapi.testclient import TestClient
from backend.main import app
from backend.core import connect
with TestClient(app) as c:
    assert c.get('/').status_code==200
    assert '/api/v1/uploads' in c.get('/openapi.json').json()['paths']
    token=c.post('/api/v1/auth/login',json={'username':'admin','password':'Demo12345'}).json()['token']
    c.headers['Authorization']='Bearer '+token
    assert c.get('/api/v1/auth/me').json()['role']=='admin'
    batch=c.post('/api/v1/xdata/sync',json={'start':'2026-10-26','end':'2026-10-27'}).json()
    assert batch.get("id") and not batch.get("error"),batch
    assert 'strong' in c.post('/api/v1/knowledge/preview',json={'body':'**标题**'}).json()['html']
    assert c.post('/api/v1/users',json={'name':'测试','username':'new','role':'student','password':'Demo12345','reason':'验收'}).status_code==200
    db=connect()
    assert not db.execute('pragma foreign_key_check').fetchall()
    assert db.execute('pragma integrity_check').fetchone()[0]=='ok'
    print(dict((t,db.execute('select count(*) from '+t).fetchone()[0]) for t in ['devices','assets','tasks','events','quality','attendance','shifts','payroll','payroll_settlements']))
    db.close()
"""
if __name__ == "__main__":
    (root / "data").mkdir(exist_ok=True)
    build()
