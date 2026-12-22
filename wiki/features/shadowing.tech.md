---
title: Shadowing — technical specification
type: feature-tech
status: in-progress
prose_page: ./shadowing.md
decision: ../decisions/ADR-080-shadowing-energy-vad-and-sentence-clips.md
last_updated: 2026-12-22
---

# Shadowing — technical specification

Prose: [[features/shadowing]]. Decision: [[decisions/ADR-080-shadowing-energy-vad-and-sentence-clips]].
Tasks: [[tasklist/shadowing.tasks]].

## 1. Files

| File | Role |
|---|---|
| `services/shadowing.py` | Pure: sentence splitting, lines, reading alignment (pinyin, furigana), clip matching. No Flask. |
| `routes/tests/shadowing.py` | `GET /api/tests/<identifier>/shadowing` |
| `migrations/shadowing_sentence_audio.sql` (+ `_rollback`) | `test_sentence_audio`, one row per line clip. Live (TASK-1334); the table is still empty until the clips are made (TASK-1335). |
| `static/js/session/shadow-endpointer.js` | Pure: start / end of the learner's turn from loudness frames |
| `static/js/session/shadow-mic.js` | Microphone, 20 ms loudness frames (dBFS), noise-floor check; records nothing |
| `static/js/session/shadow-voice.js` | Says a line: own clip → device voice → none |
| `static/js/session/players/shadowing.js` | The player (`mount(container, ctx)`, same contract as the other players) |
| `static/js/pages/test-shadowing.js`, `templates/test_shadowing.html` | Standalone page `/test/<slug>/shadowing` (`shadowing_test_page`) |
| `templates/test_preview.html`, `static/js/pages/test-preview.js` | The Shadowing tile (shown when the test has audio; seal 跟 / 影; listening difficulty) |
| `static/css/redesign/tests.css` §5 | `.shadow-player` |
| `static/i18n/*.json` | `shadowing.*`, `test_preview.shadowing` (es / ja / zh unreviewed) |
| Tests | `tests/test_shadowing_lines.py`, `tests/test_shadowing_route.py`, `tests/unit/shadow-endpointer.test.js`, `tests/unit/shadowing-player.test.js` |

## 2. Lines

Source: `test_sentences` rows for the test (TASK-902 segmenter). When there are none, or the test's
`transcript_hash` no longer matches the rows', the transcript is split on 。！？!? and newlines
(`client_split_sentences`, the same rule as `static/js/session/sentences.js`); `sentences_source` says which.

A sentence longer than 50 characters (zh, ja, ko, yue) or 140 (others) is split into parts at the break marks
`，、；：,;:—`, packed greedily up to the limit; a part shorter than 8 / 25 characters is merged into the one before;
a phrase with no break mark stays whole. Each line carries `sentence_idx`, `chunk_idx`, `chunk_count`, `text`,
`char_start` / `char_end` into the transcript and `text_hash` = sha256(text)[:32].

Readings: zh from `tests.pinyin_payload` (per character; **base tone**, so the textbook tone, not the sandhi tone;
where the payload's own base tone already holds the sandhi, as some 一 rows do, that is shown); ja from
`tests.furigana_payload.transcript` (ruby tokens; a token with `segments` gives one ruby per segment so okurigana stay
plain). Alignment skips whitespace on either side and gives up (no reading) on a mismatch. A ruby that crosses a part's
edge shows plain. Checked read-only against 30 random live tests (14 ja, 16 zh): all aligned and every line's reading
joins back to its text.

Translation: the learner's own-language row in `test_sentence_references` (active), the whole sentence on every part.

## 3. API

`GET /api/tests/<identifier>/shadowing` (JWT). 404 unknown test. **409 `DICTATION_PENDING`** while today's plan has
this test as an unfinished dictation (`_transcript_withheld_for`), because the drill shows the text.

```json
{ "test_id": 1, "slug": "…", "title": "…", "language": "ja", "audio_url": "https://…",
  "sentences_source": "server|split", "clips_ready": 0,
  "lines": [ { "sentence_idx": 0, "chunk_idx": 0, "chunk_count": 1, "text": "本を読む。",
               "reading": [ {"b": "本", "r": "ほん"}, {"t": "を"}, {"b": "読", "r": "よ"}, {"t": "む。"} ],
               "reference": "I read a book.",
               "clips": { "1": {"url": "https://…", "duration_ms": 1640}, "0.75": {…} } } ] }
```

`clips` holds only clips whose `text_hash` matches the line now (a re-segmented sentence drops its old clips).
Reading `test_sentence_audio` fails soft: before the migration is applied the endpoint returns lines with no clips.

## 4. `test_sentence_audio` (live, empty until TASK-1335)

`id` bigint identity PK · `sentence_id` → `test_sentences(id)` ON DELETE CASCADE · `chunk_idx` smallint ≥ 0 ·
`speed` real (0.25, 2] default 1.0 · `voice` text · `audio_url` text `^https://` · `duration_ms` int > 0 ·
`text_hash` text · `created_at`. UNIQUE (`sentence_id`, `chunk_idx`, `speed`). RLS on; service role only (the API reads
it server-side). Rollback drops the table.

## 5. Saying a line (`shadow-voice.js`)

1. A clip: normal speed uses `clips["1"]`; slow uses `clips["0.75"]`, else `clips["1"]` at playbackRate 0.8.
2. No clip, or it fails: the device voice (`speechSynthesis`, the language's voice, rate 0.95, slow 0.8).
3. Neither: `{mode: "none"}`; the player shows the text and says "Read it aloud".

The next line's clip is fetched while the current one plays.

## 6. End of turn (`shadow-endpointer.js`)

Frames of 20 ms, loudness in dBFS from an `AnalyserNode` (echo cancellation, noise suppression, auto gain on).

- Before the first line: 800 ms "stay quiet" check; the median is the noise floor.
- Listening starts 200 ms after the line ends (avoids the tail of the playback).
- **Start**: level ≥ max(floor + 12 dB, -52 dBFS) for 250 ms (a leaky counter, so clicks and coughs fall away).
- **Still speaking**: level ≥ max(floor + 7 dB, -58 dBFS).
- **Done**: silence for 700 ms (short 500, long 1200) **after** at least 40% of the line's length has been spoken
  (0.3-8 s); a pause before that is a breath.
- **Cap**: line length × 3 + 2 s ends the turn as done.
- **No speech**: nothing for 8 s.
- The floor follows the room while the learner is quiet (down fast, up slowly), so a fan does not count as speech.
- Line length: the clip's `duration_ms`; else the time the device voice took; else an estimate (zh 250, ja 150,
  others 70 ms per character, min 0.8 s).

## 7. Player flow

intro → (Start: mic opened inside the tap, needed on iOS) → calibrate → play → listen → speaking → gap (pause setting) →
next line; `tap` replaces listen when there is no mic; `paused` on Space, on leaving the tab, after two misses, or after
turning "Listen for me" on mid-run. Every async step checks a run token so a pause, skip or replay cancels it cleanly.
Screen wake lock while running. Settings in `localStorage` `ld_shadow_settings:<lang>`. `onComplete({lines, said,
skipped, seconds})` once; nothing is saved to the server.

## 8. Known limits

- Energy-based detection can be fooled by loud steady speech nearby (TV, café talk) and can cut a very slow speaker who
  pauses longer than the silence setting after 40% of the line. Fix if seen: the Silero VAD model
  (`@ricky0123/vad-web`, ~2 MB, TASK-1338).
- On loudspeaker without echo cancellation the app could hear its own voice; listening starts after playback ends, so
  only the tail matters. iOS may route audio to the earpiece or lower the volume while the mic is open
  (`navigator.audioSession` is not touched): real-phone check TASK-1336.
- Device voices differ by phone and can be poor; the recordings fix this.

## 9. Brief: making the per-sentence audio (for Claude Code, TASK-1335)

Paste this into Claude Code in the LinguaLoop-web repository:

> Write `scripts/build_sentence_audio.py` to make one Azure TTS clip per shadowing line and record it in
> `test_sentence_audio` (migration `migrations/shadowing_sentence_audio.sql`; apply it first, after review).
>
> - Lines: for each active test with audio, load its `test_sentences` rows ordered by `idx` (fall back to
>   `services.shadowing.client_split_sentences(transcript)` when there are none, but then skip: clips need a
>   `sentence_id`), then `services.shadowing.build_lines(rows, language_code)`. Use the same function the API uses so
>   the `text_hash` values match.
> - Voice: the test language's `dim_languages.tts_voice_ids`, picked as `voices[test_id % len(voices)]` so every line
>   of a test has the same voice. If the test row records the voice its full audio used, prefer that.
> - Speeds: 1.0 and 0.75 (`speed` column; `AudioSynthesizer` wraps speed ≠ 1 in SSML prosody).
> - Upload with `services/test_generation/agents/audio_synthesizer.AudioSynthesizer.generate_and_upload(text,
>   file_id, voice, speed)`, `file_id = f"shadow/{test_id}/{sentence_idx}-{chunk_idx}-{speed}"`.
> - Measure `duration_ms` from the MP3 you got back (e.g. mutagen) and upsert
>   `(sentence_id, chunk_idx, speed, voice, audio_url, duration_ms, text_hash)` on the unique key.
> - Skip a line whose row already has the same `text_hash`; re-make it when the hash differs.
> - Flags: `--language zh|ja|en`, `--test-id`, `--limit N`, `--dry-run` (print lines, characters and estimated cost; no
>   calls), `--speeds 1.0,0.75`. Log progress; keep going past one failed line and list failures at the end.
> - Expect about 6,100 sentences / ~340k characters per speed (zh 2,868, ja 800, en 2,449 in Dec 2026), roughly US$5-6
>   per speed at Azure neural rates; check the current price and the account's free tier first.
> - Try one test with `--test-id` and listen to it on `/test/<slug>/shadowing` before the full run.
