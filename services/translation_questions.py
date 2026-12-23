"""Check every live "pick the translation" question and repair the unfair ones.

``run`` finds active ``tl_nl_translation`` exercises that have not been checked,
and for each one:

1. looks for faults that need no model (``structural_faults``): the "translation"
   is the same sentence or the same language, options repeat, the answer is
   missing, Markdown asterisks show on screen;
2. asks the judge (``judges/translation_uniqueness.py``) whether the answer is
   right, whether a wrong option is also right, and whether one gives itself away;
3. if it fails, has new options written, and a new answer when the answer was at
   fault, and puts those through the same check before they are stored.

Questions are never switched off. One that cannot be repaired keeps its content
and is recorded as ``unrepaired``, so it can be listed and tried again.

The result is kept in ``exercises.tags.translation_check``. A question without
one is unchecked, so a new question from any source is picked up by the next run.
Content goes through the content store, with ``expected_version``: a question
that somebody else changed meanwhile is left for the next run.

Callers: the nightly job (web/scheduler.py) and
``scripts/check_translation_questions.py`` for a large backlog.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from services import language_registry
from services.exercise_content import store
from services.exercise_generation.judges.base import JudgeUnavailable
from services.exercise_generation.judges.translation_uniqueness import (
    UnreadableVerdict, check_translation_question,
)
from services.llm_service import call_llm
from services.prompt_service import get_template_config
from services.vocabulary_ladder.script_converter import ScriptConverter
from services.vocabulary_ladder.script_serving import MIRROR_KEY

logger = logging.getLogger(__name__)

EXERCISE_TYPE = 'tl_nl_translation'
TAG = 'translation_check'
CHECK_VERSION = 2            # raise it to have every question checked again

MIN_WRONG_OPTIONS = 2
MAX_WRONG_OPTIONS = 3
REPAIR_ATTEMPTS = 2

NIGHTLY_LIMIT = 100
NIGHTLY_SECONDS = 20 * 60

PASSED, REPAIRED, UNREPAIRED = 'passed', 'repaired', 'unrepaired'

# The language a question is translated into when its answer is still in the
# study language. English questions are answered in Chinese, like the ones that
# already were real translations.
ANSWER_LANGUAGE = {'zh': 'en', 'ja': 'en', 'en': 'zh'}

_KANA = re.compile(r'[\u3040-\u30ff]')
_HAN = re.compile(r'[\u3400-\u9fff]')
_MARKUP = re.compile(r'\*\*|__')


@dataclass(frozen=True)
class Result:
    outcome: str                       # passed | repaired | unrepaired
    content: dict | None               # the new content; None when it is unchanged
    faults: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Rules that need no model
# ---------------------------------------------------------------------------

def _key(text) -> str:
    """Text without case, spacing or punctuation, for "is this the same sentence"."""
    return re.sub(r'[\W_]+', '', str(text or '')).lower()


def _clean(text) -> str:
    return _MARKUP.sub('', str(text or '')).strip()


def language_of(text: str) -> str:
    """zh, ja or en, from the characters used."""
    if _KANA.search(text or ''):
        return 'ja'
    return 'zh' if _HAN.search(text or '') else 'en'


def _wrong_options(content: dict) -> list[str]:
    answer = _key(content.get('correct_nl'))
    return [o for o in content.get('options') or [] if _key(o) != answer]


def structural_faults(content: dict, tl_code: str) -> list[str]:
    sentence, answer = content.get('tl_sentence') or '', content.get('correct_nl') or ''
    options = content.get('options') or []
    faults = []
    if _key(answer) == _key(sentence):
        faults.append('copied_sentence')
    elif language_of(answer) == tl_code:
        faults.append('same_language')
    if answer not in options:
        faults.append('answer_missing')
    if len({_key(o) for o in options}) < len(options):
        faults.append('repeated_option')
    if len(_wrong_options(content)) < MIN_WRONG_OPTIONS:
        faults.append('too_few_options')
    if any(language_of(o) != language_of(answer) for o in options):
        faults.append('mixed_languages')
    return faults


def _tidy(content: dict) -> dict:
    """``content`` without Markdown marks, and with the answer's real language named."""
    tidy = {**content,
            'tl_sentence': _clean(content.get('tl_sentence')),
            'correct_nl': _clean(content.get('correct_nl')),
            'options': [_clean(o) for o in content.get('options') or []]}
    tidy['nl_language'] = language_of(tidy['correct_nl'])
    return tidy


# ---------------------------------------------------------------------------
# Repair
# ---------------------------------------------------------------------------

def _write_new_options(db, content: dict, language_id: int, answer: str | None,
                       nl_code: str) -> tuple[str, list[str]]:
    """Ask for a translation (when ``answer`` is None) and wrong options."""
    cfg = get_template_config(db, 'tl_nl_translation_generation', language_id)
    prompt = cfg['template'].format(
        tl_sentence=content['tl_sentence'],
        nl_language=language_registry.get(nl_code).display,
        correct_translation=answer or '-',
    )
    try:
        reply = call_llm(
            prompt, model=cfg['model'], provider=cfg['provider'], temperature=0.4,
            pipeline='vocab_ladder', task_name='tl_nl_translation_generation',
            template_version=cfg['version'],
            language_code=language_registry.code_of(language_id),
        )
    except Exception as exc:
        raise JudgeUnavailable(f'translation options could not be written: {exc}') from exc
    if not isinstance(reply, dict) or not isinstance(reply.get('wrong'), list):
        raise UnreadableVerdict('no list of wrong options in the reply')
    answer = answer or _clean(reply.get('answer'))
    if language_of(answer) != nl_code or not answer:
        raise UnreadableVerdict('the new answer is not in the right language')
    seen, wrong = {_key(answer)}, []
    for option in map(_clean, reply['wrong']):
        if _key(option) and _key(option) not in seen and language_of(option) == nl_code:
            seen.add(_key(option))
            wrong.append(option)
    return answer, wrong


def _with_mirror(db, content: dict, old: dict, language_id: int) -> dict:
    """``content`` with its Traditional copy (``hant``) made afresh from it.

    Learners who read Traditional are served that copy, so an old one would pair
    the new options with the old answer. The old copy's sentence is kept when
    the sentence did not change: some were corrected by hand. When no copy can
    be made it is left out, and those learners get the Simplified text.
    """
    fresh = {k: v for k, v in content.items() if k != MIRROR_KEY}
    if language_id not in language_registry.ids_with('traditional_variants'):
        return fresh
    try:
        mirror = ScriptConverter.from_db(db).convert_content(fresh)
    except Exception as exc:
        logger.warning('translation check: no Traditional copy made: %s', exc)
        return fresh
    kept = _clean((old.get(MIRROR_KEY) or {}).get('tl_sentence'))
    if kept and _clean(old.get('tl_sentence')) == fresh['tl_sentence']:
        mirror['tl_sentence'] = kept
    return {**fresh, MIRROR_KEY: mirror}


def check_question(db, content: dict, language_id: int) -> Result:
    """Check one question's content and repair it when it fails.

    Raises ``JudgeUnavailable`` when the model cannot be reached and
    ``UnreadableVerdict`` when its reply cannot be used; the question is then
    still unchecked.
    """
    tl_code = language_registry.get(language_id).code
    question = _tidy(content)
    faults = structural_faults(question, tl_code)
    keep_answer = not {'copied_sentence', 'same_language'} & set(faults)

    if not faults:
        verdict = check_translation_question(
            db, question['tl_sentence'], question['correct_nl'], _wrong_options(question),
            language_id, question['nl_language'])
        if not verdict.faults:
            changed = question != content
            return Result(PASSED, _with_mirror(db, question, content, language_id) if changed else None)
        faults, keep_answer = verdict.faults, verdict.answer_ok

    nl_code = question['nl_language'] if question['nl_language'] != tl_code \
        else ANSWER_LANGUAGE[tl_code]
    answer = question['correct_nl'] if keep_answer else None
    good: list[str] = []
    for _ in range(REPAIR_ATTEMPTS):
        written, wrong = _write_new_options(db, question, language_id, answer, nl_code)
        if not wrong:
            continue
        verdict = check_translation_question(
            db, question['tl_sentence'], written, wrong, language_id, nl_code)
        if not verdict.answer_ok:
            answer, good = None, []
            continue
        answer = written
        good += [o for o in verdict.good_options if _key(o) not in {_key(g) for g in good}]
        if len(good) >= MIN_WRONG_OPTIONS:
            return Result(REPAIRED, _with_mirror(db, {
                **question, 'correct_nl': answer, 'nl_language': nl_code,
                'options': [answer, *good[:MAX_WRONG_OPTIONS]],
            }, content, language_id), faults)
    return Result(UNREPAIRED, None, faults)


# ---------------------------------------------------------------------------
# The run
# ---------------------------------------------------------------------------

def unchecked_rows(db, limit: int, *, language_id: int | None = None,
                   retry_unrepaired: bool = False) -> list[dict]:
    """Up to ``limit`` active questions with no result for ``CHECK_VERSION``."""
    path = f'tags->{TAG}->>'
    wanted = f'{path}version.is.null,{path}version.neq.{CHECK_VERSION}'
    if retry_unrepaired:
        wanted += f',{path}result.eq.{UNREPAIRED}'
    query = (db.table('exercises')
             .select(store.select_columns('id, word_sense_id, language_id, tags, {content}'))
             .eq('exercise_type', EXERCISE_TYPE).eq('is_active', True)
             .not_.is_('word_sense_id', 'null').or_(wanted))
    if language_id is not None:
        query = query.eq('language_id', language_id)
    return query.order('word_sense_id').order('id').limit(limit).execute().data or []


def _save(db, rows: list[dict], results: dict[str, Result]) -> bool:
    """Store one word's results. False when its content changed since it was read."""
    changed = {i: r.content for i, r in results.items() if r.content is not None}
    if changed:
        try:
            store.write_sense(db, rows[0]['word_sense_id'], rows[0]['language_id'],
                              update_contents=changed, expected_version=store.base_version(rows))
        except store.ContentWriteConflict:
            return False
    for row in rows:
        result = results.get(row['id'])
        if result:
            note = {'version': CHECK_VERSION, 'result': result.outcome, 'faults': result.faults}
            db.table('exercises').update({'tags': {**(row.get('tags') or {}), TAG: note}}) \
                .eq('id', row['id']).execute()
    return True


def _check_word(db, group: list[dict], *, apply: bool, stop: threading.Event,
                on_result) -> Counter:
    """Check one word's questions and store them together (one content write per word)."""
    counts: Counter = Counter()
    if stop.is_set():
        return counts
    store.hydrate(group, language_id=group[0]['language_id'])
    results: dict[str, Result] = {}
    for row in group:
        if not row.get('content'):
            counts['content_unavailable'] += 1
            continue
        try:
            results[row['id']] = check_question(db, row['content'], row['language_id'])
        except UnreadableVerdict as exc:
            logger.warning('translation check: %s left for the next run: %s', row['id'], exc)
            counts['unreadable'] += 1
        except JudgeUnavailable as exc:
            logger.error('translation check stopped, the model could not be used: %s', exc)
            counts['model_unavailable'] += 1
            stop.set()
            break
    if on_result:
        for row in group:
            if row['id'] in results:
                on_result(row, results[row['id']])
    if results and apply:
        try:
            saved = _save(db, group, results)
        except store.ContentStorageError as exc:
            # One slow upload must not end the run. The word keeps its old content.
            logger.warning('translation check: word %s left for the next run: %s',
                           group[0]['word_sense_id'], exc)
            counts['storage_failed'] += len(results)
            return counts
        if not saved:
            counts['changed_meanwhile'] += len(results)
            return counts
    for result in results.values():
        counts[result.outcome] += 1
        counts.update(f'fault_{name}' for name in result.faults)
    return counts


def run(db, *, limit: int, seconds: float | None = None, language_id: int | None = None,
        retry_unrepaired: bool = False, apply: bool = True, workers: int = 1,
        on_result=None) -> dict:
    """Check up to ``limit`` questions and return the counts.

    ``apply=False`` checks and repairs but stores nothing. ``on_result(row,
    result)`` is called for each question before its word is stored, from the
    worker's thread. When the model cannot be reached the run stops
    (``model_unavailable``); what is already stored stays.
    """
    deadline = None if seconds is None else time.monotonic() + seconds
    rows = unchecked_rows(db, limit, language_id=language_id, retry_unrepaired=retry_unrepaired)
    words: dict[int, list[dict]] = {}
    for row in rows:
        words.setdefault(row['word_sense_id'], []).append(row)

    stop = threading.Event()

    def one(group):
        if deadline is not None and time.monotonic() >= deadline:
            return Counter()
        return _check_word(db, group, apply=apply, stop=stop, on_result=on_result)

    total: Counter = Counter(found=len(rows))
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix='translation-check') as pool:
        for counts in pool.map(one, words.values()):
            total.update(counts)
    return dict(total)


def run_nightly() -> dict:
    """The scheduled run: at most ``NIGHTLY_LIMIT`` questions and ``NIGHTLY_SECONDS``."""
    from services.supabase_factory import get_supabase_admin
    db = get_supabase_admin()
    if db is None:
        return {'skipped': True, 'reason': 'no service-role client'}
    return run(db, limit=NIGHTLY_LIMIT, seconds=NIGHTLY_SECONDS)
