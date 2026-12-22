"""Batched vector writes in scripts/backfill_sense_embeddings.py (code review 2026-12-11)."""

from types import SimpleNamespace

from scripts import backfill_sense_embeddings as bse


class _Call:
    def __init__(self, db, kind, payload):
        self.db, self.kind, self.payload = db, kind, payload

    def eq(self, _col, val):
        self.payload = (self.payload, val)
        return self

    def execute(self):
        if self.kind == 'rpc' and self.db.rpc_fails:
            raise RuntimeError('function set_sense_embeddings does not exist')
        self.db.calls.append((self.kind, self.payload))
        return SimpleNamespace(data=[])


class _Table:
    def __init__(self, db):
        self.db = db

    def update(self, values, returning=None):
        return _Call(self.db, 'update', values)


class _DB:
    def __init__(self, rpc_fails=False):
        self.rpc_fails, self.calls = rpc_fails, []

    def rpc(self, name, params):
        return _Call(self, 'rpc', (name, params))

    def table(self, _name):
        return _Table(self)


def _pairs(n):
    return [(i, [0.0, 1.0]) for i in range(n)]


def test_vectors_go_in_chunks_through_one_rpc_call_each():
    db = _DB()
    assert bse.store_vectors(db, _pairs(250), {}) == (250, 0)
    assert [k for k, _ in db.calls] == ['rpc', 'rpc', 'rpc']
    sizes = [len(p[1]['p_rows']) for _, p in db.calls]
    assert sizes == [100, 100, 50]


def test_missing_rpc_falls_back_to_row_updates_and_stays_there():
    db, state = _DB(rpc_fails=True), {}
    assert bse.store_vectors(db, _pairs(3), state) == (3, 0)
    assert [k for k, _ in db.calls] == ['update'] * 3
    assert state == {'rpc': False}
