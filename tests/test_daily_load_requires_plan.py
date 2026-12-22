"""A learner needs a study plan before there is a daily load.

The load is built only by ``build_daily_session`` from the learner's plan: with
no ``user_study_plans`` row the API answers 409 STUDY_PLAN_REQUIRED, and the
front end sends the learner to /study-plan to choose one.
"""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from flask import Flask

from services.study_session import session as study_session
from services.test_service import DailyLoadUnavailable, StudyPlanRequired, TestService
from web.errors import register_error_handlers

PLAN = {'timezone': 'UTC'}


def _admin(load_rows):
    """Fluent admin mock; each .execute() returns the next list of load rows."""
    admin = MagicMock()
    for method in ('table', 'select', 'eq'):
        getattr(admin, method).return_value = admin
    admin.execute.side_effect = [SimpleNamespace(data=rows) for rows in load_rows]
    return admin


def _service(load_rows):
    service = TestService(supabase_admin=_admin(load_rows))
    service._enrich_daily_load = MagicMock(side_effect=lambda row: {'row': row})
    return service


def _resolver(*results):
    resolver = MagicMock()
    resolver.build_daily_session.side_effect = list(results)
    return patch('services.study_plan_service.StudyPlanService', return_value=resolver), resolver


def _plan(row):
    return patch('services.test_service.plan_row', return_value=row)


def test_no_plan_raises_and_reads_nothing_else():
    service = _service([])
    patched, resolver = _resolver()

    with _plan(None), patched, pytest.raises(StudyPlanRequired):
        service.get_or_create_daily_load('u1', 1)

    resolver.build_daily_session.assert_not_called()
    service.admin.table.assert_not_called()


def test_no_plan_is_refused_even_with_a_load_already_saved_today():
    service = _service([[{'load_date': '2026-12-22', 'test_ids': []}]])

    with _plan(None), pytest.raises(StudyPlanRequired):
        service.get_or_create_daily_load('u1', 1)


def test_a_saved_load_is_served_without_rebuilding():
    row = {'load_date': '2026-12-22', 'test_ids': []}
    service = _service([[row]])
    patched, resolver = _resolver()

    with _plan(PLAN), patched:
        assert service.get_or_create_daily_load('u1', 1) == {'row': row}

    resolver.build_daily_session.assert_not_called()


def test_a_missing_load_is_built_from_the_plan():
    row = {'load_date': '2026-12-22', 'test_ids': []}
    service = _service([[], [row]])
    patched, resolver = _resolver({'load_date': '2026-12-22'})

    with _plan(PLAN), patched:
        assert service.get_or_create_daily_load('u1', 1) == {'row': row}

    resolver.build_daily_session.assert_called_once()


@pytest.mark.parametrize('load_rows, result', [
    ([[]], {'error': 'rpc failed', 'code': 'E_RPC'}),
    ([[], []], {'load_date': '2026-12-22'}),  # success, but nothing saved
])
def test_a_load_that_cannot_be_built_is_an_error(load_rows, result):
    service = _service(load_rows)
    patched, _ = _resolver(result)

    with _plan(PLAN), patched, pytest.raises(DailyLoadUnavailable):
        service.get_or_create_daily_load('u1', 1)


def test_the_study_session_does_not_swallow_the_missing_plan():
    test_service = SimpleNamespace(
        get_or_create_daily_load=MagicMock(side_effect=StudyPlanRequired()))
    practice_service = MagicMock()

    with pytest.raises(StudyPlanRequired):
        study_session.build_study_session(
            MagicMock(), 'u1', 1, '2026-12-22', test_service=test_service,
            practice_service=practice_service, mpnw=lambda: 1.0)

    practice_service.admit_daily_new_words.assert_not_called()


def test_the_api_answers_409_study_plan_required():
    app = Flask(__name__)
    register_error_handlers(app)

    @app.route('/api/probe')
    def probe():
        raise StudyPlanRequired()

    response = app.test_client().get('/api/probe')

    assert response.status_code == 409
    assert response.get_json()['error_code'] == 'STUDY_PLAN_REQUIRED'
