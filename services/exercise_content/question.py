"""Which content version an exercise's *question* dates from (TASK-1383).

A content write gives every row of its sense a new ``content_version``, also the rows whose
text it leaves alone: the version names a file, not a text. An answer explanation belongs to
the question, so it must survive a write that only adds audio, a Traditional mirror or a
note, and must not survive one that changes the sentence, the word or the options.

``writer.write_sense`` calls ``stamp`` for every updated or re-inserted row: when the question differs from
the one in the file it replaces (or that one cannot be read), the content gets
``question_version`` = the version being written. Content without the key has asked the same
question since it was first written. ``explained_by`` is the one rule for readers.

Rows changed before 2026-12-26 carry no stamp; the explanations of that time were compared
with the old content files then (wiki/tasklist/fixes-2026-12-22.tasks, TASK-1383).
"""

from __future__ import annotations

from typing import Any

KEY = 'question_version'

#: What the learner is asked and what the explanation prompt is told about it. Notes,
#: definitions, audio and the ``hant`` mirror are left out on purpose.
_FIELDS = ('sentence_with_blank', 'original_sentence', 'word', 'target_word', 'base_form',
           'form_label', 'relation', 'correct_answer', 'accepted_answers', 'options')


def _text(value: Any) -> Any:
    if isinstance(value, dict):
        value = value.get('text')
    return value.strip() if isinstance(value, str) else value


def question_of(content: Any) -> dict:
    """The parts of ``content`` an explanation depends on; {} when it has none."""
    if not isinstance(content, dict):
        return {}
    out = {}
    for name in _FIELDS:
        value = content.get(name)
        value = [_text(v) for v in value] if isinstance(value, list) else _text(value)
        if value not in (None, '', []):
            out[name] = value
    sentences = content.get('sentences')
    if isinstance(sentences, list) and sentences:
        out['sentences'] = [(_text(s), s.get('is_correct') is not False)
                            if isinstance(s, dict) else (_text(s), True) for s in sentences]
    if 'sentences' not in out and not ('options' in out and 'correct_answer' in out):
        return {}                         # not a kind of item that gets an explanation
    return out


def version_of(content: Any) -> int:
    """The version its question dates from; 0 when it never changed."""
    value = content.get(KEY) if isinstance(content, dict) else None
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0


def stamp(new: dict, old: Any, version: int) -> dict:
    """``new`` with the right ``question_version``: ``version`` when it asks another question
    than ``old`` (or ``old`` is None), else the one ``old`` had. ``new`` is not modified."""
    asked = question_of(new)
    if not asked:
        return new
    since = version if question_of(old) != asked else version_of(old)
    if version_of(new) == since:
        return new
    out = {k: v for k, v in new.items() if k != KEY}
    if since:
        out[KEY] = since
    return out


def explained_by(content: Any, content_version: int, written_for: int) -> bool:
    """Whether an explanation written for version ``written_for`` still fits this content,
    now at ``content_version``."""
    return written_for == content_version or \
        version_of(content) <= written_for < content_version
