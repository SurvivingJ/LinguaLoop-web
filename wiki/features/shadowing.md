---
title: Shadowing
type: feature
status: in-progress
tech_page: ./shadowing.tech.md
last_updated: 2026-12-18
open_questions:
  - Per-sentence recordings do not exist yet (TASK-1335); until then the device's own voice reads each line.
  - Not tried on a real phone yet (TASK-1336), above all iOS Safari with the microphone open.
---

# Shadowing

## Purpose

Shadowing trains speaking and listening together: the learner hears a sentence and says it straight back, copying the
sound, rhythm and tones. Owner, 2026-12-18: *"the user listens to a sentence, then they have to repeat it back, once the
app hears that they have said it, wait a sec or two and move to the next one."* The point is that it runs by itself, so
the learner can keep going hands-free through a whole test.

## User story

On a test's preview page the learner picks **Shadowing** (next to Listening, Reading and Dictation) and presses Start.
The page explains the three steps and starts when they press **Start shadowing**. The app says the first sentence; the
ring in the middle turns orange ("Your turn: say it back"); the learner says it; when they stop talking the ring turns
green, the text appears, and after 1.5 seconds the next sentence plays. At the end a summary shows how many sentences
they said and how long it took.

## How it works

1. `GET /api/tests/<slug>/shadowing` returns the test's lines: each sentence of the transcript (long sentences split at a
   comma into parts), its pinyin or furigana, the learner's own-language translation when there is one, and the
   sentence's own recording when one has been made.
2. Each line is read out from its own recording; without one, by the device's own voice (speechSynthesis); without
   that, the text shows and the learner reads it aloud.
3. While it is the learner's turn the app watches the microphone's loudness only (nothing is recorded or sent). It
   decides the learner has started once the level stays above the room's noise, and that they have finished after a
   short silence once they have spoken for at least 40% of the line's length.
4. After the pause (1.5 s by default) the next line starts. Nothing heard for 8 seconds: the line plays once more; still
   nothing: the drill pauses and says so.
5. With no microphone (refused, missing or unsupported) the drill runs in tap mode: say the line, tap **Next**.

## Settings (kept per study language on the device)

Listen for me (on / tap mode), pause before the next sentence (0.5-3 s), silence that ends the turn (short / normal /
long), times through each sentence (1-3), slower audio, show the text (after you say it / always / never), pinyin or
furigana, translation. Keys on a computer: Space pause, R replay, ← back, → skip, Enter "I'm done", T text.

## What it does not do (v1)

- No score, no ELO, no saved progress: it is practice only ([[decisions/ADR-080-shadowing-energy-vad-and-sentence-clips]]).
- No pronunciation check: the app hears *that* the learner spoke, not *what* they said.
- Not in the daily session yet (TASK-1337); reached from the test preview page.
- Hidden while today's plan has the same test as an unfinished dictation, because it shows the text.

## Related

[[features/dictation]] (the other "say or type what you hear" mode), [[features/test-sentence-references]] (sentences and
translations it reuses), [[tasklist/shadowing.tasks]].
