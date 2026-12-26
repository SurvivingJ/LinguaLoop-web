---
title: "ADR-080: Shadowing detects the learner's turn on the device by loudness, and plays one clip per sentence"
status: accepted
date: 2026-12-18
---

# ADR-080: Shadowing detects the learner's turn on the device by loudness, and plays one clip per sentence

Status: **accepted** (built and live, checked 2026-12-22; was proposed) (owner request 2026-12-18; built in the repository the same day, TASK-1329–1333; migration written,
not applied). Specification: [[features/shadowing.tech]]. Prose: [[features/shadowing]].

## Context
Owner, 2026-12-18: *"the user listens to a sentence, then they have to repeat it back, once the app hears that they have
said it, wait a sec or two and move to the next one."* The app has one MP3 per test (the whole passage), sentence rows
with character spans (`test_sentences`) but no timings, and no speech features. The drill has to know when the learner
has finished, on a phone, without a round trip per sentence.

## Decision
1. **Turn detection on the device, by loudness.** Web Audio `AnalyserNode` frames, a noise floor measured first and
   followed while quiet, a start threshold above it, and "done" after a silence once 40% of the line's length has been
   spoken. No new dependency, no audio leaves the device, nothing is recorded. The Silero VAD model
   (`@ricky0123/vad-web`) is the upgrade if real use shows false starts or cut-offs.
2. **One clip per line**, made offline with the existing Azure TTS path at 1.0 and 0.75 speed, stored in a new
   `test_sentence_audio` table keyed by sentence, part and speed, with the line's text hash so a changed sentence drops
   its clip. Cutting the existing passage MP3 was rejected: there are no timings, and forced alignment for zh / ja is a
   project of its own.
3. **Until clips exist**, lines are read by the device's voice (`speechSynthesis`), and failing that shown for the
   learner to read aloud. The drill works today without the migration applied.
4. **Long sentences are split** at a comma-like mark (over 50 CJK / 140 other characters), so each turn is short enough
   to repeat.
5. **No score in v1.** No ELO, no attempts row, no BKT: the app knows the learner spoke, not what they said. Pronunciation
   scoring (Azure pronunciation assessment, or Whisper) is a later decision.
6. **Its own page** from the test preview; not in the daily session until it has been tried (TASK-1337).
7. Withheld (409) while today's plan holds the same test as an unfinished dictation.

## Consequences
- Works offline from the server once loaded; costs nothing per use. Clip generation is a one-off ~US$5-6 per speed.
- Quality of the device voice varies by phone until the clips are made.
- Energy detection can be fooled by loud nearby speech; settings (silence length, "I'm done", tap mode) cover it until
  the model upgrade.
