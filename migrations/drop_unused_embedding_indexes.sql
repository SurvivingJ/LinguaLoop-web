-- Applied to the live database on 2026-12-12 (code review follow-up).
-- Both indexes had 0 scans since stats began; tests (~690) and topics (~343)
-- embedded rows scan quickly without them. Frees about 10 MB.
-- Restore with:
--   CREATE INDEX idx_tests_passage_embedding ON public.tests USING hnsw (passage_embedding vector_cosine_ops);
--   CREATE INDEX idx_topics_embedding ON public.topics USING ivfflat (embedding vector_cosine_ops) WITH (lists='100');
drop index if exists public.idx_tests_passage_embedding;
drop index if exists public.idx_topics_embedding;
