"""The stated exam level as the stand-in for a measured ability (ADR-094)."""

import math
import random
import re
from pathlib import Path

import pytest

from services import calibration_service, placement_design, prestudy, stated_level, welcome
from tests.study_plan_route_harness import FakeDB, install, plan_tables

MIGRATIONS = Path(__file__).resolve().parents[1] / 'migrations'


def test_the_sql_twin_holds_the_same_figures():
    sql = (MIGRATIONS / 'stated_level_ability.sql').read_text(encoding='utf-8')
    body = re.search(r'FUNCTION public\.stated_level_zipf\(.*?\$function\$(.*?)\$function\$', sql, re.S).group(1)
    in_sql = {(int(lang), level): float(z)
              for lang, level, z in re.findall(r"WHEN '(\d):(\w+)' THEN ([\d.]+)", body)}
    assert in_sql == {(lang, level): z for lang, levels in stated_level.ABILITY_ZIPF.items()
                      for level, z in levels.items()}


@pytest.mark.parametrize('lang', [1, 2, 3])
def test_every_level_offered_has_a_figure_and_a_higher_level_knows_rarer_words(lang):
    codes = ['new'] + [c['code'] for c in welcome.level_choices(lang) if c['code'] not in ('new', 'unsure')]
    figures = [stated_level.ability_zipf(lang, c) for c in codes]
    assert None not in figures and figures == sorted(figures, reverse=True)
    assert set(codes) == set(stated_level.ABILITY_ZIPF[lang])
    assert all(stated_level.is_level(lang, c) for c in codes)


def test_unsure_is_an_answer_without_a_figure_and_other_languages_levels_are_not():
    assert stated_level.is_level(1, 'unsure') and stated_level.ability_zipf(1, 'unsure') is None
    assert not stated_level.is_level(1, 'n2') and not stated_level.is_level(1, None)
    assert placement_design.UNSURE == stated_level.UNSURE


def test_seeding_never_raises():
    class Down:
        def rpc(self, *_a):
            raise RuntimeError('no such function')
    stated_level.seed_ratings(Down(), 'u', 1)


# ---------------------------------------------------------------- words met only in texts

def test_an_untested_word_is_raised_to_the_prior_and_a_tested_one_is_not():
    knowledge = {'1': {'p': 0.3, 'tested': False}, '2': {'p': 0.3, 'tested': True},
                 '3': {'p': 0.999, 'tested': False}}
    prestudy._rate_untested(knowledge, {1: 6.5, 2: 6.5, 3: 6.5}, 4.0)
    assert knowledge['1']['p'] > 0.95 and knowledge['2']['p'] == 0.3 and knowledge['3']['p'] == 0.999
    assert all('tested' not in k for k in knowledge.values())


@pytest.mark.parametrize('column', ['word_test_wrong', 'placement_wrong', 'self_report_known', 'placement_correct'])
def test_what_counts_as_tested(column):
    assert prestudy._is_tested({column: 1}) and not prestudy._is_tested({column: 0, 'comprehension_wrong': 5})


# ---------------------------------------------------------------- ability from a placement

def _placement(ability, words, skip_share, seed=3):
    """Answers of a learner on the prior's curve who skips ``skip_share`` of the words they do not know."""
    rng, points, skips = random.Random(seed), [], 0
    for i in range(words):
        z = 2.5 + 5 * (i % 50) / 49
        known = rng.random() < 1 / (1 + math.exp(-(1.5 * (z - ability) + math.log(.85 / .15))))
        skipped = not known and rng.random() < skip_share
        skips += skipped
        points.append((z, known or (not skipped and rng.random() < 0.25)))
    return points, skips


@pytest.mark.parametrize('ability', [4.0, 5.0, 6.0])
@pytest.mark.parametrize('skip_share', [0.0, 0.5, 1.0])
def test_the_fit_finds_the_ability_however_much_is_skipped(ability, skip_share):
    fits = [calibration_service._fit_ability_with_skips(*_placement(ability, 200, skip_share, seed))
            for seed in range(5)]
    assert None not in fits and abs(sum(fits) / 5 - ability) < 0.35


def test_nothing_is_measured_from_answers_that_do_not_follow_frequency():
    alike = [(z / 10, True) for z in range(30, 70)]
    assert calibration_service._fit_ability_with_skips(alike, 0) is None
    upside_down = [(z / 10, z < 50) for z in range(30, 70)]
    assert calibration_service._fit_ability_with_skips(upside_down, 0) is None


# ---------------------------------------------------------------- the level on Me

def _plan_db(level='hsk4'):
    tables = plan_tables()
    tables['user_study_plans'] = [{**r, 'stated_level': level} for r in tables['user_study_plans']]
    return FakeDB(tables)


def test_a_new_level_is_saved_seeds_the_ratings_and_rebuilds_today(monkeypatch):
    db = _plan_db()
    client, service = install(monkeypatch, db)
    r = client.put('/api/study-plan', json={'language_id': 1, 'stated_level': 'hsk7'})
    assert r.status_code == 200 and r.get_json()['session_rebuilt'] is True
    assert db.updates_for('user_study_plans') == [{'stated_level': 'hsk7'}]
    assert db.rpcs == [('seed_skill_ratings_from_stated_level', {'p_user_id': 'user-1', 'p_language_id': 1})]
    # The minutes are the same, so only the session is rebuilt.
    assert service.calls.compute == [] and len(service.calls.rebuild) == 1


def test_the_same_level_again_changes_nothing_else(monkeypatch):
    db = _plan_db('hsk7')
    client, service = install(monkeypatch, db)
    assert client.put('/api/study-plan', json={'language_id': 1, 'stated_level': 'hsk7'}).status_code == 200
    assert db.rpcs == [] and service.calls.rebuild == []


@pytest.mark.parametrize('level', ['n2', 'hsk9', '', 7])
def test_an_unknown_level_is_refused(monkeypatch, level):
    db = _plan_db()
    client, _ = install(monkeypatch, db)
    assert client.put('/api/study-plan', json={'language_id': 1, 'stated_level': level}).status_code == 400
    assert db.updates_for('user_study_plans') == []


@pytest.mark.parametrize('ability', [None, 5.2])
def test_the_level_and_its_choices_are_read(monkeypatch, ability):
    client, _ = install(monkeypatch, _plan_db('hsk7'))
    monkeypatch.setattr('routes.study_plan.plan_row', lambda *_a: {'stated_level': 'hsk7'})
    monkeypatch.setattr('routes.study_plan.prestudy.measured_ability', lambda *_a: ability)
    data = client.get('/api/study-plan/level?language_id=1').get_json()
    assert data['stated_level'] == 'hsk7' and data['measured'] is (ability is not None)
    assert {'code': 'hsk7'}.items() <= next(c for c in data['levels'] if c['code'] == 'hsk7').items()
