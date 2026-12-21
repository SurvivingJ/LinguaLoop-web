"""``NewWordAdmissionMixin._gate_and_admit`` -- admitted list, starved list and
the supply-gate read volume.

Intro session 1 needs no ladder exercises, so ``admitted = head[:want]``
whatever the supply; ``starved`` = the unsupplied senses among ``head[:want]``
(queued for generation); supply is read for those ``want`` senses only (a
single chunk).

DB-free: a fake ``exercises`` table records every select; ``_request_generation``
is replaced by a recorder.
"""

import pytest

from services.practice.constants import LADDER_MIN_EXERCISES_PER_SENSE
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

    def _request_generation(self, sense_ids, language_id):
        self.generation_requests.append((list(sense_ids), language_id))
        return len(sense_ids)


def _run(candidates, want, supplied_ids):
    db = _FakeDB({sid: LADDER_MIN_EXERCISES_PER_SENSE for sid in supplied_ids})
    svc = _Svc(db)
    admitted = svc._gate_and_admit(candidates, want, language_id=1)
    return admitted, svc.generation_requests, db.chunks


CANDIDATES = list(range(1000, 1000 + 400))
# A mix of supplied and unsupplied senses, inside and beyond the first `want`.
SUPPLIED = set(CANDIDATES[1::3]) | set(CANDIDATES[150:170])


@pytest.mark.parametrize('want', [5, 10, 15])
def test_admits_head_regardless_of_supply_and_reports_starved(want):
    admitted, requests, _ = _run(CANDIDATES, want, SUPPLIED)

    assert admitted == CANDIDATES[:want]
    expected_starved = [s for s in CANDIDATES[:want] if s not in SUPPLIED]
    assert requests == ([(expected_starved, 1)] if expected_starved else [])


@pytest.mark.parametrize('want', [5, 10, 15])
def test_reads_supply_for_the_admitted_senses_only(want):
    _, _, chunks = _run(CANDIDATES, want, SUPPLIED)

    assert len(chunks) == 1
    assert chunks[0] == CANDIDATES[:want]


def test_with_everything_supplied_requests_no_generation():
    admitted, requests, _ = _run(CANDIDATES, 5, set(CANDIDATES))

    assert admitted == CANDIDATES[:5]
    assert requests == []


def test_fewer_candidates_than_want():
    admitted, _, _ = _run([7, 8], 5, {8})
    assert admitted == [7, 8]


def test_empty_candidates_or_zero_want_reads_nothing():
    for candidates, want in (([], 5), (CANDIDATES, 0)):
        admitted, requests, chunks = _run(candidates, want, SUPPLIED)
        assert (admitted, requests, chunks) == ([], [], [])
