"""The counter drill is Japanese-only, so its kana readings are never pinyin (TASK-1005)."""
from __future__ import annotations


def test_counter_drill_refuses_chinese(client, auth_headers):
    r = client.get('/api/counter-drill/session?language_id=1', headers=auth_headers)
    assert r.status_code == 400
    assert 'Japanese-only' in r.get_data(as_text=True)


def test_counter_drill_refuses_a_chinese_submit(client, auth_headers):
    body = {'language_id': 1, 'correct_items': 1, 'total_items': 1}
    r = client.post('/api/counter-drill/submit', json=body, headers=auth_headers)
    assert r.status_code == 400
