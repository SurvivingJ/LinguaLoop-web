"""The level-test SQL (migrations/calibration_level_test.sql, calibration_level_evidence.sql and its
backfill) on a throwaway Postgres.

Loads a cut-down base schema (tests/sql/fixtures/calibration_level_base.sql), the real placement
migrations the level test builds on, and the level-test migration, then plays a small level of
Chinese words: one with both questions, one with no definition in the reader's language (reading
only), and one with a definition but no reading question (meaning only). Skipped without Postgres.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from tests._temp_postgres import temp_postgres

ROOT = Path(__file__).resolve().parent.parent
MIGRATIONS = ROOT / 'migrations'
FIXTURES = ROOT / 'tests' / 'sql' / 'fixtures'

USER = '11111111-1111-1111-1111-111111111111'
OTHER = '22222222-2222-2222-2222-222222222222'
BOTH, READING_ONLY, MEANING_ONLY = 1, 2, 3          # vocab ids of the level under test
LEVEL = [BOTH, READING_ONLY, MEANING_ONLY]


def _function(file: str, name: str) -> str:
    """One CREATE FUNCTION statement of a migration, verbatim."""
    src = (MIGRATIONS / file).read_text(encoding='utf-8')
    found = re.search(rf'CREATE OR REPLACE FUNCTION public\.{name}\(.*?AS (\$\w*\$).*?\1;', src, re.S)
    assert found, f'{name} not found in {file}'
    return found.group(0)


def _bkt(name: str) -> str:
    """One function of the knowledge model, from the file that still defines it."""
    src = (MIGRATIONS / 'bkt_vocabulary_tracking.sql').read_text(encoding='utf-8')
    return re.search(rf'CREATE OR REPLACE FUNCTION {name}\(.*?\$\$ LANGUAGE plpgsql IMMUTABLE;', src, re.S).group(0)


def _seed() -> str:
    """Words 1-3 are the level; words 10-15 are foils for meanings and readings."""
    words = {1: ('学校', 'xué xiào'), 2: ('昨天', 'zuó tiān'), 3: ('您们', None),
             10: ('老师', 'lǎo shī'), 11: ('水果', 'shuǐ guǒ'), 12: ('晚饭', 'wǎn fàn'),
             13: ('商店', 'shāng diàn'), 14: ('医院', 'yī yuàn'), 15: ('米饭', 'mǐ fàn')}
    english = {1: 'school', 3: 'you (plural)', 10: 'teacher', 11: 'fruit', 12: 'dinner',
               13: 'shop', 14: 'hospital', 15: 'rice'}
    sql = []
    for v, (lemma, pinyin) in words.items():
        sql.append(f"INSERT INTO dim_vocabulary VALUES ({v}, 1, '{lemma}', {5.5 - v / 100});")
        pron = f"'{pinyin}'" if pinyin else 'NULL'
        sql.append(f"INSERT INTO dim_word_senses (id, vocab_id, definition_language_id, definition, pronunciation) "
                   f"VALUES ({100 + v}, {v}, 1, '中文释义{v}', {pron});")
        sql.append(f"INSERT INTO calibration_anchor_pool VALUES (1, 1, {100 + v}, {v}, '{lemma}', '中文释义{v}', {pron}, "
                   f"{5.5 - v / 100}, 6, true, {'true' if pinyin else 'false'});")
        if v in english:
            sql.append(f"INSERT INTO dim_word_senses (id, vocab_id, definition_language_id, definition) "
                       f"VALUES ({200 + v}, {v}, 2, '{english[v]}');")
            sql.append(f"INSERT INTO calibration_anchor_pool VALUES (1, 2, {200 + v}, {v}, '{lemma}', '{english[v]}', NULL, "
                       f"{5.5 - v / 100}, 6, true, false);")
    for v in LEVEL:
        if v in english:
            sql.append(f"INSERT INTO calibration_distractor_cache VALUES ({200 + v}, 'definition', "
                       f"'{{210,211,212,213}}', NULL, '{{1,1,1,1}}');")
        if words[v][1]:
            sql.append(f"INSERT INTO calibration_distractor_cache VALUES ({100 + v}, 'pronunciation', "
                       f"'{{110,111,112,113,114,115}}', NULL, '{{1,1,1,1,1,1}}');")
    return '\n'.join(sql)


@pytest.fixture(scope='module')
def pg():
    with temp_postgres('level-pg-') as server:
        server.query('\n'.join([
            (FIXTURES / 'calibration_level_base.sql').read_text(encoding='utf-8'),
            _function('calibration_pronunciation_mode.sql', 'calibration_display_pronunciation'),
            _function('calibration_sessions_and_ability.sql', 'calibration_zipf_band'),
            _function('calibration_distractor_cache_packed.sql', 'calibration_cached_options'),
            (FIXTURES / 'calibration_zh_tone_variants_stub.sql').read_text(encoding='utf-8'),
            *(_bkt(name) for name in ('bkt_update', 'bkt_status')),
            _function('phase7_bkt_improvements.sql', 'bkt_update_word_test'),
            _function('bkt_word_test_batch.sql', 'update_vocabulary_from_word_tests_batch'),
        ]))
        for name in ('calibration_placement.sql', 'calibration_placement_rpcs.sql', 'calibration_level_test.sql',
                     'calibration_level_evidence.sql'):
            server.query((MIGRATIONS / name).read_text(encoding='utf-8'))
        server.query(_seed())
        yield server


@pytest.fixture
def db(pg):
    pg.query('TRUNCATE calibration_sessions CASCADE; TRUNCATE user_vocabulary_knowledge;')
    return pg


def _json(db, sql):
    return json.loads(db.query(sql).strip())


def _session(db, user=USER, definition=2, mode='level') -> str:
    return db.query(f"INSERT INTO calibration_sessions (user_id, word_language_id, definition_language_id, mode) "
                    f"VALUES ('{user}', 1, {definition}, '{mode}') RETURNING id;").strip()


def _next(db, sid, ids=LEVEL, since=None, user=USER):
    arr = ','.join(map(str, ids))
    when = f"'{since}'" if since else 'NULL'
    return _json(db, f"SELECT calibration_level_next('{user}', '{sid}', ARRAY[{arr}], {when});")


def _answer(db, sid, item, right=True, idk=False):
    key = int(db.query(f"SELECT key_position FROM calibration_responses WHERE id = {item['response_id']};"))
    position = 'NULL' if idk else str(key if right else (key + 1) % 4)
    return _json(db, f"SELECT calibration_level_answer('{USER}', '{sid}', {item['response_id']}, "
                     f"{position}::smallint, 900);")


def _play(db, sid, ids=LEVEL, right=lambda vocab, kind: True, since=None):
    """Answer every question until the level is exhausted; returns [(vocab_id, kind)]."""
    asked = []
    out = _next(db, sid, ids, since)
    for _ in range(40):
        if out.get('exhausted'):
            return asked
        item = out['item']
        asked.append((item['vocab_id'], item['kind']))
        result = _answer(db, sid, item, right(item['vocab_id'], item['kind']))
        out = {'item': result['next_item']} if result['next_item'] else _next(db, sid, ids, since)
    raise AssertionError(f'the level never ended: {asked}')


def _summary(db, definition=2, user=USER):
    return _json(db, f"SELECT calibration_level_summary('{user}', 1::smallint, {definition}::smallint, "
                     f"ARRAY[1,2,3], ARRAY[1,1,1]::smallint[]);")[0]


def _evidence(db):
    """[(sense, right?)] of the words with a direct check on record."""
    out = db.query('SELECT sense_id, word_test_correct > 0 FROM user_vocabulary_knowledge '
                   'WHERE word_test_correct + word_test_wrong > 0 ORDER BY sense_id;').split()
    return [(int(r.split('|')[0]), r.split('|')[1] == 't') for r in out]


def _row(db, sense):
    """(p_known, status, evidence, right checks, wrong checks) of a sense, or None."""
    out = db.query('SELECT p_known, status, evidence_count, word_test_correct, word_test_wrong '
                   f"FROM user_vocabulary_knowledge WHERE sense_id = {sense} AND user_id = '{USER}';").strip()
    if not out:
        return None
    p, status, *counts = out.split('|')
    return (float(p), status, *map(int, counts))


def _zipf(db, vocab, zipf):
    db.query(f'UPDATE dim_vocabulary SET frequency_rank = {zipf} WHERE id = {vocab};')


def test_every_word_is_asked_every_question_it_can_be(db):
    sid = _session(db)
    asked = _play(db, sid)
    assert sorted(asked) == [(BOTH, 'meaning'), (BOTH, 'reading'), (READING_ONLY, 'reading'),
                             (MEANING_ONLY, 'meaning')]
    # a word's reading follows its meaning with nothing between
    i = asked.index((BOTH, 'meaning'))
    assert asked[i + 1] == (BOTH, 'reading')
    s = _summary(db)
    assert (s['words'], s['m_can'], s['m_asked'], s['m_right']) == (3, 2, 2, 2)
    assert (s['r_can'], s['r_asked'], s['r_right']) == (2, 2, 2)
    assert (s['both'], s['tested'], s['left'], s['missed'], s['none']) == (1, 3, 0, 0, 0)
    # meaning+reading right and meaning-only right are direct checks; reading only writes nothing
    assert sorted(_evidence(db)) == [(201, True), (203, True)]


def test_meaning_right_reading_wrong_writes_no_evidence_and_is_missed(db):
    sid = _session(db)
    _play(db, sid, right=lambda v, k: not (v == BOTH and k == 'reading'))
    s = _summary(db)
    assert (s['m_right'], s['r_right'], s['both'], s['missed']) == (2, 1, 0, 1)
    assert (201, True) not in _evidence(db) and (201, False) not in _evidence(db)
    missed = _json(db, f"SELECT calibration_level_missed('{USER}', 1::smallint, 2::smallint, ARRAY[1,2,3]);")
    assert missed == {'total': 1, 'rows': [{'vocab_id': BOTH, 'meaning': True, 'reading': False}]}


def test_no_reveal_until_the_word_is_complete(db):
    sid = _session(db)
    item = _next(db, sid, [BOTH])['item']
    first = _answer(db, sid, item, right=False)
    assert first['reveal'] is None and first['next_item']['kind'] == 'reading'
    second = _answer(db, sid, first['next_item'])
    assert second['reveal']['meaning'] == 'school' and second['reveal']['reading'] == 'xué xiào'
    assert _evidence(db) == [(201, False)]


def test_a_payload_never_carries_the_key(db):
    sid = _session(db)
    item = _next(db, sid, [BOTH])['item']
    assert set(item) == {'response_id', 'vocab_id', 'lemma', 'band', 'kind', 'probe_kind', 'options', 'idk_allowed'}
    assert len(item['options']) == 4


def test_pending_question_is_resent_and_dropped_when_the_level_changes(db):
    sid = _session(db)
    item = _next(db, sid, [BOTH])['item']
    again = _next(db, sid, [BOTH])['item']
    assert again['response_id'] == item['response_id'] and again['resent'] is True
    other = _next(db, sid, [MEANING_ONLY])['item']
    assert other['vocab_id'] == MEANING_ONLY
    assert db.query('SELECT count(*) FROM calibration_responses;').strip() == '1'


def test_leaving_between_the_two_questions_keeps_the_pair(db):
    sid = _session(db)
    item = _next(db, sid, [BOTH])['item']
    _answer(db, sid, item)                                   # reading now pending
    _next(db, sid, [MEANING_ONLY])                           # ... and dropped by a level change
    back = _next(db, sid, [BOTH])['item']
    assert back['kind'] == 'reading'
    _answer(db, sid, back)
    assert _evidence(db) == [(201, True)]


def test_second_round_asks_only_the_missed_words_again_once(db):
    sid = _session(db)
    _play(db, sid, right=lambda v, k: v != BOTH)
    since = db.query('SELECT clock_timestamp();').strip()
    assert sorted(_play(db, sid, since=since)) == [(BOTH, 'meaning'), (BOTH, 'reading')]
    s = _summary(db)
    assert (s['missed'], s['both'], s['m_right'], s['m_asked']) == (0, 1, 2, 2)


def test_an_unbuildable_question_is_remembered_and_not_counted(db):
    db.query("UPDATE calibration_distractor_cache SET sense_ids = '{210}', freq_tiers = '{1}' "
             "WHERE anchor_sense_id = 203;")
    try:
        sid = _session(db)
        asked = _play(db, sid)
        assert (MEANING_ONLY, 'meaning') not in asked
        s = _summary(db)
        assert (s['m_can'], s['left'], s['none']) == (1, 0, 1)
    finally:
        db.query("UPDATE calibration_distractor_cache SET sense_ids = '{210,211,212,213}', "
                 "freq_tiers = '{1,1,1,1}' WHERE anchor_sense_id = 203;")


def test_another_learners_session_is_refused(db):
    sid = _session(db)
    out = db.query(f"SELECT calibration_level_next('{OTHER}', '{sid}', ARRAY[1]);", check=False)
    assert out.returncode != 0 and 'level session not found' in out.stderr


def test_the_ledger_gives_practice_the_latest_outcome_of_each_word(db):
    sid = _session(db)
    _play(db, sid, right=lambda v, k: not (v == MEANING_ONLY or (v == READING_ONLY and k == 'reading')))
    ledger = lambda: _json(db, f"SELECT calibration_level_ledger('{USER}', 1::smallint, "  # noqa: E731
                               f"now() - interval '1 day');")
    out = ledger()
    assert (set(out['a2']), set(out['a2r']), set(out['ok'])) == ({'3'}, {'2'}, {'1'})
    since = db.query('SELECT clock_timestamp();').strip()
    _play(db, sid, since=since)                             # the second round: both now right
    out = ledger()
    assert (out['a2'], out['a2r'], set(out['ok'])) == ({}, {}, {'1', '2', '3'})


def test_level_answers_do_not_hide_words_from_the_placement(db):
    sid = _session(db)
    _play(db, sid)
    plc = _session(db, mode='placement')
    seen = db.query(f"SELECT vocab_id FROM calibration_placement_candidates('{USER}', '{plc}', 1::smallint, "
                    f"2::smallint, NULL::smallint, 180) WHERE vocab_id IN (1, 3) ORDER BY 1;").split()
    assert seen == ['1', '3']


def test_one_level_session_per_learner_and_language_pair(db):
    _session(db)
    out = db.query(f"INSERT INTO calibration_sessions (user_id, word_language_id, definition_language_id, mode) "
                   f"VALUES ('{USER}', 1, 2, 'level');", check=False)
    assert out.returncode != 0 and 'uq_calibration_sessions_level' in out.stderr


# ------------------------------------------------ evidence (calibration_level_evidence.sql)

@pytest.mark.parametrize('zipf, p', [(2.5, 0.75), (3.5, 0.75), (4.5, 0.75), (5.5, 0.8821), (6.5, 0.9576)])
def test_a_right_word_reaches_the_known_line_however_rare(db, zipf, p):
    _zipf(db, BOTH, zipf)
    try:
        _play(db, _session(db), [BOTH])
        assert _row(db, 201) == (pytest.approx(p, abs=1e-3), 'known' if p >= 0.9 else 'probably_known', 1, 1, 0)
    finally:
        _zipf(db, BOTH, 5.49)


@pytest.mark.parametrize('zipf, p', [(2.5, 0.20), (4.5, 0.35), (6.5, 0.45)])
def test_a_half_right_word_is_seen_and_no_more(db, zipf, p):
    _zipf(db, BOTH, zipf)
    try:
        _play(db, _session(db), [BOTH, READING_ONLY], right=lambda v, k: not (v == BOTH and k == 'reading'))
        assert _row(db, 201) == (p, 'encountered', 0, 0, 0)          # meaning right, reading wrong
        assert _row(db, 102)[1:] == ('encountered', 0, 0, 0)         # only a reading to ask, and right
    finally:
        _zipf(db, BOTH, 5.49)


def test_a_reading_only_word_answered_wrong_writes_nothing(db):
    _play(db, _session(db), [READING_ONLY], right=lambda v, k: False)
    assert _row(db, 102) is None


def test_half_right_leaves_a_word_that_already_has_a_row(db):
    # The row is on the other definition of the same meaning: a newer one would outrank it.
    db.query("INSERT INTO user_vocabulary_knowledge (user_id, sense_id, language_id, p_known, status, evidence_count, "
             f"word_test_correct) VALUES ('{USER}', 101, 1, 0.9, 'known', 2, 2);")
    _play(db, _session(db), [BOTH], right=lambda v, k: k == 'meaning')
    assert _row(db, 201) is None and _row(db, 101) == (0.9, 'known', 2, 2, 0)


@pytest.mark.parametrize('before', [0.02, 0.05, 0.3, 0.75, 0.98])
def test_a_wrong_word_never_goes_up_and_loses_the_rating(db, before):
    db.query("INSERT INTO user_vocabulary_knowledge (user_id, sense_id, language_id, p_known, status, evidence_count, "
             f"word_test_correct) VALUES ('{USER}', 201, 1, {before}, bkt_status({before}), 1, 1);")
    _play(db, _session(db), [BOTH], right=lambda v, k: k == 'reading')
    p, _, evidence, right, wrong = _row(db, 201)
    assert p <= before and (evidence, right, wrong) == (2, 1, 1)
    if before == 0.75:
        assert p == pytest.approx(0.2083, abs=1e-3)


def test_a_later_wrong_answer_elsewhere_takes_the_word_back_down(db):
    _zipf(db, BOTH, 4.5)
    try:
        _play(db, _session(db), [BOTH])
        assert _row(db, 201)[0] == 0.75
        assert float(db.query('SELECT round(bkt_update_word_test(0.75, false), 4);')) < 0.25
    finally:
        _zipf(db, BOTH, 5.49)


def test_a_missed_word_got_right_in_the_second_round_is_known(db):
    sid = _session(db)
    _play(db, sid, [BOTH], right=lambda v, k: False)
    assert _row(db, 201)[3:] == (0, 1)
    since = db.query('SELECT clock_timestamp();').strip()
    _play(db, sid, [BOTH], since=since)
    p, status, evidence, right, wrong = _row(db, 201)
    assert (p, status, evidence, right, wrong) == (0.75, 'probably_known', 2, 1, 0)


def test_only_level_misses_since_the_last_right_answer_are_taken_back(db):
    sid = _session(db)
    turns = [lambda v, k: False, lambda v, k: k == 'meaning', lambda v, k: False, lambda v, k: True]
    db.query("INSERT INTO user_vocabulary_knowledge (user_id, sense_id, language_id, p_known, status, evidence_count, "
             f"word_test_wrong) VALUES ('{USER}', 201, 1, 0.3, 'encountered', 2, 2);")      # two misses in practice
    _play(db, sid, [BOTH], right=turns[0])
    for turn in turns[1:]:
        since = db.query('SELECT clock_timestamp();').strip()
        _play(db, sid, [BOTH], right=turn, since=since)
    assert _row(db, 201)[3:] == (1, 2)          # wrong, half right, wrong, right: practice misses stay


def test_a_word_the_learner_marked_unknown_stays_marked(db):
    db.query("INSERT INTO user_vocabulary_knowledge (user_id, sense_id, language_id, p_known, status) "
             f"VALUES ('{USER}', 201, 1, 0.1, 'user_marked_unknown');")
    _play(db, _session(db), [BOTH])
    assert _row(db, 201)[1] == 'user_marked_unknown'


def _run(db, name, check=True):
    return db.query((MIGRATIONS / name).read_text(encoding='utf-8'), check=check)


def _dump(db):
    return db.query('SELECT user_id, sense_id, language_id, p_known, status, evidence_count, word_test_correct, '
                    'word_test_wrong, last_evidence_at, updated_at FROM user_vocabulary_knowledge ORDER BY 1, 2;')


def test_backfill_gives_old_answers_the_new_rating_and_can_be_undone(db):
    """Play a level under the old rules, then run dry run, backfill (twice) and undo."""
    _run(db, 'calibration_level_evidence_rollback.sql')
    _zipf(db, MEANING_ONLY, 4.5)
    try:
        _play(db, _session(db), right=lambda v, k: not (v == BOTH and k == 'reading'))
        before = _dump(db)
        assert _row(db, 203) == (pytest.approx(0.6881, abs=1e-3), 'learning', 1, 1, 0)
        assert _row(db, 201) is None and _row(db, 102) is None
        counts = sorted(tuple(r.split('|')[2:5]) for r in _run(db, 'calibration_level_evidence_backfill_dry_run.sql').split())
        assert counts == [('partial', 'added', '2'), ('right', 'raised', '1')] and _dump(db) == before

        _run(db, 'calibration_level_evidence_backfill.sql')
        after = _dump(db)
        assert _row(db, 203) == (0.75, 'probably_known', 1, 1, 0)
        assert _row(db, 201)[1:] == _row(db, 102)[1:] == ('encountered', 0, 0, 0)
        # dated when the word was answered, so no study day appears on the day of the backfill
        assert db.query('SELECT count(*) FROM user_vocabulary_knowledge k JOIN calibration_responses r '
                        'ON r.answered_at = k.created_at WHERE k.evidence_count = 0;').strip() == '2'
        _run(db, 'calibration_level_evidence_backfill.sql')
        assert _dump(db) == after

        _run(db, 'calibration_level_evidence_backfill_rollback.sql')
        assert _dump(db) == before
    finally:
        db.query('DROP SCHEMA IF EXISTS backup CASCADE;')
        _zipf(db, MEANING_ONLY, 5.47)
        _run(db, 'calibration_level_evidence.sql')


def test_backfill_leaves_words_with_later_evidence_and_wrong_words_alone(db):
    _run(db, 'calibration_level_evidence_rollback.sql')
    _zipf(db, MEANING_ONLY, 4.5)
    try:
        _play(db, _session(db), [BOTH, MEANING_ONLY], right=lambda v, k: v == MEANING_ONLY)
        db.query('UPDATE user_vocabulary_knowledge SET p_known = 0.3, last_evidence_at = now() WHERE sense_id = 203;')
        before = _dump(db)
        _run(db, 'calibration_level_evidence_backfill.sql')
        assert _dump(db) == before
    finally:
        db.query('DROP SCHEMA IF EXISTS backup CASCADE;')
        _zipf(db, MEANING_ONLY, 5.47)
        _run(db, 'calibration_level_evidence.sql')


def test_undo_keeps_a_word_answered_again_since(db):
    _run(db, 'calibration_level_evidence_rollback.sql')
    _zipf(db, MEANING_ONLY, 4.5)
    try:
        _play(db, _session(db), [MEANING_ONLY])
        _run(db, 'calibration_level_evidence_backfill.sql')
        db.query("UPDATE user_vocabulary_knowledge SET p_known = 0.93, status = 'known', updated_at = clock_timestamp();")
        _run(db, 'calibration_level_evidence_backfill_rollback.sql')
        assert _row(db, 203)[:2] == (0.93, 'known')
    finally:
        db.query('DROP SCHEMA IF EXISTS backup CASCADE;')
        _zipf(db, MEANING_ONLY, 5.47)
        _run(db, 'calibration_level_evidence.sql')


def test_dry_run_selects_what_the_backfill_selects():
    part = lambda name: re.search(r'--<selection>\n(.*?)--</selection>',  # noqa: E731
                                  (MIGRATIONS / name).read_text(encoding='utf-8'), re.S).group(1)
    assert part('calibration_level_evidence_backfill.sql') == part('calibration_level_evidence_backfill_dry_run.sql')


def test_evidence_rollback_restores_the_level_test_file_verbatim():
    body = lambda name: _function(name, 'calibration_level_answer')  # noqa: E731
    assert body('calibration_level_evidence_rollback.sql') == body('calibration_level_test.sql')


def test_rollback_restores_the_placement_only_schema(db):
    sid = _session(db)
    script = (MIGRATIONS / 'calibration_level_test_rollback.sql').read_text(encoding='utf-8')
    refused = db.query(script, check=False)
    assert refused.returncode != 0 and 'level-test sessions exist' in refused.stderr
    db.query(f"DELETE FROM calibration_sessions WHERE id = '{sid}';")
    db.query(script)
    try:
        assert db.query("SELECT to_regprocedure('public.calibration_level_next(uuid,uuid,integer[],timestamptz)');").strip() == ''
    finally:
        for name in ('calibration_level_test.sql', 'calibration_level_evidence.sql'):
            db.query((MIGRATIONS / name).read_text(encoding='utf-8'))
