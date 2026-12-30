"""POST /api/reports/drill-sentence (TASK-1283): one row per learner and
sentence, and nothing to check until three learners have reported it."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

import routes.reports as reports

URL = '/api/reports/drill-sentence'
BODY = {'item_id': 'wa-ga-3', 'skill_id': 'wa', 'language_id': 3, 'mode': 'choose',
        'given': 'が', 'sentence': '私[は]学生です。'}


class _Query:
    def __init__(self, rows):
        self.rows, self.filters, self.patch, self.new = rows, [], None, None

    def select(self, *_a):
        return self

    def eq(self, column, value):
        self.filters.append((column, value))
        return self

    def insert(self, row):
        self.new = row
        return self

    def update(self, patch):
        self.patch = patch
        return self

    def execute(self):
        if self.new is not None:
            self.rows.append(dict(self.new))
            return SimpleNamespace(data=[self.new])
        hit = [r for r in self.rows if all(r.get(c) == v for c, v in self.filters)]
        for row in hit if self.patch else []:
            row.update(self.patch)
        return SimpleNamespace(data=[dict(r) for r in hit])


@pytest.fixture
def rows(monkeypatch):
    stored: list[dict] = []
    monkeypatch.setattr(reports, 'get_db',
                        lambda: SimpleNamespace(table=lambda _n: _Query(stored)))
    return stored


def _as(client, auth_headers, rows, user_id, body=BODY):
    """Report as ``user_id``: the earlier learners' rows are given other ids."""
    resp = client.post(URL, json=body, headers=auth_headers)
    assert resp.status_code == 201
    for row in rows:
        row.setdefault('who', user_id)
        row['user_id'] = row['who']


def test_row_carries_the_item_skill_mode_and_answer(client, auth_headers, rows):
    assert client.post(URL, json=BODY, headers=auth_headers).status_code == 201
    [row] = rows
    assert row['status'] == 'pending'
    assert row['current_page'] == '/particle-drill#sentence/3:wa:wa-ga-3'
    for part in ('item: wa-ga-3', 'skill: wa', 'mode: choose', 'answer given: が',
                 BODY['sentence']):
        assert part in row['description']


def test_one_learner_reporting_again_adds_nothing(client, auth_headers, rows):
    for _ in range(3):
        client.post(URL, json=BODY, headers=auth_headers)
    assert len(rows) == 1 and rows[0]['status'] == 'pending'


def test_the_third_learner_puts_it_on_the_check_list(client, auth_headers, rows):
    _as(client, auth_headers, rows, 'a')
    _as(client, auth_headers, rows, 'b')
    assert [r['status'] for r in rows] == ['pending', 'pending']
    _as(client, auth_headers, rows, 'c')
    assert [r['status'] for r in rows] == ['reviewing'] * 3


def test_dismissed_reports_do_not_count_again(client, auth_headers, rows):
    for who in 'ab':
        _as(client, auth_headers, rows, who)
    for row in rows:
        row['status'] = 'dismissed'
    _as(client, auth_headers, rows, 'c')
    assert rows[-1]['status'] == 'pending'


@pytest.mark.parametrize('missing', ['item_id', 'skill_id', 'language_id'])
def test_the_sentence_must_be_named(client, auth_headers, rows, missing):
    body = {k: v for k, v in BODY.items() if k != missing}
    assert client.post(URL, json=body, headers=auth_headers).status_code == 400
    assert rows == []
