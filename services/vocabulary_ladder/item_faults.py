"""Faults an exercise shows in its own text, and the wording of its notes.

Pure functions, used where an item is rendered (``exercise_renderer``: a faulty
variant is not built), where its notes are served (``exercise_explanations``)
and by ``scripts/find_faulty_exercises.py`` for items that already exist.

* ``learner_note``: the notes on wrong sentences were written beside a review
  verdict, and about one in twenty-five Chinese items still says "Borderline:"
  to the learner. The verdict goes; the reason stays.
* ``admits_correct``: the note on a "wrong" sentence says the sentence is fine,
  so the item marks a right answer wrong.
* ``other_word_options``: a word-form item whose options are other words
  (売り / 知り for 要る), so it does not ask about the form.
"""

from __future__ import annotations

import re
from typing import Any, Optional

_VERDICT = re.compile(
    r"\bborderline\b|\bintended (?:as )?(?:the )?wrong\b|\bwrong only (?:by|because)\b"
    r"|\bmarked wrong\b|\bteacher's note\b", re.I)
_LEAD = re.compile(
    r'^(?:wrong,?\s*(?:though\s+)?)?\(?\s*borderline(?:\s+(?:at best|wrong|case|but wrong))?\s*\)?'
    r'\s*(?:[:.;—–-]\s*|,\s*(?:but\s+)?|$)', re.I)
_IN_BRACKETS = re.compile(r'([(（])([^()（）]*)([)）])')
# ", so this is borderline and the wrong word" / "; borderline wrong for an object"
_TAIL_CLAUSE = re.compile(
    r"\s*[,;，；—–-]\s*(?:(?:and|but|so)\s+)?(?:(?:it|this|that)(?:'s| is| reads as)\s+)?"
    r'(?:only |at best |at least )?borderline\b(?![^.;。；]*,\s*(?:but|since|because))[^.;。；]*'
    r'(?=[.;。；]|$)', re.I)
_SENTENCE = re.compile(r'(?<=[.!?])\s+(?=\S)|(?<=[。！？])')


def _bracket(match: re.Match) -> str:
    if not _VERDICT.search(match.group(2)):
        return match.group(0)
    rest = [p.strip() for p in re.split(r'[,;:，；：]', match.group(2)) if not _VERDICT.search(p)]
    rest = [re.sub(r'^but\s+', '', p) for p in rest if p]
    return f"{match.group(1)}{', '.join(rest)}{match.group(3)}" if rest else ''


def _sentence_note(sentence: str) -> str:
    sentence = _TAIL_CLAUSE.sub('', _LEAD.sub('', sentence.strip())).strip()
    if _VERDICT.search(sentence) or not re.search(r'\w', sentence):
        return ''
    return sentence[0].upper() + sentence[1:]


def learner_note(text: Any) -> str:
    """``text`` without the reviewer's "borderline" verdict; '' when nothing else is left."""
    note = ' '.join(str(text or '').split())
    if not _VERDICT.search(note):
        return note
    note = _IN_BRACKETS.sub(_bracket, _LEAD.sub('', note))
    note = ' '.join(filter(None, (_sentence_note(s) for s in _SENTENCE.split(note))))
    return re.sub(r'\s+([.,;:。，；：])', r'\1', note)


def tidy_notes(content: Any) -> None:
    """Take the review verdict out of the item's own notes (the client shows them
    until, or instead of, the learner-language ones). In place."""
    if not isinstance(content, dict):
        return
    for part in [content, content.get('hant')] + list(content.get('sentences') or []) + \
            list((content.get('hant') or {}).get('sentences') or []
                 if isinstance(content.get('hant'), dict) else []):
        if isinstance(part, dict) and part.get('explanation'):
            part['explanation'] = learner_note(part['explanation'])


# "This is natural for 生徒" names the word that would fit: a reason, not an admission.
# So is a gloss ("亦可 means it is also acceptable").
_ADMITS = re.compile(
    r'(?<!means )(?<!mean )\b(?:so )?(?:this|the|it|the whole) (?:sentence )?is (?:also |actually |in fact |perfectly |quite )*'
    r'(?:acceptable|correct|valid|a normal sentence|a correct sentence|a natural sentence|natural(?! for\b| with\b))\b'
    r'(?!\s+(?:only|if|when|but))'
    r'|\bis (?:used correctly|also valid|used naturally) (?:here|in this sentence)\b'
    r'|\bnot (?:clearly|really|strictly) wrong\b'
    r'|\bmarked wrong (?:here )?only\b', re.I)


def admits_correct(note: Any) -> bool:
    """The note on a wrong sentence says that the sentence is right."""
    return bool(_ADMITS.search(str(note or '')))


def self_contradicting(content: Any) -> Optional[str]:
    """The first "wrong" sentence of a pick-the-sentence item that its own note calls right."""
    sentences = content.get('sentences') if isinstance(content, dict) else None
    for s in sentences if isinstance(sentences, list) else []:
        if isinstance(s, dict) and s.get('is_correct') is False and admits_correct(s.get('explanation')):
            return str(s.get('text') or '')
    return None


_KANJI = re.compile(r'[\u3400-\u9fff]')
_KANA = re.compile(r'^[\u3040-\u30ff]+$')
# Verbs and adjectives whose forms do not share a first sound.
_IRREGULAR = frozenset({'する', '為る', 'くる', '来る', 'ある', '有る', '在る', 'いい', '良い', 'よい'})
# Kanji spellings of words mostly written in kana (有る, 無い, 居る, 為る).
_KANA_WORD_KANJI = frozenset('有在無居為')
# A suffix on the word itself (スムーズ化), not a sign of another word.
_SUFFIX_KANJI = frozenset('化性的方')


def other_word_options(base_form: Any, correct: Any, options: Any) -> list[str]:
    """Options of a Japanese word-form item that are forms of another word.

    An option belongs to the word when it shares a kanji with it (並べ方 and
    膨大化 do; 決めら does not share one with 限る). Kana-only options are
    compared by first sound, except for irregular words (する, ある).
    """
    base, key = str(base_form or '').strip(), str(correct or '').strip()
    if not base or not key or not isinstance(options, list):
        return []
    own = set(_KANJI.findall(base + key))
    out = []
    for option in (str(o).strip() for o in options):
        kanji = set(_KANJI.findall(option)) - _SUFFIX_KANJI
        if kanji:
            other = not kanji & (own or _KANA_WORD_KANJI)
        else:
            other = bool(_KANA.match(option) and _KANA.match(key)
                         and base not in _IRREGULAR and option[0] != key[0])
        if other:
            out.append(option)
    return out
