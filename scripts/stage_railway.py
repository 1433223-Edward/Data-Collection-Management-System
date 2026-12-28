"""Create a local, code-only Railway build directory. No login, upload or deletion."""
import ast
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = frozenset("""
.dockerignore
Dockerfile
backend/__init__.py
backend/analytics.py
backend/bootstrap.py
backend/cloud.py
backend/cloud_metrics.py
backend/core.py
backend/core.sql
backend/course_library.py
backend/coverage.py
backend/device_life.py
backend/device_life.sql
backend/downtime.py
backend/downtime.sql
backend/equipment.py
backend/equipment.sql
backend/field.py
backend/field.sql
backend/field_reports.py
backend/field_roster.py
backend/insights.py
backend/insights.sql
backend/integrations.py
backend/lesson_content.py
backend/lessons.py
backend/main.py
backend/media_api.py
backend/media_store.py
backend/newcomers.py
backend/onboarding.py
backend/onboarding.sql
backend/onboarding_bank.py
backend/ops.py
backend/ops.sql
backend/ops_events.py
backend/pay.py
backend/pay.sql
backend/pay_import.py
backend/pay_rules.py
backend/pay_service.py
backend/people.py
backend/people.sql
backend/plan.py
backend/plan.sql
backend/plan_engine.py
backend/recruit.py
backend/training.py
backend/workbench.py
backend/workbench.sql
backend/xdata.py
backend/xdata.sql
backend/xdata_archive.py
backend/xdata_check.py
backend/xdata_client.py
frontend/accounts.js
frontend/admissions.js
frontend/analytics-filters.js
frontend/app.js
frontend/classroom.css
frontend/classroom.js
frontend/cloud.js
frontend/coverage.css
frontend/coverage.js
frontend/device-life.js
frontend/downtime.css
frontend/downtime.js
frontend/equipment.css
frontend/equipment.js
frontend/field-efficiency.js
frontend/field-weekly.js
frontend/field.css
frontend/field.js
frontend/frame.svg
frontend/index.html
frontend/insights.js
frontend/lesson.css
frontend/lesson.js
frontend/newcomers.js
frontend/onboarding.js
frontend/ops.css
frontend/ops.js
frontend/pay-public.js
frontend/pay.js
frontend/people.js
frontend/plan.js
frontend/portal.css
frontend/portal.js
frontend/practice.svg
frontend/project-intro.js
frontend/recruit.css
frontend/recruit.js
frontend/roster.js
frontend/student-pay.css
frontend/student-pay.js
frontend/style.css
frontend/timetable.css
frontend/timetable.js
frontend/training.js
frontend/ui.js
frontend/workbench.css
frontend/workbench.js
frontend/xdata.js
requirements.txt
""".split())


def checked(relative):
    path = ROOT / relative
    if path.resolve() != path or not path.is_file() or not path.is_relative_to(ROOT):
        raise ValueError(f"Missing or unsafe source path: {relative}")
    raw = path.read_bytes()
    if len(raw) > 2_000_000 or b"-----BEGIN PRIVATE KEY" + b"-----" in raw:
        raise ValueError(f"Review before packaging: {relative}")
    if path.suffix == ".py":
        ast.parse(raw, filename=relative)
    return path


def runtime_files():
    candidates = {path.relative_to(ROOT).as_posix()
                  for folder in ("backend", "frontend")
                  for path in (ROOT / folder).rglob("*")
                  if path.suffix in {".py", ".sql", ".js", ".html", ".css", ".svg"}}
    if candidates - FILES:
        raise ValueError(f"Review new runtime files in stage_railway.py: {sorted(candidates - FILES)}")
    return {name: checked(name) for name in sorted(FILES)}


def stage():
    sources = runtime_files()
    target = ROOT / ".cache" / "railway-source"
    if target.resolve() != target:
        raise ValueError("Use a plain local directory, without symlinks.")
    target.mkdir(parents=True, exist_ok=True)
    for path in target.rglob("*"):
        rel = path.relative_to(target).as_posix()
        if path.is_symlink() or path.resolve() != path:
            raise ValueError(f"Unexpected link: {rel}")
        if path.is_dir() and rel in {"frontend", "backend"}:
            continue
        if rel not in sources or not path.is_file() or path.stat().st_nlink != 1:
            raise ValueError(f"Unexpected staged path: {rel}. Preserve it elsewhere first.")
    for rel, src in sources.items():
        dest = target / rel
        dest.parent.mkdir(exist_ok=True)
        shutil.copyfile(src, dest)
    output = {f.relative_to(target).as_posix(): f.read_bytes()
              for f in target.rglob("*") if f.is_file()}
    if output != {k: p.read_bytes() for k, p in sources.items()}:
        raise RuntimeError("Staging verification failed. Do not upload.")
    print(f"Verified {len(output)} files in {target}. Nothing was uploaded.")


if __name__ == "__main__":
    stage()
