"""Grading-provider refusals (quota / key limit / auth) for Dual Translation.

Every grader path swallows model-call exceptions on purpose: a failed call
"fails open" for that role and the grade comes back provisional, so the learner
can re-submit (TASK-628). That is right for a timeout or a malformed response,
and wrong when the provider has *refused* the call: an exhausted key limit
(OpenRouter 403), no credits (402), a revoked key (401) or a used-up daily quota
(429 "free-models-per-day"). Those never succeed on an immediate retry, so the
submit route must say "grading is temporarily unavailable" instead.

This module records, per grading request, what each model call did, without
changing the grader functions' return contracts:

    with provider_errors.capture() as calls:
        contract = grade_submission(...)
    if calls.refused_without_answer():
        ...  # GRADING_UNAVAILABLE, nothing saved

It also decides when a refusal makes the rest of the grading chain pointless
(the circuit breaker, ``dooms_chain`` / ``circuit_open``): every grader call
goes through the same OpenRouter key (``llm_service.get_client(provider=
'openrouter')`` at every call site), so a key/account-level refusal dooms
every later call in the chain, while a per-model limit may not doom a
fallback on another model. The cascade checks ``circuit_open`` between
stages and stops instead of paying for calls that will be refused the same
way; the outcome is the one the full chain would have produced (no grade,
nothing saved, the route's GRADING_UNAVAILABLE).

The grader call sites (``grader_cascade._call_tier`` / ``_invoke_model`` and
``single_call_grader._attempt``) call ``note_answer`` when the provider returned
a response (even an unusable one) and ``note_failure`` when the call raised.
Outside ``capture()`` both are no-ops. The recorder lives in a ``ContextVar``;
code that hands a call to a worker thread must run it in
``contextvars.copy_context()`` (the copy shares the same recorder object).
"""

from __future__ import annotations

import contextlib
import contextvars
import json
import logging
from dataclasses import dataclass, field
from typing import Iterator, Optional

logger = logging.getLogger(__name__)

# Stable error code the submit route returns and the clients key on.
ERROR_CODE = "GRADING_UNAVAILABLE"

# Kinds of refusal (logged for the operator).
KIND_AUTH = "auth"            # 401: key missing, invalid or revoked
KIND_CREDITS = "credits"      # 402: no credits / payment required
KIND_FORBIDDEN = "forbidden"  # 403: key limit reached (OpenRouter), key disabled
KIND_QUOTA = "quota"          # 429 whose message names a daily quota / credits

# 429 is usually a short per-minute rate limit (transient: the existing
# provisional/retry path is right for it). It is a refusal only when the
# provider says a quota or credit limit is exhausted.
_QUOTA_MARKERS = (
    "per-day", "per day", "perday", "daily", "quota", "credit", "insufficient",
    "key limit", "billing", "exceeded your", "limit exceeded for key",
)
# A 403 that is a content-moderation verdict is not a key/limit problem.
_MODERATION_MARKERS = ("moderation", "flagged")

# Circuit-breaker markers (see dooms_chain). A refusal whose message names
# the *key* is key-level: the same key signs every grader call, so no later
# call in the chain can succeed. Other 403s (a model's access rules, an
# upstream provider's guardrail) and other quota 429s (an upstream
# provider's per-model quota) may be specific to the model just called, so
# they never short-circuit.
_KEY_LIMIT_MARKERS = (
    "key limit", "limit exceeded for key", "key disabled", "key is disabled",
)
# The free-model daily quota dooms only free models; a paid fallback is
# exactly the way out of it (the refusal message itself says so).
_FREE_QUOTA_MARKERS = ("free-models-per-day", "free models per day", "free-model", "free models")

_MESSAGE_CAP = 300


@dataclass
class Refusal:
    status: int
    kind: str
    slug: str
    role: str
    message: str

    def as_log_dict(self) -> dict:
        return {"status": self.status, "kind": self.kind, "slug": self.slug,
                "role": self.role, "message": self.message}


@dataclass
class CallRecorder:
    """What the model calls of one grading request did."""
    answered: int = 0
    failed: int = 0
    refusals: list = field(default_factory=list)
    # Every call that raised, refusal or not, in call order:
    # {slug, role, http_status, refused, error}. The submit route stores the
    # configured (v1/v2) flow's entries as dt_grading_call rows, so a failed
    # grade can be diagnosed from the database instead of the host log.
    failures: list = field(default_factory=list)

    def refused_without_answer(self) -> bool:
        """True when at least one call was refused by the provider and no call
        got any response at all — i.e. nothing graded this submission and an
        immediate retry would be refused again. A refusal followed by another
        model's answer (even a malformed one) is NOT this case: that grade, or
        its provisional state, stands as before."""
        return bool(self.refusals) and self.answered == 0

    def summary(self) -> list[dict]:
        return [r.as_log_dict() for r in self.refusals]

    def circuit_open(self, remaining_slugs=()) -> bool:
        """True when the chain should stop: a refusal that dooms every
        remaining call (``dooms_chain``) and no call has answered yet. Once
        any model has answered — even with malformed JSON — the existing
        fall-through/provisional semantics stand and this stays False."""
        return self.answered == 0 and any(
            dooms_chain(r, remaining_slugs) for r in self.refusals)


def _is_free_slug(slug) -> bool:
    return isinstance(slug, str) and slug.endswith(":free")


def dooms_chain(refusal: Refusal, remaining_slugs=()) -> bool:
    """True when ``refusal`` guarantees every remaining grader call fails
    the same way, so the chain may stop instead of paying for them.

    ``remaining_slugs`` names the models not yet called (``None``/empty for
    a slug the caller could not resolve). The rule is deliberately narrow —
    an ambiguous refusal never short-circuits:

    * auth (401): the key is missing/invalid/revoked. Every grader call
      signs with the same OpenRouter key, free models included. Dooms all.
    * forbidden (403): only when the message names the key (key limit
      reached, key disabled). Any other 403 may be specific to the model
      just called. Dooms all only in the key case.
    * credits (402): the account has no credits, so every *paid* model is
      refused — but a ``:free`` model needs no credits. Dooms only when
      every remaining slug is known and none is free; an unresolved slug
      might be free, so it blocks the short-circuit.
    * quota (429): only a key-limit message (dooms all, as above) or the
      free-models-per-day quota when every remaining slug is known to be
      free. A generic quota/daily/credit 429 may be an upstream provider's
      per-model limit that another model would not hit. Never otherwise.
    """
    remaining = list(remaining_slugs or ())
    message = (refusal.message or "").lower()
    if refusal.kind == KIND_AUTH:
        return True
    if refusal.kind == KIND_FORBIDDEN:
        return any(m in message for m in _KEY_LIMIT_MARKERS)
    if refusal.kind == KIND_CREDITS:
        return bool(remaining) and all(
            isinstance(s, str) and s and not _is_free_slug(s) for s in remaining)
    if refusal.kind == KIND_QUOTA:
        if any(m in message for m in _KEY_LIMIT_MARKERS):
            return True
        if any(m in message for m in _FREE_QUOTA_MARKERS):
            return bool(remaining) and all(_is_free_slug(s) for s in remaining)
        return False
    return False


_recorder: contextvars.ContextVar[Optional[CallRecorder]] = contextvars.ContextVar(
    "dt_grading_call_recorder", default=None,
)


@contextlib.contextmanager
def capture() -> Iterator[CallRecorder]:
    """Record the model calls made inside the block."""
    recorder = CallRecorder()
    token = _recorder.set(recorder)
    try:
        yield recorder
    finally:
        _recorder.reset(token)


@contextlib.contextmanager
def capture_if_absent() -> Iterator[CallRecorder]:
    """``capture()`` when no recorder is active, else the active one.

    The submit route captures so it can answer GRADING_UNAVAILABLE; other
    callers of ``grade_submission`` (eval harness, scripts) do not. The
    circuit breaker reads the recorder between grading stages, so the
    cascade ensures one exists for its own duration without ever shadowing
    a caller's recorder (a nested ``capture()`` would hide refusals from
    the route)."""
    existing = _recorder.get()
    if existing is not None:
        yield existing
    else:
        with capture() as recorder:
            yield recorder


def refused_without_answer() -> bool:
    """The active recorder's ``refused_without_answer``, False outside one."""
    rec = _recorder.get()
    return bool(rec is not None and rec.refused_without_answer())


def circuit_open(remaining_slugs=()) -> bool:
    """The active recorder's ``circuit_open``, False outside a capture."""
    rec = _recorder.get()
    return bool(rec is not None and rec.circuit_open(remaining_slugs))


def note_answer(slug: str = "", role: str = "") -> None:
    """The provider returned a response for this call (usable or not)."""
    rec = _recorder.get()
    if rec is not None:
        rec.answered += 1


def note_failure(exc: BaseException, slug: str = "", role: str = "") -> Optional[Refusal]:
    """A model call raised. Records (and returns) a ``Refusal`` when ``exc`` is
    a provider refusal, else counts it as an ordinary failure. Never raises."""
    try:
        refusal = classify(exc, slug=slug, role=role)
    except Exception:  # noqa: BLE001 — classification must never break grading
        refusal = None
    rec = _recorder.get()
    if rec is not None:
        if refusal is not None:
            rec.refusals.append(refusal)
        else:
            rec.failed += 1
        try:
            rec.failures.append({
                "slug": slug or "", "role": role or "",
                "http_status": _status_code(exc),
                "refused": refusal is not None,
                "error": failure_text(exc),
            })
        except Exception:  # noqa: BLE001 — recording must never break grading
            pass
    return refusal


def failure_text(exc: BaseException) -> str:
    """``"<ExceptionType>: <message>"`` capped to ``dt_grading_call.error``'s 300
    characters. The OpenAI SDK's status errors already put the provider's body
    (e.g. OpenRouter's "Key limit exceeded") in ``str(exc)``; the body is added
    only when the message does not already contain it."""
    text = _error_text(exc) if not _body_in_message(exc) else str(exc)
    return f"{type(exc).__name__}: {text}"[:_MESSAGE_CAP]


def _body_in_message(exc: BaseException) -> bool:
    """True when the exception message already says what its body says: the
    body itself, or the provider's ``error.message`` text, appears in it."""
    body = getattr(exc, "body", None)
    if body is None:
        return True
    message = str(exc)
    if str(body) in message:
        return True
    inner = body.get("error") if isinstance(body, dict) else None
    inner_text = inner.get("message") if isinstance(inner, dict) else None
    return isinstance(inner_text, str) and bool(inner_text) and inner_text in message


def classify(exc: BaseException, *, slug: str = "", role: str = "") -> Optional[Refusal]:
    """A ``Refusal`` when ``exc`` is a quota / auth / limit refusal from the
    provider, else None (timeouts, connection errors, 5xx, per-minute 429s,
    anything that is not an HTTP status error)."""
    status = _status_code(exc)
    if status is None:
        return None
    text = _error_text(exc)
    lowered = text.lower()
    if status == 401:
        kind = KIND_AUTH
    elif status == 402:
        kind = KIND_CREDITS
    elif status == 403:
        if any(m in lowered for m in _MODERATION_MARKERS):
            return None
        kind = KIND_FORBIDDEN
    elif status == 429:
        if not any(m in lowered for m in _QUOTA_MARKERS):
            return None
        kind = KIND_QUOTA
    else:
        return None
    return Refusal(status=status, kind=kind, slug=slug or "", role=role or "",
                   message=text[:_MESSAGE_CAP])


def _status_code(exc: BaseException) -> Optional[int]:
    """The HTTP status of an OpenAI-SDK ``APIStatusError`` (or anything shaped
    like one: ``status_code`` on the error or on its ``response``)."""
    for candidate in (getattr(exc, "status_code", None),
                      getattr(getattr(exc, "response", None), "status_code", None)):
        if isinstance(candidate, int):
            return candidate
    return None


def _error_text(exc: BaseException) -> str:
    parts = [str(exc)]
    body = getattr(exc, "body", None)
    if body is not None:
        try:
            parts.append(json.dumps(body, ensure_ascii=False, default=str))
        except (TypeError, ValueError):
            parts.append(str(body))
    return " ".join(p for p in parts if p)
