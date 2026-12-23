"""Trusted devices: a failed or repeated restore must not look like theft."""

from datetime import timedelta
from unittest.mock import MagicMock

import pytest

from config import Config
from services import device_service as ds
from services.device_service import REPLAY_GRACE, DeviceService


class FakeTable:
    """The few PostgREST calls DeviceService makes, over a list of dicts."""

    def __init__(self, rows):
        self.rows, self.filters, self.op, self.values = rows, [], 'select', None

    def select(self, *_):
        return self

    def insert(self, row):
        self.op, self.values = 'insert', row
        return self

    def update(self, values):
        self.op, self.values = 'update', values
        return self

    def eq(self, column, value):
        self.filters.append(lambda r: r.get(column) == value)
        return self

    def is_(self, column, _null):
        self.filters.append(lambda r: r.get(column) is None)
        return self

    def limit(self, _):
        return self

    def execute(self):
        if self.op == 'insert':
            self.rows.append({'id': f'row-{len(self.rows)}', 'revoked_at': None,
                              'revoked_reason': None, **self.values})
            return MagicMock(data=[self.rows[-1]])
        hits = [r for r in self.rows if all(f(r) for f in self.filters)]
        if self.op == 'update':
            for r in hits:
                r.update(self.values)
        return MagicMock(data=[dict(r) for r in hits])


@pytest.fixture
def db():
    tables = {'trusted_devices': [], 'users': [{'id': 'u1', 'email': 'learner@test.invalid'}]}
    fake = MagicMock(tables=tables)
    fake.table.side_effect = lambda name: FakeTable(tables[name])
    return fake


@pytest.fixture
def svc(db):
    return DeviceService(supabase_admin=db)


def _live(db):
    return [r for r in db.tables['trusted_devices'] if r['revoked_at'] is None]


def _restore(svc, raw):
    checked = svc.check_token(raw)
    return svc.rotate(checked['row'])[0] if checked else None


def _advance(monkeypatch, delta):
    later = ds._now() + delta
    monkeypatch.setattr(ds, '_now', lambda: later)


def test_checking_a_token_changes_nothing(svc, db):
    raw, _ = svc.issue_device_token('u1')
    before = [dict(r) for r in db.tables['trusted_devices']]
    assert svc.check_token(raw)['user_id'] == 'u1'
    assert svc.check_token(raw) is not None
    assert db.tables['trusted_devices'] == before


def test_rotation_keeps_the_device_and_retires_the_old_token(svc, db):
    raw, _ = svc.issue_device_token('u1')
    new = _restore(svc, raw)
    old_row, new_row = db.tables['trusted_devices']
    assert old_row['revoked_reason'] == 'rotated'
    assert new_row['device_id'] == old_row['device_id'] and new_row['generation'] == 2
    assert svc.check_token(new) is not None


def test_second_tab_or_lost_answer_restores_within_the_grace_period(svc, monkeypatch):
    raw, _ = svc.issue_device_token('u1')
    first = _restore(svc, raw)
    _advance(monkeypatch, REPLAY_GRACE - timedelta(seconds=5))
    second = _restore(svc, raw)
    # Whichever cookie the browser ended up with, it works.
    assert svc.check_token(first) and svc.check_token(second)


def test_replays_do_not_extend_the_grace_period(svc, monkeypatch):
    raw, _ = svc.issue_device_token('u1')
    _restore(svc, raw)
    _advance(monkeypatch, REPLAY_GRACE - timedelta(seconds=5))
    assert _restore(svc, raw)
    _advance(monkeypatch, timedelta(seconds=10))
    assert svc.check_token(raw) is None


def test_late_reuse_revokes_that_device_only(svc, monkeypatch):
    phone, _ = svc.issue_device_token('u1')
    laptop, _ = svc.issue_device_token('u1')
    current = _restore(svc, phone)
    _advance(monkeypatch, REPLAY_GRACE + timedelta(seconds=1))
    assert svc.check_token(phone) is None
    assert svc.check_token(current) is None
    assert svc.check_token(laptop) is not None


def test_logout_ends_every_token_of_the_device_and_the_grace_period(svc, db):
    raw, _ = svc.issue_device_token('u1')
    first, second = _restore(svc, raw), _restore(svc, raw)
    svc.revoke_by_raw_token(second)
    assert _live(db) == []
    assert not any(svc.check_token(t) for t in (raw, first, second))


def test_expired_and_unknown_tokens_are_refused(svc, monkeypatch):
    raw, _ = svc.issue_device_token('u1')
    assert svc.check_token('') is None
    assert svc.check_token('never-issued') is None
    _advance(monkeypatch, Config.REMEMBER_DEVICE_DURATION + timedelta(days=1))
    assert svc.check_token(raw) is None


# ---- the route: mint first, rotate after ------------------------------------

@pytest.fixture
def restore(client, db):
    from routes.auth import auth_bp
    auth_bp.device_service = DeviceService(supabase_admin=db)
    auth_bp.auth_service = MagicMock()
    auth_bp.auth_service.get_user_profile.return_value = {'success': False}
    raw, _ = auth_bp.device_service.issue_device_token('u1')
    client.set_cookie(Config.DEVICE_COOKIE_NAME, raw, domain='localhost', path=Config.DEVICE_COOKIE_PATH)

    def call(minted):
        auth_bp.auth_service.mint_session_for_user.return_value = minted
        return client.post('/api/auth/device-restore')
    return call


MINTED = {'success': True, 'jwt_token': 'jwt', 'refresh_token': 'r'}


def _device_cookies(resp):
    return [c for c in resp.headers.getlist('Set-Cookie') if c.startswith(Config.DEVICE_COOKIE_NAME + '=')]


def test_a_failed_mint_keeps_the_cookie_and_the_next_try_works(restore, db):
    resp = restore({'success': False})
    assert resp.status_code == 503
    assert _device_cookies(resp) == []
    assert len(_live(db)) == 1
    resp = restore(MINTED)
    assert resp.status_code == 200 and resp.get_json()['jwt_token'] == 'jwt'
    assert len(_device_cookies(resp)) == 1


def test_a_database_failure_is_not_an_invalid_token(restore, db):
    db.table.side_effect = RuntimeError('connection reset')
    resp = restore(MINTED)
    assert resp.status_code == 503
    assert _device_cookies(resp) == []


def test_a_failed_rotation_still_signs_in_on_the_old_cookie(restore, monkeypatch):
    monkeypatch.setattr(DeviceService, 'rotate', MagicMock(side_effect=RuntimeError('insert failed')))
    resp = restore(MINTED)
    assert resp.status_code == 200
    assert _device_cookies(resp) == []


# ---- refresh: "could not ask" vs "refused" ----------------------------------

@pytest.mark.parametrize('result, status', [
    ({'success': False, 'error': 'x', 'unavailable': True}, 503),
    ({'success': False, 'error': 'x', 'unavailable': False}, 401),
])
def test_refresh_status_tells_an_outage_from_a_refusal(client, result, status):
    from routes.auth import auth_bp
    auth_bp.auth_service = MagicMock()
    auth_bp.auth_service.refresh_session.return_value = result
    client.set_cookie(Config.REFRESH_COOKIE_NAME, 'r', domain='localhost', path=Config.REFRESH_COOKIE_PATH)
    assert client.post('/api/auth/refresh-token').status_code == status


def test_which_auth_errors_count_as_unavailable():
    from gotrue.errors import AuthApiError, AuthInvalidCredentialsError, AuthRetryableError
    from services.auth_service import _is_unavailable
    assert _is_unavailable(AuthRetryableError('x', 0))
    assert _is_unavailable(ConnectionError('x'))
    assert _is_unavailable(AuthApiError('rate limited', 429, None))
    assert _is_unavailable(AuthApiError('down', 502, None))
    assert not _is_unavailable(AuthApiError('Invalid Refresh Token', 400, None))
    assert not _is_unavailable(AuthInvalidCredentialsError('x'))
