import os, sys
from .core import ROOT, connect, Context, save, password, setting, now, notify
from .people import create_user
from . import training


def migrate(db):
    if db.execute("pragma user_version").fetchone()[0] > 1:
        raise RuntimeError("数据库版本较新，请使用匹配的服务版本")
    db.execute("pragma journal_mode=WAL")
    for path in sorted(ROOT.glob("*.sql")):
        db.executescript(path.read_text(encoding="utf-8"))
    db.execute("pragma user_version=1")


def initialize(demo=False, add=False, *, config=None, cloud_scene=None):
    env = os.environ if config is None else config
    db = connect(env.get("DCMS_DB"))
    try:
        migrate(db)
        db.execute("begin immediate")
        if db.execute("select id from sites").fetchone():
            if setting(Context(db), "demo", False) != demo:
                raise RuntimeError("数据库环境不匹配")
            if not add:
                return
            if demo:
                raise RuntimeError("演示库不支持追加场地")
        p = db.execute(
            "insert into projects(name) values(?)",
            (env.get("PROJECT_NAME", "触觉数据采集"),),
        ).lastrowid
        sid = db.execute(
            "insert into sites(project_id,name) values(?,?)",
            (
                p,
                env.get("SITE_NAME", "洛阳采集中心"),
            ),
        ).lastrowid
        c = Context(db, site=sid)
        raw = "Demo12345" if demo else env.get("ADMIN_PASSWORD", "")
        if not demo and (len(raw) < 12 or raw.startswith("Demo12345")):
            raise RuntimeError("请设置至少12位 ADMIN_PASSWORD")
        hashed = password(raw)
        c.uid = create_user(
            c,
            dict(
                username=env.get("ADMIN_USER", "admin") if not demo else "admin",
                name="系统管理员",
            ),
            hashed,
            role="admin",
            status="在职",
        )
        save(c, "demo", demo)
        save(c, "invite", "LY2026" if demo else env.get("INVITE_CODE", ""))
        if cloud_scene:
            if demo or add:
                raise RuntimeError("云端工作库必须独立创建")
            save(c, "cloud_scene", cloud_scene)
            save(c, "setup_password", True)
        else:
            training.seed(c)
        if demo:
            from . import ops, plan, pay

            for i, role in enumerate(
                "owner lead lead2 finance tech manager trainer collector trainee".split(),
                2,
            ):
                create_user(
                    c,
                    dict(username=role, name="演示 · " + role),
                    hashed,
                    i,
                    role.rstrip("2"),
                    "待培训" if role == "trainee" else "在职",
                    role == "trainer",
                )
            for i in range(1, 31):
                uid = create_user(
                    c,
                    dict(
                        username=f"s{i:02}",
                        name=f"采集员 {i:02}",
                        major=["自动化", "工业设计", "物联网", "材料"][i % 4],
                        grade=str(2023 + i % 4),
                    ),
                    hashed,
                    i + 10,
                    "student" if i <= 25 else "trainee",
                    "正式采集" if i <= 25 else "待培训",
                    i <= 25,
                )
                db.execute(
                    "insert into applications values(?,?,?,?,?,?,?,?)",
                    (
                        uid,
                        "示例联系号" + str(i),
                        "示范学院",
                        "周末",
                        i % 2,
                        "本学期",
                        "{}",
                        "",
                    ),
                )
                if i <= 25:
                    db.execute(
                        "insert into progress select ?,id,version,0,?,? from courses where site_id=?",
                        (uid, now(), now(), sid),
                    )
                    db.execute(
                        "insert into exams values(null,?,?,?,'[]','{}',100,1)",
                        (sid, uid, now()),
                    )
                    db.execute(
                        "insert into practical values(null,?,9,?,'{}',1,'演示验收')",
                        (uid, now()),
                    )
            db.execute("insert into referrals values(12,11,1,?)", (now(),))
            db.execute("update users set mentor=11 where id=12")
            create_user(c, dict(username="applicant", name="报名示例"), hashed)
            ops.seed(c)
            plan.seed(c)
            pay.seed(c)
            from .people import reward_check

            reward_check(c, 12)
            notify(c, 11, "请核对本周可用时间，并在排班发布后确认。")
        db.commit()
    finally:
        db.close()


if __name__ == "__main__":
    if "--demo" in sys.argv:
        os.environ.update(DCMS_DB="data/demo.db", DCMS_DEMO="1")
    initialize("--demo" in sys.argv, "--new-site" in sys.argv)
