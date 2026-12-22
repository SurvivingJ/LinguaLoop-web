"""generate_counter_curation --ceiling: a spend that cannot be read stops the run."""

import pytest

from scripts import generate_counter_curation as gen

TARGETS = [('皿', ''), ('枚', ''), ('冊', '')]


@pytest.fixture
def processed(monkeypatch, tmp_path):
    done = []
    monkeypatch.setattr(gen, 'OUTPUT_DIR', str(tmp_path))
    monkeypatch.setattr(gen, 'admin_db', lambda: object())   # every query on it fails
    monkeypatch.setattr(gen, 'process_counter',
                        lambda _db, counter, *_a: done.append(counter) or {'nouns': []})
    return done


def test_unreadable_spend_stops_a_run_with_a_ceiling(processed, caplog):
    gen.run(TARGETS, False, 5, 0, ceiling=5.0)

    assert processed == ['皿']
    assert 'could not read the spend' in caplog.text


def test_unreadable_spend_does_not_stop_a_run_without_a_ceiling(processed, caplog):
    caplog.set_level('INFO')
    gen.run(TARGETS, False, 5, 0, ceiling=None)

    assert processed == ['皿', '枚', '冊']
    assert 'run spend: unknown' in caplog.text


@pytest.mark.parametrize('spent, expected', [(1.0, ['皿', '枚', '冊']), (5.0, ['皿'])])
def test_a_readable_spend_is_held_to_the_ceiling(processed, monkeypatch, spent, expected):
    monkeypatch.setattr(gen, '_spend_since', lambda *_a: spent)
    gen.run(TARGETS, False, 5, 0, ceiling=5.0)

    assert processed == expected
