import secrets, re
from decimal import Decimal
from fastapi import APIRouter, Depends
from .core import (
    ctx,
    public_ctx,
    require,
    setting,
    notify,
    now,
    today,
    fail,
    rows,
    one,
    password,
    save,
    manager_ids,
    audit,
    ROLES,
)

router = APIRouter()
STATES = "已报名 待审核 待培训 学习中 待考试 待实操 试采集 正式采集 机动人员 暂停参与 退出".split()


def person(c, uid):
    r = one(
        c,
        "select id,role,name,status,qualified,mentor from users where site_id=? and id=?",
        (c.site, uid),
    )
    if not r:
        fail("人员不存在", 404)
    return r


def history(c, uid, status, reason):
    c.db.execute(
        "insert into history values(null,?,?,?,?,?,?)",
        (c.site, uid, c.uid, now(), status, reason),
    )


def transition(c, uid, status, reason=""):
    if status not in STATES and status != "在职":
        fail("状态无效")
    u = person(c, uid)
    good = status in STATES[7:9]
    role = u["role"]
    if role == "student" and status not in STATES[7:] and not setting(c, "demo"):
        fail("新采集员请在培训完成后开通")
    if role == "student" and status == "在职":
        fail("请选择采集员状态")
    if role != "student" and status not in ("在职", "退出", "暂停参与"):
        fail("请选择管理人员状态")
    if status in ("退出", "暂停参与"):
        c.db.execute("delete from sessions where user_id=?", (uid,))
        if setting(c, "schedule_lead_uid") == uid:
            save(c, "schedule_lead_uid", None)
    c.db.execute(
        "update users set status=?,qualified=?,role=? where id=?",
        (status, int(good), role, uid),
    )
    history(c, uid, status, reason)
    notify(c, uid, "参与状态更新为" + status + " " + reason)


def create_user(
    c, d, hashed, uid=None, role="student", status="正式采集", qualified=False
):
    if not re.fullmatch(r"[\w.-]{2,50}", d["username"]) or not d["name"].strip():
        fail("请检查用户名或姓名")
    return c.db.execute(
        """insert into users(id,site_id,username,name,password,role,status,qualified,code,created,major,grade)
    values(?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            uid,
            c.site,
            d["username"],
            d["name"],
            hashed,
            role,
            status,
            int(qualified),
            secrets.token_hex(4),
            now(),
            d.get("major", ""),
            d.get("grade", ""),
        ),
    ).lastrowid


@router.get("/applications/public")
def public(c=Depends(public_ctx), student: bool = False):
    if student:
        return {"demo": setting(c, "demo", False)}
    brand = setting(c, "brand", {})
    return dict(
        brand={k: brand[k] for k in ("name", "logo") if k in brand},
        demo=setting(c, "demo", False),
        cloudWorkspace=bool(setting(c, "cloud_scene")),
    )


@router.post("/applications")
def register():
    fail("已改为培训后联系领班，由管理员确认并开通账号", 410)


@router.post("/schedule-lead")
def schedule_lead(data: dict, c=Depends(ctx)):
    require(c, "manage")
    current = setting(c, "schedule_lead_uid")
    if "previous" not in data or data["previous"] != current:
        fail("排班授权已变更，请刷新后重试", 409)
    uid = data["uid"]
    if uid is not None:
        if type(uid) is not int:
            fail("请选择在职领班")
        u = person(c, uid)
        if u["role"] != "lead" or u["status"] != "在职":
            fail("请选择在职领班")
    save(c, "schedule_lead_uid", uid)
    audit(c, "指定排班领班", f"{current} → {uid}")
    return {"uid": uid}


@router.get("/users")
def users(c=Depends(ctx)):
    full = c.can("people") or c.can("settings")
    return rows(
        c,
        """select u.id,u.username,u.name,u.role,u.status,u.qualified,u.skills,u.created,u.major,u.grade,u.mentor,
    exists(select 1 from onboarding_members where user_id=u.id) onboarding,
    a.school,a.availability,a.flex,a.period,a.extra,a.note,case when ? then a.contact else '••••' end contact,r.referrer
    from users u left join applications a on a.user_id=u.id left join referrals r on r.user_id=u.id
    where u.site_id=? and (? or u.mentor=? or u.id=?) order by u.created desc,u.id desc""",
        (full, c.site, full, c.uid, c.uid),
    )


@router.post("/users")
def provision(data: dict, c=Depends(ctx)):
    require(c, "manage")
    role = data["role"]
    if role not in ROLES:
        fail("角色无效")
    status = "正式采集" if role == "student" else "在职"
    uid = create_user(
        c,
        data,
        password(data["password"]),
        role=role,
        status=status,
        qualified=role == "student",
    )
    if data.get("cloudAccount"):
        if role != "student":
            fail("只可为采集员绑定云端身份")
        from .field_roster import enroll

        enroll(c, uid, data)
    history(c, uid, status, "管理员建档 · " + data["reason"])
    audit(c, "建档", uid)
    return {"id": uid}


@router.get("/users/{uid}")
def profile(uid: int, c=Depends(ctx)):
    person(c, uid)
    if uid != c.uid:
        require(c, "people")
    result = {}
    for name in [
        "history",
        "shifts",
        "attendance",
        "quality",
        "progress",
        "practical",
        "exams",
        "rewards",
        "feedback",
        "payroll",
    ]:
        if name == "payroll" and uid != c.uid and not c.can("pay"):
            continue
        cols = "id,stamp,score,passed" if name == "exams" else "*"
        where = " and anonymous=0" if name == "feedback" and uid != c.uid else ""
        if name == "shifts" and not c.can("plan"):
            where = " and status!='草稿'"
        result[name] = rows(
            c, f"select {cols} from {name} where user_id=?{where}", (uid,)
        )
    return result


@router.post("/users/{uid}")
def edit(uid: int, data: dict, c=Depends(ctx)):
    require(c, "manage")
    u = person(c, uid)
    if u["role"] == "admin" and uid in manager_ids(c):
        fail("最高管理员不能通过账号页面停用或降级", 403)
    if u["role"] == "applicant" and one(
        c, "select user_id from onboarding_members where user_id=?", (uid,)
    ):
        fail("请从报名管理核验新人的培训与现场实操", 409)
    if "role" in data:
        role = data["role"]
        if role not in ROLES or set(data) - {"role", "reason"}:
            fail("请选择有效身份")
        if role != u["role"]:
            if u["status"] in ("退出", "暂停参与"):
                fail("请先恢复账号")
            if one(c, "select user_id from field_links where user_id=?", (uid,)):
                fail("请先从排班中心解除采集员绑定", 409)
            if setting(c, "schedule_lead_uid") == uid:
                save(c, "schedule_lead_uid", None)
            student = role == "student"
            c.db.execute(
                "update users set role=?,status=?,qualified=? where id=?",
                (role, "正式采集" if student else "在职", int(student), uid),
            )
            c.db.execute("delete from sessions where user_id=?", (uid,))
            history(c, uid, "角色调整", role)
    if set(data) - {"role", "reason"}:
        require(c, "people")
        if u["role"] != "student" and c.role != "admin":
            fail("不可修改管理人员", 403)
        if data.get("status") and data["status"] != u["status"]:
            transition(c, uid, data["status"], data.get("reason", "人工审核"))
        if "mentor" in data:
            mentor = data["mentor"] or None
            if mentor and (not person(c, mentor)["qualified"] or int(mentor) == uid):
                fail("请选择合格带教人员")
            c.db.execute("update users set mentor=? where id=?", (mentor, uid))
        if "skills" in data:
            c.db.execute("update users set skills=? where id=?", (data["skills"], uid))
        if "referrer" in data:
            ref = int(data["referrer"])
            if not data.get("reason") or ref == uid or not person(c, ref)["qualified"]:
                fail("检查推荐人及修改原因")
            if one(
                c,
                "select id from rewards where newcomer=? and status in ('已确认','已结算')",
                (uid,),
            ):
                fail("已确认奖励需先复核")
            c.db.execute("update rewards set status='已撤销' where newcomer=?", (uid,))
            c.db.execute(
                "insert or replace into referrals values(?,?,?,?)",
                (uid, ref, c.site, now()),
            )
            history(c, uid, "变更推荐人", str(ref) + " " + data["reason"])
            reward_check(c, uid)
    return {"ok": True}


def reward_check(c, user_id):
    r = one(
        c, "select * from referrals where user_id=? and site_id=?", (user_id, c.site)
    )
    if not r:
        return
    cfg = setting(c, "rules", {})
    visits = rows(
        c,
        """select a.day,max(coalesce(s.scarce,0)) scarce from attendance a left join shifts s on s.id=a.shift_id
    where a.site_id=? and a.user_id=? and a.end>a.start group by a.day order by a.day""",
        (c.site, user_id),
    )
    trainer = one(
        c,
        "select stamp from practical where user_id=? and passed=1 and actor=? order by stamp limit 1",
        (user_id, r["referrer"]),
    )
    scarce = [v for v in visits if v["scarce"]]
    triggers = [
        len(visits) >= int(cfg.get("first", 1)),
        trainer
        and sum(v["day"] > trainer["stamp"][:10] for v in scarce)
        >= int(cfg.get("later", 1)),
        len(visits) >= int(cfg.get("visits", 3))
        and len(scarce) >= int(cfg.get("scarce", 2)),
    ]
    for stage, reached in enumerate(triggers, 1):
        if not reached:
            continue
        for uid in [r["referrer"]] + ([user_id] if stage == 3 else []):
            amount = str(
                Decimal(str(cfg.get("reward" + str(stage), 10))).quantize(
                    Decimal(".01")
                )
            )
            if c.db.execute(
                "insert or ignore into rewards values(null,?,?,?,?,?,?,?)",
                (c.site, uid, user_id, stage, today(), amount, "待审核"),
            ).rowcount:
                notify(c, None, f"推荐奖励待审核 · 第{stage}阶段")


@router.get("/referrals")
def refs(c=Depends(ctx)):
    full = c.can("people") or c.can("pay")
    return dict(
        referrals=rows(
            c,
            """select r.*,u.name from referrals r join users u on r.user_id=u.id
        where r.site_id=? and (? or r.referrer=? or r.user_id=?)""",
            (c.site, full, c.uid, c.uid),
        ),
        rewards=rows(
            c,
            "select * from rewards where site_id=? and (? or user_id=?)",
            (c.site, full, c.uid),
        ),
    )


@router.post("/referrals/{rid}")
def approve(rid: int, data: dict, c=Depends(ctx)):
    require(c, "pay", "people")
    status = data["status"]
    r = one(c, "select * from rewards where site_id=? and id=?", (c.site, rid))
    if not r:
        fail("奖励不存在", 404)
    if status == "已确认" and one(
        c,
        "select id from payroll where user_id=? and day=? and status='已结算'",
        (r["user_id"], r["day"]),
    ):
        if one(
            c,
            "select id from payroll where user_id=? and day=? and status='已结算'",
            (r["user_id"], today()),
        ):
            fail("今日工资已锁定，请于下一结算日确认")
        c.db.execute("update rewards set day=? where id=?", (today(), rid))
    if (
        status not in ("已确认", "已撤销")
        or not c.db.execute(
            "update rewards set status=? where site_id=? and id=? and status in ('待审核','已确认')",
            (status, c.site, rid),
        ).rowcount
    ):
        fail("奖励不能变更")
    audit(c, "推荐奖励" + status, rid)
    return {"ok": True}


@router.get("/notifications")
def messages(c=Depends(ctx)):
    return rows(
        c, "select * from notifications where user_id=? order by id desc", (c.uid,)
    )


@router.post("/notifications")
def mark(data: dict, c=Depends(ctx)):
    if data.get("text"):
        require(c, "people", "ops", "plan", "pay")
        person(c, data["user_id"])
        notify(c, data["user_id"], data["text"])
    else:
        c.db.execute("update notifications set seen=1 where user_id=?", (c.uid,))
    return {"ok": True}


@router.get("/feedback")
def tickets(c=Depends(ctx)):
    tickets = rows(
        c,
        """select id,case when not anonymous then user_id end user_id,anonymous,category,body,attachment,stamp,status,owner,result
        from feedback where site_id=? and (? or user_id=?) order by id desc""",
        (c.site, c.can("people"), c.uid),
    )
    for t in tickets:
        t["history"] = rows(c, "select * from replies where ticket=?", (t["id"],))
    return tickets


@router.post("/feedback")
def feedback(data: dict, c=Depends(ctx)):
    if data.get("id"):
        require(c, "people")
        t = one(
            c, "select * from feedback where site_id=? and id=?", (c.site, data["id"])
        )
        states = "待处理 处理中 待确认 已解决 已归档".split()
        if not t or t["status"] == states[-1]:
            fail("工单不存在或已归档")
        status = states[states.index(t["status"]) + 1]
        c.db.execute(
            "update feedback set status=?,owner=?,result=? where id=?",
            (status, c.uid, data["result"], t["id"]),
        )
        c.db.execute(
            "insert into replies values(null,?,?,?,?,?)",
            (t["id"], c.uid, now(), status, data["result"]),
        )
        notify(c, t["user_id"], status + " · " + data["result"])
    else:
        c.db.execute(
            "insert into feedback values(null,?,?,?,?,?,?,?,'待处理',null,'')",
            (
                c.site,
                c.uid,
                int(bool(data.get("anonymous"))),
                data["category"],
                data["body"],
                data.get("attachment", ""),
                now(),
            ),
        )
        notify(c, None, "收到新反馈")
    return {"ok": True}
