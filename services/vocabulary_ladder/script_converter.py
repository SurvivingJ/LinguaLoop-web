# services/vocabulary_ladder/script_converter.py
"""
Simplified → Traditional Chinese script converter (TASK-509, TASK-1376).

Operator decision (plan §6.7): dual-store both scripts at generation time. ZH
vocab is authored in Simplified; this converter produces the Traditional (Taiwan
standard) mirror that the renderer pins onto ``content.hant`` and that fills
``dim_vocabulary.lemma_traditional``.

OpenCC alone matches phrases without knowing where words end, so on whole
sentences it joined characters of two words: 爱迪生|发明|了 became 愛迪生髮明瞭
(生发 → 生髮, 明了 → 明瞭). So the text is split into words first
(services/vocabulary/zh_segmenter.py, the splitter every other Chinese feature
uses) and:

  1. a word of two or more characters is converted on its own (OpenCC ``s2twp``);
  2. a one-character word (那 / 只 / 猫, 签 / 了 / 名) needs its neighbours. The
     characters in ``_single`` follow a rule; the rest take what OpenCC (``s2tw``,
     which never changes the length) gives them inside the sentence;
  3. a one-character headword takes the form of its meaning, from
     data/lexicon/zh_sense_traditional.tsv (干 "dry" 乾, "to do" 幹), when the
     caller names the sense;
  4. ``script_conversion_overrides`` (simplified PK → traditional) always wins:
     the simplified form is swapped for a private-use sentinel first, so nothing
     below can re-convert it.

Non-Han characters (pinyin, ASCII, English definitions, punctuation) pass through
unchanged, so :meth:`convert_content` can be run over a whole exercise ``content``
dict safely — only Hanzi strings are transformed.
"""

import logging
from functools import lru_cache
from pathlib import Path

logger = logging.getLogger(__name__)

# Private-use sentinels — never produced by OpenCC, never present in source text.
_SENT_OPEN = chr(0xE000)
_SENT_CLOSE = chr(0xE001)


_SENSE_FORMS = Path(__file__).resolve().parents[2] / 'data' / 'lexicon' / 'zh_sense_traditional.tsv'

# One-character words OpenCC gets wrong when it reads them with the next word
# (明|了 → 明瞭, 台|风扇 → 颱風扇): converted on their own instead.
_ALONE = frozenset('了台于家几升硅')

# 面 is 麵 (noodles, dough) in a clause that speaks of food, else 面 (surface).
_NOODLE_CUES = ('吃', '碗', '煮', '饼', '速溶', '热面', '做的面')

# Groups the splitter makes that are not the word they look like (田地里|长不出,
# 一碗面|有, 一周|游一次泳) or have two forms (不准 "not allowed" / 不準
# "inaccurate"): these take the sentence's reading, character by character.
_BY_SENTENCE = frozenset('里长 里加 里人 数里 余里 面有 周游 一斗 不准'.split())

# Everyday words s2twp replaces with a computing term or a brand (打开门 → 開啟門,
# 血液循环 → 血液迴圈, 添加剂 → 新增劑, 骏马奔驰 → 駿馬賓士). Taiwan uses the plain
# word too, so words holding one of these only have their characters converted.
# Real Taiwan terms (軟體, 網路, 資訊, 計程車) still replace the mainland ones.
_KEEP_WORD = frozenset((
    '打开 查看 发布 窗口 运行 绑定 对象 设备 消息 项目 连接 文件 支持 社区 循环 保存 进程 类型 '
    '局部 全局 性能 优化 映射 添加 激活 刷新 点击 审核 参数 函数 镜像 批量 触摸 创建 奔驰 字体 '
    '高端 高级 低级 权限 发送 扩展 声明 调度 适配器 查找 联系 挂断 抛出 分区 重装 呼出 实例 溢出 '
    '存储 截取 屏蔽 卸载 持久 外置 凉菜 电视频道 法定程序 程序代码'
).split())

# 签 is 籤 (slip, label) in these and 簽 (to sign) everywhere else; OpenCC falls
# back to 籤 for words it does not list (签合同).
_SLIP_WORDS = ('标签', '书签', '牙签', '抽签', '竹签', '求签', '便签', '签筒', '签子', '中签', '价签')


@lru_cache(maxsize=1)
def sense_forms() -> dict[int, tuple[str, str]]:
    """sense_id -> (simplified headword, traditional headword)."""
    out: dict[int, tuple[str, str]] = {}
    try:
        for line in _SENSE_FORMS.read_text(encoding='utf-8').splitlines():
            if line and not line.startswith('#'):
                sense_id, simp, trad = line.split('\t')[:3]
                out[int(sense_id)] = (simp, trad)
    except FileNotFoundError:
        logger.warning('script_converter: %s missing; headwords use the default form', _SENSE_FORMS)
    return out


def _has_han(text: str) -> bool:
    """True if the string contains at least one CJK ideograph worth converting."""
    for ch in text:
        o = ord(ch)
        if 0x3400 <= o <= 0x9FFF or 0xF900 <= o <= 0xFAFF or 0x20000 <= o <= 0x2FA1F:
            return True
    return False


class ScriptConverter:
    """Stateless-ish Simplified→Traditional converter with curated overrides."""

    def __init__(self, overrides: dict[str, str] | None = None, config: str = 's2twp'):
        import opencc  # lazy: only ZH paths need it
        self._cc = opencc.OpenCC(config)
        self._cc_chars = opencc.OpenCC('s2tw')
        # Longest simplified keys first so multi-char overrides win over any
        # single-char override that is a substring of them.
        self._overrides = dict(
            sorted((overrides or {}).items(), key=lambda kv: len(kv[0]), reverse=True)
        )

    @classmethod
    def from_db(cls, db, config: str = 's2twp') -> 'ScriptConverter':
        """Build a converter, loading curated overrides from the DB (best-effort)."""
        overrides: dict[str, str] = {}
        try:
            resp = (
                db.table('script_conversion_overrides')
                .select('simplified, traditional')
                .execute()
            )
            for row in (resp.data or []):
                simp = (row.get('simplified') or '').strip()
                trad = (row.get('traditional') or '').strip()
                if simp and trad:
                    overrides[simp] = trad
        except Exception as exc:
            logger.warning("Could not load script_conversion_overrides: %s", exc)
        return cls(overrides, config=config)

    def _single(self, tagged: list, w: int, in_sentence: str, headword: tuple[str, str] | None) -> str:
        """The traditional form of the one-character word ``w``."""
        from services.pinyin_reading_rules import clause_around, reading_for

        char = tagged[w][0]
        before = ''.join(word for word, _ in tagged[max(0, w - 2):w])
        if char == '只':  # its headword's own sentences may also hold 只 "only"
            return '隻' if reading_for(tagged, w, 0) == 'zhi1' else '只'
        if char == '表' and before.endswith(('张', '透视', '数据')) and '戴' not in clause_around(tagged, w):
            return '表'  # a table, also in the sentences of the headword "watch"
        if headword and char == headword[0]:
            return headword[1]
        if char == '签':
            return '籤' if before.endswith(('好', '求', '抽', '中了')) else '簽'
        if char == '面' and not before.endswith(('这', '那', '一', '两', '几', '次', '见', '个', '只')):
            clause = clause_around(tagged, w)
            if before.endswith('和') or any(cue in clause for cue in _NOODLE_CUES):
                return '麵'
        if char == '干':
            return '幹' if reading_for(tagged, w, 0) == 'gan4' else '乾'
        if char in _ALONE:
            return self._cc.convert(char)
        return in_sentence

    def _word(self, word: str, in_sentence: str) -> str:
        """The traditional form of a word of two or more characters."""
        if word in _BY_SENTENCE:
            return in_sentence
        out = (self._cc_chars if any(k in word for k in _KEEP_WORD) else self._cc).convert(word)
        if '籤' in out and not any(slip in word for slip in _SLIP_WORDS):
            out = out.replace('籤', '簽')
        return out

    def _convert_words(self, text: str, headword: tuple[str, str] | None) -> str:
        from services.vocabulary import zh_segmenter

        if headword and text == headword[0]:
            return headword[1]
        tagged = [(word, tag) for word, tag in zh_segmenter.cut_with_tags(text) if word]
        sentence = self._cc_chars.convert(text)
        if ''.join(word for word, _ in tagged) != text or len(sentence) != len(text):
            return self._cc.convert(text)
        out, pos = [], 0
        for w, (word, _) in enumerate(tagged):
            if len(word) == 1 and _has_han(word) and len(tagged) > 1:
                out.append(self._single(tagged, w, sentence[pos], headword))
            else:
                out.append(self._word(word, sentence[pos:pos + len(word)]))
            pos += len(word)
        return ''.join(out)

    def convert(self, text, sense_id: int | None = None):
        """Convert a string Simplified→Traditional. Non-str / non-Han pass through.

        ``sense_id`` is the meaning the text belongs to; it matters only for the
        few headwords in :func:`sense_forms`.
        """
        if not isinstance(text, str) or not text or not _has_han(text):
            return text

        work = text
        sentinels: dict[str, str] = {}
        for i, (simp, trad) in enumerate(self._overrides.items()):
            if simp in work:
                token = f'{_SENT_OPEN}{i}{_SENT_CLOSE}'
                sentinels[token] = trad
                work = work.replace(simp, token)

        converted = self._convert_words(work, sense_forms().get(sense_id))

        for token, trad in sentinels.items():
            converted = converted.replace(token, trad)
        return converted

    def convert_content(self, obj, sense_id: int | None = None):
        """Deep-convert every string in a dict/list/scalar structure."""
        if isinstance(obj, str):
            return self.convert(obj, sense_id)
        if isinstance(obj, list):
            return [self.convert_content(x, sense_id) for x in obj]
        if isinstance(obj, dict):
            return {k: self.convert_content(v, sense_id) for k, v in obj.items()}
        return obj
