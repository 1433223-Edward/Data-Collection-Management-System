import json, random
from fastapi import APIRouter, Depends
from .core import ctx, require, setting, notify, now, fail, rows, one
from .people import transition, person, reward_check

router = APIRouter()
CHECKS = "设备佩戴 连接检查 客户端操作 独立完成任务 异常识别 质量要求 问题反馈 制度与保密".split()


def allowed(c):
    if c.role == "applicant" or person(c, c.uid)["status"] == "暂停参与":
        fail("请等待审核或恢复授权", 403)


def version(c, kind, r):
    c.db.execute(
        "insert into versions values(null,?,?,?,?,?,?)",
        (c.site, kind, r["id"], c.uid, now(), json.dumps(r, ensure_ascii=False)),
    )


def courses(c):
    return rows(
        c,
        """select t.*,p.finished,p.seconds from courses t left join progress p
    on p.course_id=t.id and p.version=t.version and p.user_id=? where t.site_id=? and t.active order by position,t.id""",
        (c.uid, c.site),
    )


@router.get("/training")
def learning(c=Depends(ctx)):
    allowed(c)
    return dict(
        courses=courses(c),
        checks=CHECKS,
        threshold=setting(c, "rules", {}).get("pass", 90),
        exams=rows(
            c,
            "select id,stamp,score,passed from exams where user_id=? order by id desc",
            (c.uid,),
        ),
        versions=rows(
            c,
            "select * from versions where site_id=? and kind='course' order by id desc",
            (c.site,),
        )
        if c.can("teach")
        else [],
        questions=rows(
            c, "select * from questions where site_id=? and active", (c.site,)
        )
        if c.can("teach")
        else [],
    )


@router.post("/training")
def course(data: dict, c=Depends(ctx)):
    require(c, "teach")
    d = {
        "body": "",
        "media": "",
        "subtitle": "",
        "attachment": "",
        "public": 0,
        "active": 1,
        **data,
    }
    vals = [
        int(d["position"]),
        d["title"],
        d["body"],
        d["media"],
        d["subtitle"],
        d["attachment"],
        int(d["public"]),
        int(d["active"]),
    ]
    if data.get("id"):
        t = one(
            c, "select * from courses where id=? and site_id=?", (data["id"], c.site)
        )
        if not t:
            fail("课程不存在")
        version(c, "course", t)
        c.db.execute(
            "update courses set position=?,title=?,body=?,media=?,subtitle=?,attachment=?,public=?,active=?,version=version+1 where id=?",
            (*vals, t["id"]),
        )
        for u in rows(
            c,
            "select user_id from progress where course_id=? and version=?",
            (t["id"], t["version"]),
        ):
            notify(c, u["user_id"], "课程更新，请补学 · " + d["title"])
    else:
        c.db.execute(
            "insert into courses(site_id,position,title,body,media,subtitle,attachment,public,active,version) values(?,?,?,?,?,?,?,?,?,1)",
            (c.site, *vals),
        )
    return {"ok": True}


@router.post("/training/{cid}/progress")
def progress(cid: int, data: dict, c=Depends(ctx)):
    allowed(c)
    t = one(
        c, "select * from courses where site_id=? and id=? and active", (c.site, cid)
    )
    if not t or t["version"] != data["version"]:
        fail("课程有更新，请刷新")
    c.db.execute(
        """insert into progress values(?,?,?,?,?,?) on conflict(user_id,course_id,version)
      do update set seconds=excluded.seconds,finished=coalesce(progress.finished,excluded.finished)""",
        (
            c.uid,
            cid,
            t["version"],
            max(0, float(data.get("seconds", 0))),
            now(),
            now() if data.get("done") else None,
        ),
    )
    if person(c, c.uid)["status"] in ["待培训", "学习中"]:
        status = "待考试" if all(t["finished"] for t in courses(c)) else "学习中"
        if status != person(c, c.uid)["status"]:
            transition(c, c.uid, status)
    return {"ok": True}


@router.post("/exams/questions")
def question(data: dict, c=Depends(ctx)):
    require(c, "teach")
    if data.get("id"):
        if not c.db.execute(
            "update questions set active=0 where site_id=? and id=?",
            (c.site, data["id"]),
        ).rowcount:
            fail("题目不存在")
        if data.get("remove"):
            return {"ok": True}
    opts = data["options"].split("|")
    if (
        len(opts) < 2
        or not data["answer"]
        or not all(x in opts for x in data["answer"].split("|"))
    ):
        fail("正确答案须与选项完全一致")
    c.db.execute(
        "insert into questions values(null,?,?,?,?,?,?,?,?,?,1)",
        (
            c.site,
            data["category"],
            data["type"],
            data["title"],
            data["options"],
            data["answer"],
            data["analysis"],
            int(data.get("critical", False)),
            data.get("image", ""),
        ),
    )
    return {"ok": True}


@router.post("/exams")
def start(c=Depends(ctx)):
    allowed(c)
    ts = courses(c)
    if not ts or not all(t["finished"] for t in ts):
        fail("请先完成所有章节")
    attempt = one(c, "select * from exams where user_id=? and score is null", (c.uid,))
    if attempt:
        paper = json.loads(attempt["paper"])
        eid = attempt["id"]
    else:
        paper = rows(
            c,
            "select * from questions where site_id=? and active order by critical desc,random() limit ?",
            (c.site, max(1, int(setting(c, "rules", {}).get("count", 10)))),
        )
        if not paper:
            fail("题库未配置")
        random.SystemRandom().shuffle(paper)
        eid = c.db.execute(
            "insert into exams(site_id,user_id,stamp,paper) values(?,?,?,?)",
            (c.site, c.uid, now(), json.dumps(paper)),
        ).lastrowid
    return {
        "id": eid,
        "questions": [
            {k: q[k] for k in ["id", "title", "type", "options", "image"]}
            for q in paper
        ],
    }


def review(c, eid):
    a = one(c, "select * from exams where id=? and user_id=?", (eid, c.uid))
    if not a:
        fail("考试记录不存在", 404)
    return a


@router.get("/exams/{eid}")
def result(eid: int, c=Depends(ctx)):
    a = review(c, eid)
    if a["score"] is None:
        fail("请先提交试卷")
    return dict(
        score=a["score"],
        passed=a["passed"],
        wrong=[q for q in json.loads(a["paper"]) if not q["correct"]],
    )


@router.post("/exams/{eid}")
def submit(eid: int, data: dict, c=Depends(ctx)):
    allowed(c)
    a = review(c, eid)
    if a["score"] is not None:
        fail("请勿重复交卷")
    paper = json.loads(a["paper"])
    for q in paper:
        q["correct"] = set(data.get(str(q["id"]), [])) == set(q["answer"].split("|"))
    score = round(100 * sum(q["correct"] for q in paper) / len(paper), 2)
    passed = score >= float(setting(c, "rules", {}).get("pass", 90)) and all(
        q["correct"] or not q["critical"] for q in paper
    )
    c.db.execute(
        "update exams set paper=?,answers=?,score=?,passed=? where id=?",
        (json.dumps(paper), json.dumps(data), score, passed, eid),
    )
    if passed and person(c, c.uid)["status"] == "待考试":
        transition(c, c.uid, "待实操")
        notify(c, None, "线上考试通过，待实操验收")
    return result(eid, c)


@router.post("/training/practical")
def practical(data: dict, c=Depends(ctx)):
    uid = int(data["user_id"])
    u = person(c, uid)
    if uid == c.uid or (
        not c.can("teach")
        and not (u["mentor"] == c.uid and person(c, c.uid)["qualified"])
    ):
        fail("无带教授权", 403)
    if u["status"] != "待实操" or not one(
        c, "select id from exams where user_id=? and passed=1", (uid,)
    ):
        fail("请先通过考试")
    passed = all(data.get(x) is True for x in CHECKS)
    c.db.execute(
        "insert into practical values(null,?,?,?,?,?,?)",
        (uid, c.uid, now(), json.dumps(data), passed, data.get("note", "")),
    )
    if passed:
        transition(c, uid, "正式采集", "实操通过")
        notify(c, None, "实操通过 · " + u["name"])
        reward_check(c, uid)
    return {"passed": passed}


def seed(c):
    titles = "工作性质及薪资制度 设备组成及使用说明 手套佩戴规范 客户端操作 完整采集流程 正误动作对比 设备异常识别 现场制度及保密要求 在线考试 现场实操验收".split()
    lessons = [
        "在授权场景完成指定动作。整班收入由津贴、上传奖励和有效绩效组成，质检后复核。",
        "确认主机、相机、手套及线缆编号。检查画面清晰，清理桌面。",
        "分清左右手，调整松紧。保持标记可见，感到压迫时立即停止并反馈。",
        "使用本人账号，确认任务、配对和标定状态。按客户端提示做压力检查。",
        "领取物料，确认场景，试录，核对画面，执行任务，保存并检查上传队列。",
        "双手及标记始终在画面内。遇到遮挡、出框或动作不完整时停止并重录。",
        "压力异常时先停止，记录主机、手套编号和时间，通知领班，勿自行拆修。",
        "仅在授权区域工作。禁止拍摄无关人员，禁止私自拷贝或传播素材，离岗暂停录制。",
        "完成全部章节后进入在线考试。关键题必须答对，未通过可复习后重考。",
        "向带教人员独立演示准备、录制、上传及异常反馈，验收合格后提交意愿。",
    ]
    for i, (title, text) in enumerate(zip(titles, lessons), 1):
        course(
            dict(position=i, title=f"T{i:02d}  " + title, body=text, public=i == 1), c
        )
    for i, (title, opts, answer, reason) in enumerate(
        [
            (
                "开始录制前应完成哪些工作？",
                "核对任务|检查标定|跳过压力检查",
                "核对任务|检查标定",
                "两项都要核对",
            ),
            ("允许把素材发到私人群聊吗？", "允许|不允许", "不允许", "素材仅限授权用途"),
            (
                "压力读数持续异常时应如何处理？",
                "继续录制|停止并报告",
                "停止并报告",
                "记录时间及编号并联系领班",
            ),
            (
                "商业交付以什么时长为准？",
                "严格通过|到场时长",
                "严格通过",
                "补偿只用于计薪",
            ),
            (
                "以下哪种标记位置合格？",
                "完全入框|部分出框",
                "完全入框",
                "标记应完整可见",
            ),
        ]
    ):
        question(
            dict(
                category="入门",
                title=title,
                options=opts,
                answer=answer,
                analysis=reason,
                critical=i in (1, 2),
                type=["多选", "判断", "情景", "单选", "图片"][i],
                image="/frame.svg" if i == 4 else "",
            ),
            c,
        )
