"""Static checks of the ADR-090 migration and of the script that rebuilds the cached options."""
from pathlib import Path
from types import SimpleNamespace

from scripts import build_calibration_distractor_cache as build

M = Path(__file__).resolve().parent.parent / 'migrations'


def _read(name):
    return (M / name).read_text(encoding='utf-8')


def test_a_foil_is_checked_against_every_sense_of_the_word():
    sql = _read('calibration_distractors_not_also_correct.sql')
    picker = sql[sql.index('FUNCTION public.semantic_distractors('):sql.index('DROP FUNCTION')]
    pool = picker[picker.index('WITH pool AS'):picker.index('shown AS')]
    assert pool.index('1 - v_cos_max') < pool.index('LIMIT v_pool')      # else a common word gets no foils
    assert 'unnest(v_sense_vectors) h' in picker
    assert picker.count('WHERE s.vocab_id = v_vocab_id') == 2            # vectors and glosses of all its senses
    assert "definition_gloss_words(p.definition) && coalesce(v_gloss_words, '{}')" in picker
    assert "v.lemma !~ ('[' || v_ideographs || ']')" in picker
    assert 'ORDER BY r.same_pos DESC, r.freq_tier, r.similarity DESC' in picker


def test_cached_options_are_replaced_in_place_and_rollback_restores_the_old_functions():
    sql = _read('calibration_distractors_not_also_correct.sql')
    assert 'DROP FUNCTION IF EXISTS public.calibration_cache_distractors_chunk(smallint, smallint, text, integer);' in sql
    assert 'c.built_at >= p_rebuild_before' in sql and 'm.attempted_at >= p_rebuild_before' in sql
    loop = sql[sql.index('    LOOP\n'):]
    assert loop.index('DELETE FROM calibration_distractor_cache c') < loop.index('calibration_fill_distractor_cache(')
    rb = _read('calibration_distractors_not_also_correct_rollback.sql')
    old = _read('sense_vectors_native_standard_512.sql')
    start = old.index('CREATE OR REPLACE FUNCTION public.semantic_distractors(')
    assert old[start:old.index('$function$;', start)] in rb
    assert 'calibration_cache_distractors_chunk(smallint, smallint, text, integer, timestamptz);' in rb


class _Db:
    """Offers `chunks` answers of the chunk function, then nothing."""
    def __init__(self, chunks):
        self.chunks, self.calls = list(chunks), []

    def rpc(self, name, params):
        self.calls.append(params)
        n = self.chunks.pop(0) if self.chunks else 0
        rows = [{'anchors_processed': n, 'anchors_filled': n, 'anchors_short': 0}]
        return SimpleNamespace(execute=lambda: SimpleNamespace(data=rows))


def test_rebuild_runs_until_no_old_row_is_left_and_never_forever(capsys):
    db = _Db([25, 25, 10])
    build._build_pair(db, 1, 2, 'definition', 25, 60, '2026-12-26T12:00:00+00:00')
    assert len(db.calls) == 4 and db.calls[0]['p_rebuild_before'] == '2026-12-26T12:00:00+00:00'
    assert 'FINISHED 60 anchors' in capsys.readouterr().out
    db = _Db([25] * 100)
    build._build_pair(db, 1, 2, 'definition', 25, 60, None)
    assert len(db.calls) == 3 and 'STALLED' in capsys.readouterr().out
