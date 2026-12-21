"""Pydantic model -> OpenAI-style ``response_format`` of type ``json_schema``.

call_llm sends this instead of ``{"type": "json_object"}`` when a caller asks
for ``json_object`` and passes a Pydantic ``schema``. With ``strict: true`` the
provider constrains decoding to the schema, so a malformed or off-shape answer
cannot come back from providers that support it; Pydantic still validates the
result afterwards, and the repair turn is unchanged.

Strict mode needs every object closed (``additionalProperties: false``) and
every property listed in ``required``. A field that may be omitted can only be
expressed as nullable, so:

* an optional field whose type already allows ``null`` (``x: T | None = None``)
  becomes required-but-nullable — the same set of valid answers;
* an optional field with a non-null default (``n: int = 0``, a list default)
  becomes required: the model always fills it, and every such answer is valid
  for the Pydantic model;
* a free-form map (``dict[str, T]``) cannot be closed, so a schema containing
  one is sent with ``strict: false`` (the provider uses it as guidance only).

Keywords strict decoding does not accept (``default``, ``minLength``,
``format`` ...) are dropped from what is sent; Pydantic still enforces them.
"""

from __future__ import annotations

import copy
import functools
import re

from pydantic import BaseModel

# Keywords kept in the schema sent to the provider. Everything else is dropped
# (Pydantic validates the full model after the call).
_KEEP = frozenset({
    'type', 'properties', 'required', 'additionalProperties', 'items', 'enum',
    'const', 'anyOf', '$ref', '$defs', 'description', 'title',
    'minItems', 'maxItems', 'minimum', 'maximum', 'exclusiveMinimum',
    'exclusiveMaximum', 'multipleOf',
})


class _NotStrict(Exception):
    pass


def _clean(node, strict: bool):
    """Copy ``node`` keeping only supported keywords; close every object.

    Raises _NotStrict when ``strict`` and the schema has a free-form map.
    """
    if isinstance(node, list):
        return [_clean(n, strict) for n in node]
    if not isinstance(node, dict):
        return node
    # Pydantic can wrap a $ref as allOf: [{$ref}] to attach a description.
    if 'allOf' in node and len(node['allOf']) == 1 and isinstance(node['allOf'][0], dict):
        merged = {k: v for k, v in node.items() if k != 'allOf'}
        merged.update(node['allOf'][0])
        node = merged
    if 'allOf' in node:
        raise _NotStrict('allOf')
    out = {}
    for key, value in node.items():
        if key not in _KEEP:
            continue
        if key in ('properties', '$defs'):
            out[key] = {name: _clean(sub, strict) for name, sub in value.items()}
        elif key in ('items', 'anyOf', 'additionalProperties'):
            out[key] = _clean(value, strict) if not isinstance(value, bool) else value
        else:
            out[key] = copy.deepcopy(value)
    if out.get('type') == 'object' or 'properties' in out:
        props = out.get('properties', {})
        required = set(node.get('required', []))
        if isinstance(out.get('additionalProperties'), dict):
            # A free-form map (dict[str, T]) cannot be closed.
            if strict:
                raise _NotStrict('map')
        else:
            out['additionalProperties'] = False
        out['required'] = list(props) if strict else sorted(required & set(props))
    return out


def _name(model: type[BaseModel]) -> str:
    return re.sub(r'[^A-Za-z0-9_-]', '_', model.__name__)[:64] or 'response'


@functools.lru_cache(maxsize=256)
def response_format_for(model: type[BaseModel]) -> dict:
    """The ``response_format`` payload for ``model`` (cached per class)."""
    schema = model.model_json_schema()
    try:
        cleaned, strict = _clean(schema, strict=True), True
    except _NotStrict:
        cleaned, strict = _clean(schema, strict=False), False
    # The model's class docstring is for developers; sending it costs tokens
    # on every call. Field descriptions stay.
    cleaned.pop('description', None)
    return {
        'type': 'json_schema',
        'json_schema': {'name': _name(model), 'strict': strict, 'schema': cleaned},
    }


def is_strict(model: type[BaseModel]) -> bool:
    return response_format_for(model)['json_schema']['strict']
