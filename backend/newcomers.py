"""Site-specific capture evidence. Keep provisional names separate from payroll and sign-in."""

from collections import defaultdict
from datetime import date
import re
from unicodedata import normalize

from pydantic import BaseModel, ConfigDict, Field

from .core import audit, fail, save, setting
from .field_roster import directory, key, matches
from .xdata_check import UP, PASS
from .xdata_client import Problem


# Accept concatenated or separated pinyin, not arbitrary Latin login names.
_SYLLABLES = set(
    """
a ai an ang ao e ei en eng er o ou
ba bai ban bang bao bei ben beng bi bian biao bie bin bing bo bu
pa pai pan pang pao pei pen peng pi pian piao pie pin ping po pu
ma mai man mang mao me mei men meng mi mian miao mie min ming miu mo mou mu
fa fan fang fei fen feng fo fou fu
da dai dan dang dao de dei den deng di dia dian diao die ding diu dong dou du duan dui dun duo
ta tai tan tang tao te teng ti tian tiao tie ting tong tou tu tuan tui tun tuo
na nai nan nang nao ne nei nen neng ni nian niang niao nie nin ning niu nong nou nu nuan nun nuo nv nve nue
la lai lan lang lao le lei leng li lia lian liang liao lie lin ling liu lo long lou lu luan lun luo lv lve lue
ga gai gan gang gao ge gei gen geng gong gou gu gua guai guan guang gui gun guo
ka kai kan kang kao ke ken keng kong kou ku kua kuai kuan kuang kui kun kuo
ha hai han hang hao he hei hen heng hong hou hu hua huai huan huang hui hun huo
ji jia jian jiang jiao jie jin jing jiong jiu ju juan jue jun
qi qia qian qiang qiao qie qin qing qiong qiu qu quan que qun
xi xia xian xiang xiao xie xin xing xiong xiu xu xuan xue xun
zha zhai zhan zhang zhao zhe zhen zheng zhi zhong zhou zhu zhua zhuai zhuan zhuang zhui zhun zhuo
cha chai chan chang chao che chen cheng chi chong chou chu chua chuai chuan chuang chui chun chuo
sha shai shan shang shao she shei shen sheng shi shou shu shua shuai shuan shuang shui shun shuo
ran rang rao re ren reng ri rong rou ru ruan rui run ruo
za zai zan zang zao ze zei zen zeng zi zong zou zu zuan zui zun zuo
ca cai can cang cao ce cen ceng ci cong cou cu cuan cui cun cuo
sa sai san sang sao se sen seng si song sou su suan sui sun suo
ya yan yang yao ye yi yin ying yo yong you yu yuan yue yun
wa wai wan wang wei wen weng wo wu
""".split()
)


def pinyin(account):
    text = re.sub(r"^hn[._ -]*|[._ -]?[0-9]{1,6}$", "", account.replace("ü", "v"))
    if len(account) > 66 or not re.fullmatch(r"[a-z]+(?:[ ._'-][a-z]+)*", text):
        return False
    for part in re.split(r"[ ._'-]", text):
        ends = {0}
        for end in range(1, len(part) + 1):
            if any(
                i in ends and part[i:end] in _SYLLABLES
                for i in range(max(0, end - 6), end)
            ):
                ends.add(end)
        if len(part) not in ends:
            return False
    return True


def permitted(c):
    cfg = setting(c, "field_roster") or {}
    return (
        (c.can("manage") or c.can("newcomers"))
        and cfg.get("site") == "河南现场"
        and cfg.get("scene")
        and cfg["scene"] == setting(c, "cloud_scene")
    )


def register_key(c):
    return "newcomer_names:" + str(setting(c, "cloud_scene"))


class Newcomers:
    def __init__(self, c, members):
        from .field import device_catalog

        self.members = members
        self.saved = setting(c, register_key(c), {})
        # Only the existing site catalog can establish device ownership. Unlisted
        # collectors must never expand that catalog, even after a name is added.
        self.devices = device_catalog(c, members)
        self.local = defaultdict(list)
        for did, device in self.devices.items():
            if did.startswith("local:"):
                self.local[key(device["name"])].append(device)
        self.collectors = []
        self.accounts = {}
        self.daily = defaultdict(dict)

    def collect(self, data, dates):
        reports = data["reports"]
        self.collectors.extend(reports["collectors"])
        for person in reports["collectors"]:
            name = normalize("NFKC", person.get("display_name") or "").strip()
            account = key(name)
            if account not in self.members and pinyin(account):
                self.accounts.setdefault(account, name)

        # Match a local-only station by name only when both sides are unique.
        labels, ids = defaultdict(set), defaultdict(set)
        for client in reports["collection-clients"]:
            did = str(client["client_id"] or "")
            label = key(client.get("display_name"))
            labels[did].add(label)
            ids[label].add(did)
        for row in data["split"]:
            day = row["period_start"]
            if dates is not None and day not in dates:
                continue
            uid = row["contribution"]["identity_id"]
            did = str(row["client_id"] or "")
            if not uid or not did or did == "unassigned" or not row["uploaded_count"]:
                continue
            device = self.devices.get(did)
            if not device and len(labels[did]) == 1:
                label = next(iter(labels[did]))
                if label and len(ids[label]) == 1 and len(self.local[label]) == 1:
                    device = self.local[label][0]
            if (
                not device
                or day < device.get("activeFrom", "")
                or day > device.get("activeUntil", "9999-12-31")
            ):
                continue
            item = self.daily[uid].setdefault(
                day, dict(day=day, devices=set(), count=0, uploaded=0, strict=0)
            )
            item["devices"].add(device["name"])
            item["count"] += row["uploaded_count"]
            for column, field in ((UP, "uploaded"), (PASS, "strict")):
                if row[column] is None or row.get(column[:-2] + "missing_count"):
                    item[field] = None
                elif item[field] is not None:
                    item[field] += row[column]

    def result(self):
        result = []
        for uid, account in matches(self.collectors, self.accounts).items():
            if not self.daily.get(uid):
                continue
            saved = self.saved.get(account, {})
            days = [
                dict(r, devices=sorted(r["devices"]))
                for _, r in sorted(self.daily[uid].items(), reverse=True)
            ]
            result.append(
                dict(
                    account=self.accounts[account],
                    days=days,
                    name=saved["name"] if saved.get("uid") == uid else "",
                )
            )
        return sorted(result, key=lambda r: (bool(r["name"]), key(r["account"])))


class NameEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    account: str = Field(min_length=1, max_length=80)
    day: date
    name: str = Field(min_length=1, max_length=60)
    previous: str = Field(max_length=60)


def record_name(c, entry):
    from .cloud_metrics import facts

    if not permitted(c):
        fail("无权补录本站新人", 403)
    members = directory(c)
    account, name = key(entry.account), entry.name.strip()
    if not name or not name.isprintable():
        fail("请填写新人姓名")
    if account in members:
        fail("该账号已在正式名单中，请刷新", 409)
    if any(key(p["name"]) == key(name) for p in members.values()):
        fail("正式名单中已有同名人员，请先核对账号", 409)
    day = entry.day.isoformat()
    try:
        check = Newcomers(c, members)
        facts(setting(c, "cloud_scene"), day, day, members, observe=check.collect)
    except Problem as exc:
        fail(str(exc), 503)
    eligible = matches(check.collectors, check.accounts)
    uid = next(
        (u for u, k in eligible.items() if k == account and check.daily.get(u)), None
    )
    if not uid:
        fail("该日最新记录无法确认河南现场采集，请刷新后核对", 409)
    old = check.saved.get(account, {})
    if old.get("uid", uid) != uid or old.get("name", "") != entry.previous:
        fail("账号或姓名已发生变化，请刷新并核对", 409)
    if any(
        k != account and key(v["name"]) == key(name) for k, v in check.saved.items()
    ):
        fail("新人名单中已有同名人员，请先核对账号", 409)
    check.saved[account] = dict(uid=uid, name=name)
    save(c, register_key(c), check.saved)
    audit(c, "更正新人姓名" if old else "补录新人姓名", account)
    return dict(name=name)
