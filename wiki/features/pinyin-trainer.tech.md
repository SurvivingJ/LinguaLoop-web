---
title: Pinyin Tone Trainer — Technical Specification
type: feature-tech
status: complete
prose_page: ./pinyin-trainer.md
last_updated: 2026-12-26
dependencies:
  - "tests table (pinyin_payload JSONB column)"
  - "dim_test_types (pinyin row, id=11)"
  - "test_skill_ratings (pinyin entries)"
  - "test_attempts table"
  - "process_pinyin_submission() RPC"
  - "pypinyin library"
  - "jieba library"
  - "DeepSeek LLM (optional polyphone resolution)"
open_questions:
  - "OPEN: the UI component section below still describes the pre-extraction inline-JS template (test_pinyin.html:LINE references are historical); the game now lives in static/js/session/players/pinyin.js. Needs a rewrite against that file."
breaking_change_risk: low
---

# Pinyin Tone Trainer — Technical Specification

## Architecture Overview

```
Payload Generation (admin-triggered or automatic on test creation):
  Chinese transcript
    → jieba word segmentation
    → pypinyin tone extraction (per-character)
    → Token building (base_tone, pinyin_text, word context)
    → Deterministic sandhi rules (3rd tone, yi, bu)
    → Polyphone flagging (45+ watchlist chars)
    → [Optional] LLM polyphone resolution (DeepSeek)
    → pinyin_payload JSONB → tests.pinyin_payload column

Game Serving (user-facing):
  /test/{slug}/pinyin          → renders test_pinyin.html template
  GET /api/tests/test/{slug}?mode=pinyin   → returns test_data + pinyin_payload
  POST /api/tests/{slug}/submit-pinyin → grade + ELO update via process_pinyin_submission()
```

## Database Impact

**Tables read:** `tests` (pinyin_payload, transcript), `questions` (first question_id for synthetic response), `dim_test_types` (pinyin type_id), `test_skill_ratings`, `user_skill_ratings`
**Tables written:** `tests` (pinyin_payload on generation), `test_attempts`, `test_skill_ratings`, `user_skill_ratings`

**Schema changes (migration: `add_pinyin_mode.sql`):**

1. New row in `dim_test_types`: `('pinyin', 'Pinyin Tones', false, true, 4)`
2. New column on `tests`: `pinyin_payload JSONB` (nullable, no default)
3. Backfill: `test_skill_ratings` entries for all Chinese tests (`language_id = 1`) with `elo_rating = 1400`

## Pinyin Token Schema

Each element in the `pinyin_payload` JSON array:

```json
{
  "char": "语",
  "word": "语言",
  "pinyin_text": "yu",
  "base_tone": 3,
  "context_tone": 2,
  "is_sandhi": true,
  "sandhi_rule": "Third tone sandhi: when two 3rd tones appear together, the first changes to a 2nd tone.",
  "is_punctuation": false,
  "requires_review": false
}
```

| Field | Type | Description |
|-------|------|-------------|
| `char` | string | Single Chinese character |
| `word` | string | The jieba-segmented word containing this character |
| `pinyin_text` | string | Romanisation without tone number |
| `base_tone` | int (1-5) | Dictionary tone (5 = neutral) |
| `context_tone` | int (1-5) | Tone after sandhi rules applied — this is what the user must guess |
| `is_sandhi` | bool | Whether a sandhi rule changed the tone |
| `sandhi_rule` | string\|null | Human-readable explanation of which sandhi rule applied |
| `is_punctuation` | bool | If true, rendered but not interactive |
| `requires_review` | bool | Flagged for LLM polyphone resolution |

## API / RPC Surface

### `GET /test/{slug}/pinyin` (page route)

- **Purpose:** Render the pinyin trainer game page
- **Handler:** `pinyin_test_page`, registered from the page table in `web/pages.py` (`('/test/<slug>/pinyin', 'pinyin_test_page', 'test_pinyin.html')`)
- **Auth:** JWT required (checked client-side)
- **Returns:** Rendered `test_pinyin.html` template, a 34-line shell; the game itself is `static/js/session/players/pinyin.js`, mounted by `static/js/pages/test-pinyin.js`

### `GET /api/tests/test/{slug}?mode=pinyin` (existing, enhanced)

- **Purpose:** Fetch test content including pinyin payload
- **Handler:** `get_test_with_ratings` in `routes/tests/catalog.py` (adds `pinyin_payload` to the response when present)
- **Enhancement:** For Chinese tests, `?mode=pinyin` includes `pinyin_payload` in the response if present. Without the mode it is not sent: it can be 130 KB and only this trainer reads it
- **Returns:** `{test_data, questions_data, skill_ratings, pinyin_payload?}`

### `POST /api/tests/{slug}/submit-pinyin`

- **Purpose:** Submit pinyin game results and update ELO
- **Handler:** `submit_pinyin_attempt` in `routes/tests/submit.py` (shared skeleton `_submit_counted`; counts are validated against the test's real character count, `services/attempts.pinyin_item_count`)
- **Auth:** JWT required
- **Arguments:**
  - `correct_chars: int` — count of characters that **never received an incorrect guess**, computed client-side as `max(0, total_chars - error_count)`. Despite the field name, this is **not** `state.correctCount` (which always equals `total_chars` at game end because wrong answers retry in place).
  - `total_chars: int` — total playable characters (`state.playableTokens.length`)
  - `time_taken: int` — seconds elapsed
  - `errors: array` — (optional) error log objects, capped at 50 entries
- **Processing:**
  1. Calculate accuracy: `correct_chars / total_chars` (where the client has already encoded the error penalty into `correct_chars`)
  2. Look up test by slug, verify `language_id == 1`
  3. Get pinyin `test_type_id` via `DimensionService.get_test_type_id('pinyin')`
  4. Call `process_pinyin_submission` RPC with `p_correct_chars` and `p_total_chars` — RPC writes `test_attempts.score = correct_chars`, `total_questions = total_chars`, computes ELO, returns standard envelope
  5. Parse ELO changes from RPC response
- **Returns:**
  ```json
  {
    "status": "success",
    "result": {
      "accuracy": 87.5,
      "correct_chars": 7,
      "total_chars": 8,
      "time_taken": 45,
      "test_mode": "pinyin",
      "attempt_id": "uuid",
      "user_elo_change": {"before": 1400, "after": 1420, "change": 20},
      "test_elo_change": {"before": 1400, "after": 1395, "change": -5}
    }
  }
  ```
- **Errors:** 400 (missing fields, non-Chinese test), 404 (test not found), 401 (no auth)

## Pinyin Processing Pipeline (`services/pinyin_service.py`)

### `process_passage(text: str) -> list[dict]`

1. **Segment:** `jieba.lcut(text)` → word list
2. **Extract:** For each word, `pypinyin.pinyin(word, style=Style.TONE3, v_to_u=True, neutral_tone_with_five=True)` → per-character pinyin with tone numbers
3. **Tokenise:** Build token dicts with `char`, `word`, `pinyin_text`, `base_tone`, `context_tone` (initially = base_tone), `is_punctuation`
4. **Sandhi:** `_apply_sandhi(tokens)` — mutates `context_tone`, sets `is_sandhi` and `sandhi_rule`
5. **Flag polyphones:** Check single-character tokens against `POLYPHONE_WATCHLIST` → set `requires_review = true`
6. **Return:** Token list ready for JSON serialisation

### Sandhi Rules (`_apply_sandhi`)

Applied in order, each rule checks consecutive token pairs:

| Rule | Condition | Result | Exception |
|------|-----------|--------|-----------|
| Third tone sandhi | Two consecutive base_tone=3 | First → context_tone=2 | Not yi or bu chars |
| Yi before 4th | yi + next base_tone=4 | yi → context_tone=2 | — |
| Yi before 1st/2nd/3rd | yi + next base_tone=1/2/3 | yi → context_tone=4 | — |
| Yi in A-yi-A | Repeated verb pattern | yi → context_tone=5 (neutral) | — |
| Bu before 4th | bu + next base_tone=4 | bu → context_tone=2 | — |
| Bu in A-bu-A | Repeated verb pattern | bu → context_tone=5 (neutral) | — |

### `resolve_polyphones_llm(tokens: list, text: str) -> list[dict]`

- **Trigger:** Only via `--resolve-polyphones` flag in batch script
- **Model:** DeepSeek (via `llm_service.call_llm()`)
- **Prompt:** Asks LLM to analyse grammatical context and return `{"pinyin_text": str, "tone": int}`
- **Post-processing:** Re-applies sandhi rules after LLM corrections
- **Rate limit:** 0.5s delay between calls

## Component Specification (UI)

### `test_pinyin.html` (Jinja2 template with inline JS)

**State:**

| Variable | Type | Description |
|----------|------|-------------|
| `slug` | string | Test identifier from URL |
| `testData` | object | Full test metadata |
| `allTokens` | array | The excerpt's tokens including punctuation (for rendering) |
| `playableTokens` | array | The excerpt's Chinese characters (punctuation, letters and digits are not asked) |
| `playableIndices` | array | Map from playable index → allTokens index |
| `currentIndex` | int | Current playable token being guessed |
| `correctCount` | int | Successful guesses |
| `errorCount` | int | Wrong guesses |
| `errors` | array | Error log for submission |
| `startTime` | timestamp | Game start |
| `isComplete` | bool | All characters answered |
| `isPaused` | bool | Error modal active |

**Input handling:**

- Keyboard: `ArrowRight`=T1, `ArrowUp`=T2, `ArrowLeft`=T3, `ArrowDown`=T4, `Space`=Neutral(T5)
- Touch: Swipe direction detection with distance threshold; tap (<300ms, small movement) = Neutral

**Rendering:**

- Characters in flex-wrap grid at 2rem font size
- Current character scaled 1.25x with underline
- Completed characters coloured by tone (CSS variables `--tone-1` through `--tone-5`)
- Pinyin romanisation revealed below each character on correct answer **with the proper diacritical tone mark applied to the correct vowel** (ā á ǎ à for tones 1–4, no mark for neutral). See *Tone-mark rendering* below.
- Error modal overlays game with character, word context, the correctly-marked pinyin, the available tones, and the sandhi explanation if any.

**Tone-mark rendering — `applyToneMark(syllable, tone)` (now in `static/js/session/players/pinyin.js`):**

A precomposed Unicode glyph table maps each vowel × tone (1–4) to the one-character precomposed form. The function picks which vowel to mark using standard pinyin orthography rules:

| Priority | Rule | Example |
|---|---|---|
| 1 | If `a` is present, mark `a`. | `hao` (3) → `hǎo` |
| 2 | Else if `e` is present, mark `e`. | `hen` (3) → `hěn` |
| 3 | Else if the diphthong `ou` is present, mark `o`. | `hou` (4) → `hòu` |
| 4 | Else mark the rightmost remaining vowel. | `liu` (4) → `liù` |
| ü-handling | Replace literal `v` with `ü`; ü has its own precomposed table for ǖ ǘ ǚ ǜ. | `nv` (3) → `nǚ` |

Tone 5 (neutral) renders the bare syllable without diacritics. Out-of-range tone numbers fall back to the bare-syllable form with `v→ü` substitution.

This replaced an earlier display path that appended bare combining-diacritic codepoints (`̄`, `́`, `̌`, `̀`) to the syllable. Combining marks render reliably enough on most fonts but produce awkward placement (often on the *first* character rather than the orthographically correct vowel), which the precomposed table fixes.

### Excerpt, resume and skip (2026-12-26)

Shared by both trainers: `static/js/session/excerpt.js` and `players/_syllable_trainer.js`.

- `pickExcerpt(tokens, {textOf, isPlayable, perMinute, start})` → `{from, to, next}`. Target =
  `EXCERPT_MINUTES` (4, pinned to `Config.TEST_TYPE_MINUTES` for both types by
  `tests/test_syllable_excerpt.py`) × `perMinute` (pinyin 30, pitch accent 12); maximum = target ×
  1.25. Splits at 。！？!? and newlines, closing quotes included, and never inside a
  sentence: the maximum gives way when the excerpt would otherwise be under half the target. At the end of a passage it
  takes in earlier sentences to fill up.
- `showExcerpt(drawDone, text, {render, highlight})` also runs `#trainerWhole`: a click sets the excerpt to
  `{from: 0, to: end, next: 0}`, re-indexes, redraws and keeps the answers. Hidden when the excerpt is the whole
  passage, and from the first answer on when `from > 0`.
- `setTokens(tokens, isPlayable, textOf)` slices `allTokens` to the excerpt, so indexes, progress,
  score and submitted totals are all the excerpt's. `routes/tests/submit.py::_submit_counted` accepts a total between 1 and the
  payload's item count, so nothing changed on the server.
- `localStorage['trainerPlace:<user>:<pinyin>:<slug>']` = `{start}` after a finished attempt
  (where the next one begins) or `{run: {tokens, from, to, next, done, errors, errorCount, ms, kept}}`
  during one, written on every answer. A run is ignored when the payload's token count has changed.
  On resume the clock starts at now − `ms`, so time away is not counted.
- `[data-trainer-skip]` calls `ctx.onSkip()`; hidden when the host has none (the standalone page).
- The plan's estimate stays 4 minutes for both types; it was never computed from length.

**Grading thresholds:**

| Grade | Accuracy |
|-------|----------|
| Excellent | >= 95% |
| Good | >= 80% |
| Fair | >= 60% |
| Poor | < 60% |

## Batch Generation Script (`scripts/batch_generate_pinyin.py`)

Backfills `pinyin_payload` for existing Chinese tests.

```
Usage:
  python scripts/batch_generate_pinyin.py --apply              # All Chinese tests
  python scripts/batch_generate_pinyin.py --limit 100 --apply  # First 100
  python scripts/batch_generate_pinyin.py --resolve-polyphones --apply  # With LLM
  python scripts/batch_generate_pinyin.py                      # Preview only (dry run; --dry-run is the same)
```

**Flow:**
1. Query Supabase for Chinese tests (`language_id=1`) where `pinyin_payload IS NULL`
2. For each test: `process_passage(transcript)` → tokens
3. If `--resolve-polyphones`: call LLM for flagged tokens (0.5s rate limit)
4. If not `--dry-run`: update test record with `pinyin_payload` JSONB
5. Log per-test stats: playable chars, sandhi count, unresolved polyphones

## Integration Points

1. **Test creation** (`services/test_generation/orchestrator.py`, which calls `process_passage` from `services/pinyin_service.py` after inserting the test) — automatically generates `pinyin_payload` for Chinese tests on save. Fails gracefully (non-blocking).
2. **Skill ratings** (`insert_test_skill_ratings` in `services/test_generation/database_client.py`, filtered by `Config.test_type_applies_to_language`) — includes pinyin test_type in initial `test_skill_ratings` for Chinese tests.
3. **Test retrieval** (`get_test_with_ratings` in `routes/tests/catalog.py`) — includes `pinyin_payload` in API response for Chinese tests when present.
4. **Test preview** (`static/js/pages/test-preview.js`, which un-hides `pinyinOptionWrapper` in `templates/test_preview.html`) — shows the pinyin mode button when `language === 'zh' || language_id === 1`.

## Key Architectural Decisions

1. **Pre-computed payload stored on test record**
   - **Rationale:** Pinyin extraction + sandhi rules are deterministic for a given transcript. Computing once and storing as JSONB avoids repeated processing per user session. Payload is ~1-3KB per test.
   - **Alternatives rejected:** On-the-fly computation — adds latency and requires pypinyin/jieba on the serving path.

2. **Dedicated `process_pinyin_submission` RPC** (revised 2026-05-15)
   - **Rationale:** Pinyin produces a pre-counted (correct_chars, total_chars) pair — there are no MC questions to validate. An earlier design fed a synthetic response into `process_test_submission`, but that RPC iterates the test's real `questions` rows and string-compares each correct answer against the synthetic value; the comparison always failed, so every attempt was recorded as `score=0, total_questions=<n_mc>, percentage=0` and ELO dropped. The dedicated RPC takes accuracy directly, writes truthful score/total/percentage rows, and reuses the same K=32 ELO formula and atomicity guarantees as `process_test_submission`.
   - **Alternatives rejected:** Extending `process_test_submission` with optional precomputed-score parameters — mixes concerns and touches a function used by all comprehension test types. Direct INSERT from Python — duplicates ELO math, no atomic security_definer guarantees.

3. **Deterministic sandhi rules with optional LLM fallback**
   - **Rationale:** The three main sandhi rules cover the vast majority of cases. LLM resolution is expensive and only needed for ambiguous polyphones, so it runs as a batch job, not per-request.
   - **Alternatives rejected:** Full LLM tone annotation — too slow, too expensive, unnecessary for ~95% of characters.

4. **Keyboard arrows + touch swipes for tone input**
   - **Rationale:** Maps spatial direction to tone contour (right=flat T1, up=rising T2, left=dipping T3, down=falling T4). Intuitive for learners who know tone contours. Works on both desktop and mobile.
   - **Alternatives rejected:** Number keys — less intuitive spatial mapping. Dropdown selectors — too slow for game flow.

## Security Considerations

- JWT auth required for all endpoints
- Language check: backend verifies `language_id == 1` before processing pinyin submissions
- No user-supplied text processed — only pre-computed payloads from admin-generated tests
- LLM calls only in batch script (admin-only), not in user-facing request path

## `process_pinyin_submission` — behaviour changes (live 2026-11-23)

Source: `migrations/process_pinyin_submission.sql` (matches the live body). Not visible to learners.
- A call with a NULL `p_user_id`, or from a caller that is neither that user nor `service_role`, returns `{success:false, error_code:'unauthorized'}` (the route turns it into HTTP 403). A missing user is rejected, never silently accepted.
- A database error no longer returns the Postgres message: the message and SQLSTATE are written to the database log (`RAISE WARNING`) and the caller gets `{success:false, error_code:'submission_failed', sqlstate}`. The route logs and returns HTTP 500 `submission_failed` without database text.
- EXECUTE is granted to `service_role` only; `search_path = public, pg_temp`.
- Known limitation: the user and test rating rows are created with a plain SELECT-then-INSERT, and neither table has a unique key on its natural key live (checked 2026-11-23), so two simultaneous first-ever pinyin submissions could create duplicate rows (none exist). Fix pending: `migrations/skill_ratings_natural_key_unique.sql` then `migrations/skill_ratings_writers_on_conflict.sql`. See [[algorithms/elo-implementation-analysis.tech]].

## Testing Strategy

The pytest suite is hermetic: Supabase is unreachable unless a test is marked `live` (run those with `pytest -m live`). Relevant offline tests: `tests/test_pinyin_format.py`, `tests/test_pinyin_service_sandhi.py`, `tests/test_pinyin_display_payloads.py`, `tests/test_pinyin_display_surfaces.py`, `tests/test_submission_rpc_error_envelope.py`.


- Unit test: sandhi rule application with known character sequences
- Unit test: token generation from sample Chinese passages
- Integration test: submit-pinyin endpoint with mock accuracy data, verify ELO changes
- Edge cases: empty transcript, all-punctuation text, polyphone-heavy passages, 100% and 0% accuracy submissions

## Recent Changes (2026-05-15)

- **Dedicated submission RPC** (`process_pinyin_submission`): replaced the synthetic-response-into-`process_test_submission` path, which silently scored every pinyin attempt as 0/N_mc and dragged user pinyin ELO down on every play. The new RPC writes `test_attempts.score = correct_chars`, `total_questions = total_chars`, `percentage = accuracy * 100` and uses the same ELO formula as the comprehension-test RPC. Corrupt historical rows for `test_type_id = 11` were deleted and pinyin user/test ELOs reset to defaults via `migrations/cleanup_corrupt_pinyin_attempts.sql`.
- **Profile dashboard rendering** (`templates/profile.html`): introduced a `SKILL_ICONS` map (listening 🎧, reading 📖, dictation ✍️, pinyin 🀄) used by both `renderSkillTabs` and `renderStats`. Pinyin history rows now render as `87/100 chars` to disambiguate from MC test scores. Added `test_list.pinyin` to en/zh/ja/es i18n bundles.

## Recent Changes (2026-05-06 → 07)

- **Scoring fix** (`d056a169`): the client now sends `correct_chars = max(0, total - error_count)` rather than `state.correctCount`. The previous behaviour computed accuracy from `correctCount`, which always equalled `total` at game end because wrong answers retry in place — yielding a flat 100% score regardless of how many attempts the learner needed. The new formula penalises errors (one error → 1 lost point, regardless of how many retries followed). The server-side `accuracy = correct_chars / total_chars` calc is unchanged; the change is purely in what `correct_chars` denotes.
- **Tone-mark display** (`0a46c254`): replaced the appended-combining-mark display path with the precomposed-glyph `applyToneMark()` function described above. Affects both the in-game `.char-pinyin` element and the error modal's `.error-pinyin` block.

## Related Pages

- [[features/pinyin-trainer]] — Prose description
- [[features/comprehension-tests.tech]] — Parent test engine
- [[algorithms/elo-ranking.tech]] — ELO formula shared by pinyin mode
- [[database/schema.tech]] — `tests.pinyin_payload`, `dim_test_types`, `test_skill_ratings`
- [[database/rpcs.tech]] — `process_pinyin_submission` RPC
