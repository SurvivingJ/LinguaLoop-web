"""Placement keeps knowledge_frame_bands() for an hour per process (code review 2026-12-11)."""

import pytest

import services.calibration_placement as cp
from services import placement_design as pd

FRAME = {'1:2': [10] * pd.N_BANDS}


@pytest.fixture
def rpc_calls(monkeypatch):
    calls = []

    def fake_rpc(name, params):
        calls.append(name)
        return dict(FRAME)

    monkeypatch.setattr(cp, '_rpc', fake_rpc)
    monkeypatch.setattr(cp, '_frame_cache', {'at': None, 'value': None})
    return calls


def test_frame_is_read_once_for_repeated_steps(rpc_calls):
    assert cp.frame_for(1, 2) == [10] * pd.N_BANDS
    assert cp.frame_for(1, 2) == [10] * pd.N_BANDS
    assert rpc_calls == ['knowledge_frame_bands']


def test_missing_pair_is_rechecked_once_before_404(rpc_calls):
    cp.frame_for(1, 2)
    with pytest.raises(cp.PlacementError):
        cp.frame_for(3, 2)
    assert rpc_calls == ['knowledge_frame_bands', 'knowledge_frame_bands']


def test_cache_expires(rpc_calls, monkeypatch):
    cp.frame_for(1, 2)
    cp._frame_cache['at'] -= cp.FRAME_TTL_S + 1
    cp.frame_for(1, 2)
    assert len(rpc_calls) == 2
