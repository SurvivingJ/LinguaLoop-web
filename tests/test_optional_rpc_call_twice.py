"""``call_twice``: a stalled read-or-grade function gets a second try, other errors do not."""

from types import SimpleNamespace

import httpx
import pytest
from postgrest.exceptions import APIError

from services import optional_rpc


class _DB:
    def __init__(self, *outcomes):
        self.outcomes, self.calls = list(outcomes), []
        self.postgrest = SimpleNamespace(session=SimpleNamespace(timeout=30))

    def rpc(self, name, params):
        def execute():
            self.calls.append((params, self.postgrest.session.timeout))
            out = self.outcomes.pop(0)
            if isinstance(out, Exception):
                raise out
            return SimpleNamespace(data=out)
        return SimpleNamespace(execute=execute)


def _api_error(code):
    return APIError({'code': code, 'message': 'x', 'hint': None, 'details': None})


@pytest.mark.parametrize('stall', [httpx.ReadTimeout('slow'), httpx.RemoteProtocolError('gone'), _api_error('57014')])
def test_a_stall_is_tried_once_more(stall):
    db = _DB(stall, ['row'])
    assert optional_rpc.call_twice(db, 'f', {'a': 1}, second_params={'a': None}) == ['row']
    # The first try is cut short; the second has the client's own time, which is restored.
    assert db.calls == [({'a': 1}, optional_rpc.FIRST_TRY_S), ({'a': None}, 30)]


def test_the_first_answer_is_enough():
    db = _DB(['row'])
    assert optional_rpc.call_twice(db, 'f', {}) == ['row'] and len(db.calls) == 1
    assert db.postgrest.session.timeout == 30


def test_a_refusal_is_not_tried_again():
    db = _DB(_api_error('P0001'))
    with pytest.raises(APIError):
        optional_rpc.call_twice(db, 'f', {})
    assert len(db.calls) == 1


def test_the_second_stall_is_raised():
    db = _DB(httpx.ReadTimeout('slow'), httpx.ReadTimeout('slow'))
    with pytest.raises(httpx.ReadTimeout):
        optional_rpc.call_twice(db, 'f', {})
