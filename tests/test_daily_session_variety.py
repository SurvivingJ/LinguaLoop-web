"""What one day holds (ADR-093, migrations/daily_session_variety.sql).

The real build_daily_session runs in a throwaway Postgres (skipped where none is installed);
its tables hold only the columns it reads and the functions it calls are small stand-ins.
"""

import json
from collections import Counter

import pytest

from tests.test_learner_speed_and_new_word import session_postgres
from tests.test_ladder_priority import USER, _sql

BODY = "SELECT md5(regexp_replace(prosrc, '\\s+', ' ', 'g')) FROM pg_proc WHERE proname = 'build_daily_session';"
MINUTES = {'reading': 6, 'listening': 5, 'dictation': 8, 'pinyin': 4, 'classifier_drill': 4,
           'flashcards': 0.33, 'dual_translation': 2}
TYPES = ['reading', 'listening', 'dictation', 'pinyin', 'classifier_drill']

STANDINS = """
DROP TABLE weekly_plan_states, user_study_plans;
CREATE TABLE user_study_plans (user_id uuid, language_id smallint, weekday_shape jsonb, excluded_modules text[],
    new_words_per_day int, timezone text);
CREATE TABLE weekly_plan_states (user_id uuid, language_id smallint, week_start_date date, target_counts jsonb,
    skill_values jsonb, completed_counts jsonb, practice_target_minutes int, practice_completed_maint_min int,
    practice_completed_acq_min int, total_weekly_minutes int, budget_scope text);
CREATE TABLE daily_test_loads (id bigserial, user_id uuid, language_id smallint, load_date date, test_ids jsonb,
    completed_test_ids jsonb, daily_session_targets jsonb, UNIQUE (user_id, language_id, load_date));
CREATE TABLE daily_test_load_items (load_id bigint, test_id uuid, is_completed boolean, UNIQUE (load_id, test_id));
CREATE TABLE dim_complexity_tiers (difficulty_max int, initial_elo int);
INSERT INTO dim_complexity_tiers VALUES (3, 1200);
CREATE TABLE dim_test_types (id int, type_code text, is_active boolean);
CREATE TABLE user_skill_ratings (user_id uuid, language_id smallint, test_type_id int, elo_rating int);
CREATE TABLE tests (id uuid DEFAULT gen_random_uuid(), language_id smallint DEFAULT 1, slug text, skill text,
    difficulty int DEFAULT 3, topic_id int, tier text DEFAULT 'free-tier', is_active boolean DEFAULT true,
    transcript_hash text);
CREATE TABLE test_skill_ratings (test_id uuid, test_type_id int, elo_rating int);
CREATE TABLE test_attempts (user_id uuid, language_id smallint, test_id uuid, test_type_id int, percentage numeric,
    created_at timestamptz);
CREATE TABLE users (id uuid, native_language_id int, subscription_tier_id int);
CREATE TABLE dim_subscription_tiers (id int, tier_code text);
CREATE TABLE user_word_watchlist (id bigserial, user_id uuid, language_id smallint, active boolean DEFAULT true,
    last_matched_test_id uuid, last_matched_at timestamptz, last_matched_surfaced_at timestamptz);
CREATE TABLE dt_passage (id bigserial, source_ref_id uuid, sentence_start int, sentence_end int, status text,
    l2_language_id int);
CREATE TABLE dt_submission (id bigserial, user_id uuid, passage_id bigint, created_at timestamptz);
CREATE TABLE dt_grade (submission_id bigint);
CREATE TABLE test_sentences (id bigserial, test_id uuid, idx int, transcript_hash text);
CREATE TABLE test_sentence_references (sentence_id bigint, l1_language_id int, is_active boolean,
    review_verdict text, tightness numeric, faithful_reviews int);
CREATE OR REPLACE FUNCTION week_start_for(date) RETURNS date LANGUAGE sql AS $$ SELECT date_trunc('week', $1)::date $$;
CREATE OR REPLACE FUNCTION resolve_plan_timezone(text) RETURNS text LANGUAGE sql AS $$ SELECT 'UTC' $$;
CREATE OR REPLACE FUNCTION new_words_for_day(int, numeric) RETURNS int LANGUAGE sql AS $$ SELECT $1 $$;
CREATE OR REPLACE FUNCTION new_words_effective(int, text) RETURNS int LANGUAGE sql AS $$ SELECT $1 $$;
CREATE OR REPLACE FUNCTION new_word_minutes(smallint) RETURNS numeric LANGUAGE sql AS $$ SELECT 3.0 $$;
CREATE OR REPLACE FUNCTION review_governor_state(uuid, smallint, date) RETURNS jsonb LANGUAGE sql
    AS $$ SELECT '{"level": "normal", "due_minutes": 30}'::jsonb $$;
CREATE OR REPLACE FUNCTION ladder_new_word_state(uuid, smallint, timestamptz) RETURNS jsonb LANGUAGE sql
    AS $$ SELECT '{}'::jsonb $$;
CREATE OR REPLACE FUNCTION test_time_estimate(text, int DEFAULT NULL) RETURNS numeric LANGUAGE sql AS $$
    SELECT (%s::jsonb ->> $1)::numeric $$;
CREATE OR REPLACE FUNCTION get_recommended_tests(uuid, smallint) RETURNS TABLE (test_id uuid, test_type text, elo_diff int)
    LANGUAGE sql AS $$ SELECT t.id, t.skill, 0 FROM tests t WHERE t.skill <> 'classifier_drill'
        AND NOT EXISTS (SELECT 1 FROM test_attempts a WHERE a.test_id = t.id) $$;
CREATE OR REPLACE FUNCTION get_replay_tests(uuid, smallint, text, int, uuid[], int) RETURNS TABLE (test_id uuid)
    LANGUAGE sql AS $$ SELECT NULL::uuid WHERE false $$;
""" % f"'{json.dumps(MINUTES)}'"


@pytest.fixture(scope='module')
def pg():
    with session_postgres() as p:
        p.query(STANDINS)
        p.query(''.join(f"INSERT INTO dim_test_types VALUES ({i}, '{t}', true);" for i, t in enumerate(TYPES, 1)))
        before = p.query(BODY)
        p.query(_sql('daily_session_variety'))
        after = p.query(BODY)
        p.query(_sql('daily_session_variety_rollback'))
        assert p.query(BODY) == before != after
        p.query(_sql('daily_session_variety'))
        yield p


class Day:
    """One learner with the live Chinese plan: 30 minutes a day, tests about half of them."""

    TARGETS = {'reading': 2, 'listening': 2, 'dictation': 2, 'pinyin': 7, 'classifier_drill': 7}

    def __init__(self, q, targets=None, minutes=30, practice=90):
        self.q, self.targets = q, dict(targets or self.TARGETS)
        q("TRUNCATE user_study_plans, weekly_plan_states, daily_test_loads, daily_test_load_items, tests,"
          " test_skill_ratings, test_attempts, user_word_watchlist, dt_submission, dt_passage;")
        q(f"""INSERT INTO user_study_plans VALUES ({USER}, 1, '[1,1,1,1,1,1,1]', '{{}}', 5, 'UTC');
            INSERT INTO weekly_plan_states VALUES ({USER}, 1, date_trunc('week', now())::date,
                '{json.dumps(self.targets)}', '{{}}', '{{}}', {practice}, 0, 0, {minutes * 7}, 'tests_and_review');
            INSERT INTO tests (skill, slug, topic_id) SELECT s, '__' || s || '_' || g,
                    (row_number() OVER ())::int FROM unnest(ARRAY{TYPES!r}) s, generate_series(1, 9) g;""")

    def build(self):
        return json.loads(self.q(f"SELECT build_daily_session({USER}, 1::smallint, now()::date);"))

    def attempt(self, test_id, skill, days_ago, pct=100):
        self.q(f"""INSERT INTO test_attempts VALUES ({USER}, 1, '{test_id}', {TYPES.index(skill) + 1}, {pct},
            now() - interval '{days_ago} days' - interval '1 hour');""")

    def one(self, skill):
        return self.q(f"SELECT id FROM tests WHERE skill = '{skill}' ORDER BY id LIMIT 1;").strip()

    def next_day(self, day, results=()):
        """The learner does every test of ``day``; everything then moves one day into the past."""
        for t in day['test_ids']:
            self.attempt(t['test_id'], t['test_type'], 0, dict(results).get(t['test_type'], 100))
        for t, n in Counter(t['test_type'] for t in day['test_ids']).items():
            self.targets[t] = max(0, self.targets[t] - n)
        self.q(f"""UPDATE test_attempts SET created_at = created_at - interval '1 day';
            DELETE FROM daily_test_loads WHERE load_date < now()::date;
            UPDATE daily_test_loads SET load_date = load_date - 1;
            UPDATE weekly_plan_states SET target_counts = '{json.dumps(self.targets)}';""")


def _kinds(day):
    return [t['test_type'] for t in day['test_ids']]


def _test_minutes(day):
    return sum(MINUTES[k] for k in _kinds(day)) + sum(MINUTES[k] * n for k, n in day['surface_counts'].items())


def test_the_first_day_is_not_two_tests_of_the_shortest_kind(pg):
    day = Day(pg.query).build()
    kinds = _kinds(day)
    assert len(kinds) == len(set(kinds)) >= 3
    assert _test_minutes(day) <= day['test_budget_minutes'] + 0.15 * 30
    assert day['used_minutes'] <= 31


def test_every_kind_comes_within_a_few_days_and_none_twice_a_day(pg):
    d, seen = Day(pg.query), []
    for _ in range(3):
        day = d.build()
        assert max(Counter(_kinds(day)).values()) == 1
        seen.append(_kinds(day))
        d.next_day(day)
    assert set(sum(seen, [])) == set(TYPES), seen


def test_the_kind_done_longest_ago_comes_first(pg):
    d = Day(pg.query)
    for i, skill in enumerate(['pinyin', 'dictation', 'classifier_drill', 'reading', 'listening']):
        d.attempt(d.one(skill), skill, 9 - i)
    assert _kinds(d.build())[:2] == ['pinyin', 'dictation']


def test_a_kind_comes_twice_only_when_no_other_kind_is_left(pg):
    targets = {'pinyin': 7, 'listening': 1}
    roomy = Day(pg.query, targets=targets, minutes=45, practice=60).build()
    assert _kinds(roomy) == ['pinyin', 'listening', 'pinyin']          # second round last
    tight = Day(pg.query, targets=targets).build()
    assert 8 < tight['test_budget_minutes'] < 9                       # one tone test and 4 minutes
    assert _kinds(tight) == ['pinyin']                                 # listening leads tomorrow


def test_a_short_day_still_holds_one_test(pg):
    day = Day(pg.query, targets={'reading': 7}, minutes=10, practice=20).build()
    assert _kinds(day) == ['reading']


def test_a_retry_counts_as_its_kind_inside_the_minutes(pg):
    d = Day(pg.query)
    d.attempt(d.one('pinyin'), 'pinyin', 2, pct=20)
    day = d.build()
    assert [t['slot_type'] for t in day['test_ids'] if t['test_type'] == 'pinyin'] == ['retry']
    assert _test_minutes(day) <= day['test_budget_minutes'] + 0.15 * 30


def test_a_switched_off_test_is_never_the_retry(pg):
    """A failed test that was switched off since came back as a retry and opened as "not found"."""
    d = Day(pg.query)
    failed = d.one('pinyin')
    d.attempt(failed, 'pinyin', 2, pct=10)
    d.q(f"UPDATE tests SET is_active = false WHERE id = '{failed}';")
    assert failed not in [t['test_id'] for t in d.build()['test_ids']]


def test_failed_tests_do_not_crowd_out_new_ones_on_a_short_plan(pg):
    """With room for one test, a retry comes at most every second day."""
    d = Day(pg.query, targets={'reading': 7}, minutes=12, practice=20)
    d.attempt(d.one('reading'), 'reading', 3, pct=10)
    slots = []
    for _ in range(4):
        day = d.build()
        slots.append([t['slot_type'] for t in day['test_ids']])
        d.next_day(day, {'reading': 10})
    assert slots == [['retry'], ['new'], ['retry'], ['new']]


def test_a_rebuild_keeps_finished_tests_and_adds_nothing_on_top(pg):
    d = Day(pg.query)
    first = d.build()
    done = first['test_ids'][0]
    d.attempt(done['test_id'], done['test_type'], 0)
    pg.query(f"UPDATE daily_test_loads SET completed_test_ids = '[\"{done['test_id']}\"]';")
    again = d.build()
    assert done in again['test_ids']
    assert Counter(_kinds(again)) == Counter(_kinds(first))
    assert again['used_minutes'] <= first['used_minutes'] + 0.01


def test_an_uploaded_word_waits_when_the_day_is_full(pg):
    d = Day(pg.query, targets={'reading': 7}, minutes=12, practice=20)
    d.attempt(d.one('reading'), 'reading', 2, pct=10)                  # the retry takes the room
    pg.query(f"""INSERT INTO test_skill_ratings SELECT id, 2, 1200 FROM tests WHERE skill = 'listening' LIMIT 1;
        INSERT INTO user_word_watchlist (user_id, language_id, last_matched_test_id)
            SELECT {USER}, 1, test_id FROM test_skill_ratings;""")
    assert [t['slot_type'] for t in d.build()['test_ids']] == ['retry']
    assert pg.query("SELECT last_matched_surfaced_at IS NULL FROM user_word_watchlist;").strip() == 't'
