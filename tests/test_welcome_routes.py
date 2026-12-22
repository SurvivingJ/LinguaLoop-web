"""GET /api/welcome/options and POST /api/welcome (TASK-1364, wiki/features/welcome-flow.tech.md)."""
from __future__ import annotations

import sys
from datetime import date
from types import SimpleNamespace

import pytest
from flask import Flask

from services import calibration_placement as cp
from services import user_settings_cache, welcome
from tests.study_plan_route_harness import make_fake_service_module

USER = 'user-1'
COUNTS = {
    1: {'reading': 6, 'listening': 5, 'dictation': 2, 'pinyin': 1, 'classifier_drill': 1,
        'flashcards': 7, 'dual_translation': 2},
    2: {'reading': 7, 'listening': 6, 'dictation': 2, 'flashcards': 7, 'dual_translation': 2},
    3: {'reading': 6, 'listening': 6, 'dictation': 2, 'pitch_accent': 1, 'flashcards': 7,
        'dual_translation': 2},
}
FRAMES = {'1:1': [9] * 7, '1:2': [9] * 7, '1:3': [9] * 7, '2:2': [9] * 7, '3:2': [9] * 7}


class Query:
    def __init__(self, db, table):
        self.db, self.table, self.filters, self.patch = db, table, {}, None

    def select(self, *_a, **_k):
        return self

    order = limit = select

    def eq(self, column, value):
        self.filters[column] = value
        return self

    def update(self, patch):
        self.patch = patch
        return self

    def execute(self):
        if self.patch is not None and self.table == self.db.fail_update:
            raise RuntimeError('database down')
        rows = [r for r in self.db.tables[self.table]
                if all(r.get(k) == v for k, v in self.filters.items())]
        if self.patch is not None:
            self.db.writes.append((self.table, set(self.patch)))
            for r in rows:
                r.update(self.patch)
        return SimpleNamespace(data=[dict(r) for r in rows])


class Db:
    """Keeps state, so a repeated save can be compared with the first."""

    def __init__(self):
        self.fail_update = None
        self.fail_rpc = False
        self.writes = []
        self.tables = {
            'users': [{'id': USER, 'native_language_id': None, 'has_seen_welcome': False}],
            'user_study_plans': [],
            'dim_study_plan_templates': [
                {'template_id': lang * 100 + n, 'language_id': lang, 'daily_minutes': minutes,
                 'weekly_test_counts': COUNTS[lang], 'practice_total_minutes': 90}
                for lang in (1, 2, 3) for n, minutes in enumerate((30, 45, 60), 1)],
        }

    def table(self, name):
        return Query(self, name)

    def rpc(self, name, params):
        assert name == 'apply_study_plan_template'

        def execute():
            if self.fail_rpc:
                raise RuntimeError('rpc down')
            template = next(t for t in self.tables['dim_study_plan_templates']
                            if t['template_id'] == params['p_template_id'])
            values = {'template_id': template['template_id'], 'daily_minutes': template['daily_minutes']}
            mine = [r for r in self.tables['user_study_plans'] if r['language_id'] == params['p_language_id']]
            if not mine:
                self.tables['user_study_plans'].append({
                    'user_id': params['p_user_id'], 'language_id': params['p_language_id'],
                    'excluded_modules': [], 'budget_scope': 'tests_and_review', 'new_words_per_day': 5,
                    'stated_level': None})
                mine = self.tables['user_study_plans'][-1:]
            mine[0].update(values)
            return SimpleNamespace(data=dict(mine[0]))
        return SimpleNamespace(execute=execute)

    @property
    def plan(self):
        rows = self.tables['user_study_plans']
        return rows[0] if rows else None

    @property
    def user(self):
        return self.tables['users'][0]


@pytest.fixture
def env(monkeypatch):
    import middleware.auth as auth
    import routes.welcome as route
    db = Db()
    service = make_fake_service_module()
    service._test_time_estimate = lambda skill, _db: 0.5 if skill == 'flashcards' else 5.0
    monkeypatch.setitem(sys.modules, 'services.study_plan_service', service)
    monkeypatch.setattr(auth, '_authenticate', lambda token: ({'sub': USER}, None))
    monkeypatch.setattr(route, 'get_db', lambda: db)
    monkeypatch.setattr(route, 'plan_today', lambda *_a: date(2026, 12, 22))
    monkeypatch.setattr(cp, '_frame_bands', lambda fresh=False: FRAMES)
    app = Flask(__name__)
    app.config['TESTING'] = True
    app.register_blueprint(route.welcome_bp, url_prefix='/api/welcome')
    from web.errors import register_error_handlers
    register_error_handlers(app)
    client = app.test_client()
    client.environ_base['HTTP_AUTHORIZATION'] = 'Bearer fake'
    return SimpleNamespace(client=client, db=db, calls=service.calls)


def body(**changes):
    return {'language_id': 1, 'native_language_id': 2, 'stated_level': 'hsk3', 'daily_minutes': 30,
            'excluded_modules': [], **changes}


def post(env, **changes):
    return env.client.post('/api/welcome', json=body(**changes))


# ---------------------------------------------------------------- options

@pytest.mark.parametrize('lang,first,last,count', [
    (1, 'hsk1', 'hsk7', 7), (3, 'n5', 'n1', 5), (2, 'a1', 'c2', 6)])
def test_options_per_language(env, lang, first, last, count):
    res = env.client.get(f'/api/welcome/options?language_id={lang}')
    assert res.status_code == 200
    data = res.get_json()
    codes = [x['code'] for x in data['levels']]
    assert (codes[0], codes[-1], len(codes)) == (first, last, count)
    assert set(data['modules']) == set(COUNTS[lang]) | {'practice'}
    assert [t['daily_minutes'] for t in data['templates']] == [30, 45, 60]
    assert set(data['minutes_per_slot']) == set(COUNTS[lang])
    assert data['placement_ready'] is True


@pytest.mark.parametrize('query', ['', '?language_id=9', '?language_id=x'])
def test_options_unknown_language(env, query):
    assert env.client.get('/api/welcome/options' + query).status_code == 400


def test_every_level_that_can_be_stated_has_a_start_band():
    from services import placement_design as pd
    for language_id, levels in welcome.LEVELS.items():
        assert [c for c, _, _ in levels] == list(pd.START_BAND[language_id])


# ---------------------------------------------------------------- save

@pytest.mark.parametrize('minutes,template,words', [
    (10, 101, 10), (30, 101, 10), (44, 101, 10), (45, 102, 10), (120, 103, 20)])
def test_template_minutes_and_new_words(env, minutes, template, words):
    assert post(env, daily_minutes=minutes).status_code == 200
    plan = env.db.plan
    assert (plan['template_id'], plan['daily_minutes'], plan['new_words_per_day']) == (template, minutes, words)


def test_week_is_computed_from_the_chosen_minutes(env, monkeypatch):
    seen = []
    service = sys.modules['services.study_plan_service']
    monkeypatch.setattr(service.StudyPlanService, 'compute_weekly_plan',
                        lambda self, *_a: seen.append(env.db.plan['daily_minutes']))
    post(env, daily_minutes=15)
    assert seen[-1] == 15


def test_saves_every_answer_and_marks_the_welcome_last(env):
    res = post(env, excluded_modules=['dictation', 'listening'])
    assert res.status_code == 200
    data = res.get_json()
    assert data['next'] == 'placement' and data['definition_language_id'] == 2
    assert data['plan']['stated_level'] == 'hsk3'
    assert set(env.db.plan['excluded_modules']) == {'dictation', 'listening'}
    assert env.db.user == {'id': USER, 'native_language_id': 2, 'has_seen_welcome': True}
    assert env.db.writes[-1] == ('users', {'native_language_id', 'has_seen_welcome'})


def test_repeating_the_save_changes_nothing(env):
    answers = dict(daily_minutes=50, excluded_modules=['pinyin'], native_language_id=None)
    post(env, **answers)
    first = (dict(env.db.plan), dict(env.db.user))
    assert post(env, **answers).status_code == 200
    assert (env.db.plan, env.db.user) == first and len(env.db.tables['user_study_plans']) == 1


@pytest.mark.parametrize('fail', ['rpc', 'user_study_plans', 'users'])
def test_a_failure_leaves_the_welcome_unseen_and_a_retry_works(env, fail):
    env.db.fail_rpc = fail == 'rpc'
    env.db.fail_update = fail
    assert post(env).status_code == 500
    assert env.db.user['has_seen_welcome'] is False
    env.db.fail_rpc, env.db.fail_update = False, None
    assert post(env).status_code == 200
    assert env.db.user['has_seen_welcome'] is True


@pytest.mark.parametrize('changes', [
    {'language_id': 4}, {'language_id': '1'}, {'native_language_id': 9}, {'native_language_id': 1},
    {'stated_level': 'n3'}, {'stated_level': None}, {'daily_minutes': 9}, {'daily_minutes': 121},
    {'daily_minutes': 30.5}, {'excluded_modules': ['pitch_accent']}, {'excluded_modules': 'reading'},
    {'excluded_modules': [*COUNTS[1], 'practice']}, {'definition_language_id': 7}])
def test_bad_answers_are_400_and_write_nothing(env, changes):
    assert post(env, **changes).status_code == 400
    assert env.db.plan is None and env.db.writes == []


def test_native_language_key_is_required(env):
    answers = body()
    del answers['native_language_id']
    assert env.client.post('/api/welcome', json=answers).status_code == 400


def test_where_the_learner_goes_next(env, monkeypatch):
    assert post(env, stated_level='new').get_json()['next'] == 'session'
    assert post(env, stated_level='unsure').get_json()['next'] == 'placement'
    monkeypatch.setattr(cp, '_frame_bands', lambda fresh=False: {})
    assert post(env).get_json() | {'plan': 0} == {'plan': 0, 'next': 'session', 'definition_language_id': None,
                                                  'status': 'success'}


def test_placement_meanings_use_the_interface_language_when_the_pool_has_it(env):
    def definition(**changes):
        return post(env, **changes).get_json()['definition_language_id']
    assert definition(definition_language_id=3) == 3
    assert definition() == 2
    # English words only have English meanings: a Japanese interface still gets a placement.
    assert definition(language_id=2, native_language_id=3, stated_level='b1', definition_language_id=3) == 2


def test_cached_settings_are_forgotten(env):
    user_settings_cache.remember_native_language(USER, 3)
    post(env)
    assert user_settings_cache.native_language(USER) is None


def test_signed_out_is_401(client):
    assert client.post('/api/welcome', json=body()).status_code == 401
    assert client.get('/api/welcome/options?language_id=1').status_code == 401


def test_save_is_rate_limited():
    from web.rate_limits import ENDPOINT_LIMITS
    assert 'welcome_api.save_welcome' in ENDPOINT_LIMITS
