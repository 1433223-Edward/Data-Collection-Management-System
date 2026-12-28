"""Quality, import and payroll endpoints."""

import base64
import hashlib
import json
from collections import defaultdict
from datetime import date
from decimal import Decimal as D
from fractions import Fraction
from io import BytesIO
from statistics import median

from fastapi import APIRouter, Depends, Form, UploadFile
from openpyxl import Workbook

from .core import audit, ctx, fail, notify, now, one, public_ctx, require, rows, today
from .pay_import import parse
from .pay_rules import DEFAULT, LEGACY, MULTI, amount, calculate, dec, validate, weekend
from .pay_service import dump, group, recalc, rule_for, save_quality, settle

router = APIRouter()
STUDENT_RATES = (
    "model",
    "basis",
    "comp",
    "base",
    "upload1",
    "upload2",
    "tier1",
    "tier2",
    "tier3",
    "temp",
    "legacyBase",
    "legacyBonus",
    "legacyStep",
    "floor",
    "cap",
    "threshold",
)


@router.get("/payroll/public")
def public(c=Depends(public_ctx), student: bool = False):
    version, rule = rule_for(c, today())
    if student:
        return {"rule": {k: rule[k] for k in STUDENT_RATES}}
    return dict(version=version, rule=rule)


def _minute_hours(value):
    if type(value) is not int or not 0 <= value <= 1440:
        fail("时长请填 0 到 1440 之间的整数分钟")
    return Fraction(value, 60)


def _simulation_hours(data):
    if "uploaded_minutes" not in data:
        if "passed_minutes" in data or "gap_minutes" in data:
            fail("按分钟试算时请填写上传分钟数")
        u = dec(data["uploaded"], 24)
        e = u * dec(data["rate"], 100) / 100
        return u, e, e + dec(data.get("gap", 0), u - e)

    if "uploaded" in data or "gap" in data:
        fail("请统一按分钟填写时长")
    if ("rate" in data) == ("passed_minutes" in data):
        fail("通过比例和通过分钟数请选择其中一种填写")
    uploaded = _minute_hours(data["uploaded_minutes"])
    if "rate" in data:
        percent = dec(data["rate"], 100)
        if percent.as_tuple().exponent < -2:
            fail("通过比例最多保留两位小数")
        passed = uploaded * Fraction(percent) / 100
    else:
        passed = _minute_hours(data["passed_minutes"])
    gap = _minute_hours(data.get("gap_minutes", 0))
    if passed + gap > uploaded:
        fail("通过时间与只因触觉问题未通过的时间相加不能超过上传时间")
    return uploaded, passed, passed + gap


def _estimate(data, c, *, with_curve):
    _, rule = rule_for(c, today())
    if type(data.get("holiday")) is not bool or data.get("kind") not in (
        "早班",
        "中班",
        "晚班",
        "临时班",
        *MULTI,
    ):
        fail("请检查计薪日和班型")
    u, e, i = _simulation_hours(data)

    def estimate(strict, ignored):
        return calculate(
            rule,
            data["kind"],
            data["holiday"],
            u,
            strict,
            ignored,
            allowance_minutes=data.get("minutes"),
        )

    def cost(strict):
        test = estimate(strict, strict)
        number = Fraction if isinstance(strict, Fraction) else D
        return amount(number(test["total"]) / strict)

    result = estimate(e, i)
    if with_curve:
        result["curve"] = [cost(u * n / 10) for n in range(1, 11)] if u else []
    return result


@router.post("/payroll/simulate")
def simulate(data: dict, c=Depends(public_ctx)):
    return _estimate(data, c, with_curve=False)


@router.post("/payroll/curve")
def curve(data: dict, c=Depends(ctx)):
    require(c, "pay")
    return _estimate(data, c, with_curve=True)


def authorize(c, uid):
    if not c.can("pay"):
        if uid is not None and uid != c.uid:
            fail("只可查看本人数据", 403)
        return c.uid
    return uid


def scope(c, user_id, start, end):
    uid = authorize(c, user_id)
    return (c.site, uid, uid, start or "0001-01-01", end or "9999-12-31")


@router.get("/quality")
def quality(user_id: int | None = None, start: str = "", end: str = "", c=Depends(ctx)):
    return rows(
        c,
        """select q.*,u.name,u.username,p.status from quality q join users u on q.user_id=u.id
        left join payroll p on q.site_id=p.site_id and p.user_id=q.user_id and p.day=q.day
        where q.site_id=? and (? is null or q.user_id=?) and q.day between ? and ? order by q.day desc,q.id""",
        scope(c, user_id, start, end),
    )


@router.get("/imports")
def imports(c=Depends(ctx)):
    require(c, "pay")
    return rows(
        c,
        "select id,filename,digest,actor,created,items,revoked,source from import_batches where site_id=? order by id desc",
        (c.site,),
    )


@router.get("/imports/devices")
def devices(c=Depends(ctx)):
    require(c, "pay")
    return rows(
        c,
        """select d.* from device_imports d where site_id=? and batch_id=(
        select max(i.batch_id) from device_imports i join import_batches b on b.id=i.batch_id
        where i.site_id=d.site_id and i.day=d.day and i.device=d.device and b.revoked is null) order by day desc""",
        (c.site,),
    )


@router.post("/imports")
def upload(
    file: UploadFile,
    commit: bool = Form(False),
    mapping: str = Form("{}"),
    c=Depends(ctx),
):
    require(c, "pay")
    b = file.file.read(5 * 1024**2 + 1)
    if not b or len(b) > 5 * 1024**2:
        fail("文件为空或超过 5 MB")
    try:
        mapped = json.loads(mapping)
        data = parse(file.filename, b, mapped)
    except ValueError as exc:
        fail("导入失败，请核对日期、表头和数值。" + str(exc)[:140])
    except Exception:
        fail("文件无法解析，请核对格式及字段映射")
    if not data:
        fail("仅含合计或无明细，停产日不参与计薪")
    digest = hashlib.sha256(
        b + dump([sorted(mapped.items()), sorted(set(r["day"] for r in data))]).encode()
    ).hexdigest()
    previous = one(
        c,
        "select id from import_batches where site_id=? and digest=? and revoked is null",
        (c.site, digest),
    )
    if previous:
        return dict(duplicate=True, id=previous["id"])
    groups = group(c, data)
    if not commit:
        return dict(rows=data, people_days=len({(u, d) for u, d, _ in groups}))
    return commit_import(c, file.filename, digest, b, data, groups)


def commit_import(c, filename, digest, b, data, groups):
    """Apply a verified whole-day source atomically, using the shared payroll lifecycle."""
    bid = c.db.execute(
        """insert into import_batches(site_id,filename,digest,original,actor,created,items,source) values(?,?,?,?,?,?,?,?)""",
        (
            c.site,
            filename,
            digest,
            b,
            c.uid,
            now(),
            len(data),
            " / ".join(sorted(set(r["source"] for r in data))),
        ),
    ).lastrowid
    for r in data:
        r["batch_id"] = bid
        if r["source"] == "设备":
            c.db.execute(
                "insert into device_imports values(?,?,?,?,?,?,?,?)",
                (
                    c.site,
                    bid,
                    *(
                        r[k]
                        for k in [
                            "day",
                            "device",
                            "uploaded",
                            "strict",
                            "ignored",
                            "pending",
                        ]
                    ),
                ),
            )
    for (uid, day, source), items in groups.items():
        c.db.execute(
            "insert into import_entries values(?,?,?,?,?,?)",
            (bid, c.site, uid, day, source, dump(items)),
        )
        if source == "成绩":
            save_quality(c, (c.site, uid, day))
    issues = 0
    for uid, day in {(uid, day) for uid, day, _ in groups}:
        r = recalc(c, uid, day)
        if r and r["status"] not in ("已计入", "已排除"):
            issues += 1
    if issues:
        notify(c, None, f"成绩批次 #{bid} 有 {issues} 个人日待审或需核对")
    audit(c, "导入成绩", bid)
    return dict(id=bid, issues=issues)


@router.post("/imports/{bid}/revoke")
def revoke(bid: int, c=Depends(ctx)):
    require(c, "pay")
    if not c.db.execute(
        "update import_batches set revoked=? where id=? and site_id=? and revoked is null",
        (now(), bid, c.site),
    ).rowcount:
        fail("无可撤销批次")
    for rec in rows(
        c,
        "select user_id,day,source from import_entries where site_id=? and batch_id=?",
        (c.site, bid),
    ):
        key = (c.site, rec["user_id"], rec["day"])
        if one(
            c,
            "select id from payroll where site_id=? and user_id=? and day=? and status='已结算'",
            key,
        ):
            fail("已结算工资不允许撤销")
        if rec["source"] == "成绩":
            save_quality(c, key)
        recalc(c, *key[1:])
    return {"ok": True}


@router.get("/payroll")
def payroll(user_id: int | None = None, start: str = "", end: str = "", c=Depends(ctx)):
    return rows(
        c,
        """select p.*,u.name,u.username from payroll p join users u on u.id=p.user_id
        where p.site_id=? and (? is null or p.user_id=?) and p.day between ? and ? and p.status!='已撤销'
        order by p.day desc,p.id""",
        scope(c, user_id, start, end),
    )


@router.get("/payroll/export")
def export(user_id: int | None = None, start: str = "", end: str = "", c=Depends(ctx)):
    book = Workbook()
    sheet = book.active
    sheet.title = "人日核算"
    sheet.append(
        "日期 账号 姓名 制度 津贴 上传奖励 绩效 奖励及调整 方案A 方案B 应付 状态".split()
    )
    for r in payroll(user_id, start, end, c):
        for field in "base bonus performance extra plan_a plan_b total".split():
            if r[field] is not None:
                r[field] = D(r[field])
        sheet.append(
            [
                r[k]
                if k not in ["username", "name", "version"]
                or r[k][0:1] not in ("=", "+", "-", "@")
                else "'" + r[k]
                for k in "day username name version base bonus performance extra plan_a plan_b total status".split()
            ]
        )
    for cells in sheet.iter_rows(min_row=2, min_col=5, max_col=11):
        for cell in cells:
            cell.number_format = "#,##0.00"
    for key in "ABCDEFGHIJKL":
        sheet.column_dimensions[key].width = 16
    sheet.freeze_panes = "D2"
    sheet.auto_filter.ref = sheet.dimensions
    output = BytesIO()
    book.save(output)
    return dict(content=base64.b64encode(output.getvalue()).decode())


@router.get("/payroll/rules")
def rules(c=Depends(ctx)):
    require(c, "pay")
    return [
        dict(version="V1", since="0001-01-01", rule=LEGACY),
        dict(version="V2", since="2026-12-09", rule=DEFAULT),
    ] + [
        dict(version=r["version"], since=r["since"], rule=json.loads(r["config"]))
        for r in rows(
            c,
            "select * from payroll_rules where site_id=? order by since,id",
            (c.site,),
        )
    ]


@router.post("/payroll/rules")
def save_rule(data: dict, c=Depends(ctx)):
    require(c, "pay")
    version = str(data["version"]).strip()
    if (
        not version
        or len(version) > 40
        or any(r["version"] == version for r in rules(c))
    ):
        fail("请使用新的版本名")
    since = date.fromisoformat(data["since"]).isoformat()
    config = validate(data["rule"])
    c.db.execute(
        "insert into payroll_rules(site_id,version,since,config,author,created) values(?,?,?,?,?,?)",
        (c.site, version, since, dump(config), c.uid, now()),
    )
    audit(c, "新增薪资制度", version)
    return {"ok": True}


@router.post("/payroll/replay")
def replay(data: dict, c=Depends(ctx)):
    require(c, "pay")
    config = validate(data["rule"])
    changes = defaultdict(lambda: D(0))
    before, after = D(0), D(0)
    old_hours, new_hours = [], []
    detail = []
    for r in payroll(data.get("user_id"), data.get("start"), data.get("end"), c):
        s = json.loads(r["snapshot"])
        if (
            not r["total"]
            or not s.get("kind")
            or s.get("pending")
            or s["kind"] == "原班"
            and config["model"] == "V2"
        ):
            continue
        day = s["holiday"] if s["special"] else weekend(r["day"], config)
        trial = calculate(
            config,
            s["kind"],
            day,
            s["uploaded"],
            s["strict"],
            s["ignored"],
            allowance_minutes=s.get("minutes"),
        )
        old = D(r["total"])
        new = D(trial["total"]) + D(r["extra"])
        changes[r["user_id"]] += new - old
        before += old
        after += new
        if s.get("minutes"):
            old_hours.append(old * 60 / s["minutes"])
            new_hours.append(new * 60 / s["minutes"])
        detail.append(
            dict(
                day=r["day"],
                name=r["name"],
                before=amount(old),
                after=amount(new),
                change=amount(new - old),
            )
        )
    return dict(
        rows=detail,
        before=amount(before),
        after=amount(after),
        delta=amount(after - before),
        people=sum(v != 0 for v in changes.values()),
        median_before=amount(median(old_hours)) if old_hours else None,
        median_after=amount(median(new_hours)) if new_hours else None,
    )


@router.post("/payroll/recalculate")
def refresh(data: dict, c=Depends(ctx)):
    require(c, "pay")
    pairs = rows(
        c,
        """select distinct user_id,day from (
        select user_id,day from shifts where site_id=? and status in ('已确认','已发布')
        union select user_id,day from payroll where site_id=? and status not in ('已撤销','已结算')
        union select user_id,day from rewards where site_id=? and status='已确认'
        ) where day between ? and ?""",
        (
            c.site,
            c.site,
            c.site,
            data.get("start") or "0001-01-01",
            data.get("end") or today(),
        ),
    )
    for r in pairs:
        recalc(c, r["user_id"], r["day"])
    return dict(count=len(pairs))


@router.post("/payroll/action")
def action(data: dict, c=Depends(ctx)):
    require(c, "pay")
    ids = set(int(i) for i in data["ids"])
    if not ids:
        fail("请至少选择一行")
    for pid in ids:
        row = one(c, "select * from payroll where id=? and site_id=?", (pid, c.site))
        if not row or row["status"] in ("已结算", "已撤销"):
            fail("记录不存在或已经锁定")
        cur = recalc(c, row["user_id"], row["day"])
        if not cur or row["snapshot"] != cur["snapshot"]:
            fail("依据发生变动，请先重新核算")
        if data["action"] == "confirm":
            if cur["status"] != "已计入" or D(cur["total"]) < 0:
                fail("仅可确认非负、已计入的工资")
            c.db.execute("update payroll set status='已确认' where id=?", (pid,))
        elif data["action"] == "settle":
            settle(c, cur)
        else:
            fail("未知操作")
    audit(c, "工资" + data["action"], sorted(ids))
    return dict(count=len(ids))


@router.get("/payroll/history/{pid}")
def history(pid: int, c=Depends(ctx)):
    p = one(c, "select user_id from payroll where id=? and site_id=?", (pid, c.site))
    if not p:
        fail("记录不存在", 404)
    authorize(c, p["user_id"])
    return dict(
        history=rows(
            c,
            "select * from payroll_history where payroll_id=? order by id desc",
            (pid,),
        ),
        adjustments=rows(
            c, "select * from payroll_adjustments where payroll_id=?", (pid,)
        ),
        settlement=one(
            c, "select * from payroll_settlements where payroll_id=?", (pid,)
        ),
    )


@router.post("/payroll/adjust/{pid}")
def adjustment(pid: int, data: dict, c=Depends(ctx)):
    require(c, "pay")
    p = one(c, "select * from payroll where site_id=? and id=?", (c.site, pid))
    delta = amount(dec(data["delta"], 10000, -10000))
    reason = data["reason"].strip()
    stamp = data["stamp"]
    if not p or not p["total"] or not D(delta) or not reason or not stamp:
        fail("需指定有效工资、非零金额和原因")
    if not c.db.execute(
        "insert or ignore into payroll_adjustments(site_id,payroll_id,actor,delta,reason,created,stamp) values(?,?,?,?,?,?,?)",
        (c.site, pid, c.uid, delta, reason, now(), stamp),
    ).rowcount:
        fail("已提交此调整")
    if p["status"] != "已结算":
        recalc(c, p["user_id"], p["day"])
    audit(c, "工资调整", f"{pid} {delta} {reason}")
    return {"ok": True}


@router.post("/payroll/difference/{aid}")
def difference(aid: int, c=Depends(ctx)):
    require(c, "pay")
    a = one(
        c,
        """select p.user_id,p.day,a.delta from payroll_adjustments a join payroll p on p.id=a.payroll_id
        where a.id=? and a.site_id=? and a.settled is null and p.status='已结算'""",
        (aid, c.site),
    )
    if not a:
        fail("差额不可重复结算")
    c.db.execute("update payroll_adjustments set settled=? where id=?", (now(), aid))
    notify(c, a["user_id"], f"{a['day']} 工资补差 {a['delta']} 元已单独结算")
    return {"ok": True}


def seed(c):
    shifts = rows(
        c,
        "select * from shifts where site_id=? and status='已确认' and day<=? order by day,id",
        (c.site, today()),
    )
    first = True
    for idx, s in enumerate(shifts):
        uid, day = s["user_id"], s["day"]
        if idx:
            upload = D(18 + idx % 16) / 10
            strict = upload * D(44 + idx * 7 % 48) / 100
            item = dict(
                device_id=s["device_id"],
                task_id=s["task_id"],
                uploaded=str(upload),
                recorded=str(upload + D("0.2")),
                strict=str(strict),
                ignored=str(strict + D("0.08")),
                pending=(idx % 9 + 1 if idx > 20 and idx % 4 == 0 else 0),
                line=idx + 1,
            )
            if idx == 1:
                bid = c.db.execute(
                    "insert into import_batches(site_id,filename,actor,created,items,source) values(?,?,?,?,?,?)",
                    (c.site, "演示数据", c.uid, now(), len(shifts) - 1, "成绩"),
                ).lastrowid
            item["batch_id"] = bid
            c.db.execute(
                "insert into import_entries values(?,?,?,?,?,?)",
                (bid, c.site, uid, day, "成绩", dump([item])),
            )
            save_quality(c, (c.site, uid, day))
        r = recalc(c, uid, day)
        if first and r and r["status"] == "已计入":
            r["status"] = "已确认"
            settle(c, r)
            first = False
