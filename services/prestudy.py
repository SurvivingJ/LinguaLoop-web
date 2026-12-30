"""Test prestudy: the data a learner needs to study a test before taking it.

Spec: wiki/features/test-prestudy.md (modes 1 and 2, readiness check).

``build_prestudy_payload`` returns one object in the shape the prestudy page
(static/js/prestudy/prestudy.js) reads:

    {
      test:       {id, slug, title, language_id, transcript, audio_url,
                   difficulty, target_age_tier, vocab_sense_ids,
                   vocab_token_map, furigana_payload, pinyin_payload},
      questions:  [{sense_ids}],                 # question-linked senses only
      senses:     {sense_id: {lemma, pos, freq, reading,
                              glosses: {lang_id: {def, ex}}}},
      knowledge:  {sense_id: {p, status, n}},    # the learner's BKT rows
      exercises:  {sense_id: [{id, type, group, level, c}]},   # drill senses only
      has_exercises: [sense_id, ...],            # every linked sense with prime-renderable exercises
      gloss_language_id, ability_zipf,
      plan:       {unknown_share, unknown, n, plan_mode},   # share_plan()
      produce_available, produce_l1_language_id
    }

Exercise content is loaded only for the senses the word prime drills
(``drill_sense_ids``, the same rule as the page; ADR-049 open question 1).
``has_exercises`` lists every linked sense that has active exercises of a type
the prime renders, from row ids only. A word that joins the drill set later
("I don't know this") fetches its exercises from
``GET /api/tests/<id>/prestudy/exercises`` (``on_demand_exercises``).

The scored questions' text, choices and answers are never included: prestudy
must not leak the test. Only each question's linked senses are sent, so the
page can rank the words the questions turn on first.

Functions here read the database but never write; evidence is written by the
route through VocabularyKnowledgeService.update_from_word_tests_batch.
"""

from __future__ import annotations

import logging
import math
import random
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Iterable, Optional

from services import language_registry, stated_level
from services.calibration_service import MODE_DEFINITION
from services.concurrency import read_chunks, run_parallel
from services.exercise_content import store
from services.pagination import fetch_all
from services.vocabulary.usual_spelling import show_in_exercises, shown

logger = logging.getLogger(__name__)

# Ladder exercise types the prestudy prime can render, the content fields each
# renderer needs, and which practice round (use / judge) it belongs to.
EXERCISE_FIELDS = {
    'cloze_completion': ['sentence_with_blank', 'options', 'correct_answer', 'explanation', 'original_sentence'],
    'cloze_typed': ['sentence_with_blank', 'answer', 'original_sentence', 'target_word',
                    'word_definition'],
    'semantic_discrimination': ['sentences', 'explanation', 'target_word', 'option_explanations'],
    'spot_incorrect_sentence': ['sentences', 'option_explanations'],
    'tl_nl_translation': ['tl_sentence', 'options', 'correct_nl'],
    'jumbled_sentence': ['chunks', 'correct_ordering', 'original_sentence'],
    'definition_match': ['word', 'options', 'correct_definition', 'pronunciation'],
    'particle_selection': ['sentence_with_blank', 'options', 'correct_answer', 'original_sentence', 'nl'],
    'morphology_slot': ['sentence_with_blank', 'options', 'correct_answer', 'explanation', 'original_sentence', 'form_instruction'],
    'synonym_antonym_match': ['word', 'options', 'correct_answer', 'relation', 'nl'],
}
EXERCISE_GROUP = {
    'cloze_completion': 'use', 'cloze_typed': 'use', 'particle_selection': 'use',
    'morphology_slot': 'use', 'definition_match': 'use',
    'semantic_discrimination': 'judge', 'spot_incorrect_sentence': 'judge',
    'tl_nl_translation': 'judge', 'jumbled_sentence': 'judge', 'synonym_antonym_match': 'judge',
}
MAX_EXERCISES_PER_TYPE = 2
DEFAULT_ABILITY_ZIPF = 5.0
#: Senses per on-demand exercises request (GET /api/tests/<id>/prestudy/exercises);
#: static/js/prestudy/prestudy.js MAX_FETCH_SENSES sends at most this many.
MAX_ON_DEMAND_SENSES = 20

# Zipf prior for a sense the learner has no row for (recommended_tests_ranked;
# static/js/prestudy/prestudy.js PRIOR_K / PRIOR_B).
_PRIOR_K = 1.5
_PRIOR_B = math.log(0.85 / 0.15)

# The prime drills every word below probably_known (p < 0.75): unknown,
# encountered and learning. The unknown share that picks the plan mode still
# counts only p < 0.5.
DRILL_MAX_P = 0.75


def prior_p_known(freq, ability: float) -> float:
    """Zipf prior used when a learner has no row for a sense (matches the page)."""
    if freq is None:
        return 0.3
    return 1.0 / (1.0 + math.exp(-(_PRIOR_K * (float(freq) - ability) + _PRIOR_B)))


def drill_sense_ids(sense_ids: Iterable, senses: dict, knowledge: dict, ability: float) -> list[int]:
    """The senses the word prime drills before the learner adds any word.

    THE drill rule, kept in step with its client twin ``drillSenseIds`` /
    ``isDrilled`` in static/js/prestudy/prestudy.js (``analyse()`` -> ``ranked``,
    which also drills the words the learner adds; those fetch their exercises
    on demand). A sense is drilled when it has an entry in ``senses`` (the
    payload's ``senses`` map; the page ignores a linked sense without one) and
    its p_known is below ``DRILL_MAX_P``: the learner's row (``knowledge[sid]['p']``,
    after ``_rate_untested``) when there is one, otherwise the Zipf prior from ``senses[sid]['freq']`` and
    ``ability``. Both sides are tested against tests/unit/fixtures/prestudy-drill-rule.json.

    ``sense_ids`` are the test's linked senses (``tests.vocab_sense_ids``);
    ``senses`` / ``knowledge`` are keyed by the sense id as a string, as in the
    payload. Returns sorted, distinct ints.
    """
    out: set[int] = set()
    for raw in sense_ids or []:
        try:
            sid = int(raw)
        except (TypeError, ValueError):
            continue
        sense = senses.get(str(sid))
        if sense is None:
            continue
        k = knowledge.get(str(sid))
        p = float(k['p']) if k is not None else prior_p_known(sense.get('freq'), ability)
        if p < DRILL_MAX_P:
            out.add(sid)
    return sorted(out)


# A stated level this low says the learner is starting out: no word is taken as known without a measurement.
_BEGINNER_LEVELS = frozenset({'new', 'hsk1', 'n5', 'a1'})
# This many wrong answers to questions about the word itself, this recently, override "known"
# (ADR-047). A missed comprehension question does not: it carries several words.
_MISSES_MIN = 2
_MISS_WINDOW_DAYS = 28
# user_vocabulary_knowledge columns that count answers about the word itself.
_TEST_COUNTS = ('word_test_correct', 'word_test_wrong', 'placement_correct', 'placement_wrong',
                'self_report_known')


def _is_tested(k: dict) -> bool:
    """Whether a knowledge row holds an answer about the word itself: a word question, a placement
    question, or the learner's own "I know this"."""
    return any((k.get(c) or 0) > 0 for c in _TEST_COUNTS)


def _p_with_prior(k: dict, freq, ability: float) -> float:
    """p_known of a knowledge row: the row decides once the word was tested; without a test (the word was
    only met in a text) the row may only raise the Zipf prior (ADR-093, ADR-094)."""
    p = float(k.get('p_known') or 0)
    return p if _is_tested(k) else max(p, prior_p_known(freq, ability))


def _recently_missed(db, user_id: str, sense_ids: list[int]) -> set[int]:
    """The words answered wrong ``_MISSES_MIN`` times or more in the window, in exercises, the
    new-word drill, pre-study or a test's word quiz."""
    if not sense_ids:
        return set()
    since = (datetime.now(timezone.utc) - timedelta(days=_MISS_WINDOW_DAYS)).isoformat()

    def wrong(table):
        return lambda: read_chunks(lambda part: db.table(table).select('sense_id')
                                   .eq('user_id', user_id).eq('is_correct', False).gte('created_at', since)
                                   .in_('sense_id', part).execute().data, sense_ids)
    exercises, quizzes = run_parallel(wrong('exercise_attempts'), wrong('word_quiz_results'))
    counts = Counter(int(r['sense_id']) for r in [*exercises, *quizzes])
    return {sid for sid, n in counts.items() if n >= _MISSES_MIN}


def rated_known(db, user_id: str, language_id: int, sense_ids: Iterable,
                p_known: Optional[dict[int, float]] = None) -> set[int]:
    """The words of ``sense_ids`` the app already rates as known (p >= ``DRILL_MAX_P``, the bar of the
    prestudy drill), so they are not taught as new words (ADR-093).

    A word missed twice in the last four weeks, in questions about the word itself, is not known,
    whatever its rating (ADR-047, owner's decision 2026-12-26). Otherwise the learner's row decides once the
    word was tested; without a test the row may only raise the Zipf prior. The prior
    uses the measured ability, else the stated level's, else the default; it is not used for a
    learner who stated a beginner's level and has no measurement. A failed read rates nothing as known.
    ``p_known``: ratings the caller has just written; they stand in for the stored ones, which frequency
    inference may be raising at the same time.
    """
    from services.day_boundary import plan_row
    ids = sorted({int(s) for s in sense_ids or [] if s is not None})
    if not ids:
        return set()
    try:
        level = (plan_row(db, user_id, language_id) or {}).get('stated_level')
        knowledge, words, ability = run_parallel(
            lambda: read_chunks(lambda part: db.table('user_vocabulary_knowledge').select(
                'sense_id, p_known, ' + ', '.join(_TEST_COUNTS))
                .eq('user_id', user_id).in_('sense_id', part).execute().data, ids),
            lambda: read_chunks(lambda part: db.table('dim_word_senses').select(
                'id, dim_vocabulary(frequency_rank)').in_('id', part).execute().data, ids),
            lambda: measured_ability(db, user_id, language_id),
        )
        missed = _recently_missed(db, user_id, [
            int(k['sense_id']) for k in knowledge if (k.get('word_test_wrong') or 0) >= _MISSES_MIN])
    except Exception as e:
        logger.warning('known-word check failed for user=%s lang=%s: %s', user_id, language_id, e)
        return set()
    if ability is None and level not in _BEGINNER_LEVELS:
        ability = _unmeasured_ability(language_id, level)
    rows = {int(k['sense_id']): {**k, 'p_known': (p_known or {}).get(int(k['sense_id']), k.get('p_known'))}
            for k in knowledge}
    known: set[int] = set()
    for w in words:
        k = rows.get(int(w['id'])) or {}
        if int(w['id']) in missed:
            continue
        p = (float(k.get('p_known') or 0) if ability is None else
             _p_with_prior(k, (w.get('dim_vocabulary') or {}).get('frequency_rank'), ability))
        if p >= DRILL_MAX_P:
            known.add(int(w['id']))
    return known


def trim_exercise(row: dict, rng: random.Random | None = None) -> Optional[dict]:
    """Keep only what a prestudy renderer needs from an ``exercises`` row."""
    t = row.get('exercise_type')
    fields = EXERCISE_FIELDS.get(t)
    content = row.get('content') or {}
    if not fields or not isinstance(content, dict):
        return None
    c = {k: content.get(k) for k in fields if k in content}
    if isinstance(c.get('nl'), dict):
        c['nl'] = {'en': c['nl'].get('en')}
    if t == 'cloze_typed':
        c['answer'] = {'accepted': ((content.get('answer') or {}).get('accepted') or [])}
    return {'id': row.get('id'), 'type': t, 'group': EXERCISE_GROUP[t],
            'level': row.get('ladder_level'), 'c': c}


def group_exercises(rows: list[dict], seed: int = 0) -> dict[str, list[dict]]:
    """At most MAX_EXERCISES_PER_TYPE trimmed exercises per sense and type."""
    rng = random.Random(seed)
    by_sense: dict[int, dict[str, list[dict]]] = {}
    for r in rows:
        item = trim_exercise(r)
        if item is None:
            continue
        by_sense.setdefault(r['word_sense_id'], {}).setdefault(item['type'], []).append(item)
    out: dict[str, list[dict]] = {}
    for sid, types in by_sense.items():
        picked: list[dict] = []
        for items in types.values():
            rng.shuffle(items)
            picked.extend(items[:MAX_EXERCISES_PER_TYPE])
        out[str(sid)] = picked
    return out


def _chunks(seq: list, n: int = 200):
    for i in range(0, len(seq), n):
        yield seq[i:i + n]


def _with_zh_numbered(reading: Optional[str], language_id) -> Optional[str]:
    """A zh reading stored tone-marked only ('mù tou') gains its numbered part ('mù tou (mu4 tou5)'),
    the shape the prestudy page and the intro drill read: without it their typed-reading formats are
    dropped for most zh words (vocab-placement tech E17). Other languages and readings that already
    carry a numbered part, or are not pinyin, are returned unchanged."""
    if not reading or language_id not in language_registry.ids_with('pinyin') or '(' in reading:
        return reading
    from services.intro_drill import _zh_numbered
    numbered = _zh_numbered(reading.strip())
    return f'{reading.strip()} ({numbered})' if numbered else reading


def _load_senses(db, sense_ids: list[int], gloss_language_id: Optional[int]) -> dict[str, dict]:
    """Lemma, POS, frequency, reading and glosses (native + preferred) per sense."""
    rows: list[dict] = read_chunks(lambda part: db.table('dim_word_senses').select(
        'id, vocab_id, sense_rank, definition_level, definition, definition_language_id, example_sentence, '
        'pronunciation, dim_vocabulary(lemma, part_of_speech, frequency_rank, reading, language_id)'
    ).in_('id', part).execute().data, sense_ids)
    senses: dict[str, dict] = {}
    # (vocab_id, sense_rank) -> [(linked sense id, its definition_level)]
    wanted: dict[tuple, list[tuple[int, Optional[str]]]] = {}
    for r in rows:
        v = r.get('dim_vocabulary') or {}
        sid = str(r['id'])
        senses[sid] = {
            'lemma': shown(v.get('lemma'), v.get('language_id')) or '',
            'headword': v.get('lemma') or '',
            'pos': v.get('part_of_speech'),
            'freq': v.get('frequency_rank'),
            'reading': _with_zh_numbered(v.get('reading') or r.get('pronunciation'), v.get('language_id')),
            'glosses': {str(r.get('definition_language_id')): {'def': r.get('definition'), 'ex': r.get('example_sentence')}},
        }
        if gloss_language_id and gloss_language_id != r.get('definition_language_id'):
            wanted.setdefault((r['vocab_id'], r.get('sense_rank')), []).append(
                (r['id'], r.get('definition_level')))
    if wanted:
        # Each meaning exists once per definition level ('simple' and
        # 'standard' are both sense_rank 1, and a test may link either), so a
        # linked sense takes the gloss at its own level; keying on rank alone
        # kept whichever level PostgREST returned last (TASK-994 / INT-1).
        # Only when no gloss exists at that level: the standard one, then the
        # simple one, then any other.
        found: dict[tuple, dict[Optional[str], dict]] = {}
        vocab_ids = sorted({k[0] for k in wanted})
        for part in _chunks(vocab_ids):
            for g in db.table('dim_word_senses').select(
                'vocab_id, sense_rank, definition_level, definition, example_sentence, definition_language_id'
            ).in_('vocab_id', part).eq('definition_language_id', gloss_language_id).execute().data or []:
                key = (g['vocab_id'], g.get('sense_rank'))
                if key in wanted and g.get('definition'):
                    found.setdefault(key, {}).setdefault(
                        g.get('definition_level'),
                        {'def': g['definition'], 'ex': g.get('example_sentence')})
        for key, linked in wanted.items():
            by_level = found.get(key)
            if not by_level:
                continue
            for sid, level in linked:
                gloss = (by_level.get(level) or by_level.get('standard') or by_level.get('simple')
                         or next(iter(by_level.values())))
                senses[str(sid)]['glosses'][str(gloss_language_id)] = gloss
    return senses


def _load_knowledge(db, user_id: str, sense_ids: list[int]) -> dict[str, dict]:
    """The learner's rows. ``tested`` is for ``_rate_untested`` and is not sent to the page."""
    out: dict[str, dict] = {}
    for part in _chunks(sense_ids):
        for k in db.table('user_vocabulary_knowledge').select(
            'sense_id, p_known, status, evidence_count, ' + ', '.join(_TEST_COUNTS)
        ).eq('user_id', user_id).in_('sense_id', part).execute().data or []:
            out[str(k['sense_id'])] = {'p': float(k['p_known']), 'status': k.get('status'),
                                       'n': k.get('evidence_count') or 0, 'tested': _is_tested(k)}
    return out


def _rate_untested(knowledge: dict, freq: dict[int, Optional[float]], ability: float) -> None:
    """Apply the untested-row rule of ``_p_with_prior`` in place: ``p`` becomes the figure every reader of
    the payload (the drill rule here and on the page, the unknown share) uses as it stands."""
    for sid, k in knowledge.items():
        if not k.pop('tested', True) and int(sid) in freq:
            k['p'] = max(k['p'], prior_p_known(freq[int(sid)], ability))


def _load_exercises(db, sense_ids: list[int], *, language_id: Optional[int] = None,
                    nl_language_id: Optional[int] = None) -> dict[str, list[dict]]:
    """Grouped, trimmed exercises of ``sense_ids`` (the drill senses, or an
    on-demand batch). Content comes through the exercise-content store: in
    ``storage`` mode the rows carry ``content_version`` and one ``hydrate``
    call fills ``content`` (rows whose content cannot be found are dropped).

    ``nl_language_id``: the learner's definition language; definition_match
    options are rebuilt in it, or the item dropped (definition_serving).
    cloze_typed items get the word's definition (typed_definition), and the
    two sentence types their already-written explanations (ADR-064)."""
    rows: list[dict] = []
    columns = store.select_columns('id, word_sense_id, exercise_type, {content}, ladder_level')
    for part in _chunks(sense_ids):
        # Paged: 200 senses can have far more than PostgREST's 1000-row cap.
        rows += fetch_all(lambda part=part: db.table('exercises').select(columns)
                          .eq('is_active', True).in_('word_sense_id', part)
                          .in_('exercise_type', list(EXERCISE_FIELDS)).order('id'))
    store.hydrate(rows, language_id=language_id)
    from services.vocabulary_ladder.item_faults import tidy_notes
    for row in rows:
        tidy_notes(row.get('content'))
    if nl_language_id:
        from services.vocabulary_ladder import definition_serving
        definition_serving.localise(db, rows, language_id=language_id,
                                    nl_language_id=nl_language_id, sense_key='word_sense_id')
    from services.vocabulary_ladder import form_names, typed_definition
    # replace=False: of these definitions, prestudy draws only the typed blank's.
    typed_definition.attach(db, rows, nl_language_id=nl_language_id, sense_key='word_sense_id',
                            replace=False)
    form_names.attach(rows, nl_language_id=nl_language_id)
    show_in_exercises(rows, language_id)
    if nl_language_id and language_id:
        from services import exercise_explanations
        for row in rows:
            # copies: what is attached must not stay on the shared, cached content
            if isinstance(row.get('content'), dict):
                row['content'] = dict(row['content'])
        # warm_limit=0: prestudy shows what is written and calls no model
        exercise_explanations.prepare_items(
            db, rows, language_id=language_id, nl_language_id=nl_language_id,
            id_key='id', warm_limit=0)
    return group_exercises(rows)


def _ability_zipf(db, user_id: str, language_id: int) -> float:
    """The learner's measured ability, else their stated level's, else the default."""
    from services.day_boundary import plan_row
    measured = measured_ability(db, user_id, language_id)
    if measured is not None:
        return measured
    try:
        level = (plan_row(db, user_id, language_id) or {}).get('stated_level')
    except Exception as e:  # optional signal, like the measurement
        logger.info("stated level lookup skipped for %s: %s", user_id, e)
        level = None
    return _unmeasured_ability(language_id, level)


def _unmeasured_ability(language_id: int, level: Optional[str]) -> float:
    stated = stated_level.ability_zipf(language_id, level)
    return DEFAULT_ABILITY_ZIPF if stated is None else stated


def measured_ability(db, user_id: str, language_id: int) -> Optional[float]:
    """The learner's definition-mode calibration ability, or None.

    ``user_calibration_state`` is keyed (user, language, mode); only the
    definition mode measures word knowledge (a pronunciation ability measures
    reading), so the other modes never feed this prior."""
    try:
        r = db.table('user_calibration_state').select('ability_zipf').eq('user_id', user_id) \
            .eq('language_id', language_id).eq('mode', MODE_DEFINITION).limit(1).execute().data
        if r and r[0].get('ability_zipf') is not None:
            return float(r[0]['ability_zipf'])
    except Exception as e:  # optional signal; the prior falls back to the default
        logger.info("ability_zipf lookup skipped for %s: %s", user_id, e)
    return None


def _linked_sense_ids(test: dict) -> list[int]:
    """The test's linked senses (``tests.vocab_sense_ids``), sorted and distinct."""
    out: set[int] = set()
    for s in test.get('vocab_sense_ids') or []:
        try:
            n = int(s)
        except (TypeError, ValueError):
            continue
        if n:
            out.add(n)
    return sorted(out)


def build_prestudy_payload(db, test: dict, user_id: str, gloss_language_id: Optional[int]) -> dict:
    """Everything the prestudy page needs for one test (see module docstring).

    ``test`` is a ``tests`` row with at least id, slug, title, language_id,
    transcript, audio_url, difficulty, target_age_tier, vocab_sense_ids,
    vocab_token_map, furigana_payload, pinyin_payload.

    Exercise content is loaded for the drill senses only (``drill_sense_ids``
    over the linked senses, restricted to those in ``has_exercises``).
    """
    sense_ids = _linked_sense_ids(test)
    language_id = int(test.get('language_id') or 0)
    # Two concurrent batches. The first needs only the test row: the questions,
    # the ability prior, the linked senses' words and knowledge (all the drill
    # rule reads) and which linked senses have exercises (row ids only). The
    # second needs the first: question-only senses and the drill senses'
    # exercise content.
    questions, ability, senses, knowledge, with_exercises = run_parallel(
        lambda: db.table('questions').select('sense_ids').eq('test_id', test['id']).execute().data or [],
        lambda: _ability_zipf(db, user_id, language_id),
        lambda: _load_senses(db, sense_ids, gloss_language_id) if sense_ids else {},
        lambda: _load_knowledge(db, user_id, sense_ids) if sense_ids else {},
        lambda: senses_with_exercises(db, sense_ids, exercise_types=list(EXERCISE_FIELDS)) if sense_ids else set(),
    )
    q_sense_ids = sorted({int(s) for q in questions for s in (q.get('sense_ids') or []) if s})
    extra_ids = sorted(set(q_sense_ids) - set(sense_ids))
    _rate_untested(knowledge, {int(sid): s.get('freq') for sid, s in senses.items()}, ability)
    drill = [s for s in drill_sense_ids(sense_ids, senses, knowledge, ability) if s in with_exercises]
    produce_l1 = resolve_produce_l1(language_id, gloss_language_id)
    extra_senses, extra_knowledge, exercises, can_produce = run_parallel(
        lambda: _load_senses(db, extra_ids, gloss_language_id) if extra_ids else {},
        lambda: _load_knowledge(db, user_id, extra_ids) if extra_ids else {},
        lambda: _load_exercises(db, drill, language_id=language_id or None,
                                nl_language_id=gloss_language_id) if drill else {},
        lambda: produce_available(db, test, produce_l1),
    )
    senses.update(extra_senses)
    _rate_untested(extra_knowledge, {int(sid): s.get('freq') for sid, s in extra_senses.items()}, ability)
    knowledge.update(extra_knowledge)
    freq = {int(sid): s.get('freq') for sid, s in senses.items()}
    plan = share_plan(sense_ids, _p_known_fn(knowledge, freq, ability))
    return {
        'test': {k: test.get(k) for k in (
            'id', 'slug', 'title', 'language_id', 'transcript', 'audio_url', 'difficulty',
            'target_age_tier', 'vocab_sense_ids', 'vocab_token_map', 'furigana_payload', 'pinyin_payload')},
        'questions': [{'sense_ids': q.get('sense_ids') or []} for q in questions],
        'senses': senses,
        'knowledge': knowledge,
        'exercises': exercises,
        'has_exercises': sorted(with_exercises),
        'gloss_language_id': gloss_language_id or language_id,
        'ability_zipf': ability,
        # The same unknown share the daily session's prestudy card shows
        # (plan_for_tests): one definition, so the two figures agree.
        'plan': plan,
        # Whether POST .../prestudy/produce can find a window for this learner
        # (same rule: choose_produce_window); the page and the result screen
        # offer Produce only when true.
        'produce_available': can_produce,
        'produce_l1_language_id': produce_l1,
    }


def on_demand_exercises(db, test: dict, requested: Iterable,
                        nl_language_id: Optional[int] = None) -> tuple[list[int], dict[str, list[dict]]]:
    """Exercises of senses that joined the drill set on the page
    (GET /api/tests/<id>/prestudy/exercises).

    ``requested`` ids that are not ints or not linked to ``test``
    (``tests.vocab_sense_ids``) are ignored; at most ``MAX_ON_DEMAND_SENSES``
    distinct ids are served (the route rejects longer lists). Returns
    ``(sense_ids served, {sense_id: [trimmed exercise]})`` in the payload's
    ``exercises`` shape; a served sense with no exercise has no key.
    """
    linked = set(_linked_sense_ids(test))
    ids: list[int] = []
    for raw in requested or []:
        try:
            sid = int(raw)
        except (TypeError, ValueError):
            continue
        if sid in linked and sid not in ids:
            ids.append(sid)
        if len(ids) >= MAX_ON_DEMAND_SENSES:
            break
    if not ids:
        return [], {}
    return ids, _load_exercises(db, ids, language_id=int(test.get('language_id') or 0) or None,
                                nl_language_id=nl_language_id)


def evidence_rows(answers: list[dict], allowed_sense_ids: set[int]) -> list[dict]:
    """Collapse the prime's answers into one word-test evidence row per sense.

    Each answer is {sense_id, correct, idk}. "I don't know" counts as wrong,
    the same as calibration's explicit skip. A sense is recorded correct only
    when its correct answers outnumber its wrong ones: the batch RPC merges
    duplicate rows with bool_or, so sending every answer would let one late
    correct answer erase four misses. Senses not in the test are dropped, so
    the endpoint cannot write evidence for arbitrary words.
    """
    tally: dict[int, list[int]] = {}
    for a in answers or []:
        try:
            sid = int(a.get('sense_id'))
        except (TypeError, ValueError):
            continue
        if sid not in allowed_sense_ids:
            continue
        ok = bool(a.get('correct')) and not a.get('idk')
        t = tally.setdefault(sid, [0, 0])
        t[0 if ok else 1] += 1
    return [{'sense_id': sid, 'is_correct': c > w} for sid, (c, w) in sorted(tally.items())]


# ---------------------------------------------------------------------------
# Sessions, measurement and next-day review (migrations/prestudy_workflow.sql)
#
# Every function below is best-effort around the new tables: until the
# migration is applied PostgREST answers "relation not found" and prestudy
# keeps working unmeasured (start returns None, nothing is verified).
# ---------------------------------------------------------------------------

from datetime import date  # noqa: E402

PRESTUDY_WINDOW_HOURS = 6
TRIGGERS = ('opt_in', 'auto', 'retry')
PLAN_MODES = ('full', 'light', 'none')
FOLLOWUP_REASONS = ('idk_twice', 'readiness_missed', 'primed_missed_in_test', 'omitted_in_produce')
MAX_ACTIVE_SECONDS = 3600
GENERATION_REASON = 'prestudy'
MAX_GENERATION_PER_SESSION = 8


def is_missing_relation_error(exc) -> bool:
    """PostgREST/PG "table or column does not exist" (migration not applied)."""
    text = str(exc)
    return any(code in text for code in ('PGRST205', 'PGRST204', '42P01', '42703')) \
        or 'does not exist' in text or 'Could not find the table' in text


def _int(v, lo: int = 0, hi: int = 100000) -> int:
    if isinstance(v, bool):
        return lo
    try:
        n = int(v)
    except (TypeError, ValueError):
        return lo
    return max(lo, min(hi, n))


def _sense_list(values, allowed: set[int], limit: int = 200) -> list[int]:
    out: list[int] = []
    for v in values or []:
        try:
            n = int(v)
        except (TypeError, ValueError):
            continue
        if n in allowed and n not in out:
            out.append(n)
        if len(out) >= limit:
            break
    return out


def test_sense_ids(db, test: dict) -> set[int]:
    """The senses a prestudy for ``test`` may write about: the passage's linked
    senses plus every question's senses."""
    allowed = {int(s) for s in (test.get('vocab_sense_ids') or []) if s}
    rows = db.table('questions').select('sense_ids').eq('test_id', test['id']).execute().data or []
    allowed |= {int(s) for q in rows for s in (q.get('sense_ids') or []) if s}
    return allowed


MAX_KNOWN_PER_CALL = 200


def record_self_reported_known(db, user_id: str, language_id: int, sense_ids,
                               allowed: set[int]) -> Optional[list[int]]:
    """The learner marked words "I already know this" on the prestudy page.

    Only senses of this test are accepted (``allowed``, from ``test_sense_ids``).
    Returns the sense ids written, [] when none of ``sense_ids`` is the test's,
    and None when the write failed (the page keeps the marks pending and sends
    them again). See ADR-078: p_known goes to at least 0.90, as a self-report
    evidence kind, with no ladder admission and no frequency inference.
    """
    from services.vocabulary.knowledge_service import VocabularyKnowledgeService
    ids = _sense_list(sense_ids, allowed, MAX_KNOWN_PER_CALL)
    if not ids:
        return []
    rows = VocabularyKnowledgeService(db).update_from_self_report_batch(user_id, language_id, ids)
    if rows is None:
        return None
    return sorted(int(r.get('out_sense_id') or r.get('sense_id')) for r in rows
                  if (r.get('out_sense_id') or r.get('sense_id')) is not None)


def start_session(db, user_id: str, test: dict, *, test_type: str = 'reading', trigger: str = 'opt_in',
                  plan_mode: Optional[str] = None, unknown_share=None, mode: str = 'prime',
                  session_block_id: Optional[str] = None, load_date: Optional[str] = None) -> Optional[str]:
    """Insert an ``open`` prestudy_sessions row; returns its id or None."""
    try:
        share = float(unknown_share)
        share = round(max(0.0, min(1.0, share)), 3)
    except (TypeError, ValueError):
        share = None
    row = {
        'user_id': user_id,
        'language_id': int(test['language_id']),
        'test_id': test['id'],
        'test_type': test_type if test_type in ('reading', 'listening') else 'reading',
        'mode': mode if mode in ('prime', 'followup') else 'prime',
        'trigger': trigger if trigger in TRIGGERS else 'opt_in',
        'plan_mode': plan_mode if plan_mode in PLAN_MODES else None,
        'unknown_share_at_open': share,
        'session_block_id': (str(session_block_id)[:64] if session_block_id else None),
        'load_date': load_date,
        'minutes_source': 'tests_share' if session_block_id else 'free',
    }
    try:
        res = db.table('prestudy_sessions').insert(row).execute()
        return (res.data or [{}])[0].get('id')
    except Exception as e:
        if is_missing_relation_error(e):
            logger.info("prestudy_sessions not available yet: %s", e)
        else:
            logger.warning("prestudy session start failed: %s", e)
        return None


def get_session(db, user_id: str, session_id: str) -> Optional[dict]:
    if not session_id:
        return None
    try:
        rows = db.table('prestudy_sessions').select('*').eq('id', session_id).eq('user_id', user_id) \
            .limit(1).execute().data or []
    except Exception as e:
        logger.info("prestudy session lookup skipped: %s", e)
        return None
    return rows[0] if rows else None


def followups_from_answers(answers: list[dict], allowed: set[int]) -> dict[int, str]:
    """Senses that earn a next-day review, from the prime's own answers:
    "I don't know" twice -> idk_twice; missed in the readiness check ->
    readiness_missed. Server-derived, so the client cannot add arbitrary words."""
    idk: dict[int, int] = {}
    out: dict[int, str] = {}
    for a in answers or []:
        try:
            sid = int(a.get('sense_id'))
        except (TypeError, ValueError):
            continue
        if sid not in allowed:
            continue
        if a.get('idk'):
            idk[sid] = idk.get(sid, 0) + 1
        if a.get('stage') == 'readiness' and (a.get('idk') or not a.get('correct')):
            out.setdefault(sid, 'readiness_missed')
    for sid, n in idk.items():
        if n >= 2:
            out[sid] = 'idk_twice'
    return out


def _tomorrow_iso(db, user_id: str, language_id: int) -> str:
    try:
        from services.day_boundary import plan_today_iso
        today = date.fromisoformat(plan_today_iso(db, user_id, language_id))
    except Exception:
        today = datetime.now(timezone.utc).date()
    return (today + timedelta(days=1)).isoformat()


def add_followups(db, user_id: str, language_id: int, session_id: Optional[str],
                  reasons: dict[int, str]) -> int:
    """Insert next-day review rows (idempotent per user, sense, due date)."""
    rows = [r for r in reasons.items() if r[1] in FOLLOWUP_REASONS]
    if not rows:
        return 0
    due = _tomorrow_iso(db, user_id, language_id)
    payload = [{'user_id': user_id, 'language_id': int(language_id), 'sense_id': int(sid),
                'session_id': session_id, 'reason': reason, 'due_date': due} for sid, reason in rows]
    try:
        db.table('prestudy_followups').upsert(payload, on_conflict='user_id,sense_id,due_date',
                                              ignore_duplicates=True).execute()
        return len(payload)
    except Exception as e:
        logger.info("prestudy followups not written: %s", e)
        return 0


def request_generation(db, sense_ids: list[int], language_id: int, exercises: dict) -> int:
    """Queue exercise generation for primed words that have no ladder exercises
    (reason ``prestudy``); the nightly drain picks them up."""
    missing = [s for s in sense_ids if not exercises.get(str(s))][:MAX_GENERATION_PER_SESSION]
    if not missing:
        return 0
    try:
        from services.vocabulary_ladder import queue_drain
    except Exception as e:
        logger.warning("generation queue unavailable: %s", e)
        return 0
    queued = 0
    for sid in missing:
        try:
            if queue_drain.enqueue(db, int(sid), int(language_id), GENERATION_REASON, detail={'source': 'prestudy'}):
                queued += 1
        except Exception as e:
            logger.warning("could not queue sense %s for generation: %s", sid, e)
    return queued


def senses_with_exercises(db, sense_ids: list[int], *, exercise_types: Optional[list[str]] = None) -> set[int]:
    """Senses with at least one active exercise row (row ids only, never
    content), optionally only rows of ``exercise_types``. Generation decisions
    (``request_generation``) and the payload's ``has_exercises`` read this, so a
    content-hydration miss can never make a sense look exercise-less."""
    out: set[int] = set()
    for part in _chunks(sorted(set(sense_ids))):
        # Paged: a chunk can match more rows than PostgREST's 1000-row cap,
        # which used to drop senses silently (undercounting exercise coverage).
        def query(part=part):
            q = db.table('exercises').select('word_sense_id').eq('is_active', True).in_('word_sense_id', part)
            if exercise_types is not None:
                q = q.in_('exercise_type', list(exercise_types))
            return q.order('id')
        for r in fetch_all(query):
            out.add(int(r['word_sense_id']))
    return out


def complete_session(db, user_id: str, session: dict, metrics: dict, allowed: set[int],
                     followup_reasons: dict[int, str]) -> dict:
    """Write the measurement record, credit the minutes, add next-day reviews.

    ``metrics`` is the client's summary; every number is clamped and every
    sense list is restricted to ``allowed`` (the test's senses).
    """
    m = metrics or {}
    words_quizzed = _sense_list(m.get('words_quizzed'), allowed)
    next_day = sorted(set(_sense_list(m.get('next_day_review_senses'), allowed)) | set(followup_reasons))
    readiness_n = _int(m.get('readiness_n'), 0, 20)
    update = {
        'words_shown': _sense_list(m.get('words_shown'), allowed),
        'words_quizzed': words_quizzed,
        'exposures': _int(m.get('exposures')),
        'first_try_correct': _int(m.get('first_try_correct')),
        'first_try_total': _int(m.get('first_try_total')),
        'idk_count': _int(m.get('idk_count')),
        'boosters': _int(m.get('boosters')),
        'ladder_exercises': _int(m.get('ladder_exercises')),
        'readiness_score': _int(m.get('readiness_score'), 0, readiness_n) if readiness_n else None,
        'readiness_n': readiness_n or None,
        'readiness_rounds': _int(m.get('readiness_rounds'), 0, 5),
        'ready': bool(m.get('ready')) if m.get('ready') is not None else None,
        'next_day_review_senses': next_day,
        'minutes_est': _int(m.get('minutes_est'), 0, 60),
        'active_seconds': _int(m.get('active_seconds'), 0, MAX_ACTIVE_SECONDS),
        'tests_dropped_today': _int(m.get('tests_dropped_today'), 0, 3),
        'status': 'completed' if session.get('status') == 'open' else session.get('status'),
        'completed_at': datetime.now(timezone.utc).isoformat(),
    }
    if session.get('mode') == 'followup':
        update['followup'] = {'words': words_quizzed, 'first_try_correct': update['first_try_correct'],
                              'first_try_total': update['first_try_total']}
    marked_known = _sense_list(m.get('marked_known_sense_ids'), allowed)
    if marked_known:
        update['marked_known_senses'] = marked_known
    try:
        db.table('prestudy_sessions').update(update).eq('id', session['id']).eq('user_id', user_id).execute()
    except Exception as first_error:
        # marked_known_senses needs migrations/prestudy_self_report_known.sql; without it
        # the whole row would be refused, so the record is kept without that field.
        error = first_error
        if marked_known:
            update.pop('marked_known_senses', None)
            try:
                db.table('prestudy_sessions').update(update).eq('id', session['id']).eq('user_id', user_id).execute()
                error = None
            except Exception as retry_error:
                error = retry_error
        if error is not None:
            logger.warning("prestudy session complete failed: %s", error)
    credited = False
    if update['active_seconds'] > 0:
        try:
            from services.study_time import credit_study_time
            credited = credit_study_time(db, user_id, session['language_id'], 'prestudy',
                                         update['active_seconds'], 'prestudy_sessions', session['id'])
        except Exception as e:
            logger.warning("prestudy minutes not credited: %s", e)
    n_follow = add_followups(db, user_id, int(session['language_id']), session['id'], followup_reasons)
    return {'session_id': session['id'], 'credited': credited, 'followups': n_follow,
            'next_day_review_senses': next_day}


def find_prestudy_for_attempt(db, user_id: str, test_id: str, now: Optional[datetime] = None):
    """The completed, unspent prime session for this test in the last 6 hours.

    Returns (session_id | None, verifiable). ``verifiable`` is False when the
    table does not exist yet, so the caller may fall back to the client flag.
    """
    now = now or datetime.now(timezone.utc)
    since = (now - timedelta(hours=PRESTUDY_WINDOW_HOURS)).isoformat()
    try:
        rows = db.table('prestudy_sessions').select('id, status, mode, completed_at') \
            .eq('user_id', user_id).eq('test_id', test_id).eq('mode', 'prime').eq('status', 'completed') \
            .gte('completed_at', since).order('completed_at', desc=True).limit(1).execute().data or []
    except Exception as e:
        if is_missing_relation_error(e):
            return None, False
        logger.warning("prestudy verification failed: %s", e)
        return None, True
    return (rows[0]['id'] if rows else None), True


def consume_session(db, session_id: str, attempt_id: Optional[str]) -> None:
    try:
        db.table('prestudy_sessions').update({
            'status': 'consumed', 'attempt_id': attempt_id,
            'consumed_at': datetime.now(timezone.utc).isoformat(),
        }).eq('id', session_id).execute()
    except Exception as e:
        logger.warning("prestudy session %s not marked consumed: %s", session_id, e)


# ---------------------------------------------------------------------------
# Post-test follow-up and Produce
# ---------------------------------------------------------------------------

#: Mean reference tightness a Produce window needs, per test language
#: (wiki/evaluations/sentence-refs-pilot-2026-10-30.md: ja 0.65, zh 0.70, en 0.60).
PRODUCE_TIGHTNESS_FLOOR = {1: 0.70, 2: 0.60, 3: 0.65}
_USABLE_VERDICTS = ('pass', 'rewritten')


def wrong_question_senses(db, user_id: str, test_id: str) -> tuple[Optional[str], list[int]]:
    """Senses behind the questions answered wrong on the learner's latest
    attempt at this test: (attempt_id, sense ids in question order)."""
    att = db.table('test_attempts').select('id').eq('user_id', user_id).eq('test_id', test_id) \
        .order('created_at', desc=True).limit(1).execute().data or []
    if not att:
        return None, []
    attempt_id = att[0]['id']
    qar = db.table('question_attempt_results').select('question_id, is_correct') \
        .eq('attempt_id', attempt_id).eq('user_id', user_id).execute().data or []
    wrong_q = [r['question_id'] for r in qar if r.get('is_correct') is False]
    if not wrong_q:
        return attempt_id, []
    qs = db.table('questions').select('id, sense_ids').in_('id', wrong_q).execute().data or []
    out: list[int] = []
    for q in qs:
        for s in q.get('sense_ids') or []:
            if s and int(s) not in out:
                out.append(int(s))
    return attempt_id, out


def latest_prime_session(db, user_id: str, test_id: str, hours: int = 24) -> Optional[dict]:
    since = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
    try:
        rows = db.table('prestudy_sessions').select('id, words_quizzed, produce, status, language_id') \
            .eq('user_id', user_id).eq('test_id', test_id).eq('mode', 'prime') \
            .in_('status', ['completed', 'consumed']).gte('started_at', since) \
            .order('started_at', desc=True).limit(1).execute().data or []
    except Exception as e:
        logger.info("prime session lookup skipped: %s", e)
        return None
    return rows[0] if rows else None


def primed_missed(prime_words, followup_answers: list[dict], allowed: set[int]) -> dict[int, str]:
    """Primed in Study and still behind a wrong question -> next-day review."""
    primed = {int(s) for s in (prime_words or [])}
    out: dict[int, str] = {}
    for a in followup_answers or []:
        try:
            sid = int(a.get('sense_id'))
        except (TypeError, ValueError):
            continue
        if sid in primed and sid in allowed:
            out[sid] = 'primed_missed_in_test'
    return out


def choose_produce_window(db, test: dict, l1_language_id: int, primed: list[int],
                          wrong: list[int]) -> Optional[tuple[int, int]]:
    """The two-sentence window with the most primed senses (then wrong-question
    senses, then shorter) whose references all exist in ``l1_language_id``,
    clear the language's tightness floor and stay within the language's
    character cap."""
    from services.dual_translation.passage_builder import max_window_chars, select_window_for_primed
    from services.dual_translation.sentence_refs import LANG_CODE
    from services.dual_translation.sentence_refs import FLOOR_OVERRIDE_REVIEWS
    rows = db.table('test_sentences').select('id, idx, l2_text, token_start, token_end, transcript_hash') \
        .eq('test_id', test['id']).order('idx').execute().data or []
    # Rows built from an older transcript cannot be opened (the passage route
    # answers 409 SENTENCES_STALE), so they never make a window eligible. They
    # stay in the list (as do placeholders for missing indices): the window
    # chooser walks list positions, so dropping a row would let a window
    # straddle it and name a range the passage route then refuses.
    stored_hash = test.get('transcript_hash')
    fresh = [r for r in rows if not stored_hash or r.get('transcript_hash') == stored_hash]
    if not fresh:
        return None
    present = {int(r['idx']) for r in rows}
    rows = sorted(rows + [{'id': None, 'idx': i, 'l2_text': ''}
                          for i in range(min(present), max(present) + 1) if i not in present],
                  key=lambda r: int(r['idx']))
    by_id = {r['id']: r for r in fresh}
    refs = read_chunks(lambda part: db.table('test_sentence_references')
                       .select('sentence_id, tightness, review_verdict, faithful_reviews')
                       .in_('sentence_id', part).eq('l1_language_id', int(l1_language_id)).eq('is_active', True)
                       .in_('review_verdict', list(_USABLE_VERDICTS)).execute().data, list(by_id))
    refs_ok, tight, agreed = set(), {}, set()
    for r in refs:
        row = by_id.get(r['sentence_id'])
        if not row:
            continue
        refs_ok.add(int(row['idx']))
        if r.get('tightness') is not None:
            tight[int(row['idx'])] = float(r['tightness'])
        if (r.get('faithful_reviews') or 0) >= FLOOR_OVERRIDE_REVIEWS:
            agreed.add(int(row['idx']))
    floor = PRODUCE_TIGHTNESS_FLOOR.get(int(test['language_id']), 0.6)
    return select_window_for_primed(rows, primed, wrong, refs_ok, tight, floor,
                                    token_map=test.get('vocab_token_map'), agreed=frozenset(agreed),
                                    max_chars=max_window_chars(LANG_CODE.get(int(test['language_id']))))


def resolve_produce_l1(test_language_id, preferred) -> Optional[int]:
    """The reference language Produce uses: the learner's definition language
    (English when unset), never the test's own language (then English, or
    nothing for an English test)."""
    try:
        l1 = int(preferred or 2)
    except (TypeError, ValueError):
        l1 = 2
    if l1 == int(test_language_id or 0):
        return 2 if int(test_language_id) != 2 else None
    return l1


def produce_available(db, test: dict, l1_language_id: Optional[int]) -> bool:
    """Can Produce open a passage on this test in ``l1_language_id``?

    The same rule as POST /api/tests/<id>/prestudy/produce: a window exists
    (choose_produce_window). Window eligibility does not depend on the primed
    or wrong-question senses (they only rank eligible windows), so asking with
    none answers for every learner. The attempt requirement is not checked:
    callers show this only where an attempt exists or is about to. Never
    raises; False on any read failure, so nothing is offered that may fail.
    """
    if not l1_language_id or not test or not test.get('id'):
        return False
    try:
        return choose_produce_window(db, test, int(l1_language_id), [], []) is not None
    except Exception as e:
        logger.info("produce availability unknown for %s: %s", test.get('id'), e)
        return False


def record_produce(db, user_id: str, test_id: str, language_id: int, submission_id,
                   target_rows: list[dict]) -> int:
    """After a Produce grade: store the result on the prime session and send
    omitted primed words to next-day review. Never raises."""
    try:
        rows = [r for r in (target_rows or []) if r.get('sense_id')]
        if not rows:
            return 0
        omitted = {int(r['sense_id']): 'omitted_in_produce' for r in rows if r.get('status') == 'omitted'}
        session = latest_prime_session(db, user_id, test_id)
        if session:
            try:
                db.table('prestudy_sessions').update({'produce': {
                    'submission_id': submission_id,
                    'produced': sum(1 for r in rows if r.get('status') == 'produced'),
                    'variant': sum(1 for r in rows if r.get('status') == 'variant'),
                    'omitted': len(omitted),
                    'senses': [int(r['sense_id']) for r in rows],
                }}).eq('id', session['id']).eq('user_id', user_id).execute()
            except Exception as e:
                logger.info("produce result not stored: %s", e)
        return add_followups(db, user_id, language_id, session['id'] if session else None, omitted)
    except Exception as e:
        logger.warning("record_produce failed (non-fatal): %s", e)
        return 0


# ---------------------------------------------------------------------------
# Next-day review: served inside the Maintenance practice pool
# ---------------------------------------------------------------------------

def due_followup_senses(db, user_id: str, language_id: int, today_iso: str, limit: int = 10) -> list[int]:
    """Senses whose prestudy next-day review is due and not yet done."""
    try:
        rows = db.table('prestudy_followups').select('sense_id') \
            .eq('user_id', user_id).eq('language_id', int(language_id)) \
            .lte('due_date', today_iso).is_('completed_at', 'null') \
            .order('due_date').limit(limit).execute().data or []
    except Exception as e:
        if not is_missing_relation_error(e):
            logger.warning("prestudy followups lookup failed: %s", e)
        return []
    out: list[int] = []
    for r in rows:
        if r['sense_id'] not in out:
            out.append(int(r['sense_id']))
    return out


def mark_followups(db, user_id: str, sense_ids: list[int], field: str = 'served_at') -> None:
    if not sense_ids or field not in ('served_at', 'completed_at'):
        return
    try:
        q = db.table('prestudy_followups').update({field: datetime.now(timezone.utc).isoformat()}) \
            .eq('user_id', user_id).in_('sense_id', [int(s) for s in sense_ids]).is_('completed_at', 'null')
        if field == 'served_at':
            q = q.is_('served_at', 'null')
        q.execute()
    except Exception as e:
        logger.info("prestudy followups not marked %s: %s", field, e)


# ---------------------------------------------------------------------------
# Daily session planning (Triggers; Time, shown honestly)
# ---------------------------------------------------------------------------

AUTO_THRESHOLD = 0.25          # unknown share above which a new test gets a full prestudy block
LIGHT_THRESHOLD = 0.05         # 5-25%: light prime (three words)
PRESTUDY_TEST_TYPES = ('reading', 'listening')
PRESTUDY_MODES = ('auto', 'ask', 'off')
#: p_known below which a key word counts as new ("N% of key words new to you").
UNKNOWN_MAX_P = 0.5


def plan_mode_for_share(share: float) -> str:
    return 'full' if share > AUTO_THRESHOLD else ('light' if share >= LIGHT_THRESHOLD else 'none')


def _p_known_fn(knowledge: dict, freq: dict, ability: float):
    """p(sense): the learner's BKT row, else the zipf prior on frequency."""
    def p(sid: int) -> float:
        k = knowledge.get(str(sid))
        return float(k['p']) if k else prior_p_known(freq.get(int(sid)), ability)
    return p


def share_plan(sense_ids, p_of) -> dict:
    """The one definition of a test's "share of key words that are new":
    the test's linked senses (``tests.vocab_sense_ids``, deduplicated) with
    p_known < 0.5, over all of them. Used by the daily session's prestudy card
    (plan_for_tests) and the prestudy page (build_prestudy_payload)."""
    ids = sorted({int(s) for s in (sense_ids or []) if s})
    unknown = [s for s in ids if p_of(s) < UNKNOWN_MAX_P]
    share = len(unknown) / len(ids) if ids else 0.0
    return {'unknown_share': round(share, 3), 'unknown': len(unknown), 'n': len(ids),
            'plan_mode': plan_mode_for_share(share)}
MAX_EST_MINUTES = 30


def estimate_minutes(unknown: int, with_exercises: int, plan_mode: str) -> int:
    """Study-first estimate: ~5 exposures x 8 s per drilled word, two ladder
    exercises x 20 s where the word has them, the readiness check and a
    minute of preview. Same formula as static/js/prestudy/prestudy.js."""
    if plan_mode == 'light':
        return max(1, round(unknown * 2 * 8 / 60))
    k = unknown
    ex = min(k, with_exercises)
    return int(min(MAX_EST_MINUTES, max(2, round((60 + k * 5 * 8 + ex * 2 * 20 + 5 * 8) / 60))))


#: Fewest words a daily-session block drills (when the test has that many to drill).
MIN_BLOCK_WORDS = 3


def words_for_block(unknown: int, with_exercises: int, plan_mode: str, max_minutes: float) -> int:
    """How many words a daily-session block drills: as many as fit in ``max_minutes``, the time the
    test itself takes, so preparing a short clip never takes longer than a long one (ADR-093)."""
    k = min(unknown, MIN_BLOCK_WORDS)
    while k < unknown and estimate_minutes(k + 1, min(k + 1, with_exercises), plan_mode) <= max_minutes:
        k += 1
    return k


def get_prestudy_mode(db, user_id: str, language_id: int) -> str:
    try:
        from services.day_boundary import plan_row
        row = plan_row(db, user_id, language_id)
        mode = (row.get('prestudy_mode') if row else None) or 'auto'
        return mode if mode in PRESTUDY_MODES else 'auto'
    except Exception as e:
        logger.info("prestudy_mode not readable (%s); using auto", e)
        return 'auto'


def plan_for_tests(db, user_id: str, language_id: int, tests: list[dict]) -> dict[str, dict]:
    """Unknown share and study estimate per reading/listening test.

    ``tests`` are daily-load test dicts (id, test_type, slot_type, is_completed).
    Returns {test_id: {unknown_share, unknown, n, plan_mode, words, minutes_est}} for
    tests that have linked senses, from one call for the whole day. ``words`` is how
    many the daily-session block drills and ``minutes_est`` what those take.
    """
    wanted = [t for t in tests if t.get('test_type') in PRESTUDY_TEST_TYPES and t.get('id')]
    if not wanted:
        return {}
    # One round trip for everything the plan reads (ADR-043 option B). When it
    # fails the day is shown without prestudy figures.
    from services.optional_rpc import call_bundle
    bundle = call_bundle(db, 'prestudy_plan_inputs', {
        'p_user_id': user_id, 'p_language_id': language_id,
        'p_test_ids': [t['id'] for t in wanted],
    })
    if bundle is None:
        return {}
    senses_by_test = {r['id']: sorted({int(s) for s in (r.get('vocab_sense_ids') or []) if s})
                      for r in (bundle.get('tests') or [])}
    all_ids = sorted({s for ids in senses_by_test.values() for s in ids})
    if not all_ids:
        return {}
    knowledge = {str(k['sense_id']): {'p': float(k['p_known']), 'status': k.get('status'),
                                      'n': k.get('evidence_count') or 0, 'tested': bool(k.get('tested', True))}
                 for k in (bundle.get('knowledge') or [])}
    freq: dict[int, Optional[float]] = {int(r['id']): r.get('frequency_rank')
                                        for r in (bundle.get('freq') or [])}
    raw_ability = bundle.get('ability_zipf')
    ability = (float(raw_ability) if raw_ability is not None
               else _unmeasured_ability(language_id, bundle.get('stated_level')))
    _rate_untested(knowledge, freq, ability)
    with_exercises = {int(s) for s in (bundle.get('with_exercises') or [])}

    p = _p_known_fn(knowledge, freq, ability)
    # The page's drill rule (drill_sense_ids); every linked sense counts here (no
    # senses map is loaded for the plan, so a sense without frequency gets the 0.3 prior).
    described = {str(s): {'freq': freq.get(s)} for s in all_ids}
    drill_by_test = {tid: drill_sense_ids(ids, described, knowledge, ability)
                     for tid, ids in senses_by_test.items()}
    top = sorted({s for d in drill_by_test.values() for s in d})
    have_ex = with_exercises & set(top)
    from services.study_plan_service import _test_time_estimate
    by_id = {t['id']: t for t in wanted}
    plans: dict[str, dict] = {}
    for tid, ids in senses_by_test.items():
        if not ids:
            continue
        plan = share_plan(ids, p)
        drill = drill_by_test[tid]
        ex = sum(1 for s in drill if s in have_ex)
        # A retry always gets the full block.
        mode = 'full' if by_id[tid].get('slot_type') == 'retry' else plan['plan_mode']
        plan['words'] = words_for_block(
            len(drill), ex, mode, _test_time_estimate(by_id[tid]['test_type'], db))
        plan['minutes_est'] = estimate_minutes(plan['words'], min(plan['words'], ex), mode)
        plans[tid] = plan
    return plans
