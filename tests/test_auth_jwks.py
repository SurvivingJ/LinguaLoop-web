"""ES256 access tokens are verified locally against the project JWKS (TASK-1239)."""

import json
import time
from types import SimpleNamespace
from unittest.mock import MagicMock

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from flask import Flask

from middleware import auth

URL = 'https://proj.supabase.co'
ISS = f'{URL}/auth/v1'


def _key(kid):
    private = ec.generate_private_key(ec.SECP256R1())
    jwk = json.loads(jwt.algorithms.ECAlgorithm.to_jwk(private.public_key()))
    jwk.update({'kid': kid, 'alg': 'ES256', 'use': 'sig'})
    return private, jwk


KEY, JWK = _key('k1')
OTHER_KEY, _ = _key('k1')


class FakeJwks:
    """Stands in for PyJWKClient: serves a fixed key set, or fails like a network error."""

    def __init__(self, keys, fail=False):
        self.keys, self.fail, self.calls = keys, fail, 0

    def get_signing_key_from_jwt(self, token):
        self.calls += 1
        if self.fail:
            raise jwt.PyJWKClientConnectionError('Fail to fetch data from the url')
        kid = jwt.get_unverified_header(token).get('kid')
        for k in self.keys:
            if k['kid'] == kid:
                return jwt.PyJWK(k)
        raise jwt.PyJWKClientError(f'Unable to find a signing key that matches: "{kid}"')


@pytest.fixture
def ctx(monkeypatch):
    monkeypatch.setenv('SUPABASE_URL', URL)
    monkeypatch.setenv('AUTH_LOCAL_JWKS', 'true')
    monkeypatch.delenv('SUPABASE_JWT_SECRET', raising=False)
    monkeypatch.delenv('BATCH_SERVICE_TOKEN', raising=False)
    monkeypatch.setattr(auth, '_AUTH_CACHE_TTL', 60.0)
    auth.clear_auth_cache()
    gotrue = MagicMock()
    gotrue.auth.get_user.return_value = SimpleNamespace(user=SimpleNamespace(id='user-1', email='a@b.c'))
    monkeypatch.setattr(auth, '_get_supabase_client', lambda: gotrue)
    jwks = FakeJwks([JWK])
    monkeypatch.setattr(auth, '_get_jwks_client', lambda: jwks)
    with Flask(__name__).test_request_context('/x'):
        yield SimpleNamespace(gotrue=gotrue, jwks=jwks, monkeypatch=monkeypatch)
    auth.clear_auth_cache()


def _token(key=KEY, kid='k1', **overrides):
    payload = {'sub': 'user-1', 'email': 'a@b.c', 'role': 'authenticated', 'aud': 'authenticated',
               'iss': ISS, 'exp': int(time.time()) + 3600}
    payload.update(overrides)
    payload = {k: v for k, v in payload.items() if v is not None}
    return jwt.encode(payload, key, algorithm='ES256', headers={'kid': kid})


def test_valid_es256_token_needs_no_gotrue_call(ctx):
    claims, err = auth._authenticate(_token())
    assert err is None and claims['sub'] == 'user-1' and claims['role'] == 'authenticated'
    ctx.gotrue.auth.get_user.assert_not_called()


@pytest.mark.parametrize('overrides', [
    {'exp': int(time.time()) - 10},
    {'aud': 'something-else'},
    {'iss': 'https://evil.example/auth/v1'},
    {'iss': None},
    {'sub': None},
    {'role': 'service_role'},
    {'key': OTHER_KEY},          # right kid, wrong signature
])
def test_bad_es256_tokens_are_rejected_locally(ctx, overrides):
    claims, err = auth._authenticate(_token(**overrides))
    assert claims is None and err[1] == 401
    ctx.gotrue.auth.get_user.assert_not_called()


def test_unreachable_jwks_falls_back_to_gotrue(ctx):
    ctx.monkeypatch.setattr(auth, '_get_jwks_client', lambda: FakeJwks([JWK], fail=True))
    claims, err = auth._authenticate(_token())
    assert err is None and claims['sub'] == 'user-1'
    assert ctx.gotrue.auth.get_user.call_count == 1


def test_unknown_kid_falls_back_to_gotrue(ctx):
    claims, err = auth._authenticate(_token(kid='rotated'))
    assert err is None
    assert ctx.gotrue.auth.get_user.call_count == 1


def test_switch_off_uses_gotrue(ctx):
    ctx.monkeypatch.setenv('AUTH_LOCAL_JWKS', 'false')
    auth._authenticate(_token())
    assert ctx.jwks.calls == 0 and ctx.gotrue.auth.get_user.call_count == 1


def test_success_is_cached(ctx):
    token = _token()
    auth._authenticate(token)
    auth._authenticate(token)
    assert ctx.jwks.calls == 1


def test_revoked_token_is_refused_even_though_its_signature_is_valid(ctx):
    token = _token()
    auth.revoke_token(token)
    claims, err = auth._authenticate(token)
    assert claims is None and err[1] == 401


def test_real_client_points_at_the_project_jwks(monkeypatch):
    monkeypatch.setenv('SUPABASE_URL', URL + '/')
    auth.reset_jwks_client()
    client = auth._get_jwks_client()
    assert client.uri == f'{ISS}/.well-known/jwks.json'
    auth.reset_jwks_client()
