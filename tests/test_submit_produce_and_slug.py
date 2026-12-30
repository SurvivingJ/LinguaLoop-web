"""Test submit: the produce_available field (TASK-992) and unknown slugs (TASK-1220)."""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from routes.tests import submit
from services import prestudy
from services.test_service import TestService as _TestService


def _db_with(rows):
    db = MagicMock()
    query = db.table.return_value.select.return_value.eq.return_value
    query.eq.return_value.limit.return_value.execute.return_value = SimpleNamespace(data=rows)
    query.limit.return_value.execute.return_value = SimpleNamespace(data=rows)
    return db


@pytest.mark.parametrize('route, body', [
    ('submit', {'responses': [{'question_id': 'q', 'selected_answer': 'a'}]}),
    ('submit-pinyin', {'correct_chars': 1, 'total_chars': 2}),
    ('submit-pitch-accent', {'correct_units': 1, 'total_units': 2}),
])
def test_unknown_slug_is_404(client, auth_headers, monkeypatch, route, body):
    db = _db_with([])
    monkeypatch.setattr('services.supabase_factory.get_supabase_admin', lambda: db)
    with patch('routes.tests.DimensionService.get_test_type_id', return_value=1):
        r = client.post(f'/api/tests/no-such-test/{route}', json=body, headers=auth_headers)
    assert r.status_code == 404, r.data


def _submit(client, auth_headers, monkeypatch, *, prestudied, available):
    db = _db_with([{'id': 'T7', 'language_id': 1}])
    monkeypatch.setattr('services.supabase_factory.get_supabase_admin', lambda: db)
    monkeypatch.setattr(prestudy, 'find_prestudy_for_attempt',
                        lambda *a, **k: ('session-1' if prestudied else None, True))
    monkeypatch.setattr(prestudy, 'consume_session', lambda *a, **k: None)
    monkeypatch.setattr(prestudy, 'produce_available', available)
    monkeypatch.setattr(
        'services.vocabulary.gloss_lookup.get_user_definition_language_id', lambda *a: 2)
    body = {'responses': [{'question_id': 'q', 'selected_answer': 'a'}], 'test_mode': 'reading'}
    rpc = {'success': True, 'attempt_id': 'att-1', 'score': 1, 'total_questions': 1}
    with patch.object(submit, '_call_submission_rpc', return_value=rpc), \
         patch.object(submit, '_update_vocabulary_tracking', return_value=None), \
         patch.object(submit, '_build_submission_response', return_value={}), \
         patch.object(submit, '_attach_explanations'), \
         patch.object(submit, '_apply_timing_and_progress'), \
         patch('routes.tests.DimensionService.get_test_type_id', return_value=1), \
         patch.object(_TestService, 'mark_daily_slot_complete_on_submit', return_value=True):
        r = client.post('/api/tests/slug/submit', json=body, headers=auth_headers)
    assert r.status_code == 200, r.data
    return r.get_json()['result']


def test_prestudied_submit_says_whether_produce_can_run(client, auth_headers, monkeypatch):
    result = _submit(client, auth_headers, monkeypatch, prestudied=True,
                     available=lambda db, test, l1: l1 == 2)
    assert result['produce_available'] is True


def test_produce_read_failure_answers_false(client, auth_headers, monkeypatch):
    def broken(*a, **k):
        raise RuntimeError('db down')
    result = _submit(client, auth_headers, monkeypatch, prestudied=True, available=broken)
    assert result['produce_available'] is False


def test_unprestudied_submit_has_no_produce_field(client, auth_headers, monkeypatch):
    result = _submit(client, auth_headers, monkeypatch, prestudied=False,
                     available=lambda *a: True)
    assert 'produce_available' not in result
