-- ja_oushuu_lemma_rename.sql
--
-- Rename オウシュウ-外国 (22688) to オウシュウ. The "-外国" is a UniDic homograph
-- annotation that leaked in as part of the headword (see
-- services/vocabulary/processors/japanese.py::_strip_lemma_annotation).
-- No オウシュウ entry exists, and uq_vocab_lemma (language_id, lemma) would
-- reject the rename if one did, so the UPDATE is guarded.
-- The reading and sense pronunciations carried the same annotation (おうしゅう-がいこく).

UPDATE dim_word_senses
SET pronunciation = regexp_replace(pronunciation, '-.*$', '')
WHERE vocab_id = 22688 AND pronunciation LIKE '%-%';

UPDATE calibration_anchor_pool SET lemma = 'オウシュウ' WHERE vocab_id = 22688;

UPDATE dim_vocabulary
SET lemma = 'オウシュウ', reading = regexp_replace(reading, '-.*$', '')
WHERE id = 22688 AND lemma = 'オウシュウ-外国'
  AND NOT EXISTS (SELECT 1 FROM dim_vocabulary WHERE language_id = 3 AND lemma = 'オウシュウ');
