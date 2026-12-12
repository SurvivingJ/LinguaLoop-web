-- Applied to the live database on 2026-12-12.
-- Batched sense-embedding writes for scripts/backfill_sense_embeddings.py.
-- One call stores up to ~100 vectors instead of one UPDATE round trip per sense.
-- p_rows: [{"id": <sense id>, "embedding": [512 floats]}, ...]; returns rows updated.

create or replace function public.set_sense_embeddings(p_rows jsonb)
returns integer
language sql
security invoker
set search_path = public, pg_temp
as $$
  with r as (
    select (e->>'id')::bigint as id,
           (e->>'embedding')::halfvec(512) as emb
    from jsonb_array_elements(p_rows) as e
  ),
  u as (
    update public.dim_word_senses s
       set embedding = r.emb
      from r
     where s.id = r.id
    returning 1
  )
  select count(*)::int from u
$$;

revoke all on function public.set_sense_embeddings(jsonb) from public, anon, authenticated;
grant execute on function public.set_sense_embeddings(jsonb) to service_role;
