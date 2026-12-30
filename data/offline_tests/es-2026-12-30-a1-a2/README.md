# 110 Spanish tests, A1 and A2 (2026-12-30)

One test for each A1 and A2 topic of the Spanish pack (`data/language_packs/es/topics/`), five questions each. Nothing here is in the
database yet, and **no native speaker or teacher has read it**.

| Level | App level | Tests | Words in a passage | Questions |
|---|---|---|---|---|
| A1 | 1 | 50 | 75 to 95 | three on details, two on a word |
| A2 | 2 | 60 | 111 to 148 | two on details, two on a word, one on the main idea |

Texts are dialogues, messages, notices, adverts, portraits and short articles. Each question has a short explanation in English.

| File | What it is |
|---|---|
| `tests.jsonl.xz`, `manifest.json` | The bundle the upload script reads |
| `topics.sql` | The 110 topics. Run it first |
| `tests.md` | All tests to read, right answers in bold |
| `index.csv` | One line per test |

## Upload

Spanish must exist in the app first: steps 1 to 3 of `data/language_packs/es/wiring/tasks.md`. Load the word meanings before the tests, so that
the words in the passages are found instead of being written anew by a paid model. From the repository root, with the usual keys:

1. Run `topics.sql` in the Supabase SQL editor. Safe to run twice; it queues nothing.
2. To keep the 550 explanations, `git apply data/offline_tests/zh-2026-12-25-news/keep-explanations.patch` (the same small change, still not
   in the app; it applies to main as of 2026-12-30).
3. `python -m scripts.upload_offline_tests --bundle data/offline_tests/es-2026-12-30-a1-a2` is a dry run. Expect `110 loaded, 0 skipped, 0 failed`.
4. Ten tests, then look at them: `LLM_CALLS_DB_LOGGING=false python -m scripts.upload_offline_tests --bundle data/offline_tests/es-2026-12-30-a1-a2 --apply --limit 10`.
   This makes the audio with Azure (about 66,000 characters for all 110 passages) and may use a model for words the pack does not hold.
5. The same without `--limit 10`. Tests that are in already are skipped. Expect up to 5 MB in the database.

Then `scripts/build_test_sentences.py --apply` for the example sentences. The level check (`retier_tests_with_jev.py`) has no Spanish scale yet.

```sql
-- expect 110 and 550
SELECT count(DISTINCT t.id) AS tests, count(q.id) AS questions
FROM tests t JOIN questions q ON q.test_id = t.id WHERE t.generation_model = 'claude-authored-2026-12-30-es';
-- hide them all
UPDATE tests SET is_active = false WHERE generation_model = 'claude-authored-2026-12-30-es';
```

## Checked

- A second AI reader answered all 550 questions without the key: five differed, all typing slips. It then read each test with the key and made 62
  corrections. The five questions it rewrote were solved again without the key; all five matched.
- A script checked the words: at A1 at most eight different words of a passage are above A1 and at most one above A2; at A2 at most four are
  above A2. The words asked about are in the passage, right answers are spread evenly over A to D and are never clearly the longest choice.
- `topics.sql` ran twice on a local database with stand-in tables.

## Not checked

- People, shops and small towns are invented. Ten texts use real facts. Those most likely to be wrong were looked up on 2026-12-30: Lake
  [Chungará](https://en.wikipedia.org/wiki/Chungar%C3%A1_Lake), the 2004 [cable cars of Medellín](https://www.metrodemedellin.gov.co/en/who-we-are/history),
  the [two metres](https://www.vistazo.com/sostenibilidad/2026-09-21-parque-nacional-galapagos-actualiza-reglas-visita-estas-son-nuevas-normas-restricciones-OB11238475)
  to keep from animals in the Galápagos, the weight and age of the [tortoises](https://www.nationalgeographic.com/animals/reptiles/facts/galapagos-tortoise),
  more than [500 million speakers](https://cvc.cervantes.es/lengua/anuario/anuario_25/moreno-alvarez/p01.htm) of Spanish, and
  [Frida Kahlo's house](https://www.museofridakahlo.org.mx/es/la-casa-azul), where two details were corrected. The rest rests on general knowledge.
- The audio, and the dry run against the real database.
