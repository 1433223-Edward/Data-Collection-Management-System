"""Read only the identity and schedule columns in the local operator's workbook."""

from collections import defaultdict
from contextlib import closing
from datetime import date
from functools import lru_cache
from pathlib import Path
from zipfile import ZipFile
import re
import json
import hashlib
from unicodedata import normalize

from openpyxl import load_workbook
from .core import fail, setting, save, one, now, audit


def clean(value):
    return "" if value is None else str(value).strip()


def key(value):
    return normalize("NFKC", clean(value)).casefold()


def attendance(slots):
    """Return complete daily minutes only. Don't substitute a standard shift length."""
    included = [s for s in slots if s["action"] != "排除"]
    if not included:
        return None, "排班已排除" if slots else "无到场登记"
    intervals = []
    durations = 0
    for s in included:
        period, minutes = s["period"], s["minutes"]
        if not period and not minutes:
            return None, "时长未登记"
        if minutes and not period and minutes.isdecimal() and 0 < int(minutes) <= 1440:
            durations += int(minutes)
            continue
        match = re.fullmatch(
            r"(\d{1,2}):([0-5]\d)[-–—](\d{1,2}):([0-5]\d)",
            normalize("NFKC", period).replace(" ", ""),
        )
        if not match or minutes:
            return None, "到场时间待核对"
        h1, m1, h2, m2 = map(int, match.groups())
        start, end = 60 * h1 + m1, 60 * h2 + m2
        if not start < end <= 1440:
            return None, "到场时间待核对"
        intervals.append((start, end))
    intervals.sort()
    if any(a[1] > b[0] for a, b in zip(intervals, intervals[1:])):
        return None, "时间段重叠，待核对"
    total = durations + sum(end - start for start, end in intervals)
    return (total, "") if total <= 1440 else (None, "到场时长待核对")


def table(book, sheet, columns):
    source = book[sheet].iter_rows(
        min_row=6, min_col=2, max_col=1 + len(columns), values_only=True
    )
    if tuple(map(clean, next(source))) != columns:
        raise ValueError(sheet)
    for row in source:
        if any(map(clean, row)):
            yield tuple(map(clean, row))


@lru_cache(maxsize=2)
def read_file(path, stamp, size):
    return parse_roster(path)


def parse_roster(source):
    members = {}
    with closing(load_workbook(source, read_only=True, data_only=True, keep_links=False)) as book:
        for account, name, pinyin, role, status, scope in table(
            book,
            "人员对照",
            (
                "CSV 原始账号",
                "标准姓名",
                "标准拼音",
                "人员身份",
                "参与状态",
                "工资核算",
            ),
        ):
            ident = key(account)
            if not ident or not name or ident in members:
                raise ValueError("账号缺失或重复")
            group = (
                (
                    "active"
                    if status == "在岗"
                    else "left"
                    if "退出" in status
                    else "other"
                )
                if role == "采集学生"
                else "management"
                if "管理" in role
                else "other"
            )
            members[ident] = dict(
                account=account,
                name=name,
                pinyin=pinyin,
                role=role,
                status=status,
                payScope="不计入"
                if group == "left"
                else scope
                if scope in ("计入", "不计入")
                else "待确认",
                group=group,
                plan=defaultdict(list),
            )
        if not members:
            raise ValueError("空名单")
        for day, account, name, shift, period, minutes, rate, action in table(
            book,
            "标准排班",
            (
                "日期",
                "统计对象",
                "姓名",
                "班次",
                "到场时间段",
                "仅时长(分钟)",
                "计薪日",
                "手选班型",
            ),
        ):
            person = members.get(key(account))
            if person is None or not day:
                raise ValueError("标准排班日期或账号无效")
            day = date.fromisoformat(day[:10].replace("/", "-")).isoformat()
            person["plan"][day].append(
                dict(
                    shift=shift,
                    period=period,
                    minutes=minutes,
                    action={"临时": "临时班", "自动": "待核"}.get(
                        action, action or "待核"
                    ),
                    rate=rate,
                )
            )
    return members


def span(start, end):
    return f"{start // 60:02}:{start % 60:02}-{end // 60:02}:{end % 60:02}"


def source_file(cfg):
    try:
        path = Path(cfg["path"])
        stat = path.stat()
        return read_file(path, stat.st_mtime_ns, stat.st_size)
    except Exception:
        fail(
            "无法读取现场名单。请检查手动排班文件、表头及账号。",
            503,
        )


def uploaded_roster(file):
    if not (file.filename or "").lower().endswith(".xlsx"):
        fail("请选择 .xlsx 格式的手动排班表")
    if file.size is None or file.size > 8 * 1024**2:
        fail("排班表不能超过 8 MB")
    try:
        with ZipFile(file.file) as book:
            if sum(entry.file_size for entry in book.infolist()) > 36 * 1024**2:
                raise ValueError("解压文件过大")
        file.file.seek(0)
        return parse_roster(file.file)
    except Exception:
        fail("无法读取排班表，请核对「人员对照」「标准排班」及账号、日期和表头")


def sync_source(c, file=None):
    """Keep a local, immutable copy of the roster columns, never the entire workbook."""
    cfg = setting(c, "field_roster")
    if not cfg or cfg["scene"] != setting(c, "cloud_scene"):
        fail("请先关联当前场景的排班表")
    if file is not None:
        members = uploaded_roster(file)
        stops = cfg.get("stops", [])
    else:
        members = source_file(cfg)
        stop_path = Path(cfg["path"]).parent / "raw_data" / "collectors" / "停产日期.txt"
        stops = []
        if stop_path.is_file():
            stops = [
                date.fromisoformat(s.strip()).isoformat()
                for s in stop_path.read_text("utf-8-sig").splitlines()
                if s.strip() and not s.strip().startswith("#")
            ]
    entries = [(d, len(v)) for p in members.values() for d, v in p["plan"].items()]
    if not entries:
        fail("排班为空，未更改历史")
    if set(stops).intersection(d for d, _ in entries):
        fail("停产日期与排班冲突，请先核对")
    raw = json.dumps(members, sort_keys=True, ensure_ascii=False)
    checksum = hashlib.sha256(raw.encode()).hexdigest()
    args = (c.site, cfg["scene"], checksum)
    c.db.execute(
        "insert or ignore into field_sources(site_id,scene,digest,payload,actor,stamp) values(?,?,?,?,?,?)",
        (*args, raw, c.uid, now()),
    )
    sid = one(
        c, "select id from field_sources where site_id=? and scene=? and digest=?", args
    )["id"]
    save(c, "field_roster", dict(cfg, snapshot=sid, stops=stops, synced=now()))
    audit(c, "同步现场历史排班", sid)
    return dict(
        people=len(members),
        personDays=len(entries),
        segments=sum(n for _, n in entries),
        version=sid,
    )


def enroll(c, uid, data):
    """Bind an operator-confirmed cloud identity even before the next workbook refresh."""
    scene = setting(c, "cloud_scene")
    members = directory(c)
    account = clean(data["cloudAccount"])
    k = key(account)
    name = clean(data["name"])
    if (
        not scene
        or members is None
        or not account
        or len(account) > 80
        or len(name) > 60
    ):
        fail("请先配置现场名单并核对云端账号")
    if k in members:
        if members[k]["group"] != "active" or members[k]["name"] != name:
            fail("云端账号与已有名单不符，不能自动绑定", 409)
    else:
        if any(p["name"] == name for p in members.values()):
            fail("名单已有同名人员，请先核实原账号", 409)
        extra = setting(c, "new_members:" + str(scene), {})
        extra[k] = dict(
            account=account,
            name=name,
            pinyin=clean(data["username"]),
            role="采集学生",
            status="在岗",
            payScope="计入",
            group="active",
            plan={},
        )
        save(c, "new_members:" + str(scene), extra)
    c.db.execute(
        "insert into field_links(site_id,account,user_id) values(?,?,?)",
        (c.site, k, uid),
    )
    audit(c, "建档并绑定现场名单", uid)


def directory(c):
    cfg = setting(c, "field_roster")
    if cfg is None:
        return None
    if cfg.get("scene") != setting(c, "cloud_scene"):
        fail("现场名单与当前场景不一致，统计已暂停", 503)
    if cfg.get("snapshot"):
        source = one(
            c,
            "select payload from field_sources where site_id=? and scene=? and id=?",
            (c.site, cfg["scene"], cfg["snapshot"]),
        )
        if not source:
            fail("未找到现场名单版本，统计已暂停", 503)
        base = json.loads(source["payload"])
    else:
        base = source_file(cfg)
    # A later workbook entry takes precedence, including departures.
    extra = setting(c, "new_members:" + str(cfg["scene"]), {})
    if extra:
        base = {**extra, **base}
    # Never mutate cached workbook objects. Resolve the most recent revision per person-day.
    members = {k: {**p, "plan": dict(p["plan"]), "edits": {}} for k, p in base.items()}
    # Workbook entries are explicit human decisions. Device dispatch fills gaps only.
    for shift in c.db.execute(
        """select l.account,s.day,s.kind,s.start,s.end,s.status,a.start arrived,a.end departed
        from shifts s join field_links l on l.site_id=s.site_id and l.user_id=s.user_id
        left join attendance a on a.shift_id=s.id and a.site_id=s.site_id
        where s.site_id=? and s.status in ('已发布','已确认') order by s.day,s.start""",
        (c.site,),
    ):
        account, d = shift["account"], shift["day"]
        if account not in members or d in base[account]["plan"]:
            continue
        temp = shift["kind"] == "临时班"
        members[account]["plan"].setdefault(d, []).append(
            dict(
                shift="" if temp else "原班" if d < "2026-12-09" else shift["kind"],
                action="待核"
                if shift["status"] != "已确认"
                else "临时班"
                if temp
                else "整班",
                period=span(shift["arrived"], shift["departed"])
                if shift["arrived"] is not None
                else "",
                planned=span(shift["start"], shift["end"]),
                minutes="",
                rate="",
                origin="设备排班",
            )
        )
    for edit in c.db.execute(
        """select * from field_edits where id in
        (select max(id) from field_edits where site_id=? group by account,day)""",
        (c.site,),
    ):
        m = members.get(edit["account"])
        if m:
            d = edit["day"]
            m["edits"][d] = dict(
                id=edit["id"], stamp=edit["stamp"], manual=edit["segments"] is not None
            )
            if edit["segments"] is not None:
                saved = json.loads(edit["segments"])
                if c.role == "student":
                    for slot in saved:
                        slot.pop("training_group", None)
                m["plan"][d] = saved
    return members


def matches(collectors, members):
    # An external ID and an account must identify each other uniquely within the snapshot.
    ids = defaultdict(set)
    accounts = defaultdict(set)
    for row in collectors:
        uid = row["identity_id"]
        if uid:
            account = key(row.get("display_name"))
            ids[account].add(uid)
            accounts[uid].add(account)
    return {
        uid: account
        for uid, values in accounts.items()
        if len(values) == 1
        for account in values
        if account in members and len(ids[account]) == 1
    }


def label(person):
    parts = [person["name"], person["pinyin"]]
    if key(person["account"]) != key(person["pinyin"]):
        parts.append(person["account"])
    return " · ".join(filter(None, parts))
