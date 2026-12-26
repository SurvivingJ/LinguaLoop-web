"""
Reading rules for Chinese characters whose pypinyin default is often wrong.

pypinyin picks one reading for a character it does not find inside a phrase it
knows (得 dé, 长 zhǎng, 弹 dàn ...). These rules choose by the neighbouring
words. A rule returns None to keep pypinyin's reading.
"""

_COUNTERS_BEFORE = frozenset("一二三四五六七八九十两几每这那哪某各半双首百千万数第整多")
_CLAUSE_PUNCT = frozenset("。！？；，：、.!?;,:\n")

# 得: verbs written as one word with a neutral second syllable.
_DE_NEUTRAL_WORDS = frozenset((
    "变得 显得 觉得 记得 认得 懂得 晓得 舍得 值得 使得 弄得 搞得 看得 听得 "
    "来得 免得 省得 落得 长得"
).split())
# Words ending in 得 where it is still dé (to get).
_DE2_WORDS = frozenset("获得 取得 赢得 占得 分得 难得 心得 所得 不得 只得 博得 夺得 购得 求得 测得 习得".split())
_DEI_AFTER = frozenset("就 先 也 还 都 总 只 又 可 非 你 我 他 她 它 我们 你们 他们 她们 大家".split())

# 为 wéi ("be / become"): what usually stands before it.
_WEI2_AFTER = frozenset("成 作 认 视 称 变 化 分 改 定 选 列 评 设 誉 译 名 极 大 更 颇 甚 尤 升 类 实 结 此 题 义".split())
_WEI4_VERBS = frozenset("愿意 愿 想 要 能 会 可以 专门 特意 正在 请 来 去 需要 需 应该".split())

# Words pypinyin has no phrase entry for, or reads wrongly: word -> {index: reading}
_WORD_READINGS = {
    "重构": {0: "chong2"}, "重塑": {0: "chong2"}, "重归": {0: "chong2"},
    "重来": {0: "chong2"}, "重写": {0: "chong2"}, "多重": {1: "chong2"},
    "长时间": {0: "chang2"}, "多长时间": {1: "chang2"}, "最长": {1: "chang2"},
    "不长": {1: "chang2"}, "长裙": {0: "chang2"}, "长勺": {0: "chang2"}, "长板": {0: "chang2"},
    "此为": {1: "wei2"}, "实为": {1: "wei2"}, "大为": {1: "wei2"}, "题为": {1: "wei2"},
    "为名": {0: "wei2"}, "数着": {0: "shu3"}, "晒干": {1: "gan1"}, "拧干": {1: "gan1"},
    "发丝": {0: "fa4"},
    "归结为": {2: "wei2"}, "为题": {0: "wei2"}, "负担得起": {2: "de5"},
    "重重地": {0: "zhong4", 1: "zhong4"}, "会弹": {1: "tan2"}, "微调": {1: "tiao2"},
    "地调": {1: "tiao2"}, "复调音乐": {1: "diao4", 3: "yue4"}, "吹倒": {1: "dao3"},
    "着数": {0: "zhe5"}, "着火": {0: "zhao2"}, "摸得着": {1: "de5", 2: "zhao2"},
}
# 干 "dry" (gān) in words pypinyin reads as gàn "do", or does not list.
_GAN1_WORDS = frozenset(
    "干湿 吹干 擦干 沥干 烤干 甩干 抽干 流干 晾干 果干 干妈 干衣机 干季 干热".split()
)
_DAN4_WORDS = frozenset("子弹 炮弹 导弹 炸弹 弹药 弹丸 弹壳 弹头 飞弹 流弹 弹幕 弹孔".split())


# A lone 干 is "do" next to work, and "dry" next to things that dry.
_WORK_CUES = ("活", "工作", "家务", "事业", "行业", "工厂", "公司", "工人", "员工", "反着", "一起", "大家", "年")
_DRY_CUES = tuple("漆胶墙泥草树河湖土纤鞋袜毛发叶花嘴喉井布粮") + (
    "衣服", "地面", "地板", "房子", "桌", "黏合剂", "头发", "眼睛", "快", "慢", "擦", "挤", "东西")


def clause_around(tagged: list, w: int) -> str:
    """The text of word ``w``'s clause, between punctuation marks."""
    start = end = w
    while start and tagged[start - 1][0][-1:] not in _CLAUSE_PUNCT:
        start -= 1
    while end + 1 < len(tagged) and tagged[end + 1][0][:1] not in _CLAUSE_PUNCT:
        end += 1
    return "".join(word for word, _ in tagged[start:end + 1])


def _gan_is_do(tagged: list, w: int, prev_char: str, next_char: str) -> bool:
    """Whether the one-character word 干 at ``w`` is gàn "do", not gān "dry"."""
    if prev_char == "一" or next_char in ("活", "什", "嘛", "事", "劳", "过", "着", "出", "下", "完", "掉"):
        return True
    if prev_char in ("很", "太", "变", "又", "更", "点", "晒", "风", "弄", "没"):
        return False
    clause = clause_around(tagged, w)
    if any(cue in clause for cue in _WORK_CUES):
        return True
    return next_char in ("了", "得") and not any(cue in clause for cue in _DRY_CUES)


def reading_for(tagged: list, w: int, i: int) -> str | None:
    """TONE3 reading ('de5') for character ``i`` of word ``w``, or None.

    ``tagged`` is the splitter's [(word, tag), ...] for the whole passage.
    """
    word, _tag = tagged[w]
    char = word[i]
    if word in _WORD_READINGS and i in _WORD_READINGS[word]:
        return _WORD_READINGS[word][i]

    prev_word, prev_tag = tagged[w - 1] if w else ("", "x")
    next_word, _next_tag = tagged[w + 1] if w + 1 < len(tagged) else ("", "x")
    before = word[:i] or prev_word
    after = word[i + 1:] or next_word
    prev_char, next_char = before[-1:], after[:1]
    alone = len(word) == 1

    if char == "得":
        if word in _DE_NEUTRAL_WORDS:
            return "de5"
        if word.startswith("值得"):
            return "de5" if i == 1 else None
        if len(word) == 3 and i == 1 and word[0] != "不":  # 4-character idioms: keep
            return "de2" if word[2] == "不" else "de5"  # 看得见, 用得上
        if not alone:
            return "de5" if len(word) == 2 and i == 1 and word not in _DE2_WORDS else None
        if next_char in ("了", "到") or prev_word in ("占", "赢", "取", "获", "各"):
            return "de2"
        if prev_word in _DEI_AFTER:
            return "dei3"
        return "de5"

    if char == "为":
        if not alone and word not in ("名为",):
            return None
        if next_char in ("了", "什", "何"):
            return "wei4"
        if prev_word in _WEI4_VERBS:
            return "wei4"
        clause = []
        for earlier, _ in reversed(tagged[:w]):
            if earlier[-1:] in _CLAUSE_PUNCT:
                break
            clause.append(earlier)
        if (prev_char in _WEI2_AFTER or prev_tag.startswith("v")
                or any(x.startswith("以") or x in ("视", "将") for x in clause) or word == "名为" or next_char.isdigit()):
            return "wei2"
        return "wei4"

    if char == "只":
        if next_char in ("是", "有", "能", "会", "要", "不", "好"):
            return None
        if (prev_char in _COUNTERS_BEFORE and prev_char != "数") or prev_char == "只":
            return "zhi1"
        return None

    if char == "长" and alone:
        if prev_char in ("很", "太", "更", "较", "最", "还", "不") or prev_word == "时间":
            return "chang2"
        if next_char == "了" or (prev_char == "要" and next_char in _COUNTERS_BEFORE):
            return "zhang3"
        if next_char in ("大", "得", "出", "成", "高", "满", "到", "在") or prev_char in ("渐", "稍"):
            return "zhang3"
        if prev_tag.startswith("n") and next_char in ("了", "起", "不"):
            return "zhang3"
        return "chang2"

    if char == "种" and alone:
        return "zhong3" if prev_char in _COUNTERS_BEFORE or prev_char in ("酸", "酵", "球") else "zhong4"

    if char == "重" and alone:
        if _next_tag.startswith("v"):
            return "chong2"
        return None

    if char == "弹" and word not in _DAN4_WORDS:
        return "tan2" if alone or word.startswith("弹") else None

    if char == "干" and word in _GAN1_WORDS:
        return "gan1"

    if char == "干" and alone:
        return "gan4" if _gan_is_do(tagged, w, prev_char, next_char) else "gan1"

    if char == "教" and alone:
        return "jiao1"

    if char == "行":
        head = word[:i]
        if head and all(c in _COUNTERS_BEFORE for c in head):
            return "hang2"
        if alone and prev_char in _COUNTERS_BEFORE:
            return "hang2"
        return None

    if char == "量" and alone:
        # Otherwise a noun suffix (订单量, 借阅量): keep liàng.
        return "liang2" if next_char in ("一", "身", "投", "体") else None

    if char == "调" and alone:
        return "diao4" if next_char in ("出", "查", "到", "入", "走", "回") else "tiao2"

    if char == "倒" and alone:
        return "dao3" if next_char in ("了", "。", "") else None

    if char == "还":
        following = after + (tagged[w + 2][0] if w + 2 < len(tagged) else "")
        if prev_char == "借" or following[:1] in ("书", "钱", "清", "款") or (
                following[:1] == "完" and following[:2] != "完全"):
            return "huan2"
        return None

    return None


# The rules for these characters are wrong often enough to ask a language model,
# except inside words that have only one reading.
_UNRELIABLE = frozenset("为得长")
_SETTLED_WORDS = frozenset(
    "认为 因为 成为 作为 行为 为了 为什么 得到 获得 觉得 取得 变得 显得 记得 值得 "
    "长期 成长 增长 长度 生长 长时间".split()
)


def needs_review(word: str, char: str) -> bool:
    """True when the reading of ``char`` in ``word`` should be checked."""
    return char in _UNRELIABLE and word not in _SETTLED_WORDS
