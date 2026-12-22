"""L2-only prompt builders for the dual-translation grading cascade (TASK-606).

Per the repo override of the brief's §4.4 (see ADR-015 + the cascade doc): grading
prompts are **target-language (L2) only — no English** instructional text, and the
model must emit **numerical indices**, never prose. The three instructional template
strings below (EN/ZH/JA) are first drafts authored by an AI assistant, not a native
speaker of ZH/JA — they are functionally complete (the model only needs to follow the
JSON-shape instructions) but should get native-speaker linguistic review before this
ships to real users, same as any other ZH/JA content in this pipeline pending TASK-616.

JSON field names (`scores`, `errors`, `span_repro`, `category`, ...) stay in English in
every prompt regardless of L2 — they are protocol/schema tokens for the Python parser on
the other end, not natural-language content, so they don't violate the L2-only rule any
more than an XML tag name would.

What is left here after the v1 and v2 graders were removed (2026-12-21) is
the shared vocabulary the single-call grader (single_call_prompts) and the
cascade's error decoding read: the category/source/severity enums, the
required error keys, the per-language templates and labels, the band
descriptor text, and the word_choice explanation_variant helpers.
"""

from __future__ import annotations

import json
import logging

logger = logging.getLogger(__name__)

# Shared cross-linguistic schema (category/source/severity). These are NOT versioned
# taxonomy data — they are already hardcoded as CHECK constraints on the live
# `dt_error_instance` table (migrations/dual_translation_groundwork.sql, TASK-602), so
# fixing them as code constants here just mirrors a constraint the DB already enforces.
# Only `subtype` is the open-ended, per-pair axis that must come from dt_taxonomy_version.
CATEGORY_ENUM: tuple[str, ...] = ("grammatical", "lexical", "pragmatic_expressional")
SOURCE_ENUM: tuple[str, ...] = ("interlingual", "intralingual")
# TASK-625: MQM severity triad (new indices 0=minor / 1=major / 2=critical),
# replacing the 2-level global/local enum. Reader-impact tests live in
# _SEVERITY_TESTS below; the DB CHECK is migrations/dt_severity_triad.sql.
# _decode_error's range check widens automatically via len(SEVERITY_ENUM).
SEVERITY_ENUM: tuple[str, ...] = ("minor", "major", "critical")

_REQUIRED_ERROR_KEYS = (
    "span_repro", "span_ref", "category", "source", "severity",
    "subtype", "learner_form", "corrected_form", "confidence",
)

# ---------------------------------------------------------------------------
# Per-language instructional text (the only thing that's hand-authored per L2)
# ---------------------------------------------------------------------------


_USER_PROMPT_LABELS: dict[str, tuple[str, str]] = {
    "en": ("REFERENCE", "LEARNER"),
    "zh": ("参考译文", "学习者译文"),
    "ja": ("参照文", "学習者文"),
}

# Label for the tier-0 candidate-regions block in the user prompt (TASK-624 §7b).
_REGION_LABEL: dict[str, str] = {
    "en": "CANDIDATE REGIONS",
    "zh": "候选区域",
    "ja": "候補領域",
}

# ---------------------------------------------------------------------------
# TASK-624 system-prompt blocks (false-positive-reduction levers), shared by
# the Detector/Verifier builders below. Byte-stable, versioned in code (the
# *content* the model reads that varies per rubric/taxonomy lives in
# dt_rubric_version.config — acceptable_variation + exemplars). ZH/JA strings
# are AI-authored first drafts flagged for native review (same caveat as the
# module docstring).
# ---------------------------------------------------------------------------


# Reader-impact severity tests — the MQM triad (SEVERITY_ENUM = ('minor','major',
# 'critical'); indices 0=minor / 1=major / 2=critical). TASK-625 restores the full
# 3-level §7a wording (TASK-624 shipped a 2-level global/local down-mapping while
# the DB CHECK was still global/local). Replaces the terse severity gloss line.
_SEVERITY_TESTS: dict[str, str] = {
    "en": (
        "Severity — apply this reader-impact test to each error: minor (0) = a native reader "
        "notices but reads on without hesitation; meaning fully intact. major (1) = a native "
        "reader hesitates or must reread; the form is plainly wrong but the intended meaning "
        "survives. critical (2) = the meaning is lost, changed or inverted (wrong actor, dropped "
        "negation, missing essential information), or the register failure would cause real "
        "offence."
    ),
    "zh": (
        "严重程度——对每个错误应用以下读者影响测试：轻微（0）＝母语读者会注意到，但不会停顿，"
        "意义完全保留；较重（1）＝母语读者会迟疑或需要重读，形式明显有误，但原意仍可理解；"
        "严重（2）＝意义丢失、改变或颠倒（如动作主体错误、否定丢失、关键信息缺失），"
        "或语域失误会造成真正的冒犯。"
    ),
    "ja": (
        "重大度——各誤りに次の読者影響テストを適用してください：軽微（0）＝母語話者は気づくが、"
        "止まらずに読み進められ、意味は完全に保たれる。重大（1）＝母語話者がつまずく、"
        "または読み返す必要があり、形は明らかに誤っているが意図された意味は伝わる。"
        "致命的（2）＝意味が失われる・変わる・逆転する（動作主の誤り、否定の欠落、"
        "必須情報の欠落など）、または敬語の失敗が実際に失礼にあたる。"
    ),
}


def build_user_prompt(
    l2_code: str,
    gold_l2: str,
    reproduction: str,
    regions: list[dict] | None = None,
) -> str:
    """Build the small, never-cached per-submission suffix.

    Args:
        regions: tier-0 non-equal diff opcodes as candidate regions (TASK-624
            §7b) — a list of ``{"op","ref","repro"}`` dicts, capped by the
            caller (grader_cascade). Rendered as a compact JSON list under the
            per-L2 CANDIDATE REGIONS label. ``None``/empty omits the line, so
            the user prompt is unchanged for callers that pass no regions.
    """
    ref_label, learner_label = _USER_PROMPT_LABELS.get(l2_code, _USER_PROMPT_LABELS["en"])
    lines = [f"{ref_label}: {gold_l2}", f"{learner_label}: {reproduction}"]
    if regions:
        region_label = _REGION_LABEL.get(l2_code, _REGION_LABEL["en"])
        lines.append(f"{region_label}: {json.dumps(regions, ensure_ascii=False)}")
    return "\n".join(lines)


def error_has_required_keys(raw_error: dict) -> bool:
    return isinstance(raw_error, dict) and all(k in raw_error for k in _REQUIRED_ERROR_KEYS)


# ---------------------------------------------------------------------------
# Internals
# ---------------------------------------------------------------------------


def _band_descriptors_text(rubric_cfg: dict, dims: tuple[str, ...], age_tier: int, l2_code: str) -> str:
    """Quote whatever band-descriptor text dt_rubric_version has for these dims
    at this age tier. Returns '' (and the caller omits the section entirely) for
    any piece that's missing — TASK-604 content may be partial or not yet
    seeded; a missing descriptor degrades calibration quality, it must never
    crash the cascade."""
    descriptors = (rubric_cfg or {}).get("band_descriptors", {})
    tier_block = descriptors.get(str(age_tier), {})
    lines = []
    for dim in dims:
        per_lang = tier_block.get(dim, {})
        bands = per_lang.get(l2_code) if isinstance(per_lang, dict) else None
        if not bands:
            continue
        band_text = "; ".join(f"{band}={text}" for band, text in sorted(bands.items()))
        lines.append(f"- {dim}: {band_text}")
    return "\n".join(lines)


def _slug_index(enum_values, slug) -> int | None:
    """Resolve a stored slug to its index in the live ordered list, or None.

    The inverse of ``grader_cascade._enum_lookup`` (index -> slug). It lives here
    rather than next to its twin because grader_cascade imports this module, not
    the reverse.

    Returns None — never a fallback index — when the slug is missing or absent
    from the list. Every index in this schema is a *legal* value, so guessing one
    doesn't fail, it silently relabels: index 0 of the JA subtype list is
    `omission`, so a missed `particle_wa_ga` taught every JA prompt that a HA/GA
    swap is an omission (TASK-637, ADR-020). Callers must skip, not substitute.
    """
    if not isinstance(slug, str):
        return None
    try:
        return list(enum_values).index(slug)
    except (ValueError, TypeError):
        return None


# ===========================================================================
# TASK-628 — Evidence-First Grading v2 (Detector / Verifier prompt builders).
#
# The v2 flow replaces the tier1/tier2 "band + detect" prompts with two roles:
#   Detector — exhaustive detection (errors + highlights), NO scores (§6a/§7a-b).
#   Verifier — verdicts (confirm/reject/adjust) on the detector's proposals,
#              added_errors it missed, and naturalness/range judgments with
#              mandatory evidence spans (§6b/§7c-d).
# Derived scoring (accuracy/fidelity/understandability) is computed in Python
# from the merged error list (services.dual_translation.scoring, TASK-627), so
# neither model call emits a `scores` object. These builders reuse the same
# cacheable-prefix architecture and every shared block above (acceptable
# variation, severity tests, enum/subtype lines, span discipline). ZH/JA strings
# are AI-authored first drafts flagged for native review, same caveat as above.
# ===========================================================================


# TASK-845 (taxonomy v6, ADR-031 Decision A): the word_choice explanation_variant.
# Order is the index contract the model reports; the slugs match the
# dt_error_instance CHECK (migrations/dt_taxonomy_v6_columns.sql).
VARIANT_ENUM: tuple[str, ...] = ("wrong_word", "wrong_sense", "false_synonym")


def variants_enabled(subtypes) -> bool:
    """True only under a v6+ taxonomy (same `meaning_inversion` marker as the
    TASK-843 precedence gate) that has `word_choice`. False → no variant prompt
    text, no schema field, no decoded key: v5 grading stays byte-identical."""
    return "meaning_inversion" in subtypes and "word_choice" in subtypes

# The two model-judged dimensions the Verifier scores with evidence spans; the
# other three (accuracy/fidelity/understandability) are derived, not judged.
JUDGE_DIMENSIONS: tuple[str, ...] = ("naturalness", "range")


# --- Detector system-prompt blocks (§7a) ----------------------------------


# --- Verifier system-prompt blocks (§7c) ----------------------------------


# --- TASK-843: meaning_inversion by-effect precedence (taxonomy v6, ADR-031) ---
#
# ADR-031 labels meaning_inversion BY EFFECT: any error whose effect reverses the
# reference's polarity/negation, direction, quantity/degree or agent/recipient is
# meaning_inversion (fidelity/critical), whatever its surface form; a pure content
# loss stays omission; contradiction is sentence-internal only.
#
# Version gate: the block renders only when the resolved subtype list contains
# `meaning_inversion` — i.e. only when the taxonomy row the grader resolved at
# runtime (active row, or a pinned version) is v6+. v5 has no such slug, so every
# v5 prompt stays byte-identical (tests/test_dual_translation_prompts.py pins
# pre-change hashes). Subtypes are referenced by the same "index (label)" the
# model reads in the subtype list above — it reports indices, and under glossed
# taxonomies it never sees the English slug. {mi}/{om}/{ad}/{co}/{surface} are
# filled by _precedence_block. ZH/JA are AI-authored drafts flagged for native
# review (TASK-839/840), same caveat as every other block in this module.
#
# String review 2026-10-07 (en item 1, applied to en + zh): each placeholder is
# used exactly once, "a clash with the reference" is narrowed to a reversal that
# only shows against the reference, {co} carries both limbs of its definition
# (self-contradiction OR an illogical clause link), and the "report it once, never
# also under its surface type" rule is explicit. References render as
# "index (short name)" — see _short_label.
# ja review 2026-10-08 (TASK-840, AI review — not a native-speaker review): the ja
# block follows the same structure. Its {co} keeps only the self-contradiction
# limb (time / relation / cause-effect), because a wrong ja connective (のに for
# ので) is clause_linkage, not contradiction.
_PRECEDENCE_V6: dict[str, str] = {
    "en": (
        "Meaning inversion — label by EFFECT, not by surface form. Use subtype {mi} for any error "
        "whose effect is to reverse the reference's polarity (negation), direction, quantity or "
        "degree (more → less, always → never), or who does what to whom — whatever its surface "
        "form: a preposition swap, a different word, or a dropped or added word. In particular, a "
        "negator (not, no, never …) that the learner dropped or added so that the polarity "
        "reverses belongs here, not under {om} or {ad}. Report such an error once, under this "
        "subtype only — never also under its surface-form type. Content that is lost without any "
        "reversal stays an omission, and a change of degree that does not reverse it "
        "(very → quite) is not an inversion. {co} is only for a sentence that contradicts itself "
        "or links its clauses illogically, visible from the learner text alone; a reversal that "
        "only shows when compared with the reference is a meaning inversion. A meaning inversion "
        "is always severity critical (2)."
    ),
    "zh": (
        "语义反转——按效果标注，而非按表面形式。若某个错误的效果是使学习者译文相对参考译文在极性（否定）、"
        "方向、数量或程度（多→少、总是→从不）、施事/受事（谁对谁做什么）上发生反转，无论其表面形式是"
        "介词替换、换了另一个词，还是漏掉或多加了某个词，一律标为子类型{mi}。特别是学习者漏掉或多加"
        "否定词（不、没、别、无等）导致极性反转的，属于此类，不标{om}或{ad}。这类错误只按此子类型"
        "报告一次，不要再按其表面形式的类型重复标注。只是丢失内容而没有发生反转的，仍属成分缺失；"
        "程度有变化但没有反转的（如“很”→“比较”）不算反转。{co}仅用于不看参考译文、仅凭学习者译文"
        "本身即可看出的句内自相矛盾或分句之间逻辑关系错误；只有与参考译文对照才能看出的反转，属于"
        "语义反转。语义反转的严重程度一律为严重（2）。"
    ),
    "ja": (
        "意味の反転——表面形式ではなく効果で判定してください。誤りの効果が、参照文と比べて極性（肯定／否定）、"
        "方向、数量・程度（多い→少ない、いつも→決して〜ない）、または動作主と受け手（誰が誰に何をするか）を"
        "反転させるものであれば、表面上は助詞の置き換え、別の語への置き換え、語の脱落・追加のいずれであっても、"
        "サブタイプ{mi}として報告してください。特に、学習者が否定（ない・ず・ません等）を落とした、または"
        "加えたことで極性が反転する場合は、{om}や{ad}ではなくこちらです。このような誤りはこのサブタイプで"
        "一度だけ報告し、表面形式の種類で重ねて報告しないでください。反転を伴わず内容が失われるだけの場合は"
        "欠落のままとし、程度が変わっても反転しない場合（「とても」→「かなり」など）は反転ではありません。"
        "{co}は、参照文を見なくても学習者文だけで分かる文内の自己矛盾（時間・関係・因果の食い違い）に限ります。"
        "参照文と比べて初めて分かる反転は意味の反転です。意味の反転の重大度は常に致命的（2）です。"
    ),
}

# Verifier-only addendum: re-type a Detector error whose effect is an inversion
# but whose subtype is a surface-form type.
_PRECEDENCE_V6_VERIFIER: dict[str, str] = {
    "en": (
        "If a proposed error's effect is such an inversion but it was typed as {surface}, adjust "
        "it (verdict 2) to subtype {mi} with severity critical (2)."
    ),
    "zh": (
        "若某个待核错误的效果属于上述反转，却被标为{surface}中的任一子类型，请裁定为调整（2），"
        "将子类型改为{mi}，严重程度改为严重（2）。"
    ),
    "ja": (
        "審査対象誤りの効果が上記の反転に当たるのに、{surface}のいずれかに分類されている場合は、修正（2）と"
        "判定し、サブタイプを{mi}に、重大度を致命的（2）に変更してください。"
    ),
}

# Surface-form subtypes an inversion is typically mis-filed under, per L2 (the
# v6 slug for the adposition type differs: en preposition / zh coverb / ja
# case_particle). Only those present in the resolved list are named.
_INVERSION_SURFACE_SUBTYPES: dict[str, tuple[str, ...]] = {
    "en": ("preposition", "word_choice", "omission", "addition"),
    "zh": ("coverb", "word_choice", "omission", "addition"),
    "ja": ("case_particle", "word_choice", "omission", "addition"),
}

# --- TASK-844: zh 的/地/得 rule (taxonomy v6, ADR-031 user ruling 2026-09-27) ---
#
# ANY 的/地/得 misuse (的-for-得, 的-for-地, attributive 地-for-的, ...) is a
# `de_particle` error at minor severity — never acceptable variation, never
# word_choice/orthography. zh only; rendered by _precedence_block under the same
# v6 gate as TASK-843 (and only when the resolved list has `de_particle`, a
# v6-only slug — v5 has `de_particles`), so v5 prompts stay byte-identical.
# {de}/{wc}/{orth} are filled with the live "index（label）" references. AI draft,
# in scope for the TASK-839/840 native review. String review 2026-10-07 (zh item
# 105): a MISSING obligatory 得 in a degree/state complement (跑快 → 跑得快) is
# also {de}, not complement — reviewer-proposed boundary pending user
# confirmation (ADR-031, 2026-10-07 note); the redundant "（含定语位置误用“地”）"
# was dropped (地-for-的 is attributive by definition).
_ZH_DE_RULE = (
    "结构助词“的、地、得”：三者之间的任何误用——包括用“的”代替“地”或“得”、用“地”代替“的”、"
    "用“得”代替“的”或“地”——以及缺少必需的“得”（如“跑快”应为“跑得快”），一律标为子类型{de}，"
    "严重程度为轻微（0）。这类误用不属于可接受的变体，不得因“意思不受影响”而忽略；不要标为{wc}或{orth}。"
)
_ZH_DE_RULE_VERIFIER = (
    "若待核错误是“的、地、得”误用，不得以可接受的变体为由驳回（1）；若被标为{wc}或{orth}，"
    "请裁定为调整（2），将子类型改为{de}，严重程度改为轻微（0）。"
)

_SUBTYPE_REF_FORMAT: dict[str, str] = {
    "en": "{i} ({label})",
    "zh": "{i}（{label}）",
    "ja": "{i}（{label}）",
}
_SUBTYPE_REF_SEP: dict[str, str] = {"en": " / ", "zh": "、", "ja": "、"}

# Name/definition separators used by the v6 glosses: en "name — definition",
# zh/ja "名称——定义". (A single "—" can sit inside a name, e.g. 话题—述题结构.)
_GLOSS_NAME_SEPARATORS: tuple[str, ...] = (" — ", "——")


def _short_label(label: str) -> str:
    """The gloss's short name — the text before its first name/definition
    separator — for inline "index (label)" references (string review
    2026-10-07, en item 84). The full gloss is already listed once in the
    subtype list above the block; repeating the whole definition at every
    reference made the rendered block unreadable. A label with no separator
    (bare slug, test labels) is returned unchanged."""
    cut = min((label.find(sep) for sep in _GLOSS_NAME_SEPARATORS if sep in label), default=-1)
    return label[:cut] if cut > 0 else label


def _precedence_block(
    l2_code: str, subtypes: list[str], subtype_labels, *, verifier: bool,
) -> str:
    """The TASK-843 meaning_inversion precedence block, or '' when the resolved
    subtype list has no `meaning_inversion` (every pre-v6 taxonomy) — the caller
    then appends nothing, keeping v5 prompts byte-identical."""
    if "meaning_inversion" not in subtypes:
        return ""
    labels = subtype_labels if subtype_labels is not None else subtypes
    ref_fmt = _SUBTYPE_REF_FORMAT[l2_code]

    def ref(slug: str) -> str:
        idx = _slug_index(subtypes, slug)
        if idx is None:
            return slug
        return ref_fmt.format(i=idx, label=_short_label(labels[idx]))

    fields = {
        "mi": ref("meaning_inversion"),
        "om": ref("omission"),
        "ad": ref("addition"),
        "co": ref("contradiction"),
    }
    text = _PRECEDENCE_V6[l2_code].format(**fields)
    if verifier:
        surface = _SUBTYPE_REF_SEP[l2_code].join(
            ref(s) for s in _INVERSION_SURFACE_SUBTYPES[l2_code] if s in subtypes
        )
        text += "\n" + _PRECEDENCE_V6_VERIFIER[l2_code].format(mi=fields["mi"], surface=surface)
    # TASK-844: zh 的/地/得 rule, same v6 gate (+ the v6-only de_particle slug).
    if l2_code == "zh" and "de_particle" in subtypes:
        de_fields = {"de": ref("de_particle"), "wc": ref("word_choice"), "orth": ref("orthography")}
        text += "\n" + _ZH_DE_RULE.format(**de_fields)
        if verifier:
            text += "\n" + _ZH_DE_RULE_VERIFIER.format(**de_fields)
    return text


# --- TASK-845: word_choice explanation_variant (taxonomy v6, ADR-031 A) ------
#
# One line per L2 defining the three VARIANT_ENUM indices. The model's call is
# only the residual: same-lemma (wrong_sense) and shared-L1-gloss (false_synonym)
# are re-decided in Python from the sense dictionary
# (services/dual_translation/word_choice_variant.py). `explanation_variant` is a
# machine-contract key and stays Latin in every L2. {wc} is the live
# "index (short name)" reference for word_choice. ZH/JA are AI-authored drafts, in
# scope for the TASK-839/840 native review.
#
# String review 2026-10-07 (en item 86, zh item 107): the field is REQUIRED on
# every word_choice error under v6 (merged_taxonomy marks it required; the
# decoder still tolerates its absence and falls back to the variant-less
# template), the variants are decided in ADR-031's precedence order (same lemma
# -> wrong_sense; else shared L1 translation -> false_synonym; else wrong_word),
# and the learner's L1 is named — the false_synonym question cannot be answered
# without it. {l1_sentence}/{l1_ref}/{example} come from _variant_l1_fields: with
# no l1_code they fall back to L1-neutral wording. ja review 2026-10-08 (TASK-840,
# AI review — not a native-speaker review): the ja line now has the same
# structure (required, decision order, L1 named via {l1_sentence}/{l1_ref}, per-L1
# {example}), replacing its old "任意" wording and {l1_paren} slot.
_VARIANT_BLOCK: dict[str, str] = {
    "en": (
        "explanation_variant (required on every error of subtype {wc}; omit it on all other "
        "errors).{l1_sentence} Decide in this order: 1 = wrong sense — the learner used the same "
        "word (same lemma) as the reference, but in a different one of its dictionary senses; "
        "otherwise 2 = false synonym — a different word that {l1_ref} would translate the same "
        "way as the reference word, but whose meaning or usage differs{example}; otherwise "
        "0 = wrong word — a different word that does not mean what the reference word means."
    ),
    "zh": (
        "explanation_variant（子类型为{wc}的每个错误都必须填写，其他错误不填）。{l1_sentence}"
        "请按以下顺序判断：1＝用错义项——学习者用的正是参考译文中的那个词（同一词条），但用成了它的"
        "另一个义项；否则，2＝假同义词——用了另一个词，它在{l1_ref}中与参考译文中的词译法相同，"
        "但意思或用法不同{example}；否则，0＝用错词——用了一个与参考译文中的词意思不同的词"
        "（不属于1或2的情况）。"
    ),
    "ja": (
        "explanation_variant（サブタイプ{wc}の誤りには必ず付け、それ以外の誤りには付けない）。{l1_sentence}"
        "次の順に判定してください：1＝誤った語義——学習者が参照文と同じ語（同じ見出し語）を使っているが、"
        "その語の辞書上の別の語義で使っている。そうでなければ、2＝偽の同義語——別の語で、{l1_ref}では"
        "参照文の語と同じ語に訳されるが、意味や用法が異なる{example}。そうでなければ、0＝誤った語——"
        "参照文の語と意味の異なる別の語（1にも2にも当たらない場合）。"
    ),
}

# The learner's L1, named in the L2 the prompt is written in.
_L1_NAME: dict[str, dict[str, str]] = {
    "en": {"en": "English", "zh": "Chinese", "ja": "Japanese"},
    "zh": {"en": "英语", "zh": "汉语", "ja": "日语"},
    "ja": {"en": "英語", "zh": "中国語", "ja": "日本語"},
}

# Per-(L2, L1) false_synonym example — a pair that THIS L1 translates with one
# word (borrow / lend is a false synonym for Chinese speakers, 借, but not for
# Japanese speakers, 借りる / 貸す). Absent pair -> the L1-neutral default below.
_VARIANT_EXAMPLE: dict[str, dict[str, str]] = {
    "en": {
        "zh": " (e.g. borrow / lend, both 借 in Chinese)",
        "ja": " (e.g. look / watch, both 見る in Japanese)",
    },
    "zh": {
        "en": "（如“知道”与“认识”，在英语中都译作同一个词）",
        "ja": "（如“知道”与“认识”，在日语中都译作「知っている」）",
    },
    # 着る / 履く is one verb in English (wear) and in Chinese (穿). The en example
    # avoids the Latin word so the ja block carries no English prose.
    "ja": {
        "en": "（例：「着る」と「履く」は英語ではどちらも同じ一語に訳される）",
        "zh": "（例：「着る」と「履く」は中国語ではどちらも「穿」）",
    },
}
_VARIANT_EXAMPLE_NEUTRAL: dict[str, str] = {
    "en": "",
    "zh": "（如“知道”与“认识”）",
    "ja": "（例：「着る」と「履く」）",
}


def _variant_l1_fields(l2_code: str, l1_code) -> dict[str, str]:
    """Fill the L1 slots of _VARIANT_BLOCK[l2_code]. A known L1 is named (and gets
    its own false_synonym example where one is authored); with no/unknown L1 the
    wording stays L1-neutral ("the learner's native language")."""
    name = _L1_NAME[l2_code].get(l1_code) if l1_code else None
    example = (_VARIANT_EXAMPLE.get(l2_code, {}).get(l1_code)
               or _VARIANT_EXAMPLE_NEUTRAL.get(l2_code, ""))
    if l2_code == "en":
        return {
            "l1_sentence": f" The learner's native language is {name}." if name else "",
            "l1_ref": name or "the learner's native language",
            "example": example,
        }
    if l2_code == "zh":
        return {
            "l1_sentence": f"学习者的母语是{name}。" if name else "",
            "l1_ref": name or "学习者母语",
            "example": example,
        }
    return {
        "l1_sentence": f"学習者の母語は{name}です。" if name else "",
        "l1_ref": name or "学習者の母語",
        "example": example,
    }


# --- v2 internals ----------------------------------------------------------


# ===========================================================================
# TASK-630 — Explainer pass (Evidence-First Grading v2, tech spec §6c/§7e).
#
# The Explainer is the ONE prompt in this module written in the learner's **L1**,
# not the L2 (the module docstring's L2-only rule is a Detector/Verifier property —
# those tag numeric indices and read L2 band descriptors; the Explainer writes
# learner-facing prose, so it must speak the learner's native language). It takes
# the merged final errors — each already carrying its Rule-template explanation —
# and returns a per-error instance-specific *Application* layer that names the
# actual words in THIS sentence. Output is validated in services.dual_translation.
# explainer and falls back to Rule-only silently. JSON field names stay English
# protocol tokens; all natural language (header, subtype gloss, rule text) is L1.
# ZH/JA strings are the tech spec §7e drafts, flagged for native review like the
# rest of this module.
# ===========================================================================


