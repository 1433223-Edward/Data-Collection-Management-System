"""星桥图书馆的虚构演示题库，仅用于软件演示与测试，禁止用于真实考核。"""
import random

from .core import fail

CLIP_SEQUENCE = ("n01", "n06", "n02", "n03", "n04", "n05")
CORE = (
    "演示·书架编号",
    "演示·借阅状态",
    "演示·图案标签",
    "演示·字母排序",
    "演示·复本区分",
    "演示·目录修订",
    "演示·书签归位",
    "演示·检索范围",
)


def item(
    number,
    clip_number,
    category,
    kind,
    title,
    options,
    correct,
    analysis,
    *,
    priority="P0",
    image="",
):
    clip_id = f"n{clip_number:02d}"
    choices = options.split("|")
    return {
        "id": f"Q{number:02d}",
        "chapter": CLIP_SEQUENCE.index(clip_id) + 1,
        "clip_id": clip_id,
        "category": category,
        "type": kind,
        "title": title,
        "options": choices,
        "answer": [choices[i] for i in correct],
        "analysis": analysis,
        "priority": priority,
        "critical": priority == "P0",
        "image": image,
    }


def _demo(number, clip, group, kind, title, choices, correct, explanation, *, extra=False):
    return item(
        number, clip, CORE[group], kind, "【演示】" + title, choices, correct,
        explanation, priority="P1" if extra else "P0",
    )


BANK = [
    _demo(1, 1, 0, "情景", "卡片标有 B03，应该去哪个书架？",
          "B 架第 3 格|A 架第 3 格|B 架第 30 格", [0], "字母表示书架，两位数字表示格位。"),
    _demo(2, 2, 3, "判断", "按字母升序排列时，C 架排在 B 架之前。",
          "正确|错误", [1], "升序为 A、B、C。"),
    _demo(3, 1, 0, "多选", "哪些编号符合一个大写字母加两位数字的规则？",
          "A01|B10|03C|C05", [0, 1, 3], "书架字母在前，格位数字在后。"),
    _demo(4, 6, 1, "单选", "要判断一本书能否借出，先查看哪一栏？",
          "封面颜色|借阅状态|页数", [1], "状态栏标明书是否可借。", extra=True),
    _demo(5, 6, 2, "多选", "星桥图书馆使用哪些图案标记体裁？",
          "星星|月亮|云朵|方格", [0, 1, 2], "三种图案依次表示故事、诗歌、画册。"),
    _demo(6, 6, 1, "单选", "当前能借走哪一本？",
          "已借出|待整理|在架", [2], "只有在架的书可以借走。"),
    _demo(7, 6, 1, "情景", "想读的书正在整理，应该怎么办？",
          "直接取走|等状态变为在架|改写书名", [1], "待整理的书还不能借出。"),
    _demo(8, 6, 2, "情景", "想找诗歌集，应留意哪一种图案？",
          "月亮|星星|云朵", [0], "月亮标签表示诗歌。"),
    _demo(9, 6, 2, "单选", "星星标签表示哪一类书？",
          "诗歌|故事|画册", [1], "星星对应故事。"),
    _demo(10, 6, 1, "判断", "带有月亮标签的书一定可以借走。",
          "正确|错误", [1], "图案只说明体裁，借阅要看状态。"),
    _demo(11, 3, 4, "情景", "同一本书有两册，怎样分别记录？",
          "各给一个馆藏号|共用一个馆藏号|省略馆藏号", [0], "每册有独立的馆藏号。"),
    _demo(12, 3, 5, "多选", "更正目录前应对照哪些信息？",
          "原卡片|封面资料|馆藏号|天气", [0, 1, 2], "先由馆藏号定位，再对照原卡片与封面。"),
    _demo(13, 3, 5, "情景", "发现书名有错别字，应怎样处理？",
          "删除卡片|核对后记录更正|改变馆藏号", [1], "保留原条目及更正记录。", extra=True),
    _demo(14, 3, 4, "判断", "两册同名的书可以共用一个馆藏号。",
          "正确|错误", [1], "馆藏号对应单独的一册书。", extra=True),
    _demo(15, 3, 4, "情景", "只归还两册同名书中的一册，更新哪条记录？",
          "两册都更新|任意一册|归还册的馆藏号对应记录", [2], "同名书也按馆藏号分别管理。"),
    _demo(16, 3, 5, "多选", "更正记录要保留哪些内容？",
          "修订前内容|修订后内容|唱片名称", [0, 1], "保留前后版本方便核对。"),
    _demo(17, 4, 6, "单选", "取书时，临时书签应该放在哪儿？",
          "原书位|借阅台|任意一格", [0], "临时书签用来记住原来的位置。"),
    _demo(18, 4, 6, "情景", "图书放回正确书位后，临时书签放在哪里？",
          "夹在书里|放入收纳盒|交给下一位读者", [1], "归位后把书签放回收纳盒。"),
    _demo(19, 4, 6, "判断", "书签颜色可以替代书架编号。",
          "正确|错误", [1], "归位前仍需核对架号和格位。"),
    _demo(20, 5, 7, "多选", "目录支持哪些检索范围？",
          "书名|体裁|馆藏号|封面像素", [0, 1, 2], "目录提供书名、体裁和馆藏号三种检索。"),
    _demo(21, 1, 0, "情景", "位于 C 架第 4 格的书应写哪个位置编号？",
          "C4|04C|C04", [2], "个位数格位前补零。", extra=True),
    _demo(22, 5, 7, "判断", "检索无结果时，可以清空筛选后重试。",
          "正确|错误", [0], "过窄的筛选会隐藏部分结果。"),
    _demo(23, 6, 1, "多选", "哪些状态暂时不能借出？",
          "已借出|待整理|在架", [0, 1], "只有在架状态允许借阅。"),
    _demo(24, 2, 3, "单选", "A03、A01、A02 按升序排列后最后一个是什么？",
          "A02|A03|A01", [1], "同架按格位数字从小到大排列。", extra=True),
    _demo(25, 6, 2, "判断", "云朵标签用于表示画册。",
          "正确|错误", [0], "图书馆用云朵表示画册。"),
    _demo(26, 4, 6, "判断", "核对位置后把图书放回，再收起临时书签。",
          "正确|错误", [0], "先归位，再收纳临时书签。", extra=True),
    _demo(27, 1, 0, "多选", "位置编号包含哪些信息？",
          "架号|格位|借阅次数|封面颜色", [0, 1], "位置编号由架号和格位组成。"),
    _demo(28, 6, 2, "情景", "带月亮标签的书标着已借出，能确定什么？",
          "在架的故事|已借出的诗歌|待整理的画册", [1], "标签看体裁，状态看借阅情况。", extra=True),
    _demo(29, 5, 7, "情景", "想看全部故事书，应选择哪种检索范围？",
          "体裁|馆藏号|页数", [0], "按体裁可以找到同类图书。"),
    _demo(30, 5, 7, "情景", "只想查看某一册的借阅状态，优先搜什么？",
          "封面颜色|体裁|馆藏号", [2], "馆藏号能定位到单册。"),
    _demo(31, 5, 7, "情景", "只记得书名中的两个字，应该尝试哪种搜索？",
          "书名关键词|架号|馆藏号", [0], "书名检索支持关键词。"),
    _demo(32, 3, 5, "单选", "修改卡片后最适合留下什么？",
          "只有新版|前后版本|空白卡", [1], "前后版本让修订可以复核。", extra=True),
    _demo(33, 2, 3, "单选", "A10、B01、A02 按升序排列，哪个排第一？",
          "B01|A10|A02", [2], "先比较书架字母，再比较格位数字。"),
]


def draw(count):
    rng = random.SystemRandom()
    groups = [
        [q for q in BANK if q["category"] == group and q["critical"]] for group in CORE
    ]
    others = [q for q in BANK if not q["critical"]]
    if (
        not len(CORE) <= count <= len(BANK)
        or not all(groups)
        or len({q["id"] for q in BANK}) != len(BANK)
        or any(
            not q["answer"]
            or not set(q["answer"]) <= set(q["options"])
            or len(set(q["options"])) != len(q["options"])
            for q in BANK
        )
    ):
        fail("演示题库暂不可用，请检查配置", 409)
    selected = [rng.choice(group) for group in groups]
    selected += rng.sample(others, min(2, count - len(selected), len(others)))
    selected += rng.sample(
        [q for q in BANK if q not in selected], count - len(selected)
    )
    rng.shuffle(selected)
    return [
        dict(
            q,
            options=q["options"][:]
            if q["type"] == "判断"
            else rng.sample(q["options"], len(q["options"])),
        )
        for q in selected
    ]
