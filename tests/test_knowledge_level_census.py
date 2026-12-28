"""Level-tested words in the vocabulary estimate (TASK-1401, ADR-096).

The arithmetic, the service wiring, and ``knowledge_level_census`` on a throwaway Postgres.
"""
from __future__ import annotations

import json
import re

import pytest

from services.vocabulary import knowledge_estimate as ke
from tests._temp_postgres import temp_postgres
from tests.test_calibration_level_sql import FIXTURES, MIGRATIONS

FRAME = [1000] * 7
BANDS = [[20, 5, 10]] * 7                      # per band: 20 answers, 5 IDK, 10 right, 5 wrong
NONE = [[0, 0, 0]] * 7


def _measured(census, overlap=NONE):
    return {'census': census, 'overlap': overlap}


def _at(band: int, row):
    return [row if b == band else [0, 0, 0] for b in range(1, 8)]


def test_nothing_measured_changes_nothing():
    plain = ke.estimate_range(BANDS, FRAME)
    for measured in (None, _measured(NONE)):
        assert ke.estimate_range(BANDS, FRAME, measured=measured) == plain
    assert plain['measured'] == 0


def test_measured_words_are_counted_and_the_sample_estimates_the_rest():
    # Band 7: 400 words tested, 388 right, 12 "don't know", none wrong.
    est = ke.estimate_range(BANDS, FRAME, measured=_measured(_at(7, [400, 12, 388])))
    plain = ke.estimate_range(BANDS, FRAME)
    k = 10 / 20 - (5 / 20) / 3
    assert est['measured'] == 400
    assert est['T'] == pytest.approx(plain['T'] - 1000 * k + 388 + 600 * k)
    assert est['SD'] < plain['SD']             # less is left to chance


def test_wrong_picks_among_measured_words_cost_a_third():
    est = ke.estimate_range(BANDS, FRAME, measured=_measured(_at(3, [90, 0, 60])))
    plain = ke.estimate_range(BANDS, FRAME)
    k = 10 / 20 - (5 / 20) / 3
    assert est['T'] == pytest.approx(plain['T'] - 90 * k + (60 - 30 / 3))


def test_sample_answers_on_measured_words_leave_the_sample():
    # 8 of band 7's right answers were on tested words: the rest is estimated from the other 12.
    measured = _measured(_at(7, [100, 0, 100]), _at(7, [8, 0, 8]))
    est = ke.estimate_range(BANDS, FRAME, measured=measured)
    plain = ke.estimate_range(BANDS, FRAME)
    k_all, k_rest = 10 / 20 - (5 / 20) / 3, 2 / 12 - (5 / 12) / 3
    assert est['T'] == pytest.approx(plain['T'] - 1000 * k_all + 100 + 900 * k_rest)


def test_a_range_never_falls_below_the_words_measured_as_known():
    nothing_known = [[20, 20, 0]] * 7
    est = ke.estimate_range(nothing_known, FRAME, measured=_measured(_at(7, [700, 0, 700])))
    assert est['shown'] and est['lo'] >= 700 and est['hi'] >= est['lo']


def test_testing_words_never_takes_an_estimate_away():
    """Every sample answer of a band is on a tested word: the band keeps its whole sample, and
    what is shown still follows the sample's size."""
    measured = _measured(_at(7, [500, 0, 500]), _at(7, [20, 5, 10]))
    assert ke.estimate_range(BANDS, FRAME, measured=measured)['shown']
    thin = [[5, 1, 2]] * 7
    assert not ke.estimate_range(thin, FRAME, measured=_measured(_at(7, [500, 0, 500])))['shown']


def test_group_shares_use_the_measured_words():
    measured = _measured(_at(7, [1000, 0, 1000]))
    share = {g['group']: g for g in ke.group_shares(BANDS, FRAME, headline_eligible=True, measured=measured)}
    assert share['most_common']['share'] == pytest.approx(1.0)
    assert share['most_common']['half_width'] == 0
    plain = ke.group_shares(BANDS, FRAME, headline_eligible=True)
    assert share['common']['share'] == plain[1]['share']


# ---------------------------------------------------------------- SQL

USER = '11111111-1111-1111-1111-111111111111'


def _function() -> str:
    return (MIGRATIONS / 'knowledge_level_census.sql').read_text(encoding='utf-8')


@pytest.fixture(scope='module')
def pg():
    base = (FIXTURES / 'calibration_level_base.sql').read_text(encoding='utf-8')
    with temp_postgres('census-pg-') as server:
        server.query(base)
        server.query('ALTER TABLE calibration_responses ADD item_kind text, ADD instrument text, '
                     'ADD probe_kind text, ADD chosen_position smallint;')
        server.query(_function())
        server.query('\n'.join(
            f"INSERT INTO dim_vocabulary VALUES ({v}, 3, 'w{v}', 5.0);"
            f"INSERT INTO dim_word_senses (id, vocab_id, definition_language_id, definition) VALUES ({v}, {v}, 2, 'd{v}');"
            f"INSERT INTO calibration_anchor_pool VALUES (3, 2, {v}, {v}, 'w{v}', 'd{v}', NULL, 5.0, "
            f"{7 if v <= 5 else 6}, true, false);"
            for v in range(1, 9)))
        yield server


def _session(pg, mode, user=USER):
    return pg.query(f"INSERT INTO calibration_sessions (user_id, word_language_id, definition_language_id, mode) "
                    f"VALUES ('{user}', 3, 2, '{mode}') RETURNING id;").strip()


def _answer(pg, session, word, *, ok, idk=False, kind=None, instrument=None, days_ago=1, user=USER):
    band = 7 if word <= 5 else 6
    position = 'NULL' if idk else '0'
    chosen = 'NULL' if idk else str(word)
    pg.query(f"INSERT INTO calibration_responses (session_id, user_id, anchor_sense_id, anchor_vocab_id, "
             f"zipf_band, is_correct, chosen_position, chosen_sense_id, item_kind, instrument, answered_at) "
             f"VALUES ('{session}', '{user}', {word}, {word}, {band}, {str(ok).lower()}, {position}, {chosen}, "
             f"{f'{chr(39)}{kind}{chr(39)}' if kind else 'NULL'}, "
             f"{f'{chr(39)}{instrument}{chr(39)}' if instrument else 'NULL'}, "
             f"now() - interval '{days_ago} days');")


def _census(pg, instrument='meaning_bare_v1'):
    arg = f"'{instrument}'" if instrument else 'NULL'
    return json.loads(pg.query(f"SELECT coalesce(knowledge_level_census('{USER}', 3::smallint, 2::smallint, "
                               f"{arg}), 'null');").strip())


def test_census_counts_the_latest_answer_and_the_overlapping_sample(pg):
    pg.query('TRUNCATE calibration_sessions CASCADE;')
    assert _census(pg) is None
    level, placement, check = (_session(pg, m) for m in ('level', 'placement', 'definition'))
    _answer(pg, level, 1, ok=False, kind='meaning', days_ago=3)
    _answer(pg, level, 1, ok=True, kind='meaning', days_ago=1)         # the second round wins
    _answer(pg, level, 2, ok=False, idk=True, kind='meaning')
    _answer(pg, level, 6, ok=False, kind='meaning')
    _answer(pg, level, 3, ok=True, kind='reading', instrument='reading_v1')   # meaning only counts
    _answer(pg, level, 4, ok=True, kind='meaning', days_ago=400)               # outside the window
    _answer(pg, placement, 1, ok=True, kind='meaning', instrument='meaning_bare_v1')
    _answer(pg, placement, 7, ok=True, kind='meaning', instrument='meaning_bare_v1')   # not tested
    _answer(pg, check, 2, ok=True)
    got = _census(pg)
    assert got['census'] == _at(6, [1, 0, 0])[:5] + [[1, 0, 0], [2, 1, 1]]
    assert got['overlap'] == _at(7, [1, 0, 1])
    assert _census(pg, instrument=None)['overlap'] == _at(7, [1, 0, 1])      # the check sample: word 2


def test_census_is_per_learner(pg):
    pg.query('TRUNCATE calibration_sessions CASCADE;')
    other = '22222222-2222-2222-2222-222222222222'
    _answer(pg, _session(pg, 'level', other), 1, ok=True, kind='meaning', user=other)
    assert _census(pg) is None


def test_the_function_is_service_role_only():
    sql = _function()
    assert re.search(r'REVOKE ALL ON FUNCTION public\.knowledge_level_census\([^)]*\)\s+FROM PUBLIC, anon, authenticated;', sql)
    assert not re.search(r'GRANT [^;]* TO (PUBLIC|anon|authenticated)', sql, re.I)


# ---------------------------------------------------------------- service wiring

def _service(census):
    from tests._knowledge_fakes import FRAMES, FakeDB, de6_summary_rpc, tier_row
    summary = de6_summary_rpc()
    summary['calibration']['instrument'] = 'meaning_bare_v1'
    return FakeDB(tables={'users': [tier_row()]},
                  rpc_results={'knowledge_report_summary': summary, 'knowledge_frame_bands': FRAMES,
                               'knowledge_level_census': census})


@pytest.fixture
def report():
    from services.vocabulary import knowledge_report as kr
    kr.reset_frame_cache()
    kr.reset_summary_cache()
    yield kr
    kr.reset_frame_cache()
    kr.reset_summary_cache()


def test_the_summary_counts_level_tested_words(report):
    from tests._knowledge_fakes import USER as LEARNER
    plain = report.summary(_service(None), LEARNER, 3)['estimate']
    report.reset_summary_cache()
    db = _service({'census': _at(3, [200, 0, 200]), 'overlap': NONE})
    est = report.summary(db, LEARNER, 3)['estimate']
    assert (plain['level_words'], est['level_words']) == (0, 200)
    assert est['lo'] > plain['lo']
    assert db.rpc_calls('knowledge_level_census') == [
        {'p_user_id': LEARNER, 'p_language_id': 3, 'p_definition_language_id': 2,
         'p_instrument': 'meaning_bare_v1'}]


def test_a_failed_census_reads_as_unavailable_not_as_another_number(report):
    from tests._knowledge_fakes import USER as LEARNER
    db = _service(None)
    db.rpc_errors['knowledge_level_census'] = 'PGRST202'
    assert report.summary(db, LEARNER, 3) is None


def test_a_completed_placement_alone_is_enough_for_a_range(report):
    """ADR-058 eligibility (b): a placement leaves a few answers per band, not ADR-051's ten."""
    from tests._knowledge_fakes import USER as LEARNER
    db = _service(None)
    cal = db.rpc_results['knowledge_report_summary']['calibration']
    cal.update(bands=[[5, 1, 3]] * 7, alltime_n=[5] * 7)
    assert report.summary(db, LEARNER, 3)['estimate']['reason'] == 'too_few_answers'
    report.reset_summary_cache()
    cal['placement_eligible'] = True
    est = report.summary(db, LEARNER, 3)['estimate']
    assert (est['shown'], est['label']) == (True, 'low')
