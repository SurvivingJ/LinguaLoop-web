"""What the learner is shown about a stored mistake before the answer: which part of
their sentence is wrong and why (tech 17). Pure.

The grader quotes a missing or extra word together with its neighbours, so a stored
span is often wider than the mistake, and two such spans can cover a whole sentence.
``narrow`` takes the shared words at both ends off again.
"""

from __future__ import annotations

import re
from typing import Optional

from services.dual_translation.repair import drill, hints

_HAN_RUN_RE = re.compile(r"[㐀-鿿々]+|.", re.DOTALL)


def _tokens(text: str, l2_code: Optional[str]) -> list:
    """Tokens that tile ``text``: words, and single characters between them. Japanese
    has no segmenter here: a run of kanji is one token, so a cut never splits it."""
    if (l2_code or "").lower().startswith("ja"):
        return _HAN_RUN_RE.findall(text)
    out, pos = [], 0
    for start, end in drill.units(text, l2_code):
        out.extend(text[pos:start])
        out.append(text[start:end])
        pos = end
    out.extend(text[pos:])
    return out


def narrow(learner: str, corrected: str, l2_code: Optional[str]) -> tuple:
    """((start, end) in ``learner``, (start, end) in ``corrected``): the parts that
    differ, without the words both share at either end. A side with nothing of its own
    is a point (a word left out / added). Equal texts are returned whole."""
    a, b = _tokens(learner, l2_code), _tokens(corrected, l2_code)
    shortest = min(len(a), len(b))
    head = 0
    while head < shortest and a[head] == b[head]:
        head += 1
    tail = 0
    while tail < shortest - head and a[-1 - tail] == b[-1 - tail]:
        tail += 1
    if head == len(a) == len(b):
        return (0, len(learner)), (0, len(corrected))

    def bounds(tokens):
        start = len("".join(tokens[:head]))
        return start, start + len("".join(tokens[head:len(tokens) - tail]))

    return bounds(a), bounds(b)


def covers_all(marks: list, sentence: str) -> bool:
    """Every letter of the sentence is marked: the marks say nothing about where."""
    letters = [i for i, ch in enumerate(sentence) if ch.isalnum()]
    return bool(letters) and all(any(s <= i < e for s, e in marks) for i in letters)


def gives_away(text: str, reference: str, learner_sentence: str, l2_code: str) -> bool:
    """True when ``text`` contains a word of the correct sentence that the learner did
    not write themselves."""
    text, reference, learner = (hints._norm(t, l2_code) for t in (text, reference, learner_sentence))
    own = {learner[s:e] for s, e in drill.units(learner, l2_code)}
    words = {reference[s:e] for s, e in drill.units(reference, l2_code)} - own
    if drill._lang(l2_code) == "latin":
        return bool(words & {text[s:e] for s, e in drill.units(text, l2_code)})
    return any(w in text and w not in learner for w in words)


def reason(row: dict, *, learner_sentence: str, reference: str, fragment: str, l1_code: str,
           l2_code: str) -> dict:
    """Why ``row`` was marked -> {kind, text, lang}. The stored explanation when it does
    not hand over the answer; otherwise the clue for this kind of mistake, which never
    does (tech 5.3)."""
    slug = row.get("subtype") or ""
    kind, kind_lang = hints.render_kind(slug, l1_code)[:2]
    note = (row.get("model_note") or "").strip() if row.get("explanation_source") == "model" else ""
    corrected = row.get("corrected_form") or ""
    if (note and corrected in reference
            and not gives_away(note, reference, learner_sentence, l2_code)
            and not hints.leaks(note, row.get("learner_form") or "", corrected, l2_code)):
        return {"kind": kind, "text": note, "lang": l1_code}
    text, lang = hints.render_clue(
        slug, l1_code, learner_form=fragment, current_text=learner_sentence, corrected_form=corrected,
        l2_code=l2_code)[:2]
    if kind_lang != lang:  # one language per line: the clue has no text in this L1 either
        kind = hints.render_kind(slug, lang)[0]
    return {"kind": kind, "text": text, "lang": lang}
