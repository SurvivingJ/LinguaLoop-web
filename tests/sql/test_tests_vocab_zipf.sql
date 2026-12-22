-- Pairs with migrations/tests_vocab_zipf.sql. Rollback-only; leaves nothing behind.
--   psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f tests/sql/test_tests_vocab_zipf.sql
-- 1. The stored frequencies equal the looked-up ones on every test.
-- 2. They follow a new id list, a changed word frequency and a sense moved to another word.
BEGIN;

CREATE FUNCTION pg_temp.wrong_tests() RETURNS bigint LANGUAGE sql AS $$
    SELECT count(*) FROM public.tests t
     WHERE t.vocab_zipf IS DISTINCT FROM CASE WHEN t.vocab_sense_ids IS NOT NULL THEN ARRAY(
        SELECT v.frequency_rank
          FROM unnest(t.vocab_sense_ids) WITH ORDINALITY x(sid, ord)
          LEFT JOIN public.dim_word_senses s ON s.id = x.sid
          LEFT JOIN public.dim_vocabulary v ON v.id = s.vocab_id
         ORDER BY x.ord) END
$$;

DO $$
DECLARE
    v_test uuid; v_ids integer[]; v_sense integer; v_vocab integer; v_other integer; v_zipf real[];
BEGIN
    IF pg_temp.wrong_tests() <> 0 THEN RAISE EXCEPTION 'FAIL 1: % tests differ', pg_temp.wrong_tests(); END IF;

    SELECT id, vocab_sense_ids INTO v_test, v_ids FROM public.tests
     WHERE cardinality(vocab_sense_ids) >= 10 ORDER BY id LIMIT 1;
    UPDATE public.tests SET vocab_sense_ids = v_ids[2:5] || -1 WHERE id = v_test;
    SELECT vocab_zipf INTO v_zipf FROM public.tests WHERE id = v_test;
    IF cardinality(v_zipf) <> 5 OR v_zipf[5] IS NOT NULL OR pg_temp.wrong_tests() <> 0 THEN
        RAISE EXCEPTION 'FAIL 2a: new id list, got %', v_zipf;
    END IF;
    UPDATE public.tests SET vocab_sense_ids = NULL WHERE id = v_test;
    IF pg_temp.wrong_tests() <> 0 THEN RAISE EXCEPTION 'FAIL 2b: NULL id list'; END IF;
    UPDATE public.tests SET vocab_sense_ids = v_ids, vocab_zipf = '{9}' WHERE id = v_test;
    IF pg_temp.wrong_tests() <> 0 THEN RAISE EXCEPTION 'FAIL 2c: a written vocab_zipf was kept'; END IF;

    v_sense := v_ids[1];
    SELECT vocab_id INTO v_vocab FROM public.dim_word_senses WHERE id = v_sense;
    UPDATE public.dim_vocabulary SET frequency_rank = 1.23 WHERE id = v_vocab;
    SELECT vocab_zipf INTO v_zipf FROM public.tests WHERE id = v_test;
    IF v_zipf[1] IS DISTINCT FROM 1.23::real OR pg_temp.wrong_tests() <> 0 THEN
        RAISE EXCEPTION 'FAIL 2d: word frequency change, got %', v_zipf[1];
    END IF;

    SELECT v.id INTO v_other FROM public.dim_vocabulary v
     WHERE v.language_id = (SELECT language_id FROM public.dim_vocabulary WHERE id = v_vocab)
       AND v.frequency_rank IS NOT NULL AND v.frequency_rank <> 1.23::real
       AND NOT EXISTS (SELECT 1 FROM public.dim_word_senses s WHERE s.vocab_id = v.id) LIMIT 1;
    IF v_other IS NULL THEN
        RAISE NOTICE 'sense move not checked: every word has a sense';
    ELSE
        UPDATE public.dim_word_senses SET vocab_id = v_other WHERE id = v_sense;
        IF pg_temp.wrong_tests() <> 0 THEN RAISE EXCEPTION 'FAIL 2e: moved sense'; END IF;
    END IF;
    RAISE NOTICE 'PASS tests_vocab_zipf';
END $$;

ROLLBACK;
