"""The word form a ``morphology_slot`` item asks for, in the learner's definition language.

An item stores the form's name as free text in the language being studied
(``form_label``: 辞書形, 過去形（た形）, 'singular noun'), and the options are all
forms of one word, so the learner needs only that name, in a language they
read. The base form is never shown: often it is the answer.

``attach`` adds ``content['form_instruction']`` at serve time, the one line the
client prints under the sentence. A label that names no particular form (活用,
派生) or that this table does not know gets no line, never the stored text.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from typing import Iterable, Optional

from services import language_registry

logger = logging.getLogger(__name__)

TYPE = 'morphology_slot'

_LEAD = {'en': 'Change to: {}', 'zh': '变形为：{}', 'ja': '変える形：{}'}

# (English, Chinese, Japanese, stored labels separated by '|'). Labels are matched
# after NFKC, whole first, then without their bracketed note ("語幹（な の前）" is
# found as "語幹"), so a bracketed label is listed only where the note changes it.
_FORMS = (
    ('dictionary form', '辞书形（原形）', '辞書形',
     '辞書形|基本形|終止形・連体形|終止・連体形|普通形|終止形（辞書形）|辞書形+と|終止形・辞書形'),
    ('sentence-ending plain form', '终止形（句末形）', '終止形', '終止形|断定形'),
    ('noun-modifying form', '连体形（修饰名词）', '連体形', '連体形|連体修飾'),
    ('past noun-modifying form', '过去连体形', '過去の連体形',
     '過去の連体形|連体形（過去）|連体形（た形）|過去・連体形|過去形（連体形）|過去形(連体)|'
     '過去形（連体修飾）|た形（連体）|た形（連体修飾）|た形（名詞修飾）|た形（連体形）'),
    ('continuative / adverbial form', '连用形（连接或副词形）', '連用形',
     '連用形|連用形+は|連用形「に」の前|連用中止形|連用形（副詞形）|連用形（副詞用法）|連用形（く形）|連用形（く）|'
     '連用形（に）|連用形（〜に）|連用形（で）|断定の連用形|連用形（中止）|連用形（中止法）'),
    ('te-form', 'て形', 'て形',
     'て形|テ形|テ形（〜てあります）|連用形+て形|て形（連用中止）|て形（連用形）|連用形（て）|連用形（て形）'),
    ('past form', '过去形', '過去形',
     '過去形|た形|タ形|夕形|普通体過去形|過去形の語幹|普通形（過去）'),
    ('stem (the word without its ending)', '词干', '語幹',
     '語幹|語幹のまま|語幹+かどうか|形状詞|名詞用法（語幹）|述語（です）|述語（です）の前|「すぎて」の前の語幹|'
     '連体形の語幹|連体修飾（〜な）の語幹|受け身の語幹'),
    ('ます-stem', 'ます形词干', 'ます形の語幹',
     'ます形の語幹|連用形（ます形）|連用形（ます形の語幹）|連用形（ます・ません前）|'
     '連用形（名詞化）|連用形（名詞形）|連用形（たい形）'),
    ('stem used before て / た', 'て・た前的词干', 'て・た形の語幹',
     'て形の語幹|て形・た形の語幹|て・た形の語幹|て形・た形（語幹）|連用形（て形の語幹）|'
     '連用形（た形の語幹）|連用形（〜っている）|連用形（「ている」に続く形）|連用形（意向「よう」に続く形）|'
     '連用形（「における」の語幹）|連用形（「において」の語幹）|連用形（た形・て形の前）|連用形（た形の前）|連用形（た形）|'
     '連用形（音便）|連用形（撥音便）'),
    ('polite form', '敬体（礼貌形）', '丁寧形', '丁寧形|丁寧な形'),
    ('polite ます form', 'ます形', 'ます形',
     'ます形|ます形（丁寧形）|ます形（丁寧・非過去）|丁寧形（ます）|丁寧形(ます形)'),
    ('polite です form', 'です形', 'です形', '丁寧形（です）|語幹＋です'),
    ('polite past form', '敬体过去形', '丁寧な過去形',
     'ました形|丁寧な過去形|丁寧過去形|丁寧過去|過去丁寧形|丁寧形（過去）|丁寧形・過去|'
     '過去・丁寧形|ます形（過去）|過去形（ました）|丁寧な過去（ました形）|丁寧過去（ました形）|'
     'ました形（丁寧な過去）'),
    ('polite negative form', '敬体否定形', '丁寧な否定形', '丁寧否定形|ません形'),
    ('negative form', '否定形', '否定形', '否定形|ない形|ナイ形|否定連用形'),
    ('past negative form', '否定过去形', '否定の過去形', '否定過去形|過去否定形'),
    ('negative te-form', '否定て形', '否定のて形', '否定のて形|否定形+て形|否定連用形て形'),
    ('negative conditional form', '否定假定形', '否定の仮定形',
     '否定仮定形|否定の仮定形|否定条件形|なければ形|ない形の仮定形'),
    ('stem used before ない / れる / ず', '未然形（ない・れる前的词干）', '未然形',
     '未然形|未然形（受身）|ない形の語幹|ない形（語幹）|否定形（語幹）'),
    ('ず form (without doing)', 'ず形', 'ず形', 'ず形|未然形（+ず）|ない形（未然形）+ず'),
    ('conditional form', '假定形', '仮定形', '仮定形|条件形'),
    ('ば conditional form', 'ば假定形', 'ば形', 'ば形|仮定形（ば）|ば形（条件）'),
    ('たら conditional form', 'たら假定形', 'たら形',
     'たら形|条件形(たら)|仮定形（〜たら）|た形（たら節）|た形+ら（仮定）|た形+ら（条件）'),
    ('と conditional form', 'と假定形', 'と形',
     'と形|と形（条件）|条件形（と）'),
    ('ても form (even if)', 'ても形', 'ても形', 'ても形|連用形+ても'),
    ('volitional form', '意志形', '意向形', '意志形|意向形|意志・勧誘形'),
    ('imperative form', '命令形', '命令形', '命令形'),
    ('なさい command form', 'なさい形', 'なさい形', 'なさい形'),
    ('potential form', '可能形', '可能形', '可能形'),
    ('negative potential form', '可能否定形', '可能の否定形',
     '可能否定形|可能形の否定形|可能形（否定）|可能・受身形（否定）'),
    ('past potential form', '可能过去形', '可能の過去形', '可能・過去形|可能形の過去形'),
    ('past negative potential form', '可能否定过去形', '可能の否定過去形',
     '可能形・過去否定形|可能形・過去否定'),
    ('polite negative potential form', '可能敬体否定形', '可能の丁寧な否定形',
     '可能形（丁寧否定形）|可能形の丁寧否定形'),
    ('potential continuative form', '可能连用形', '可能形の連用形',
     '可能形の連用形|可能形（連用形）|可能形の否定連用形'),
    ('passive form', '被动形', '受身形', '受身形'),
    ('potential / passive form', '可能・被动形', '可能・受身形', '可能形・受身形'),
    ('past passive form', '被动过去形', '受身の過去形',
     '受身の過去形|受身形（過去）|受身形（過去形）|受身形（た形）|受身・過去形|受身の過去連体形|'
     '受身形（連用形・〜た）'),
    ('passive te-form', '被动て形', '受身のて形',
     '受身形（て形）|受身形・て形|受身・て形|受身て形|受身のて形|受身形+て'),
    ('passive continuative form', '被动连用形', '受身の連用形', '受身形（連用形）|受身・連用形'),
    ('negative passive form', '被动否定形', '受身の否定形', '受身・否定'),
    ('passive stem', '被动词干', '受身形の語幹', '受身形の語幹'),
    ('causative form', '使役形', '使役形', '使役形'),
    ('causative te-form', '使役て形', '使役て形', '使役て形'),
    ('causative continuative form', '使役连用形', '使役の連用形', '使役形(連用)'),
    ('negative causative form', '使役否定形', '使役の否定形', '使役否定形'),
    ('causative ている form', '使役ている形', '使役のている形', '使役形+ている'),
    ('ている form (ongoing action or state)', 'ている形（进行或状态）', 'ている形',
     'ている形|て形（ている）|て形+いる（進行・継続）|て形+いる（進行）|進行形|進行形（〜ている）|'
     'ている|継続形|継続形（ている）'),
    ('ていた form (was doing)', 'ていた形', 'ていた形',
     'ていた形|ていた|過去進行形|過去継続形|継続形・過去|ている形の過去|て形+いた（過去の継続）'),
    ('ていて form', 'ていて形', 'ていて形', 'ていて形|継続形(ていて)|て形（〜ていて）'),
    ('ていない form (not yet)', 'ていない形', 'ていない形', 'ていない形|ている形の否定'),
    ('polite ている form', '敬体进行形', '丁寧な進行形', '丁寧な進行形|ている形(丁寧)'),
    ('てある form', 'てある形', 'てある形', 'てある形'),
    ('てしまった form', 'てしまった形', 'てしまった形', 'てしまった形'),
    ('てきた form', 'てきた形', 'てきた形', 'てきた形'),
    ('ておく form', 'ておく形', 'ておく形', 'ておく形'),
    ('たい form (want to)', 'たい形（想要）', 'たい形', 'たい形|願望形|希望形|〜たい（希望）の連用形'),
    ('たくて form (wanting to)', 'たくて形', 'たくて形', 'たい形+て（願望）'),
    ('たくなくて form (not wanting to)', 'たくなくて形', 'たくなくて形', 'たくなくて形'),
    ('ながら form (while doing)', 'ながら形', 'ながら形', 'ながら形'),
    ('にくい form (hard to)', 'にくい形（难以）', 'にくい形', 'にくい形'),
    ('やすい form (easy to)', 'やすい形（容易）', 'やすい形', '基本形（〜やすい）'),
    ('そう form (looks like)', 'そう形（样态）', 'そう形', 'そう形|様態（そう）|様態'),
    ('べき form (should)', 'べき形（应该）', 'べき形', '終止形+べき'),
    ('noun form', '名词形', '名詞形', '名詞化|名詞形|派生（名詞形）'),
    ('で form', 'で形', 'で形', 'で形|連用中止形(で)'),
    ('である form', 'である形', 'である形', 'である形'),
    ('すぎて form (too much)', 'すぎて形（过于）', 'すぎて形', '活用（すぎる+て形）'),
    # English items
    ('singular', '单数形', '単数形', 'singular|singular noun'),
    ('plural', '复数形', '複数形', 'plural|plural noun'),
    ('possessive', '所有格', '所有格', 'possessive'),
    ('base form', '动词原形', '原形', 'base form|base|infinitive'),
    ('third-person singular', '第三人称单数', '三人称単数形',
     'third person singular|third-person singular|3rd person singular'),
    ('past tense', '过去式', '過去形', 'past|past tense|simple past'),
    ('past participle', '过去分词', '過去分詞', 'past participle'),
    ('-ing form', '现在分词（-ing）', 'ing形', 'present participle|gerund|ing form|-ing form'),
    ('comparative', '比较级', '比較級', 'comparative'),
    ('superlative', '最高级', '最上級', 'superlative'),
    ('noun', '名词', '名詞', 'noun'),
    ('verb', '动词', '動詞', 'verb'),
    ('adjective', '形容词', '形容詞', 'adjective'),
    ('adverb', '副词', '副詞', 'adverb'),
)

_BRACKETS = re.compile(r'\s*\([^()]*(?:\([^()]*\))?[^()]*\)\s*$')


def _key(label: str) -> str:
    return unicodedata.normalize('NFKC', label).strip().lstrip('〜~').strip().lower()


_BY_LABEL: dict[str, dict[str, str]] = {
    _key(label): {'en': en, 'zh': zh, 'ja': ja}
    for en, zh, ja, labels in _FORMS
    for label in labels.split('|')
}


def form_name(label: object, code: str) -> Optional[str]:
    """``label`` named in language ``code`` ('en' / 'zh' / 'ja'), else None."""
    if not isinstance(label, str) or not label.strip():
        return None
    key = _key(label)
    names = _BY_LABEL.get(key) or _BY_LABEL.get(_BRACKETS.sub('', key))
    return names.get(code) if names else None


def instruction(label: object, nl_language_id: Optional[int]) -> Optional[str]:
    """The line shown under the sentence, or None when the form cannot be named."""
    code = next((lang.code for lang in language_registry.all_languages()
                 if lang.id == nl_language_id), 'en')
    if code not in _LEAD:
        code = 'en'
    name = form_name(label, code)
    return _LEAD[code].format(name) if name else None


def attach(items: Iterable[dict], *, nl_language_id: Optional[int]) -> None:
    """Add ``content['form_instruction']`` to the morphology_slot items, in place."""
    for item in items:
        if not isinstance(item, dict) or item.get('exercise_type') != TYPE:
            continue
        content = item.get('content')
        if not isinstance(content, dict):
            continue
        line = instruction(content.get('form_label'), nl_language_id)
        if line:
            content['form_instruction'] = line
        elif content.get('form_label'):
            logger.info('no form name for morphology_slot label %r', content['form_label'])
