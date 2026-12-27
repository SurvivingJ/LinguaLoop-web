"""
Definition-language preference resolution.

Given senses already fetched in their word's own (native) language, swaps in
a cross-language gloss (written by .claude/skills/cross-language-glosses)
when a user's preferred definition
language differs from the word's own -- e.g. a Japanese word served to a
learner whose users.native_language_id is English gets its English gloss
instead of the Japanese definition, when one exists.

This is generation-time content's counterpart at SERVE time: exercise
content baked in by services/vocabulary_ladder/exercise_renderer.py is
shared across every user and stays in the word's own language on purpose
(the L2 immersion definition shown inside an exercise) -- this module only
touches definitions rendered fresh per request, where a specific user's
preference is known (vocab dojo, flashcards, exercise list fallback fill).

Falls back to the native definition silently when no gloss exists yet for
that (word, language) pair -- additive, best-effort substitution, never a
hard requirement.
"""

import logging

logger = logging.getLogger(__name__)

PAGE = 1000


def get_user_definition_language_id(db, user_id: str) -> int | None:
    """The learner's preferred definition language.

    Reuses users.native_language_id (TASK-607/619, dual translation) --
    "what language does this learner read" is the same question dual
    translation already asks, so this deliberately does not add a second
    setting.

    When it is unset (or cannot be read) this returns the configured default
    native language (Config.DEFAULT_NATIVE_LANGUAGE, English). Before
    2026-11-11 it returned None, which meant "definitions in the language being
    learned" -- a learner who never set a native language had every
    explanation in Chinese while learning Chinese, harder than the word being
    explained (decided with the developer after the browser walkthrough). The
    client also asks once for the native language (base.html), falling back to
    the browser language, then English.
    """
    return get_cached_native_language_id(db, user_id) or _default_definition_language_id()


def get_cached_native_language_id(db, user_id: str, *, raise_on_error: bool = False) -> int | None:
    """The learner's ``users.native_language_id`` as stored, or None when
    unset (or, unless ``raise_on_error``, unreadable) -- no default applied.

    This is the one cached read behind every native-language caller:
    ``get_user_definition_language_id`` above adds the configured default,
    while callers with their own fallback rule (dual translation's English
    L1, the particle drill's never-Japanese gloss, the word-upload queue's
    no-gloss-when-native) map None themselves, so routing them through here
    changes neither their fallback value nor -- with ``raise_on_error`` --
    whether a database error propagates. A missing users row is None, not
    an error (the read is ``limit(1)``, not ``single()``).
    """
    from services import user_settings_cache
    from services.request_cache import memo
    native = user_settings_cache.native_language(user_id)
    if native:
        return native
    native = memo(_request_key(user_id),
                  lambda: _read_native_language_id(db, user_id, raise_on_error=raise_on_error),
                  cache_none=False)
    if native:
        # Per process too (PATCH /api/users/native-language forgets it).
        user_settings_cache.remember_native_language(user_id, native)
    return native or None


def _request_key(user_id) -> tuple:
    return ('native_language_id', str(user_id))


def _read_native_language_id(db, user_id: str, *, raise_on_error: bool = False) -> int | None:
    try:
        rows = db.table('users').select('native_language_id').eq('id', user_id).limit(1).execute().data or []
        return rows[0].get('native_language_id') if rows else None
    except Exception as e:
        if raise_on_error:
            raise
        logger.warning("Could not resolve definition language for user %s: %s", user_id, e)
        return None


def remember_user_definition_language_id(user_id: str, native_language_id: int | None) -> None:
    """Seed the per-request memo with a value read on a pool thread (where the
    request cache is out of reach), so later reads in this GET reuse it."""
    if native_language_id:
        from services.request_cache import put
        put(_request_key(user_id), native_language_id)


def _default_definition_language_id() -> int | None:
    from config import Config
    return Config.LANGUAGE_CODE_TO_ID.get(getattr(Config, 'DEFAULT_NATIVE_LANGUAGE', 'en') or 'en')


def apply_definition_language_preference(
    db, rows: list[dict], preferred_language_id: int | None,
) -> None:
    """Mutate ``rows`` in place, substituting a gloss definition where one
    exists and is wanted.

    Each row must already carry: ``vocab_id``, ``sense_rank``,
    ``definition_level``, ``definition``, and ``language_id`` (the WORD's own
    language -- i.e. dim_vocabulary.language_id, NOT definition_language_id).

    Every row gets four keys stamped so callers can rely on them unconditionally:
    - ``definition_language_id``: the language the served ``definition`` is
      actually in (== preferred_language_id on a substitution, else the
      word's own language).
    - ``definition_is_gloss``: True only when a substitution happened.
    - ``definition_untranslated``: True when a gloss was wanted and this meaning
      has none, so ``definition`` is in the language being learned.
    - ``main_gloss``: for such a row, the gloss of the word's first meaning, or
      None. Another meaning, so a caller must label it.

    No-op substitution-wise (but still stamps the keys) when
    ``preferred_language_id`` is None or already matches a row's own language.
    """
    for r in rows:
        r['definition_is_gloss'] = False
        r['definition_language_id'] = r.get('language_id')
        r['definition_untranslated'] = False
        r['main_gloss'] = None

    if not preferred_language_id:
        return

    needed = [r for r in rows if r.get('language_id') != preferred_language_id]
    # Words whose language has a gloss pool loaded in this process
    # (definition_serving, warmed at start-up for zh->en and ja->en) are
    # served from it: the same llm_gloss rows, without a database read per
    # flashcards or test load (efficiency review 2026-12-19).
    needed = _fill_from_loaded_pools(needed, preferred_language_id)
    vocab_ids = sorted({r['vocab_id'] for r in needed if r.get('vocab_id') is not None})
    if not vocab_ids:
        return

    glosses: dict[tuple[int, int, str], str] = {}
    offset = 0
    while True:
        page = (
            db.table('dim_word_senses')
            .select('vocab_id, sense_rank, definition_level, definition')
            .eq('definition_language_id', preferred_language_id)
            .eq('source', 'llm_gloss')
            .in_('vocab_id', vocab_ids)
            .order('id')
            .range(offset, offset + PAGE - 1)
            .execute()
        ).data or []
        for g in page:
            glosses[(g['vocab_id'], g['sense_rank'], g['definition_level'])] = g['definition']
        if len(page) < PAGE:
            break
        offset += PAGE

    for r in needed:
        key = (r.get('vocab_id'), r.get('sense_rank'), r.get('definition_level'))
        _set_gloss(r, preferred_language_id, glosses.get(key),
                   glosses.get((r.get('vocab_id'), 1, r.get('definition_level'))))


def _set_gloss(row: dict, language_id: int, gloss: str | None, main_gloss: str | None) -> None:
    if gloss:
        row['definition'] = gloss
        row['definition_language_id'] = language_id
        row['definition_is_gloss'] = True
    else:
        row['definition_untranslated'] = True
        row['main_gloss'] = main_gloss or None


def _fill_from_loaded_pools(needed: list[dict], preferred_language_id: int) -> list[dict]:
    """Substitute glosses from loaded pools; return the rows still to look up."""
    try:
        from services.vocabulary_ladder.definition_serving import cached_pool
    except Exception:  # pragma: no cover - never blocks the database path
        return needed
    left = []
    pools: dict = {}
    for r in needed:
        lang = r.get('language_id')
        if lang not in pools:
            pools[lang] = cached_pool(lang, preferred_language_id) if lang is not None else None
        pool = pools[lang]
        if pool is None or r.get('vocab_id') is None:
            left.append(r)
            continue
        level = r.get('definition_level') or ''
        gloss, main = ((pool.glosses.get((r['vocab_id'], rank)) or {}).get(level)
                       for rank in (int(r.get('sense_rank') or 1), 1))
        _set_gloss(r, preferred_language_id, gloss, main)
    return left
