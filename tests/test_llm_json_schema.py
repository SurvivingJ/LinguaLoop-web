"""Structured outputs: Pydantic schemas go out as response_format json_schema."""

from typing import Optional
from unittest.mock import patch

import httpx
import pytest
from openai import BadRequestError, NotFoundError
from pydantic import BaseModel, Field

import services.llm_service as svc
from services import llm_json_schema as js


class Inner(BaseModel):
    word: str = Field(min_length=1, description='the word')
    note: Optional[str] = None


class Outer(BaseModel):
    """A long developer docstring that should not be sent to the provider."""
    items: list[Inner] = Field(min_length=1)
    count: int = 0
    tag: str = Field(default='x', pattern='^[a-z]$')


class WithMap(BaseModel):
    ratings: dict[str, int]


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.delenv('LLM_JSON_SCHEMA', raising=False)
    monkeypatch.setattr(svc.call_llm.retry, 'sleep', lambda *_a, **_k: None)
    svc._JSON_SCHEMA_REFUSED.clear()
    yield
    svc._JSON_SCHEMA_REFUSED.clear()


def _objects(node, out=None):
    out = [] if out is None else out
    if isinstance(node, dict):
        if 'properties' in node:
            out.append(node)
        for v in node.values():
            _objects(v, out)
    elif isinstance(node, list):
        for v in node:
            _objects(v, out)
    return out


# ---------------------------------------------------------------------------
# Conversion
# ---------------------------------------------------------------------------

def test_strict_schema_closes_every_object_and_requires_every_field():
    rf = js.response_format_for(Outer)
    assert rf['type'] == 'json_schema'
    body = rf['json_schema']
    assert body['strict'] is True and body['name'] == 'Outer'
    objs = _objects(body['schema'])
    assert len(objs) == 2
    for o in objs:
        assert o['additionalProperties'] is False
        assert o['required'] == list(o['properties'])


def test_optional_none_field_stays_nullable():
    note = js.response_format_for(Outer)['json_schema']['schema']['$defs']['Inner']['properties']['note']
    assert {'type': 'null'} in note['anyOf']


def test_unsupported_keywords_and_root_docstring_are_dropped():
    schema = js.response_format_for(Outer)['json_schema']['schema']
    text = repr(schema)
    for kw in ("'default'", "'minLength'", "'pattern'"):
        assert kw not in text
    assert 'description' not in schema                         # class docstring
    assert schema['$defs']['Inner']['properties']['word']['description'] == 'the word'
    assert schema['properties']['items']['minItems'] == 1      # supported, kept


def test_a_free_form_map_is_sent_non_strict():
    body = js.response_format_for(WithMap)['json_schema']
    assert body['strict'] is False
    assert body['schema']['properties']['ratings']['additionalProperties'] == {'type': 'integer'}


def test_every_answer_the_strict_schema_allows_validates():
    # Strict makes defaulted fields required; a full answer is still valid.
    Outer.model_validate({'items': [{'word': 'a', 'note': None}], 'count': 0, 'tag': 'x'})


# ---------------------------------------------------------------------------
# call_llm wiring
# ---------------------------------------------------------------------------

class _Msg:
    def __init__(self, c):
        self.content = c


class _Resp:
    def __init__(self, c):
        self.choices = [type('C', (), {'message': _Msg(c)})()]
        self.usage = None
        self.model = None


class _Client:
    base_url = 'http://localhost:11434/v1'

    def __init__(self, behaviours):
        self.behaviours = list(behaviours)
        self.payloads = []
        self.chat = type('Chat', (), {'completions': self})()

    def create(self, **payload):
        self.payloads.append(payload)
        b = self.behaviours.pop(0) if len(self.behaviours) > 1 else self.behaviours[0]
        if isinstance(b, Exception):
            raise b
        return _Resp(b)


OK = '{"items": [{"word": "a", "note": null}], "count": 1, "tag": "x"}'


def _err(cls, status, msg):
    req = httpx.Request('POST', 'http://x')
    return cls(msg, response=httpx.Response(status, request=req), body=None)


def _call(client, **kw):
    with patch.object(svc, 'get_client', return_value=client), patch.object(svc, '_log_llm_call'):
        return svc.call_llm('p', model='m1', provider='ollama', schema=Outer,
                            response_format=kw.pop('response_format', 'json_object'), **kw)


def test_json_object_with_schema_sends_json_schema():
    client = _Client([OK])
    out = _call(client)
    assert isinstance(out, Outer)
    assert client.payloads[0]['response_format'] == js.response_format_for(Outer)


def test_switch_off_restores_json_object(monkeypatch):
    monkeypatch.setenv('LLM_JSON_SCHEMA', 'off')
    client = _Client([OK])
    _call(client)
    assert client.payloads[0]['response_format'] == {'type': 'json_object'}


def test_plain_json_callers_are_unchanged():
    client = _Client([OK])
    _call(client, response_format='json')
    assert 'response_format' not in client.payloads[0]


def test_json_object_without_schema_is_unchanged():
    client = _Client(['{"a": 1}'])
    with patch.object(svc, 'get_client', return_value=client), patch.object(svc, '_log_llm_call'):
        assert svc.call_llm('p', model='m1', provider='ollama', response_format='json_object') == {'a': 1}
    assert client.payloads[0]['response_format'] == {'type': 'json_object'}


@pytest.mark.parametrize('exc', [
    _err(BadRequestError, 400, "Invalid parameter: 'response_format' of type 'json_schema' is not supported"),
    _err(NotFoundError, 404, 'No endpoints found that can handle the requested parameters.'),
])
def test_a_refusal_falls_back_to_json_object_and_is_remembered(exc):
    client = _Client([exc, OK, OK])
    assert isinstance(_call(client), Outer)
    assert [p['response_format']['type'] for p in client.payloads] == ['json_schema', 'json_object']
    assert 'm1' in svc._JSON_SCHEMA_REFUSED
    _call(client)
    assert client.payloads[-1]['response_format'] == {'type': 'json_object'}


def test_an_unrelated_400_is_not_retried():
    client = _Client([_err(BadRequestError, 400, 'max_tokens is too large')])
    with pytest.raises(BadRequestError):
        _call(client)
    assert len(client.payloads) == 1 and not svc._JSON_SCHEMA_REFUSED


def test_a_failed_fallback_does_not_blame_json_schema():
    exc = _err(BadRequestError, 400, 'response_format: bad request')
    client = _Client([exc, _err(BadRequestError, 400, 'still bad')])
    with pytest.raises(BadRequestError):
        _call(client)
    assert not svc._JSON_SCHEMA_REFUSED


def test_claude_cli_treats_json_schema_like_json_object():
    import inspect
    from services import claude_cli_client
    assert "('json_object', 'json_schema')" in inspect.getsource(claude_cli_client)


# ---------------------------------------------------------------------------
# scripts/audit_prompt_cache_prefix.py (read-only estimate)
# ---------------------------------------------------------------------------

def test_cache_prefix_estimate():
    from scripts.audit_prompt_cache_prefix import analyse, est_tokens
    assert est_tokens('abcd' * 10) == 10 and est_tokens('漢字かな') == 4
    fixed = 'x' * 8000                                   # ~2000 tokens of instructions
    late = analyse(fixed + '\nWord: {lemma}')
    early = analyse('Word: {lemma}\n' + fixed)
    assert late['cacheable_now'] and late['gain_tok'] == 0
    assert not early['cacheable_now'] and early['fixed_prefix_tok'] == 1
    assert early['gain_tok'] > 1900
    assert analyse('{{not_a_placeholder}} ' + fixed)['cacheable_now']
