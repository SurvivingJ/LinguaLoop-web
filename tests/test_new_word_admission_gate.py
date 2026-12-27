"""``NewWordAdmissionMixin._admit`` -- the words put on the ladder, the starved
ones sent to generation and the supply read volume.

Intro session 1 needs no ladder exercises, so every word is admitted whatever
the supply; ``starved`` = the unsupplied senses among them (queued for
generation, capped per call); supply is read for those senses only (a single
chunk).

DB-free: a fake ``exercises`` table records every select; ``_request_generation``
is replaced by a recorder.
"""

import pytest

from services.practice.constants import (
    DEMAND_GENERATION_MAX_PER_CALL, LADDER_MIN_EXERCISES_PER_SENSE,
)
from services.practice.new_word_admission import NewWordAdmissionMixin


class _Resp:
    def __init__(self, data):
        self.data = data


class _ExercisesQuery:
    def __init__(self, db):
        self._db = db
        self._ids = []

    def select(self, *_a, **_k):
        return self

    def in_(self, _col, ids):
        self._ids = list(ids)
        return self

    def eq(self, *_a, **_k):
        return self

    def limit(self, *_a, **_k):
        return self

    def execute(self):
        self._db.chunks.append(list(self._ids))
        rows = []
        for sid in self._ids:
            rows += [{'word_sense_id': sid}] * self._db.supply.get(sid, 0)
        return _Resp(rows)


class _FakeDB:
    def __init__(self, supply):
        self.supply = supply
        self.chunks = []

    def table(self, name):
        assert name == 'exercises'
        return _ExercisesQuery(self)


class _Svc(NewWordAdmissionMixin):
    def __init__(self, db):
        self.db = db
        self.generation_requests = []
        self.inserted = []

    def _insert_ladder_rows(self, user_id, sense_ids, language_id):
        self.inserted += sense_ids
        return True

    def _request_generation(self, sense_ids, language_id):
        self.generation_requests.append((list(sense_ids), language_id))
        return len(sense_ids)


def _run(fresh, supplied_ids, eligible=()):
    db = _FakeDB({sid: LADDER_MIN_EXERCISES_PER_SENSE for sid in supplied_ids})
    svc = _Svc(db)
    svc._admit('u', 1, fresh, eligible=eligible)
    return svc.inserted, svc.generation_requests, db.chunks


CANDIDATES = list(range(1000, 1000 + 400))
SUPPLIED = set(CANDIDATES[1::3]) | set(CANDIDATES[150:170])


@pytest.mark.parametrize('want', [5, 10, 15])
def test_admits_regardless_of_supply_and_reports_starved(want):
    admitted, requests, _ = _run(CANDIDATES[:want], SUPPLIED)

    assert admitted == CANDIDATES[:want]
    starved = [s for s in CANDIDATES[:want] if s not in SUPPLIED]
    assert requests == [(starved[:DEMAND_GENERATION_MAX_PER_CALL], 1)]


@pytest.mark.parametrize('want', [5, 10, 15])
def test_reads_supply_for_the_admitted_senses_only(want):
    _, _, chunks = _run(CANDIDATES[:want], SUPPLIED)

    assert chunks == [CANDIDATES[:want]]


def test_with_everything_supplied_requests_no_generation():
    admitted, requests, _ = _run(CANDIDATES[:5], set(CANDIDATES))

    assert admitted == CANDIDATES[:5]
    assert requests == []


def test_subscribed_words_have_a_cap_of_their_own():
    n = DEMAND_GENERATION_MAX_PER_CALL
    _, requests, _ = _run(CANDIDATES[:n + 1], (), eligible=CANDIDATES[100:100 + n + 1])
    assert sorted(requests) == [(CANDIDATES[:n], 1), (CANDIDATES[100:100 + n], 1)]


def test_nothing_admitted_and_nothing_subscribed_reads_nothing():
    assert _run([], SUPPLIED) == ([], [], [])
