"""A word can climb the whole ladder and take its final test (TASK-1368).

Runs migrations/ladder_mastery_reachable.sql in a throwaway Postgres and climbs
with right answers, serving what a session serves: one exercise per family of
the current ring, then the gate battery. Skipped where no Postgres is installed.
"""

import json
import re
from pathlib import Path

import pytest

from services.vocabulary_ladder import ladder_service
from services.vocabulary_ladder.config import LADDER_LEVELS, compute_active_levels
from tests._temp_postgres import temp_postgres

MIGRATIONS = Path(__file__).resolve().parents[1] / 'migrations'
MIGRATION = (MIGRATIONS / 'ladder_mastery_reachable.sql').read_text(encoding='utf-8')
ROLLBACK = (MIGRATIONS / 'ladder_mastery_reachable_rollback.sql').read_text(encoding='utf-8')

SCHEMA = """
CREATE TABLE exercises (id uuid PRIMARY KEY DEFAULT gen_random_uuid(), exercise_type text,
    ladder_level integer, language_id smallint);
INSERT INTO exercises (ladder_level, language_id) SELECT generate_series(1, 9), 1;
CREATE TABLE user_word_ladder (user_id uuid, sense_id integer, active_levels integer[],
    current_level integer, word_state text DEFAULT 'active', current_ring integer DEFAULT 1,
    family_confidence jsonb DEFAULT '{}', family_success_dates jsonb DEFAULT '{}',
    gates_passed jsonb DEFAULT '{}', review_due_at timestamptz, total_attempts integer,
    first_try_success_count integer, first_try_failure_count integer,
    consecutive_failures integer, last_success_session_date date,
    last_exercised_family text, stress_test_score real, updated_at timestamptz,
    PRIMARY KEY (user_id, sense_id));
CREATE FUNCTION ladder_get_family(p_level integer) RETURNS text LANGUAGE sql IMMUTABLE AS $$
    SELECT CASE p_level %s END $$;
""" % ' '.join(f"WHEN {lv} THEN '{i['family']}'" for lv, i in LADDER_LEVELS.items())

USER = "'00000000-0000-0000-0000-000000000001'::uuid"


@pytest.fixture(scope='module')
def psql():
    with temp_postgres('ladder-pg-') as pg:
        pg.query(SCHEMA)
        pg.query(ROLLBACK)       # the functions as they were
        pg.query(MIGRATION)
        yield pg.query


# Every level set the capability matrix gives a word, with the levels that have exercises.
WORDS = sorted({
    (tuple(compute_active_levels(cls, lang)), have)
    for lang in (1, 2, 3) for cls in ('concrete', 'abstract', 'function')
    for have in (tuple(range(1, 10)), tuple(range(1, 8)))     # with and without ring 4 exercises
})


def _answer(psql, sense, level, right=True, context='standard'):
    return json.loads(psql(
        f"SELECT ladder_apply_progress({USER}, {sense}, (SELECT id FROM exercises "
        f"WHERE ladder_level = {level}), {right}, true, '{context}');"))


@pytest.mark.parametrize('sense,word', list(enumerate(WORDS, 1)))
def test_a_word_answered_right_reaches_its_final_test(psql, sense, word):
    active, have = word
    psql(f"INSERT INTO user_word_ladder (user_id, sense_id, active_levels) "
         f"VALUES ({USER}, {sense}, ARRAY{list(active)});")
    ring, state = 1, 'active'
    for session in range(1, 61):
        families = psql(f"SELECT unnest(ladder_ring_families({ring}, ARRAY{list(active)}));").split()
        assert families, f'ring {ring} serves nothing'
        for family in families:
            level = next(lv for lv in active if lv in have and LADDER_LEVELS[lv]['family'] == family)
            got = _answer(psql, sense, level)
        if got['gate_pending']:
            got = json.loads(psql(
                f"SELECT ladder_pass_gate({USER}, {sense}, '{got['gate_pending']}');"))
            ring = got['new_ring']
        else:
            ring = got['current_ring']
        state = got['word_state']
        if got.get('stress_test_ready'):
            break
        # Next day: the stored success dates move one day into the past.
        psql(f"""UPDATE user_word_ladder SET family_success_dates = COALESCE((
            SELECT jsonb_object_agg(k, (SELECT jsonb_agg(to_jsonb((d::date - 1)::text))
                                        FROM jsonb_array_elements_text(v) d))
            FROM jsonb_each(family_success_dates) e(k, v)), '{{}}') WHERE sense_id = {sense};""")
    assert state == 'pre_mastery' and got['stress_test_ready'], (session, got)
    assert session <= 40


def test_score_counts_only_the_skills_a_word_has(psql):
    full = json.dumps({i['family']: 0.98 for i in LADDER_LEVELS.values()})
    for active, _ in WORDS:
        assert float(psql(f"SELECT ladder_compute_p_known('{full}', ARRAY{list(active)});")) == 0.98
    # An untouched word scores the starting 0.10; missing levels mean all nine.
    assert float(psql("SELECT ladder_compute_p_known('{}', NULL);")) == 0.10


def test_only_the_new_score_function_remains(psql):
    assert psql("SELECT count(*) FROM pg_proc WHERE proname = 'ladder_compute_p_known';").strip() == '1'
    assert not re.search(r'ladder_compute_p_known\([^(),]+\)', MIGRATION.split('BEGIN;', 1)[1]
                         .replace('ladder_compute_p_known(jsonb)', ''))


# ---------------------------------------------------------------------------
# Batteries
# ---------------------------------------------------------------------------

def _service(monkeypatch, active, have):
    rows = [{'id': f'{lv}{v}', 'exercise_type': 't', 'content': {}, 'ladder_level': lv,
             'tags': {'variant': v}} for lv in have for v in 'AB']

    class Q:
        levels = None

        def __getattr__(self, _):
            return lambda *a, **k: self

        def in_(self, _col, levels):
            self.levels = levels
            return self

        def execute(self):
            return type('R', (), {'data': [dict(r) for r in rows if r['ladder_level'] in self.levels]})

    svc = ladder_service.LadderService(db=type('D', (), {'table': lambda s, n: Q()})())
    monkeypatch.setattr(svc, '_get_ladder_row', lambda *a: {'active_levels': active})
    monkeypatch.setattr(ladder_service.store, 'hydrate', lambda *a, **k: None)
    return svc


@pytest.mark.parametrize('active,have', [
    ([1, 2, 3, 4, 6, 7, 9], [1, 2, 3, 4, 6, 7]),     # most zh and ja words
    ([1, 2, 3, 4, 6, 7, 9], [1, 2, 3, 4, 6, 7, 9]),
    ([1, 2, 3, 6, 7], [1, 2, 3, 6, 7]),              # function words
    ([1, 2, 3, 4, 5, 6, 7, 8, 9], list(range(1, 10))),
])
def test_batteries_are_full_and_never_repeat_an_exercise(monkeypatch, active, have):
    svc = _service(monkeypatch, active, have)
    for gate, top in (('gate_a', 3), ('gate_b', 4)):
        items = svc.assemble_gate('u', 1, 1, gate)
        assert len({i['exercise_id'] for i in items}) == len(items) == 3
        assert max(LADDER_LEVELS[i['ladder_level']]['ring'] for i in items) <= top
    items = svc.assemble_stress_test('u', 1, 1)
    assert len({i['exercise_id'] for i in items}) == len(items) == 8
    assert {i['family'] for i in items} == {LADDER_LEVELS[lv]['family'] for lv in have}
