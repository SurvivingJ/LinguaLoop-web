"""Grading cascade orchestrator for dual-translation (TASK-606).

The "heart" of Feature 1: turns a Tier-0-unresolved submission into the full §2.2
contract (scores, overall_band, diff, errors[] with eager explanations, grader_trace).
Never persists anything — TASK-607's route handler owns the dt_grade/dt_error_instance
INSERTs; this module is a pure function of (gold, reproduction, config) -> contract dict.

Flow:
  1. services.dual_translation.tier0.grade_tier0 — reused unmodified. If it resolves
     (exact/near-exact), short-circuit straight to the contract; no model call.
  2. Single-call generative grader (ADR-044), the only model-call flow: one
     structured-output call, then its fallback model. When neither produces a
     usable grade the contract has no scores (overall_band None, provisional):
     never a silent full-marks default, and the route persists nothing so the
     learner's retry grades again. (The v1 tier1/tier2 and v2 Detector/Verifier
     flows were removed in the flag-removal work, 2026-12-21.)
  3. Eager explanation rendering: every decoded error's `explanation` is rendered from
     the active dt_taxonomy_version's per-subtype × per-L1 template table — never model
     prose, per ADR-015.

"""

from __future__ import annotations

import logging
import os
from typing import Optional

from services import language_registry
from services.dictation.tokenizer import normalize as _dictation_normalize
from services.dimension_service import DimensionService
from services.dual_translation import prompts, explainer
from services.dual_translation.tier0 import MAX_BAND, RUBRIC_DIMENSIONS, grade_tier0, _normalize_l2

logger = logging.getLogger(__name__)


_GENERIC_EXPLANATION_TEMPLATE = "corrected: {corrected_form}"

# Addition errors span zero width in the reference (TASK-624), so corrected_form
# is legitimately empty and the generic template above would render a dangling
# "corrected: ".
_GENERIC_ADDITION_EXPLANATION_TEMPLATE = "remove: {learner_form}"

# 'rubric' | 'taxonomy' -> the active version row's JSONB. Both only change when
# an operator activates a new version, so they're read once per process rather
# than once per submission. Entries are handed out by reference; every consumer reads them via .get() and none mutate,
# so nothing is copied on the hot path.
_cfg_cache: dict[str, dict] = {}


def clear_caches() -> None:
    """Test/ops hook: drop the cached rubric/taxonomy so the next load re-reads
    the DB (e.g. after an operator activates a new version)."""
    _cfg_cache.clear()


def grade_submission(
    db,
    *,
    passage_id: int,
    gold_l2: str,
    reproduction: str,
    l2_language_id: int,
    l1_language_id: int,
    age_tier: int,
    max_tier: str = "tier2",
    target_sense_ids: Optional[list[int]] = None,
    target_token_map: Optional[list] = None,
    target_lemmas: Optional[dict] = None,
) -> dict:
    """Grade one submission and return the §2.2 contract dict, plus — when the
    caller names ``target_sense_ids`` (TASK-910, the prestudy Produce stage) — a
    ``target_words`` list with one produced / variant / omitted row per sense.

    The cascade itself is ``_grade_cascade`` (unchanged contract). Target-word
    classification is a pure post-pass over the contract's diff/errors (see
    ``classify_target_words``); it never calls a model and never touches the
    DB — persistence of the per-word evidence is the route's job, exactly as
    for ``dt_error_instance`` rows.

    Args (target words only; the rest are documented on ``_grade_cascade``):
        target_sense_ids: primed senses to report on. ``None``/empty -> the
            contract is returned exactly as before, with no ``target_words`` key.
        target_token_map: ``[[surface, sense_id], ...]`` covering the gold
            window (the slice of ``tests.vocab_token_map`` between the window's
            sentence token spans), used to locate each sense's surface in the gold.
        target_lemmas: ``{sense_id: lemma}`` for the variant (lemma-present) rule.
    """
    contract = _grade_cascade(
        db,
        passage_id=passage_id,
        gold_l2=gold_l2,
        reproduction=reproduction,
        l2_language_id=l2_language_id,
        l1_language_id=l1_language_id,
        age_tier=age_tier,
        max_tier=max_tier,
    )
    if target_sense_ids:
        l2_code = DimensionService.get_language_code(l2_language_id) or ""
        contract["target_words"] = classify_target_words(
            target_sense_ids,
            token_map=target_token_map or [],
            gold=gold_l2,
            reproduction=reproduction,
            errors=contract.get("errors") or [],
            l2_code=l2_code,
            lemmas=target_lemmas or {},
        )
    return contract


# Status values for target-word rows (TASK-910).
TARGET_PRODUCED = "produced"
TARGET_VARIANT = "variant"
TARGET_OMITTED = "omitted"


def _target_norm(text: str, l2_code: str) -> str:
    """Normalisation for surface/lemma presence checks: Tier 0's width + kana
    fold, then case-fold (en) and whitespace removal (CJK)."""
    out = _normalize_l2(text or "", l2_code).casefold()
    if (l2_code or "").lower() in language_registry.cjk_codes():
        out = "".join(out.split())
    return out


def _gold_surfaces(token_map: list, gold: str) -> list[tuple[int, str, int, int]]:
    """``(sense_id, surface, gold_start, gold_end)`` for every sense-bearing token
    in ``token_map``, located left-to-right in the raw gold. Tokens concatenate
    to the gold within a sentence; the single space ``join_sentences`` inserts
    between en sentences is skipped by searching forward from the cursor. A
    token that cannot be found keeps a ``(-1, -1)`` span (no error-overlap)."""
    out: list[tuple[int, str, int, int]] = []
    pos = 0
    for entry in token_map or []:
        if not entry or len(entry) < 2:
            continue
        surface, sense_id = entry[0], entry[1]
        surface = surface or ""
        at = gold.find(surface, pos) if surface else -1
        if at >= 0:
            start, end = at, at + len(surface)
            pos = end
        else:
            start, end = -1, -1
        if sense_id:
            out.append((int(sense_id), surface, start, end))
    return out


def _overlapping_error(errors: list[dict], start: int, end: int) -> Optional[dict]:
    """First ``dt_error_instance``-shaped error whose ``span_reference`` overlaps
    the half-open gold span ``[start, end)``."""
    if start < 0 or end <= start:
        return None
    for err in errors or []:
        span = err.get("span_reference")
        if not isinstance(span, (list, tuple)) or len(span) != 2:
            continue
        try:
            a, b = int(span[0]), int(span[1])
        except (TypeError, ValueError):
            continue
        if a < end and b > start:
            return err
    return None


def classify_target_words(
    target_sense_ids: list[int],
    *,
    token_map: list,
    gold: str,
    reproduction: str,
    errors: list[dict],
    l2_code: str,
    lemmas: Optional[dict] = None,
) -> list[dict]:
    """Classify each primed sense as produced / variant / omitted (TASK-910).

    Per sense, with its surface(s) taken from the gold's token map:
      * ``produced`` — a surface (Tier 0-normalised) occurs in the reproduction;
      * ``variant``  — the lemma occurs instead, or a cascade error's
        ``span_reference`` overlaps the surface's position in the gold (the
        learner attempted the word and the model typed what went wrong; the
        error's subtype and learner form are attached);
      * ``omitted``  — none of the above.

    A sense absent from the token map (not in this window) is still reported,
    as ``omitted`` with ``in_gold`` None, so the client's table stays aligned
    with the primed list. Rows are returned in ``target_sense_ids`` order,
    de-duplicated.

    Row shape: ``{sense_id, status, in_gold, in_yours, lemma, error_subtype,
    learner_form, is_correct}`` — ``is_correct`` is the BKT evidence the route
    writes (produced, or a lemma variant -> True; an error-typed variant or an
    omission -> False).
    """
    lemmas = lemmas or {}
    surfaces = _gold_surfaces(token_map or [], gold or "")
    repro_norm = _target_norm(reproduction or "", l2_code)
    rows: list[dict] = []
    seen: set[int] = set()
    for raw in target_sense_ids or []:
        try:
            sense_id = int(raw)
        except (TypeError, ValueError):
            continue
        if sense_id in seen:
            continue
        seen.add(sense_id)
        mine = [t for t in surfaces if t[0] == sense_id]
        lemma = lemmas.get(sense_id) or lemmas.get(str(sense_id))
        in_gold = mine[0][1] if mine else None
        row = {
            "sense_id": sense_id,
            "status": TARGET_OMITTED,
            "in_gold": in_gold,
            "in_yours": None,
            "lemma": lemma,
            "error_subtype": None,
            "learner_form": None,
            "is_correct": False,
        }
        produced = next(
            (t for t in mine if t[1] and _target_norm(t[1], l2_code) in repro_norm), None,
        )
        if produced is not None:
            row.update(status=TARGET_PRODUCED, in_gold=produced[1], in_yours=produced[1], is_correct=True)
            rows.append(row)
            continue
        overlap = None
        for _sid, surface, start, end in mine:
            err = _overlapping_error(errors, start, end)
            if err is not None:
                overlap = (surface, err)
                break
        lemma_norm = _target_norm(lemma, l2_code) if lemma else ""
        if lemma_norm and lemma_norm in repro_norm:
            # The lemma was retrieved; a typed error on the same gold span says
            # the form was wrong (and names how), so it outranks the bare lemma
            # match for the evidence row.
            row.update(status=TARGET_VARIANT, in_yours=lemma, is_correct=True)
            if overlap is not None:
                surface, err = overlap
                row.update(
                    in_gold=surface,
                    in_yours=err.get("learner_form") or lemma,
                    error_subtype=err.get("subtype"),
                    learner_form=err.get("learner_form"),
                    is_correct=False,
                )
            rows.append(row)
            continue
        if overlap is not None:
            surface, err = overlap
            row.update(
                status=TARGET_VARIANT,
                in_gold=surface,
                in_yours=err.get("learner_form"),
                error_subtype=err.get("subtype"),
                learner_form=err.get("learner_form"),
                is_correct=False,
            )
        rows.append(row)
    return rows


def _grade_cascade(
    db,
    *,
    passage_id: int,
    gold_l2: str,
    reproduction: str,
    l2_language_id: int,
    l1_language_id: int,
    age_tier: int,
    max_tier: str = "tier2",
) -> dict:
    """Grade one submission end-to-end and return the §2.2 contract dict.

    Args:
        db: Supabase client, threaded through to the rubric/taxonomy reads.
        passage_id: dt_passage.id (Tier 0's cache key).
        gold_l2: dt_passage.l2_text (raw, NOT tier0-normalized — spans reported by
            the model are character offsets into this exact string).
        reproduction: dt_submission.reproduction (raw).
        l2_language_id: dim_languages.id of the language being graded.
        l1_language_id: dim_languages.id of the learner's L1 (selects which
            language explanations are rendered in).
        age_tier: 1-6 (ADR-003) — selects rubric band descriptors; naturalness
            visibility at tiers 1-2 is a UI concern (TASK-608), not handled here.
        max_tier: budget-gate hook for TASK-601: 'tier1' when the learner is
            at/over the daily token budget, else 'tier2'.
    """
    l2_code = DimensionService.get_language_code(l2_language_id)
    if not l2_code:
        raise ValueError(f"No dim_languages row for l2_language_id={l2_language_id}")
    l1_code = DimensionService.get_language_code(l1_language_id)
    if not l1_code:
        raise ValueError(f"No dim_languages row for l1_language_id={l1_language_id}")

    tier0_result = grade_tier0(passage_id, gold_l2, reproduction, l2_code)
    if tier0_result.resolved:
        return {
            "scores": tier0_result.scores,
            "overall_band": tier0_result.overall_band,
            "diff": tier0_result.diff,
            "errors": [],
            "grader_trace": tier0_result.grader_trace,
        }

    rubric_cfg = get_active_rubric(db)
    taxonomy_cfg = get_active_taxonomy(db)
    subtypes = _resolve_subtypes(taxonomy_cfg, l1_code, l2_code)
    # TASK-841: v5-slugged rubric exemplars → v6 slugs (no-op unless the loaded
    # taxonomy carries legacy_aliases, i.e. v6).
    rubric_cfg = alias_rubric_exemplars(rubric_cfg, taxonomy_cfg, subtypes)

    # ADR-044: the single-call generative grader is the only model-call flow.
    # On success its contract is returned as-is. If neither its primary nor its
    # fallback model produced a usable grade (or the loaded taxonomy's type list
    # is not the one hardcoded in its prompt), the contract carries no scores:
    # never a silent full-marks default. The route then persists nothing and
    # the learner is asked to try again.
    from services.dual_translation import single_call_grader  # lazy: it imports this module

    contract, failure = single_call_grader.grade(
        db,
        tier0_result=tier0_result,
        rubric_cfg=rubric_cfg,
        taxonomy_cfg=taxonomy_cfg,
        subtypes=subtypes,
        gold_l2=gold_l2,
        reproduction=reproduction,
        l2_code=l2_code,
        l1_code=l1_code,
        l2_language_id=l2_language_id,
        l1_language_id=l1_language_id,
        age_tier=age_tier,
    )
    if contract is not None:
        return contract
    return single_call_grader.no_grade_contract(db, tier0_result, failure)


def compute_overall_band(scores: dict[str, int], rubric_cfg: dict, l2_code: str) -> int:
    """Weighted mean of the 5 dimension scores, per dt_rubric_version.config
    (default weights overridden per-language), rounded to the nearest band
    and clipped to [1,4]. Falls back to an equal-weight mean if rubric_cfg has
    no weights configured yet (TASK-604 content may not exist)."""
    weights_cfg = (rubric_cfg or {}).get("weights", {})
    default_weights = weights_cfg.get("default", {})
    overrides = weights_cfg.get("by_language", {}).get(l2_code, {})

    raw_weights = {
        dim: overrides.get(dim, default_weights.get(dim, 1.0 / len(RUBRIC_DIMENSIONS)))
        for dim in RUBRIC_DIMENSIONS
    }
    total_weight = sum(raw_weights.values()) or 1.0
    weighted_sum = sum(scores.get(dim, MAX_BAND) * (w / total_weight) for dim, w in raw_weights.items())

    band = round(weighted_sum)
    return max(1, min(MAX_BAND, band))


def get_active_rubric(db) -> dict:
    """Load the active dt_rubric_version row's config. No silent fallback —
    an operator must seed + activate a row (TASK-604); mirrors
    services.prompt_service.get_template_config's contract.

    Cached process-wide after the first successful read; call `clear_caches()`
    to pick up a newly activated version."""
    if "rubric" not in _cfg_cache:
        _cfg_cache["rubric"] = _fetch_active_config(
            db,
            table="dt_rubric_version",
            column="config",
            missing_msg="No active dt_rubric_version row. Seed + activate one (TASK-604).",
        )
    return _cfg_cache["rubric"]


def taxonomy_version_pin() -> Optional[int]:
    """TASK-841: the `DT_TAXONOMY_VERSION` env pin, read at call time (so an eval
    harness / staging / rollback drill can grade under a chosen version without
    touching the DB active flag). Unset or blank → None → today's behaviour
    (highest active row). A non-integer value is a misconfiguration and raises."""
    raw = os.environ.get("DT_TAXONOMY_VERSION", "").strip()
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError as exc:
        raise RuntimeError(f"DT_TAXONOMY_VERSION={raw!r} is not an integer version") from exc


def get_active_taxonomy(db) -> dict:
    """Load the active dt_taxonomy_version row's taxonomy. No silent fallback —
    an operator must seed + activate a row (at minimum a baseline; full
    per-pair localisation is TASK-616).

    TASK-841: when `DT_TAXONOMY_VERSION` is set, load exactly that version's row
    regardless of `is_active` (cached under its own key, so flipping the pin never
    serves the other version's cached config).

    Cached process-wide after the first successful read; call `clear_caches()`
    to pick up a newly activated version."""
    pin = taxonomy_version_pin()
    if pin is not None:
        key = f"taxonomy@{pin}"
        if key not in _cfg_cache:
            _cfg_cache[key] = _fetch_version_config(
                db,
                table="dt_taxonomy_version",
                column="taxonomy",
                version=pin,
                missing_msg=f"No dt_taxonomy_version row with version={pin} (DT_TAXONOMY_VERSION pin).",
            )
        return _cfg_cache[key]
    if "taxonomy" not in _cfg_cache:
        _cfg_cache["taxonomy"] = _fetch_active_config(
            db,
            table="dt_taxonomy_version",
            column="taxonomy",
            missing_msg="No active dt_taxonomy_version row. Seed + activate one (TASK-604/616).",
        )
    return _cfg_cache["taxonomy"]


def _fetch_active_config(db, *, table: str, column: str, missing_msg: str) -> dict:
    """Read the highest-version active row's JSONB from `table`. Raising rather
    than caching a miss keeps a transient outage from pinning a bad read for the
    life of the process."""
    resp = (
        db.table(table)
        .select(column)
        .eq("is_active", True)
        .order("version", desc=True)
        .limit(1)
        .execute()
    )
    if not resp.data:
        raise RuntimeError(missing_msg)
    return resp.data[0][column]


def _fetch_version_config(db, *, table: str, column: str, version: int, missing_msg: str) -> dict:
    """Read one specific version's JSONB from `table`, active or not (TASK-841 pin).
    Raises like `_fetch_active_config` when the row is missing."""
    resp = (
        db.table(table)
        .select(column)
        .eq("version", version)
        .limit(1)
        .execute()
    )
    if not resp.data:
        raise RuntimeError(missing_msg)
    return resp.data[0][column]


def alias_rubric_exemplars(rubric_cfg: dict, taxonomy_cfg: dict, subtypes: list[str]) -> dict:
    """TASK-841: keep the rubric's v5-slugged worked exemplars under a v6 taxonomy.

    The live rubric's exemplars name their error by `subtype_slug`; v6 renamed or
    merged some of those slugs, so `prompts._slug_index` misses and the exemplar is
    silently dropped (ADR-020). When the loaded taxonomy carries `legacy_aliases`
    (v6 does; v5 does not), an exemplar slug that is NOT in this call's `subtypes`
    is rewritten to its alias target — only for kind `1:1`/`merge` and only if the
    target is in `subtypes`. `split`/`dropped` slugs are left as-is, so prompts.py
    drops them with its existing warning (ja `particle_wa_ga` → needs a relabelled
    exemplar, rubric v7 follow-up).

    Returns `rubric_cfg` itself (same object) when nothing is rewritten — v5
    prompts are therefore byte-identical. Otherwise a copy; the cached rubric is
    never mutated. Covers `exemplars[l2]` (v4 shape) and `exemplars.detector[l2]`;
    verifier exemplars carry indices, not slugs."""
    aliases = (taxonomy_cfg or {}).get("legacy_aliases")
    exemplars = (rubric_cfg or {}).get("exemplars")
    if not isinstance(aliases, dict) or not aliases or not isinstance(exemplars, dict):
        return rubric_cfg

    def _target(slug):
        if slug is None or slug in subtypes:
            return None
        alias = aliases.get(slug)
        if not isinstance(alias, dict) or alias.get("kind") not in ("1:1", "merge"):
            return None
        to = alias.get("to")
        return to if to in subtypes else None

    def _rewrite(entry):
        error = entry.get("error") if isinstance(entry, dict) else None
        to = _target(error.get("subtype_slug")) if isinstance(error, dict) else None
        if to is None:
            return entry
        return {**entry, "error": {**error, "subtype_slug": to}}

    new_exemplars = dict(exemplars)
    changed = False
    for key, entry in exemplars.items():
        if key == "verifier":
            continue
        if key == "detector" and isinstance(entry, dict):
            new_map = {l2: _rewrite(e) for l2, e in entry.items()}
            if any(new_map[l2] is not entry[l2] for l2 in entry):
                new_exemplars[key] = new_map
                changed = True
            continue
        rewritten = _rewrite(entry)
        if rewritten is not entry:
            new_exemplars[key] = rewritten
            changed = True
    if not changed:
        return rubric_cfg
    return {**rubric_cfg, "exemplars": new_exemplars}


def render_explanation(
    taxonomy_cfg: dict, subtype: str, l1_code: str, learner_form: str, corrected_form: str,
    variant: Optional[str] = None,
) -> tuple[str, bool]:
    """Render an error's `explanation` from the (subtype, L1) template table.

    Returns (text, used_fallback). `used_fallback=True` means no template
    exists yet for this (subtype, L1) pair — the spec requires a non-blank
    generic fallback rather than an empty explanation; the caller logs this
    for the authoring queue (never persisted as a field — dt_error_instance
    has no such column).

    TASK-846: with a `variant` (v6 word_choice `explanation_variant`), the
    `variant_templates[subtype][variant][l1]` template wins when it exists and
    renders; otherwise — missing, bad placeholders, or quoting an empty
    correction — this falls through to the plain (subtype, L1) template exactly
    as if no variant were given (so `used_fallback` stays False there).
    `variant=None` (every v5 grade) is the pre-TASK-846 code path, unchanged.
    """
    def _generic() -> str:
        if not corrected_form:
            return _GENERIC_ADDITION_EXPLANATION_TEMPLATE.format(learner_form=learner_form)
        return _GENERIC_EXPLANATION_TEMPLATE.format(corrected_form=corrected_form)

    if variant:
        rendered_variant = _render_variant_template(
            taxonomy_cfg, subtype, variant, l1_code, learner_form, corrected_form,
        )
        if rendered_variant is not None:
            return rendered_variant, False

    templates = (taxonomy_cfg or {}).get("templates", {})
    template = templates.get(subtype, {}).get(l1_code)
    if not template:
        return _generic(), True
    try:
        rendered = template.format(learner_form=learner_form, corrected_form=corrected_form)
    except (KeyError, IndexError):
        logger.warning("dual_translation.grader_cascade: template for subtype=%r l1=%r has bad placeholders", subtype, l1_code)
        return _generic(), True
    quotes_empty = ((not corrected_form and "{corrected_form}" in template)
                    or (not learner_form and "{learner_form}" in template))
    if quotes_empty and _is_v6_taxonomy(taxonomy_cfg):
        # String review 2026-10-07 (v6 only): a template quoting an empty form
        # (a dropped "not" leaves learner_form empty) renders as L1 fallback
        # phrasing that quotes only the form that exists — never “” / 「」.
        phrased = explainer.empty_form_explanation(
            taxonomy_cfg, subtype, l1_code, learner_form, corrected_form,
        )
        if phrased is not None:
            return phrased, False
    if not corrected_form and "{corrected_form}" in template:
        # Template quotes a correction the model never produced; fall back rather
        # than show the learner an empty quotation.
        return _generic(), True
    return rendered, False


def _is_v6_taxonomy(taxonomy_cfg: dict) -> bool:
    """True for a v6+ taxonomy row — same `meaning_inversion` marker as the
    prompts' TASK-843 gate (v5 has no such slug), so v5 rendering is unchanged."""
    meta = (taxonomy_cfg or {}).get("subtype_meta")
    return isinstance(meta, dict) and "meaning_inversion" in meta


def _render_variant_template(
    taxonomy_cfg: dict, subtype: str, variant: str, l1_code: str,
    learner_form: str, corrected_form: str,
) -> Optional[str]:
    """The TASK-846 variant template rendered, or None when there is none to use
    (absent at any level, bad placeholders, or it quotes a correction the model
    never produced) — the caller then falls through to the subtype template."""
    variant_templates = (taxonomy_cfg or {}).get("variant_templates")
    per_subtype = variant_templates.get(subtype) if isinstance(variant_templates, dict) else None
    per_variant = per_subtype.get(variant) if isinstance(per_subtype, dict) else None
    template = per_variant.get(l1_code) if isinstance(per_variant, dict) else None
    if not template or not isinstance(template, str):
        return None
    if not corrected_form and "{corrected_form}" in template:
        return None
    if not learner_form and "{learner_form}" in template:  # never quote an empty form
        return None
    try:
        return template.format(learner_form=learner_form, corrected_form=corrected_form)
    except (KeyError, IndexError, ValueError):
        logger.warning(
            "dual_translation.grader_cascade: variant template for subtype=%r variant=%r l1=%r "
            "has bad placeholders — using the subtype template", subtype, variant, l1_code,
        )
        return None


def rerender_variant_explanations(errors: list[dict], taxonomy_cfg: dict, l1_code: str) -> int:
    """TASK-846 post-pass: once `word_choice_variant.resolve_variants` has fixed
    each error's `explanation_variant`, re-render the Rule-layer `explanation`
    (and `explanation_parts.rule`, if already attached) of every error that
    carries one. Errors without a variant are untouched. Returns how many were
    re-rendered. Runs before the explainer, so the explainer scaffolds its parts
    from the variant text."""
    count = 0
    for err in errors:
        variant = err.get("explanation_variant")
        if not variant:
            continue
        text, _used_fallback = render_explanation(
            taxonomy_cfg, err.get("subtype"), l1_code,
            err.get("learner_form", ""), err.get("corrected_form", ""), variant=variant,
        )
        err["explanation"] = text
        parts = err.get("explanation_parts")
        if isinstance(parts, dict):
            parts["rule"] = text
            if parts.get("application"):  # keep the explainer's concatenation contract
                err["explanation"] = f"{text}\n{parts['application']}"
        count += 1
    return count


# ---------------------------------------------------------------------------
# Internals
# ---------------------------------------------------------------------------


def _safe_float(value, *, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _resolve_subtypes(taxonomy_cfg: dict, l1_code: str, l2_code: str) -> list[str]:
    """Resolve the subtype list for this directed pair, falling back to an
    L2-only baseline key if no per-pair table has been seeded yet (TASK-616
    ships real per-pair tables; until then every L1 shares the L2 baseline,
    which also maximizes prompt-cache reuse — see prompts.py module docstring)."""
    pairs = (taxonomy_cfg or {}).get("pairs", {})
    pair_key = f"{l1_code}-{l2_code}"
    if pair_key in pairs:
        return list(pairs[pair_key].get("subtypes", []))
    if l2_code in pairs:
        return list(pairs[l2_code].get("subtypes", []))
    raise RuntimeError(
        f"No dt_taxonomy_version subtype table for pair={pair_key!r} or baseline={l2_code!r}. "
        "Seed at least an L2 baseline (TASK-604/616)."
    )


def _resolve_subtype_labels(taxonomy_cfg: dict, subtypes: list[str], l2_code: str) -> list[str]:
    """What to show the model for each subtype, in l2_code, via
    dt_taxonomy_version.taxonomy['subtype_glosses'][subtype][l2_code].

    Falls back to the bare English subtype slug (and logs once per subtype)
    when no gloss exists yet — keeps the cascade functional pre-TASK-616
    content at the cost of that one subtype line reading as English inside
    an otherwise L2-only ZH/JA prompt; the prompts module docstring
    carries the same caveat.
    """
    glosses = (taxonomy_cfg or {}).get("subtype_glosses", {})
    labels = []
    for subtype in subtypes:
        gloss = glosses.get(subtype, {}).get(l2_code)
        if not gloss:
            logger.info(
                "dual_translation.grader_cascade: no subtype_glosses entry for subtype=%r l2=%r — "
                "showing the bare English slug in this %r prompt; flagged for authoring (TASK-616)",
                subtype, l2_code, l2_code,
            )
            gloss = subtype
        labels.append(gloss)
    return labels


def _decode_errors(
    raw_errors: list,
    subtypes: list[str],
    taxonomy_cfg: dict,
    l1_code: str,
    reproduction: str,
    reference: str,
    l2_code: str = "",
) -> list[dict]:
    decoded = []
    for raw in raw_errors:
        item = _decode_error(raw, subtypes, taxonomy_cfg, l1_code, reproduction, reference, l2_code)
        if item is not None:
            decoded.append(item)
    return decoded


def _decode_error(
    raw: dict,
    subtypes: list[str],
    taxonomy_cfg: dict,
    l1_code: str,
    reproduction: str,
    reference: str,
    l2_code: str = "",
) -> Optional[dict]:
    """Validate + decode one raw model-reported error into the dt_error_instance
    shape. Returns None (drop, log) on any malformed field — untrusted model
    output must never crash the whole submission over one bad entry.

    TASK-624 substring repair: a model whose ``learner_form``/``span_repro`` (or
    ``corrected_form``/``span_ref``) disagree is reconciled by locating the form
    in the text before dropping — an off-by-one span is repaired, not discarded
    (the baseline lost a real error this way). An omission/addition point (empty
    form at a valid zero-width span) is also kept, not dropped.

    TASK-862 category repair: an unusable ``category`` (e.g. the subtype index
    copied into it) is derived from the subtype via ``_derive_category`` and
    logged; the error is dropped only when subtype/source/severity are invalid."""
    if not prompts.error_has_required_keys(raw):
        logger.warning("dual_translation.grader_cascade: dropping error with missing keys: %r", raw)
        return None

    span_repro, learner_form = _reconcile_span_form(reproduction, raw.get("span_repro"), raw.get("learner_form"), l2_code)
    span_ref, corrected_form = _reconcile_span_form(reference, raw.get("span_ref"), raw.get("corrected_form"), l2_code)
    if span_repro is None or span_ref is None or (not learner_form and not corrected_form):
        logger.warning("dual_translation.grader_cascade: dropping error with invalid spans/forms: %r", raw)
        return None

    source = _enum_lookup(prompts.SOURCE_ENUM, raw.get("source"))
    severity = _enum_lookup(prompts.SEVERITY_ENUM, raw.get("severity"))
    subtype = _enum_lookup(subtypes, raw.get("subtype"))
    if source is None or severity is None or subtype is None:
        logger.warning("dual_translation.grader_cascade: dropping error with out-of-range enum index: %r", raw)
        return None
    category = _enum_lookup(prompts.CATEGORY_ENUM, raw.get("category"))
    if category is None:
        # TASK-862: qwen (zh/ja) sometimes copies the subtype index into
        # `category` (`category: 8, subtype: 8`). Category follows from the
        # subtype, so derive it rather than discarding a real detection.
        category = _derive_category(taxonomy_cfg, subtype)
        logger.warning(
            "dual_translation.grader_cascade: repaired invalid category %r -> %r (derived from subtype=%r): %r",
            raw.get("category"), category, subtype, raw,
        )

    explanation, used_fallback = render_explanation(taxonomy_cfg, subtype, l1_code, learner_form, corrected_form)
    if used_fallback:
        logger.info("dual_translation.grader_cascade: no explanation template for subtype=%r l1=%r — flagged for authoring", subtype, l1_code)

    decoded = {
        "span_reproduction": span_repro,
        "span_reference": span_ref,
        "category": category,
        "subtype": subtype,
        "source": source,
        "severity": severity,
        "learner_form": learner_form,
        "corrected_form": corrected_form,
        "explanation": explanation,
        "confidence": _safe_float(raw.get("confidence"), default=0.5),
        "is_mistake": bool(raw.get("is_mistake", False)),
    }
    # TASK-845: v6 only — the model's word_choice explanation_variant (an index
    # into prompts.VARIANT_ENUM). Invalid/missing → None, never a dropped error;
    # word_choice_variant.resolve_variants makes the final call after the merge.
    if prompts.variants_enabled(subtypes):
        decoded["explanation_variant"] = (
            _enum_lookup(prompts.VARIANT_ENUM, raw.get("explanation_variant"))
            if subtype == "word_choice" else None
        )
    return decoded


# TASK-862: category recovery for an error whose `category` index is unusable.
# Neither taxonomy row stores a category, so it is derived from subtype_meta:
# an explicit `category` (none today) → the v6 `class` letter (ADR-031: G/S/R/D/F)
# → a slug override for v5 slugs whose dimension alone mis-derives → `dimension`.
_CATEGORY_BY_CLASS: dict[str, str] = {
    "G": "grammatical", "S": "lexical", "F": "lexical",
    "R": "pragmatic_expressional", "D": "pragmatic_expressional",
}
_CATEGORY_BY_SLUG: dict[str, str] = {
    "register": "pragmatic_expressional",        # v5 dimension = fidelity
    "keigo_register": "pragmatic_expressional",  # v5 dimension = fidelity
    "collocation": "lexical",                    # v5 dimension = naturalness
}
_CATEGORY_BY_DIMENSION: dict[str, str] = {
    "accuracy": "grammatical", "fidelity": "lexical", "naturalness": "pragmatic_expressional",
}
_CATEGORY_DEFAULT = "grammatical"


def _derive_category(taxonomy_cfg: dict, subtype: str) -> str:
    """A CATEGORY_ENUM value for a decoded subtype (TASK-862). Always returns a
    valid value — the subtype is what matters downstream, so an unknown/meta-less
    subtype gets the default rather than costing the error."""
    meta = ((taxonomy_cfg or {}).get("subtype_meta") or {}).get(subtype)
    meta = meta if isinstance(meta, dict) else {}
    explicit = meta.get("category")
    if explicit in prompts.CATEGORY_ENUM:
        return explicit
    cls, dimension = meta.get("class"), meta.get("dimension")
    if isinstance(cls, str) and cls in _CATEGORY_BY_CLASS:
        return _CATEGORY_BY_CLASS[cls]
    if subtype in _CATEGORY_BY_SLUG:
        return _CATEGORY_BY_SLUG[subtype]
    if isinstance(dimension, str) and dimension in _CATEGORY_BY_DIMENSION:
        return _CATEGORY_BY_DIMENSION[dimension]
    return _CATEGORY_DEFAULT


def _reconcile_span_form(text: str, span, form, language_code: str = "") -> tuple[Optional[list[int]], str]:
    """Reconcile one (span, form) pair against its text (TASK-624 / TASK-634).

    Returns (span, form) with the span corrected to where `form` actually sits in
    `text`, or (None, form) if the pair is unrepairable (drop). Rules:
      * form present and the span already matches it (in bounds) → keep as-is.
      * form present but span wrong/out of bounds → relocate to the occurrence of
        `form` whose start is NEAREST the model's original span start, not the
        first occurrence (TASK-634 (1): on a repeated token an off-by-one span
        must not teleport the highlight to a different, correct occurrence).
      * form present but no exact occurrence → normalization-aware fallback
        (TASK-634 (2)): fold both `text` and `form` through _normalize_l2 (NFKC +
        kata2hira for JA) + casefold and search the folded text; a full/half-width,
        kana, or case mismatch resolves here instead of silently dropping a real
        error (the ADR-019 evidence-first invariant). The span maps back to raw
        offsets and `form` becomes the raw substring (span↔form must stay exact).
      * form present but absent even under folding → unrepairable (None).
      * form empty (an omission/addition point) → keep iff the span is a valid,
        in-bounds offset pair (including zero-width); the empty form is legitimate.
    """
    text = text or ""
    n = len(text)
    form = form if isinstance(form, str) else ("" if form is None else str(form))
    valid = _valid_span(span)
    anchor = _span_start(span)

    if form:
        if valid is not None and valid[1] <= n and text[valid[0]:valid[1]] == form:
            return valid, form
        idx = _nearest_occurrence(text, form, anchor)
        if idx != -1:
            return [idx, idx + len(form)], form
        folded_span = _folded_locate(text, form, language_code, anchor)
        if folded_span is not None:
            raw_start, raw_end = folded_span
            return [raw_start, raw_end], text[raw_start:raw_end]
        return None, form

    if valid is not None and valid[1] <= n:
        return valid, ""
    return None, ""


def _span_start(span) -> Optional[int]:
    """The model's reported start offset, used as the relocation anchor. Tolerant
    of an otherwise-malformed span (only span[0] needs to be a non-negative int) so
    a span that's wrong in its END can still anchor to the intended occurrence."""
    if not isinstance(span, (list, tuple)) or not span:
        return None
    try:
        start = int(span[0])
    except (TypeError, ValueError):
        return None
    return start if start >= 0 else None


def _nearest_occurrence(text: str, form: str, anchor: Optional[int]) -> int:
    """Index of the occurrence of `form` in `text` whose start is closest to
    `anchor` (ties → earliest), or -1 if `form` never occurs. With no anchor,
    the first occurrence (matching the pre-TASK-634 text.find behaviour)."""
    starts = []
    pos = text.find(form)
    while pos != -1:
        starts.append(pos)
        pos = text.find(form, pos + 1)
    if not starts:
        return -1
    if anchor is None:
        return starts[0]
    return min(starts, key=lambda i: (abs(i - anchor), i))


def _folded_locate(text: str, form: str, language_code: str, anchor: Optional[int]) -> Optional[tuple[int, int]]:
    """Normalization-aware search (TASK-634 (2)): find `form` in `text` under an
    NFKC + kata2hira(JA) + casefold folding and return the raw [start, end) span of
    the occurrence nearest `anchor`, or None if absent even folded.

    Both `text` and `form` are folded char-by-char; the fold can change string
    length (NFKC), so a folded→raw index map carries each folded position back to
    the raw offset it originated from."""
    char_fold = lambda ch: _char_fold_l2(ch, language_code)
    folded, index_map = _fold_map(text, char_fold)
    folded_form = "".join(char_fold(ch) for ch in form)
    if not folded_form or not folded:
        return None

    starts = []
    pos = folded.find(folded_form)
    while pos != -1:
        starts.append(pos)
        pos = folded.find(folded_form, pos + 1)
    if not starts:
        return None

    if anchor is None:
        chosen = starts[0]
    else:
        chosen = min(starts, key=lambda p: (abs(index_map[p] - anchor), index_map[p]))
    raw_start = index_map[chosen]
    raw_end = index_map[chosen + len(folded_form) - 1] + 1
    return raw_start, raw_end


def _fold_map(text: str, char_fold) -> tuple[str, list[int]]:
    """Fold `text` one character at a time via `char_fold` (str -> str, possibly
    empty or multi-char), returning the folded string and a parallel index map
    where ``index_map[i]`` is the raw offset of ``folded[i]``. Per-character folding
    is what makes the map possible: a whole-string normalize would lose the
    per-position correspondence NFKC's length changes require."""
    folded_parts: list[str] = []
    index_map: list[int] = []
    for raw_idx, ch in enumerate(text):
        for folded_ch in char_fold(ch):
            folded_parts.append(folded_ch)
            index_map.append(raw_idx)
    return "".join(folded_parts), index_map


def _char_fold_l2(ch: str, language_code: str) -> str:
    """Width/kana/case fold for one character (TASK-634 (2)): the same tier0
    _normalize_l2 (NFKC + kata2hira for JA) the deterministic pre-pass uses, plus
    casefold so a capitalised EN echo matches its lower-case source. Deliberately
    does NOT strip punctuation/diacritics — that heavier fold is only for the
    diff-token relocation (_char_fold_diff), not for verifying model-reported
    forms, which should stay punctuation-faithful."""
    return _normalize_l2(ch, language_code).casefold()


def _char_fold_diff(ch: str, language_code: str) -> str:
    """Full fold for one character (TASK-634 (3)): tier0 _normalize_l2 followed by
    the dictation normalize (lower/diacritic/punct strip) — the exact pipeline that
    produced the tier-0 diff tokens, so a raw char folds to the same form those
    tokens carry and a token can be located back in the raw text."""
    return _dictation_normalize(_normalize_l2(ch, language_code))


def _valid_span(span) -> Optional[list[int]]:
    if not isinstance(span, (list, tuple)) or len(span) != 2:
        return None
    try:
        start, end = int(span[0]), int(span[1])
    except (TypeError, ValueError):
        return None
    if start < 0 or end < start:
        return None
    return [start, end]


def _enum_lookup(enum_values, index) -> Optional[str]:
    try:
        idx = int(index)
    except (TypeError, ValueError):
        return None
    if 0 <= idx < len(enum_values):
        return enum_values[idx]
    return None


# ===========================================================================
# TASK-628 — Evidence-First Grading v2 (Detector / Verifier cascade).
#
# Dispatched from grade_submission when Tier 0 did not resolve and the
# single-call grader is off or could not produce a grade. Flow (tech spec §2):
#   DETECTOR (tier1 slug) — errors[] + highlights[], NO scores.
#   VERIFIER (tier2 slug) — verdicts (confirm/reject/adjust) on the proposed
#                           errors + added_errors + naturalness/range judgments
#                           with mandatory evidence spans.
#   MERGE (Python)        — confirmed + adjusted + added.
#   DERIVED SCORING       — services.dual_translation.scoring (TASK-627): the
#                           accuracy/fidelity/understandability bands come from
#                           severity-weighted penalties, naturalness/range from
#                           the judgments; overall is the renormalized weighted mean.
#
# Failure modes never silent-full-mark (the v1 leniency this whole framework
# replaces):
#   * Detector fails → Verifier still runs (empty proposed list = a full detection
#     pass) → provisional=True.
#   * Verifier fails → Detector's errors are used unverified; naturalness/range
#     have no judgment and drop out of the (renormalized) mean → provisional=True.
#   * Both fail → no scores (overall_band=None); the route persists nothing so the
#     learner's retry re-grades (a grade with no evidence would poison the cache —
#     TASK-633/ADR-019).
# ===========================================================================


def get_active_rubric_version(db) -> Optional[int]:
    """The active dt_rubric_version.version, for grader_trace.prompt_version
    (TASK-628). Cached like the config reads; None if unavailable — a missing
    version number is non-critical trace metadata, never a grading blocker."""
    if "rubric_version" not in _cfg_cache:
        _cfg_cache["rubric_version"] = _fetch_active_scalar(db, table="dt_rubric_version", column="version")
    return _cfg_cache["rubric_version"]


def get_active_taxonomy_version(db) -> Optional[int]:
    """The active dt_taxonomy_version.version, for grader_trace.prompt_version.
    TASK-841: under a `DT_TAXONOMY_VERSION` pin, the pinned version (the one
    `get_active_taxonomy` actually loaded, or raised on)."""
    pin = taxonomy_version_pin()
    if pin is not None:
        return pin
    if "taxonomy_version" not in _cfg_cache:
        _cfg_cache["taxonomy_version"] = _fetch_active_scalar(db, table="dt_taxonomy_version", column="version")
    return _cfg_cache["taxonomy_version"]


def _fetch_active_scalar(db, *, table: str, column: str):
    """Read one scalar column off the highest-version active row of `table`.
    Unlike `_fetch_active_config` this never raises — the version is metadata, so
    a read failure degrades to None rather than blocking a submission."""
    try:
        resp = (
            db.table(table)
            .select(column)
            .eq("is_active", True)
            .order("version", desc=True)
            .limit(1)
            .execute()
        )
    except Exception as exc:  # noqa: BLE001 — non-critical trace metadata
        logger.warning("dual_translation.grader_cascade: could not read %s.%s: %s", table, column, exc)
        return None
    if not resp.data:
        return None
    return resp.data[0].get(column)


def _enum_index(enum_values, slug) -> int:
    """Inverse of _enum_lookup for a slug known to be present (decoded errors are
    already validated). -1 for the impossible miss rather than raising."""
    try:
        return list(enum_values).index(slug)
    except ValueError:
        return -1


def _judgment_band(judgments, dim: str, reproduction: str) -> Optional[int]:
    """The Verifier's band for one judged dimension, or None if the judgment lacks
    a valid evidence span or a usable band (§4: discarded → dimension missing →
    renormalized). Returning None here is what stops an evidence-free judgment from
    silently pulling the overall toward a full mark."""
    j = judgments.get(dim) if isinstance(judgments, dict) else None
    if not isinstance(j, dict):
        return None
    if not _has_valid_evidence(j.get("evidence_spans"), reproduction):
        return None
    band = j.get("band")
    if isinstance(band, bool):
        return None
    try:
        value = float(band)
    except (TypeError, ValueError):
        return None
    if not (1 <= value <= MAX_BAND):
        return None
    return int(round(value))


def _has_valid_evidence(spans, reproduction: str) -> bool:
    """True iff `spans` has at least one well-formed, in-bounds [start,end] into
    the learner text — the mandatory-evidence gate for a judgment (§4)."""
    if not isinstance(spans, list) or not spans:
        return False
    n = len(reproduction or "")
    for span in spans:
        v = _valid_span(span)
        if v is not None and v[1] <= n:
            return True
    return False


