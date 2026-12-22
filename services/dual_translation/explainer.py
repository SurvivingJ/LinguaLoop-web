"""Explanation helpers for Dual Translation grading (TASK-630, tech spec §6c).

The separate Explainer model call (v2 grading, and the single-call grader's
opt-in second call) was removed with the v2 grader on 2026-12-21. What stays
is the validation the single-call grader applies to its model's own
explanation before showing it as the Application layer
(``_validated_application``: <= ``MAX_APPLICATION_CHARS``, one paragraph, no
score-like digits, names the learner or corrected form), and the explanation
for an error with an empty learner form (``empty_form_explanation``).
"""

from __future__ import annotations

import logging
import re
from typing import Optional

from services.dual_translation import prompts

logger = logging.getLogger(__name__)

# §6c per-item validation bounds.
MAX_APPLICATION_CHARS = 240

# "digits formatted like scores" — 3/4, 3 / 4, 12/16 … (§6c). The Application layer
# carries no score authority, so any fraction-shaped number rejects the item.
_SCORE_PATTERN = re.compile(r"\d+\s*/\s*\d+")


def _validated_application(text, learner_form: str, corrected_form: str) -> Optional[str]:
    """Return the trimmed Application text if it passes every §6c check, else None
    (→ Rule-only for that error). Checks: is a non-empty string; ≤
    ``MAX_APPLICATION_CHARS``; a single paragraph (no internal line break); mentions
    ``learner_form`` or ``corrected_form`` with ≥2-char overlap; carries no
    score-like digit pattern."""
    if not isinstance(text, str):
        return None
    trimmed = text.strip()
    if not trimmed:
        return None
    if len(trimmed) > MAX_APPLICATION_CHARS:
        return None
    if "\n" in trimmed or "\r" in trimmed:  # single paragraph
        return None
    if _SCORE_PATTERN.search(trimmed):
        return None
    if not _mentions_form(trimmed, learner_form, corrected_form):
        return None
    return trimmed


def _mentions_form(text: str, learner_form: str, corrected_form: str) -> bool:
    """True iff `text` shares a ≥2-character contiguous run with either form (§6c:
    "mentions learner_form or corrected_form"). The 2-char floor stops a single
    incidental shared character (common in CJK) from passing as a mention.

    Windows that straddle a word boundary (a letter + a space, e.g. "s " from
    "has lived") are ignored — they match almost any prose ("This ...") and would
    wave through a text that names none of the actual words. A form that is itself a
    single character (or otherwise yields no whitespace-free 2-char window) is
    matched whole instead."""
    for form in (learner_form, corrected_form):
        if not form:
            continue
        windows = [form[i:i + 2] for i in range(len(form) - 1)]
        solid = [w for w in windows if not any(ch.isspace() for ch in w)]
        if solid:
            if any(w in text for w in solid):
                return True
        elif form.strip() and form in text:  # 1-char (or all-boundary) form: match whole
            return True
    return False


# --- Empty-form fallback phrasing (taxonomy v6, string review 2026-10-07 en item 3) ---
#
# An omission-like error (a dropped "not", a missing 得 or article) is a zero-width
# point in the learner text, so its learner_form is empty; an addition-like one has
# an empty corrected_form. A Rule template that quotes the empty form would show the
# learner an empty quotation (“” / 「」). Rather than special-casing templates one by
# one, grader_cascade.render_explanation (v6 only — v5 output is unchanged) asks for
# this L1 phrasing whenever the chosen template quotes a form that is empty. It names
# the type by its L1 short name and quotes only the form that exists. EN/ZH were
# written with the 2026-10-07 string review; JA was checked in the TASK-840 review
# (2026-10-08, AI review — not a native-speaker review) and kept unchanged.
_EMPTY_FORM_PHRASES: dict[str, dict[str, str]] = {
    "en": {
        "missing": "the reference has “{corrected_form}” here, and it is missing from your sentence.",
        "extra": "“{learner_form}” is not in the reference here — leave it out.",
        "prefix": "{type}: ",
    },
    "zh": {
        "missing": "这里参考译文是“{corrected_form}”，你的句子里缺少了这部分。",
        "extra": "参考译文这里没有“{learner_form}”，应该去掉。",
        "prefix": "{type}：",
    },
    "ja": {
        "missing": "参照文ではここに「{corrected_form}」がありますが、あなたの文では抜けています。",
        "extra": "「{learner_form}」は参照文のこの部分にはありません。削除してください。",
        "prefix": "{type}：",
    },
}


def empty_form_explanation(
    taxonomy_cfg: dict, subtype, l1_code: str, learner_form: str, corrected_form: str,
) -> Optional[str]:
    """The L1 Rule text for an error whose learner_form OR corrected_form is empty,
    quoting only the non-empty form — or None when the L1 has no phrasing (or both
    forms are empty), in which case the caller keeps its own fallback."""
    phrases = _EMPTY_FORM_PHRASES.get(l1_code)
    if phrases is None or (not learner_form and not corrected_form):
        return None
    if not learner_form:
        body = phrases["missing"].format(corrected_form=corrected_form)
    else:
        body = phrases["extra"].format(learner_form=learner_form)
    gloss = _subtype_gloss(taxonomy_cfg, subtype, l1_code)
    if not gloss or gloss == subtype:  # no L1 gloss seeded: don't show a bare slug
        return body[:1].upper() + body[1:]
    name = prompts._short_label(gloss)
    return phrases["prefix"].format(type=name[:1].upper() + name[1:]) + body


def _subtype_gloss(taxonomy_cfg: dict, subtype, l1_code: str) -> str:
    """The subtype's gloss in the learner's L1
    (``subtype_glosses[subtype][l1_code]``), falling back to the bare slug when no
    gloss is seeded — same graceful degradation as
    grader_cascade._resolve_subtype_labels, here for the single subtype in L1."""
    if not subtype:
        return ""
    glosses = (taxonomy_cfg or {}).get("subtype_glosses", {})
    per_subtype = glosses.get(subtype, {}) if isinstance(glosses, dict) else {}
    gloss = per_subtype.get(l1_code) if isinstance(per_subtype, dict) else None
    return gloss or subtype
