"""虚构演示课程。时长仅供进度测试，未附带视频，禁止用于真实业务或考核。"""
import os
import re
from urllib.parse import urlsplit

from .onboarding_bank import CLIP_SEQUENCE

ID = "library2"
TITLE = "【演示】星桥图书馆"

CHAPTERS = {
    "n01": (
        "浏览书架", "演示 · 书架编号", 55.5,
        "本课程为虚构演示，不用于真实业务或人员考核。位置编号由一个大写字母和两位数字组成。"
        "前面是书架，后面是格位，个位数需要补零。B03 代表 B 架第 3 格。",
    ),
    "n06": (
        "浏览书架", "演示 · 状态与标签", 206.0,
        "图案表示体裁。星星代表故事，月亮代表诗歌，云朵代表画册。借书前单独查看借阅状态。"
        "只有在架的书允许借阅，已借出和待整理的书需要等到在架。",
    ),
    "n02": (
        "整理目录", "演示 · 字母和数字", 22.2,
        "按升序整理时，先按 A、B、C 的顺序比较书架，再按格位数字从小到大排列。"
        "例如 A02、A10、B01。",
    ),
    "n03": (
        "整理目录", "演示 · 复本与修订", 50.3,
        "每册书都有独立馆藏号。归还一册，只更新该册。修订目录时用馆藏号定位，"
        "对照原卡片和封面资料，记录修订前后的内容，以便核对。",
    ),
    "n04": (
        "归位检索", "演示 · 临时书签", 30.4,
        "取书时在原书位放一张临时书签。放回时核对架号和格位，不能只看书签颜色。"
        "先将书放回原位，再将临时书签放入收纳盒。",
    ),
    "n05": (
        "归位检索", "演示 · 检索图书", 79.9,
        "选择书名检索可以输入关键词，按体裁检索可以查看同类图书。"
        "寻找特定一册时使用馆藏号。没有结果时可清空筛选，然后再试。",
    ),
}


def active():
    return os.getenv("TRAINING_COURSE") == ID


def feishu():
    return active() and os.getenv("TRAINING_STORAGE_DRIVER") == "feishu"


def bind_chapters(data):
    url = data["backup_url"]
    anchors = os.getenv("TRAINING_FEISHU_ANCHORS", "").split(",")
    if (
        url and url == backup() and "#" not in url
        and len(anchors) == len(data["clips"]) == len(set(anchors))
        and all(re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", a) for a in anchors)
    ):
        for clip, anchor in zip(data["clips"], anchors):
            clip["anchor"] = anchor


def backup(raw=None):
    raw = (os.getenv("TRAINING_FEISHU_URL", "") if raw is None else raw).strip()
    try:
        link = urlsplit(raw)
        host = link.hostname or ""
        if (
            link.scheme == "https"
            and re.fullmatch(r"(?:[a-z0-9-]+\.)+(?:feishu\.cn|larksuite\.com)", host)
            and link.port in (443, None)
            and not link.username
            and not link.password
            and re.fullmatch(r"/(?:docx|drive/folder|wiki)/[a-zA-Z0-9_-]+/?", link.path)
            and "@" not in link.netloc
            and not re.search(r"[\\\s]", raw)
        ):
            return raw
    except ValueError:
        pass
    return ""


def catalog():
    result = []
    offset = 0
    for number, key in enumerate(CLIP_SEQUENCE, 1):
        group, title, duration, body = CHAPTERS[key]
        result.append(
            dict(
                id=key,
                number=number,
                group=group,
                title=title,
                duration=duration,
                body=body,
                offset=offset,
            )
        )
        offset = round(offset + duration, 3)
    return result


def course(size):
    clips = catalog()
    return dict(
        title=TITLE,
        description="本课程仅供软件演示，使用虚构资料，不适用于真实业务或人员考核。",
        resource_id=ID,
        name="图书馆演示课程",
        clips=clips,
        duration=round(sum(item["duration"] for item in clips), 3),
        size=size,
        threshold=90,
        required=False,
        revision=0,
        chapters=[dict(seconds=i["offset"], title=i["title"]) for i in clips],
        sections=[dict(title=i["title"], body=i["body"]) for i in clips],
    )
