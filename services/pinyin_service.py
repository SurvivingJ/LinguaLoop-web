"""
Pinyin Service — Deterministic tone tokenization and sandhi engine.

Converts Chinese text into a structured JSON payload for the Pinyin Tone Trainer.
Each character gets a token with base tone, context tone (after sandhi), and metadata.

Pipeline:
  1. word segmentation: the same checked jieba splitter the word map uses
     (services/vocabulary/zh_segmenter.py), so a test's tone groups match its
     clickable words and jieba's fake guesses (人用, 很强) never appear
  2. pypinyin tone extraction per character
     then pinyin_reading_rules for characters pypinyin often gets wrong
  3. Deterministic sandhi rules (三声变调, 一, 不)
  4. Flagging of unreliable readings, checked by resolve_polyphones_llm
"""

import logging

from pypinyin import pinyin, Style

from services.pinyin_reading_rules import needs_review, reading_for

logger = logging.getLogger(__name__)

# Characters that are always punctuation / whitespace — skip in gameplay
_PUNCTUATION = set("。，！？；：""''（）【】《》、…—·,.!?;:\"'()[]<>{}\n\r\t ")

# 一 keeps its first tone as an ordinal or inside these fixed words
# (第一, 统一, 唯一, 十一 ...). Mirrored in static/js/prestudy/prestudy.js.
_YI_KEEPS_TONE_AFTER = frozenset("第统唯初十万之其归划专同单")


def tag_words(text: str) -> list[tuple[str, str]]:
    """(word, tag) pairs of `text` from the checked splitter."""
    from services.vocabulary import zh_segmenter
    return [(w, t) for w, t in zh_segmenter.cut_with_tags(text) if w]


def segment_words(text: str) -> list[str]:
    """Words of `text` (concatenating to it) from the checked splitter."""
    return [w for w, _ in tag_words(text)]


def _apply_reading_rules(tokens: list[dict], tagged: list[tuple[str, str]]) -> None:
    """Replace pypinyin's reading where a rule knows better (before sandhi)."""
    pos = 0
    for w, (word, _) in enumerate(tagged):
        for i in range(len(word)):
            token = tokens[pos]
            pos += 1
            if token["is_punctuation"]:
                continue
            reading = reading_for(tagged, w, i)
            if reading:
                tone, clean = _parse_tone(reading)
                token.update(pinyin_text=clean, base_tone=tone, context_tone=tone)


def process_passage(text: str) -> list[dict]:
    """Convert Chinese text into a list of pinyin tokens with sandhi applied.

    Returns a list of dicts, one per character (including punctuation).
    Punctuation tokens have is_punctuation=True and are skipped in gameplay.
    """
    if not text or not text.strip():
        return []

    tagged = tag_words(text)
    words = [w for w, _ in tagged]
    tokens = _build_tokens(words)
    _apply_reading_rules(tokens, tagged)
    tokens = _apply_sandhi(tokens)
    _flag_polyphones(tokens)
    return tokens


def _build_tokens(words: list[str]) -> list[dict]:
    """Build token list from jieba-segmented words using pypinyin."""
    tokens = []

    for word in words:
        # Get pinyin with tone numbers for the whole word at once
        # This gives pypinyin context for better polyphone disambiguation
        word_pinyin = pinyin(word, style=Style.TONE3, v_to_u=True, neutral_tone_with_five=True)

        for i, char in enumerate(word):
            if char in _PUNCTUATION:
                tokens.append({
                    "char": char,
                    "word": word,
                    "pinyin_text": "",
                    "base_tone": 0,
                    "context_tone": 0,
                    "is_sandhi": False,
                    "sandhi_rule": None,
                    "is_punctuation": True,
                    "requires_review": False,
                })
                continue

            # Extract pinyin and tone number
            if i < len(word_pinyin):
                raw = word_pinyin[i][0]
            else:
                raw = ""

            base_tone, clean_pinyin = _parse_tone(raw)

            tokens.append({
                "char": char,
                "word": word,
                "pinyin_text": clean_pinyin,
                "base_tone": base_tone,
                "context_tone": base_tone,  # overridden by sandhi if applicable
                "is_sandhi": False,
                "sandhi_rule": None,
                "is_punctuation": False,
                "requires_review": False,
            })

    return tokens


def _parse_tone(raw_pinyin: str) -> tuple[int, str]:
    """Extract tone number and clean pinyin text from a TONE3-style string.

    Examples: 'ni3' -> (3, 'ni'), 'ma5' -> (5, 'ma'), 'a' -> (5, 'a')

    Only ASCII digits 1-5 are treated as tone markers -- pypinyin's TONE3
    style never emits anything else. pypinyin passes non-Chinese characters
    through unchanged, so a stray Unicode digit variant (e.g. a subscript
    '₄' in a chemical formula) can reach here; str.isdigit() is True for
    those too but int() can't parse them, so checking membership in "12345"
    instead of isdigit() avoids crashing the whole pipeline on such input.
    """
    if not raw_pinyin:
        return 5, ""

    if raw_pinyin[-1] in "12345":
        return int(raw_pinyin[-1]), raw_pinyin[:-1]

    return 5, raw_pinyin


def _apply_sandhi(tokens: list[dict]) -> list[dict]:
    """Apply deterministic tone sandhi rules to the token list.

    Punctuation is a hard boundary for sandhi: rules must never treat the
    last character before a comma/full stop (or any other punctuation mark)
    as adjacent to the first character after it. The token stream is split
    into punctuation-delimited chunks and each chunk gets sandhi applied
    independently.
    """
    for chunk in _split_into_chunks(tokens):
        _apply_sandhi_to_chunk(chunk)

    return tokens


def _split_into_chunks(tokens: list[dict]) -> list[list[dict]]:
    """Split tokens into runs of consecutive non-punctuation tokens.

    Each returned chunk holds references to the original token dicts, so
    mutating them in place (as sandhi rules do) still updates `tokens`.
    """
    chunks: list[list[dict]] = []
    current: list[dict] = []

    for token in tokens:
        if token["is_punctuation"]:
            if current:
                chunks.append(current)
                current = []
        else:
            current.append(token)

    if current:
        chunks.append(current)

    return chunks


def _apply_sandhi_to_chunk(chunk: list[dict]) -> None:
    """Apply deterministic tone sandhi rules within a single chunk.

    Rules applied in order:
    1. Third tone sandhi (two consecutive 3rd tones)
    2. 一 (yī) sandhi rules
    3. 不 (bù) sandhi rules
    """
    for pos, token in enumerate(chunk):
        # Find next/previous token within this chunk only
        next_token = chunk[pos + 1] if pos + 1 < len(chunk) else None
        prev_token = chunk[pos - 1] if pos > 0 else None

        # --- Rule 1: Third tone sandhi ---
        # When two 3rd tones are consecutive, the first becomes 2nd
        if (token["base_tone"] == 3
                and next_token is not None
                and next_token["base_tone"] == 3
                and token["char"] != "一" and token["char"] != "不"):
            token["context_tone"] = 2
            token["is_sandhi"] = True
            token["sandhi_rule"] = "Third tone sandhi: when two 3rd tones appear together, the first changes to a 2nd tone."

        # --- Rule 2: 一 sandhi ---
        if token["char"] == "一":
            if next_token is not None:
                # 2a: Between duplicated verbs → neutral tone
                if (prev_token is not None
                        and prev_token["char"] == next_token["char"]):
                    token["context_tone"] = 5
                    token["is_sandhi"] = True
                    token["sandhi_rule"] = "'一' becomes neutral tone when between a repeated verb (e.g., 看一看)."
                elif (prev_token is not None
                        and prev_token["char"] in _YI_KEEPS_TONE_AFTER):
                    pass
                # 2b: Before a 4th tone → 2nd tone
                elif next_token["base_tone"] == 4:
                    token["context_tone"] = 2
                    token["is_sandhi"] = True
                    token["sandhi_rule"] = "'一' changes to 2nd tone when preceding a 4th tone."
                # 2c: Before 1st, 2nd, or 3rd tone → 4th tone
                elif next_token["base_tone"] in (1, 2, 3):
                    token["context_tone"] = 4
                    token["is_sandhi"] = True
                    token["sandhi_rule"] = "'一' changes to 4th tone when preceding a 1st, 2nd, or 3rd tone."
            # Default: remains 1st tone (end of phrase, counting, etc.)

        # --- Rule 3: 不 sandhi ---
        if token["char"] == "不":
            if next_token is not None:
                # 3a: A不A pattern → neutral tone
                if (prev_token is not None
                        and prev_token["char"] == next_token["char"]):
                    token["context_tone"] = 5
                    token["is_sandhi"] = True
                    token["sandhi_rule"] = "'不' becomes neutral tone in an A不A question pattern (e.g., 好不好)."
                # 3b: Before a 4th tone → 2nd tone
                elif next_token["base_tone"] == 4:
                    token["context_tone"] = 2
                    token["is_sandhi"] = True
                    token["sandhi_rule"] = "'不' changes to 2nd tone when preceding a 4th tone."


def _flag_polyphones(tokens: list[dict]) -> None:
    """Flag readings the rules cannot be trusted with, for the LLM to check."""
    for token in tokens:
        if not token["is_punctuation"]:
            token["requires_review"] = needs_review(token["word"], token["char"])


_SENTENCE_ENDS = frozenset("。！？!?\n")


def _sentence_around(tokens: list[dict], idx: int) -> str:
    """The sentence holding ``tokens[idx]``, with that character in 【】."""
    start = idx
    while start and tokens[start - 1]["char"] not in _SENTENCE_ENDS:
        start -= 1
    end = idx
    while end + 1 < len(tokens) and tokens[end]["char"] not in _SENTENCE_ENDS:
        end += 1
    return "".join(
        f"【{t['char']}】" if i == idx else t["char"]
        for i, t in enumerate(tokens[start:end + 1], start)
    ).strip()


def resolve_polyphones_llm(tokens: list[dict]) -> list[dict]:
    """Check the flagged readings with one LLM call for the whole passage.

    A reading is taken only if pypinyin lists it for that character. Anything
    else (failed call, missing or unknown answer) keeps the rules' reading and
    leaves the token flagged. Updates tokens in place and returns them.
    """
    from services.llm_service import call_llm
    from config import Config

    flagged = [i for i, t in enumerate(tokens) if t.get("requires_review")]
    if not flagged:
        return tokens

    items = "\n".join(f"{n}. {_sentence_around(tokens, i)}" for n, i in enumerate(flagged, 1))
    prompt = (
        "Each numbered Chinese sentence has one polyphonic character marked with 【】.\n"
        "Give the Mandarin reading of the marked character as it is used in that "
        "sentence, as pinyin with a tone number (5 = neutral tone), e.g. wei4, de5. "
        "Give the dictionary tone, before any tone sandhi.\n\n"
        f"{items}\n\n"
        'Respond in JSON: {"readings": {"1": "wei4", "2": "de5"}}'
    )

    try:
        result = call_llm(
            prompt,
            model=Config.get_model_for_language("chinese", "questions"),
            language="chinese",
            temperature=0.0,
            response_format="json",
            pipeline="test_gen",
            task_name="pinyin_polyphone_review",
        )
        readings = result["readings"]
    except Exception as e:
        logger.warning("Polyphone review failed, keeping rule readings: %s", e)
        return tokens

    for n, idx in enumerate(flagged, 1):
        token = tokens[idx]
        reading = str(readings.get(str(n), "")).strip().lower().replace("v", "ü")
        allowed = pinyin(token["char"], style=Style.TONE3, heteronym=True,
                         v_to_u=True, neutral_tone_with_five=True)[0]
        if reading not in allowed:
            logger.warning("Polyphone review: %r is not a reading of %s", reading, token["char"])
            continue
        tone, clean = _parse_tone(reading)
        token.update(pinyin_text=clean, base_tone=tone, context_tone=tone,
                     requires_review=False)

    for token in tokens:
        if not token["is_punctuation"]:
            token.update(context_tone=token["base_tone"], is_sandhi=False, sandhi_rule=None)
    return _apply_sandhi(tokens)
