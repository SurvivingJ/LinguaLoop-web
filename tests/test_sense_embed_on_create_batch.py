"""Embed-on-create writes a word's vectors in one set_sense_embeddings call,
falling back to row-by-row updates when the RPC fails (code review item 13)."""

import threading

import pytest

from services.vocabulary.sense_generator import SenseGenerator


class _Exec:
    def __init__(self, fn):
        self._fn = fn

    def execute(self):
        return self._fn()


class FakeDB:
    def __init__(self, rpc_fails=False):
        self.rpc_calls, self.updates, self.rpc_fails = [], [], rpc_fails

    def rpc(self, name, params):
        def run():
            if self.rpc_fails:
                raise RuntimeError('function set_sense_embeddings does not exist')
            self.rpc_calls.append((name, params))
            return type('R', (), {'data': len(params['p_rows'])})()
        return _Exec(run)

    def table(self, name):
        db = self

        class _T:
            def update(self, values, returning=None):
                class _U:
                    def eq(self, col, val):
                        return _Exec(lambda: db.updates.append((name, col, val, values)))
                return _U()
        return _T()


class FakeEmbedder:
    def embed_batch(self, texts):
        return [[3.0, 4.0] + [0.0] * 1534 for _ in texts]


@pytest.fixture(autouse=True)
def _embedder(monkeypatch):
    import services.topic_generation.agents.embedder as emb
    monkeypatch.setattr(emb, 'EmbeddingService', FakeEmbedder)


def _gen(db):
    g = SenseGenerator.__new__(SenseGenerator)
    g._db, g._dry_run = db, False
    g._lock = threading.Lock()
    g.stats = {'embeddings_written': 0, 'embeddings_failed': 0}
    return g


def _rows(*ids):
    return [{'id': i, 'definition': f'def {i}', 'definition_level': 'standard',
             'definition_language_id': 1, 'word_language_id': 1} for i in ids]


def test_one_rpc_call_per_word_with_normalised_512d_vectors():
    db = FakeDB()
    g = _gen(db)
    written = _rows(11, 12) + [dict(_rows(13)[0], definition_level='simple')]  # simple row: no vector
    g._embed_new_senses('词', written)
    assert len(db.rpc_calls) == 1 and not db.updates
    name, params = db.rpc_calls[0]
    assert name == 'set_sense_embeddings'
    assert [r['id'] for r in params['p_rows']] == [11, 12]
    vec = params['p_rows'][0]['embedding']
    assert len(vec) == 512 and vec[:2] == pytest.approx([0.6, 0.8])
    assert g.stats == {'embeddings_written': 2, 'embeddings_failed': 0}


def test_rpc_failure_falls_back_to_row_updates_for_the_rest_of_the_run():
    db = FakeDB(rpc_fails=True)
    g = _gen(db)
    g._embed_new_senses('词', _rows(21, 22))
    assert [u[2] for u in db.updates] == [21, 22]
    assert g.stats['embeddings_written'] == 2
    assert g._embed_write_state == {'rpc': False}

    db.rpc_fails = False                      # later words do not retry the RPC
    g._embed_new_senses('字', _rows(23))
    assert not db.rpc_calls and [u[2] for u in db.updates] == [21, 22, 23]


def test_dry_run_writes_nothing():
    db = FakeDB()
    g = _gen(db)
    g._dry_run = True
    g._embed_new_senses('词', _rows(31))
    assert not db.rpc_calls and not db.updates


def test_runtime_code_does_not_import_from_scripts():
    """scripts/ is left out of the deploy (.slugignore): app code must not need it."""
    import re
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    pattern = re.compile(r'^\s*(from scripts(\.| import)|import scripts\.)', re.M)
    hits = [str(p.relative_to(root)) for d in ('services', 'routes', 'web', 'middleware')
            for p in (root / d).rglob('*.py') if pattern.search(p.read_text(encoding='utf-8'))]
    hits += [f for f in ('app.py', 'wsgi.py', 'config.py')
             if (root / f).exists() and pattern.search((root / f).read_text(encoding='utf-8'))]
    assert not hits, hits
