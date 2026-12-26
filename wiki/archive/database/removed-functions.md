---
title: Removed Database Functions
type: api-tech
status: deprecated
prose_page: ../../api/rpcs.md
last_updated: 2026-12-22
---

# Removed Database Functions

Specifications of functions that no longer exist in the live database, moved unchanged out of [[database/rpcs.tech]] on 2026-12-22. The live list is the Live Function Reference on that page.

### `is_org_member(p_user_id uuid, p_org_id uuid): boolean`

> **ABSENT LIVE (checked 2026-11-23): this function no longer exists in the database. The section is kept as history.**

> **ARCHIVED 2026-09-21.** Never called; dropped with organizations. Code and DDL are in `archive/db_backups/stage1-unused-tables-2026-09-21.zip`; dropped by `migrations/archive_unused_modules_2026_09_21.sql` (applied 2026-09-22). Kept for history.


- **Security:** DEFINER
- **Language:** SQL (STABLE)
- **Description:** Checks whether a user belongs to a specific organization by querying `organization_members`.

```sql
CREATE OR REPLACE FUNCTION public.is_org_member(p_user_id uuid, p_org_id uuid)
 RETURNS boolean
 LANGUAGE sql
 STABLE SECURITY DEFINER
 SET search_path TO 'public', 'pg_temp'
AS $function$
  SELECT EXISTS (
    SELECT 1 FROM organization_members
    WHERE user_id = p_user_id AND organization_id = p_org_id
  );
$function$
```

---

### `get_org_role(p_user_id uuid, p_org_id uuid): text`

> **ABSENT LIVE (checked 2026-11-23): this function no longer exists in the database. The section is kept as history.**

> **ARCHIVED 2026-09-21.** Never called; dropped with organizations. Code and DDL are in `archive/db_backups/stage1-unused-tables-2026-09-21.zip`; dropped by `migrations/archive_unused_modules_2026_09_21.sql` (applied 2026-09-22). Kept for history.


- **Security:** DEFINER
- **Language:** SQL (STABLE)
- **Description:** Returns the role string (e.g. `'admin'`, `'member'`) for a user within an organization. Returns NULL if not a member.

```sql
CREATE OR REPLACE FUNCTION public.get_org_role(p_user_id uuid, p_org_id uuid)
 RETURNS text
 LANGUAGE sql
 STABLE SECURITY DEFINER
 SET search_path TO 'public', 'pg_temp'
AS $function$
  SELECT role FROM organization_members
  WHERE user_id = p_user_id AND organization_id = p_org_id;
$function$
```

---

### `get_recommended_mysteries(p_user_id uuid, p_language_id integer): SETOF jsonb`

> **ABSENT LIVE (checked 2026-11-23): this function no longer exists in the database. The section is kept as history.**

- **Security:** DEFINER
- **Language:** plpgsql
- **Description:** Returns up to 10 recommended mystery games for a user, matched by ELO proximity (within 200 points). Returns JSONB objects with mystery metadata, both ELO ratings, and the ELO gap.

```sql
CREATE OR REPLACE FUNCTION public.get_recommended_mysteries(p_user_id uuid, p_language_id integer)
 RETURNS SETOF jsonb
 LANGUAGE plpgsql
 SECURITY DEFINER
AS $function$
DECLARE
    v_user_elo integer;
    v_mystery_type_id integer;
BEGIN
    -- Get mystery test_type_id
    SELECT id INTO v_mystery_type_id
    FROM dim_test_types WHERE type_code = 'mystery';

    -- Get user's mystery ELO (default 1200 if no rating)
    SELECT COALESCE(
        (SELECT elo_rating FROM user_skill_ratings
         WHERE user_id = p_user_id
           AND language_id = p_language_id
           AND test_type_id = v_mystery_type_id),
        1200
    ) INTO v_user_elo;

    -- Return matching mysteries
    RETURN QUERY
    SELECT jsonb_build_object(
        'id', m.id,
        'slug', m.slug,
        'title', m.title,
        'premise', m.premise,
        'difficulty', m.difficulty,
        'language_id', m.language_id,
        'suspects', m.suspects,
        'total_attempts', m.total_attempts,
        'mystery_elo', COALESCE(msr.elo_rating, 1400),
        'user_elo', v_user_elo,
        'elo_gap', ABS(COALESCE(msr.elo_rating, 1400) - v_user_elo)
    )
    FROM mysteries m
    LEFT JOIN mystery_skill_ratings msr ON msr.mystery_id = m.id
    WHERE m.language_id = p_language_id
      AND m.is_active = true
      AND ABS(COALESCE(msr.elo_rating, 1400) - v_user_elo) <= 200
    ORDER BY ABS(COALESCE(msr.elo_rating, 1400) - v_user_elo) ASC
    LIMIT 10;
END;
$function$
```

- **Key behaviors:** Default mystery ELO 1400. User default 1200. Max 200 ELO gap. Up to 10 results.

---

### `process_mystery_submission(p_user_id uuid, p_mystery_id uuid, p_language_id smallint, p_test_type_id smallint, p_responses jsonb, p_idempotency_key uuid DEFAULT NULL): jsonb`

> **ABSENT LIVE (checked 2026-11-23): this function no longer exists in the database. The section is kept as history.**

- **Security:** DEFINER
- **Language:** plpgsql
- **Description:** The mystery submission handler -- analogous to `process_test_submission` but for mystery games. Validates answers against `mystery_questions` (across all scenes), calculates score, updates ELO for both user and mystery (first attempt only), records the attempt, and updates user language activity. Supports idempotency.

```sql
CREATE OR REPLACE FUNCTION public.process_mystery_submission(p_user_id uuid, p_mystery_id uuid, p_language_id smallint, p_test_type_id smallint, p_responses jsonb, p_idempotency_key uuid DEFAULT NULL::uuid)
 RETURNS jsonb
 LANGUAGE plpgsql
 SECURITY DEFINER
AS $function$
DECLARE
    v_user_elo integer;
    v_mystery_elo integer;
    v_user_tests_taken integer;
    v_mystery_attempts integer;
    v_new_user_elo integer;
    v_new_mystery_elo integer;
    v_attempt_id uuid;
    v_attempt_number integer;
    v_is_first_attempt boolean;
    v_existing_attempt record;
    v_score integer := 0;
    v_total_questions integer := 0;
    v_question_results jsonb := '[]'::jsonb;
    v_question_record record;
    v_user_answer text;
    v_correct_answer text;
    v_is_correct boolean;
    v_percentage numeric;
    v_percentage_decimal numeric;
BEGIN
    -- ========================================================================
    -- SECURITY VALIDATION
    -- ========================================================================

    IF p_user_id != auth.uid() THEN
        RAISE EXCEPTION 'Unauthorized: Cannot submit mystery for another user';
    END IF;

    -- ========================================================================
    -- INPUT VALIDATION
    -- ========================================================================

    IF p_responses IS NULL OR jsonb_array_length(p_responses) = 0 THEN
        RAISE EXCEPTION 'No responses provided';
    END IF;

    -- ========================================================================
    -- ANSWER VALIDATION
    -- ========================================================================

    CREATE TEMP TABLE temp_mystery_responses ON COMMIT DROP AS
    SELECT
        (elem->>'question_id')::UUID as question_id,
        elem->>'selected_answer' as selected_answer
    FROM jsonb_array_elements(p_responses) as elem;

    -- Validate each question across all scenes of this mystery
    FOR v_question_record IN (
        SELECT mq.id, mq.answer
        FROM mystery_questions mq
        JOIN mystery_scenes ms ON ms.id = mq.scene_id
        WHERE ms.mystery_id = p_mystery_id
        ORDER BY ms.scene_number, mq.created_at
    ) LOOP
        SELECT selected_answer INTO v_user_answer
        FROM temp_mystery_responses
        WHERE question_id = v_question_record.id;

        v_user_answer := COALESCE(v_user_answer, '');
        v_correct_answer := v_question_record.answer #>> '{}';
        v_is_correct := (v_user_answer = v_correct_answer);

        IF v_is_correct THEN
            v_score := v_score + 1;
        END IF;

        v_question_results := v_question_results || jsonb_build_object(
            'question_id', v_question_record.id::TEXT,
            'selected_answer', v_user_answer,
            'correct_answer', v_correct_answer,
            'is_correct', v_is_correct
        );

        v_total_questions := v_total_questions + 1;
    END LOOP;

    DROP TABLE IF EXISTS temp_mystery_responses;

    IF v_total_questions = 0 THEN
        RAISE EXCEPTION 'No questions found for this mystery';
    END IF;

    -- ========================================================================
    -- IDEMPOTENCY CHECK
    -- ========================================================================

    IF p_idempotency_key IS NOT NULL THEN
        SELECT * INTO v_existing_attempt
        FROM mystery_attempts
        WHERE user_id = p_user_id AND idempotency_key = p_idempotency_key;

        IF FOUND THEN
            RETURN jsonb_build_object(
                'success', true,
                'attempt_id', v_existing_attempt.id,
                'cached', true,
                'user_elo_change', COALESCE(
                    v_existing_attempt.user_elo_after - v_existing_attempt.user_elo_before, 0
                ),
                'message', 'Duplicate submission detected - returning cached result'
            );
        END IF;
    END IF;

    -- ========================================================================
    -- CALCULATE PERCENTAGE
    -- ========================================================================

    v_percentage := (v_score::numeric / v_total_questions::numeric) * 100;
    v_percentage_decimal := v_percentage / 100.0;

    -- ========================================================================
    -- DETERMINE ATTEMPT NUMBER
    -- ========================================================================

    SELECT COUNT(*) INTO v_attempt_number
    FROM mystery_attempts
    WHERE user_id = p_user_id AND mystery_id = p_mystery_id;

    v_attempt_number := v_attempt_number + 1;
    v_is_first_attempt := (v_attempt_number = 1);

    -- ========================================================================
    -- GET OR CREATE USER ELO RATING
    -- ========================================================================

    SELECT elo_rating, tests_taken
    INTO v_user_elo, v_user_tests_taken
    FROM user_skill_ratings
    WHERE user_id = p_user_id
      AND language_id = p_language_id
      AND test_type_id = p_test_type_id;

    IF NOT FOUND THEN
        v_user_elo := 1200;
        v_user_tests_taken := 0;

        INSERT INTO user_skill_ratings (
            user_id, language_id, test_type_id, elo_rating, tests_taken
        ) VALUES (
            p_user_id, p_language_id, p_test_type_id, v_user_elo, 0
        );
    END IF;

    -- ========================================================================
    -- GET OR CREATE MYSTERY ELO RATING
    -- ========================================================================

    SELECT elo_rating, total_attempts
    INTO v_mystery_elo, v_mystery_attempts
    FROM mystery_skill_ratings
    WHERE mystery_id = p_mystery_id;

    IF NOT FOUND THEN
        v_mystery_elo := 1400;
        v_mystery_attempts := 0;

        INSERT INTO mystery_skill_ratings (mystery_id, elo_rating, total_attempts)
        VALUES (p_mystery_id, v_mystery_elo, 0);
    END IF;

    -- ========================================================================
    -- CALCULATE ELO CHANGES (ONLY FOR FIRST ATTEMPTS)
    -- ========================================================================

    IF v_is_first_attempt THEN
        DECLARE
            expected_user_score numeric;
            k_factor integer := 32;
        BEGIN
            expected_user_score := 1.0 / (1.0 + POWER(10, (v_mystery_elo - v_user_elo) / 400.0));

            v_new_user_elo := ROUND(v_user_elo + k_factor * (v_percentage_decimal - expected_user_score));
            v_new_mystery_elo := ROUND(v_mystery_elo + k_factor * ((1.0 - v_percentage_decimal) - (1.0 - expected_user_score)));

            v_new_user_elo := GREATEST(400, LEAST(3000, v_new_user_elo));
            v_new_mystery_elo := GREATEST(400, LEAST(3000, v_new_mystery_elo));
        END;

        UPDATE user_skill_ratings
        SET elo_rating = v_new_user_elo,
            tests_taken = tests_taken + 1,
            last_test_date = CURRENT_DATE,
            updated_at = NOW()
        WHERE user_id = p_user_id
          AND language_id = p_language_id
          AND test_type_id = p_test_type_id;

        UPDATE mystery_skill_ratings
        SET elo_rating = v_new_mystery_elo,
            total_attempts = total_attempts + 1,
            updated_at = NOW()
        WHERE mystery_id = p_mystery_id;

        UPDATE mysteries
        SET total_attempts = total_attempts + 1,
            updated_at = NOW()
        WHERE id = p_mystery_id;
    ELSE
        v_new_user_elo := v_user_elo;
        v_new_mystery_elo := v_mystery_elo;
    END IF;

    -- ========================================================================
    -- INSERT ATTEMPT RECORD
    -- ========================================================================

    INSERT INTO mystery_attempts (
        user_id, mystery_id, score, total_questions,
        user_elo_before, user_elo_after,
        mystery_elo_before, mystery_elo_after,
        language_id, test_type_id,
        attempt_number, is_first_attempt,
        idempotency_key
    ) VALUES (
        p_user_id, p_mystery_id, v_score, v_total_questions,
        v_user_elo, v_new_user_elo,
        v_mystery_elo, v_new_mystery_elo,
        p_language_id, p_test_type_id,
        v_attempt_number, v_is_first_attempt,
        p_idempotency_key
    )
    RETURNING id INTO v_attempt_id;

    -- ========================================================================
    -- UPDATE USER_LANGUAGES
    -- ========================================================================

    INSERT INTO user_languages (
        user_id, language_id, total_tests_taken, last_test_date
    ) VALUES (
        p_user_id, p_language_id, 1, CURRENT_DATE
    )
    ON CONFLICT (user_id, language_id)
    DO UPDATE SET
        total_tests_taken = user_languages.total_tests_taken + 1,
        last_test_date = CURRENT_DATE,
        updated_at = NOW();

    -- ========================================================================
    -- RETURN RESULT
    -- ========================================================================

    RETURN jsonb_build_object(
        'success', true,
        'attempt_id', v_attempt_id,
        'attempt_number', v_attempt_number,
        'is_first_attempt', v_is_first_attempt,
        'user_elo_before', v_user_elo,
        'user_elo_after', v_new_user_elo,
        'user_elo_change', v_new_user_elo - v_user_elo,
        'mystery_elo_before', v_mystery_elo,
        'mystery_elo_after', v_new_mystery_elo,
        'score', v_score,
        'total_questions', v_total_questions,
        'percentage', v_percentage,
        'question_results', v_question_results,
        'message', CASE
            WHEN v_is_first_attempt THEN 'First attempt - ELO updated'
            ELSE 'Retake - ELO unchanged'
        END
    );

EXCEPTION WHEN OTHERS THEN
    RETURN jsonb_build_object(
        'success', false,
        'error', SQLERRM,
        'error_detail', SQLSTATE
    );
END;
$function$
```

- **Auth:** Caller must be the user.
- **Side effects:** Creates/updates `user_skill_ratings`, `mystery_skill_ratings`, `mysteries`, inserts `mystery_attempts`, upserts `user_languages`.
- **Key behaviors:** Questions span multiple scenes via `mystery_scenes` join. Uses `ON COMMIT DROP` temp table. ELO only updates on first attempt.

---

### `get_packs_with_user_selection(p_language_id integer, p_user_id uuid): TABLE(...)`

> **ABSENT LIVE (checked 2026-11-23): this function no longer exists in the database. The section is kept as history.**

> **ARCHIVED 2026-09-21.** Dropped with the language-packs archive. Code and DDL are in `archive/modules/language-packs-2026-09-21.zip`; dropped by `migrations/archive_unused_modules_2026_09_21.sql` (applied 2026-09-22). Kept for history.


- **Security:** INVOKER
- **Language:** SQL (STABLE)
- **Description:** Returns all public collocation packs for a language with a boolean flag indicating whether the user has selected each pack. Used to render the pack selection UI. **Phase 2:** `p_user_id` changed from `text` to `uuid` to match the rebuilt `user_pack_selections` table.

**Returns:** `TABLE(id bigint, pack_name text, description text, pack_type text, tags text[], total_items integer, difficulty_range text, is_selected boolean)`

```sql
CREATE OR REPLACE FUNCTION public.get_packs_with_user_selection(p_language_id integer, p_user_id uuid)
 RETURNS TABLE(id bigint, pack_name text, description text, pack_type text, tags text[], total_items integer, difficulty_range text, is_selected boolean)
 LANGUAGE sql
 STABLE
AS $function$
    SELECT
        cp.id,
        cp.pack_name,
        cp.description,
        cp.pack_type,
        cp.tags,
        cp.total_items,
        cp.difficulty_range,
        (ups.user_id IS NOT NULL) AS is_selected
    FROM collocation_packs cp
    LEFT JOIN user_pack_selections ups
        ON ups.pack_id = cp.id
       AND ups.user_id = p_user_id
    WHERE cp.language_id = p_language_id
      AND cp.is_public = TRUE
    ORDER BY cp.pack_name;
$function$
```

- **Phase 2:** Old signature with `text` parameter dropped.

---

### `sync_exercise_history(): trigger`

- **Security:** INVOKER
- **Language:** plpgsql
- **Description:** Trigger function that auto-populates `user_exercise_history` on every `exercise_attempts` INSERT. Copies user_id, exercise_id, sense_id, exercise_type, is_correct, is_first_attempt, and looks up language_id from the exercises table. **Phase 4 addition** — enables the anti-repetition table without changing existing INSERT paths. Silently catches errors (RAISE WARNING) so the main insert is never blocked.

```sql
CREATE OR REPLACE FUNCTION public.sync_exercise_history()
RETURNS trigger
LANGUAGE plpgsql
AS $function$
BEGIN
    INSERT INTO public.user_exercise_history (
        user_id, language_id, exercise_id, sense_id,
        exercise_type, is_correct, is_first_attempt, session_date
    )
    SELECT
        NEW.user_id,
        e.language_id,
        NEW.exercise_id,
        NEW.sense_id,
        NEW.exercise_type,
        NEW.is_correct,
        COALESCE(NEW.is_first_attempt, true),
        CURRENT_DATE
    FROM exercises e
    WHERE e.id = NEW.exercise_id;

    RETURN NEW;
EXCEPTION WHEN OTHERS THEN
    RAISE WARNING 'sync_exercise_history failed: %', SQLERRM;
    RETURN NEW;
END;
$function$
```

- **Trigger:** `trigger_sync_exercise_history` AFTER INSERT ON `exercise_attempts` FOR EACH ROW.
- **Key behaviors:** Joins exercises table for language_id. Defaults is_first_attempt to true. Session_date = CURRENT_DATE. Exception handler ensures main insert always succeeds.

---

### `get_ladder_session(p_user_id uuid, p_language_id smallint, p_count integer DEFAULT 20): TABLE(...)`

> **ABSENT LIVE (checked 2026-11-23); dropped 2026-11-17 by ADR-049.**

- **Security:** INVOKER
- **Language:** plpgsql (STABLE)
- **Description:** The Vocab Dojo session builder. Single SQL function: scores candidate words by priority, picks top N, picks one exercise per word preferring target-family + unseen variant + not-seen-today.
- **Priority:**
  ```
  0.35·overdue_score + 0.25·weakness_score + 0.20·gate_urgency
  + 0.10·novelty_score + 0.10·relapse_score
  ```
  - `overdue_score`: `LEAST(7, days_overdue) / 7`
  - `weakness_score`: ring-threshold − min(family confidences), floor 0; thresholds 0.50 / 0.50 / 0.65 / 0.72 by ring
  - `gate_urgency`: 1 if `word_state='gated'`
  - `novelty_score`: 0.5 if `last_exercised_family IS NULL`
  - `relapse_score`: 1 if `word_state='relearning'`
- **Anti-repetition:** correlated CTE against `user_exercise_history` for today's `session_date` — seen-today exercises are *deprioritised*, not eliminated (so users with a single exercise per word still get content).
- **Variant alternation:** prefers `exercises.tags->>'variant'` not equal to the last seen exercise for this sense.
- **Returns TABLE** (15 columns, all prefixed `out_`):
  ```
  out_sense_id, out_exercise_id, out_exercise_type, out_content,
  out_ladder_level, out_family, out_p_known, out_word_state,
  out_lemma, out_definition, out_pronunciation, out_variant,
  out_is_gate (= word_state='gated'),
  out_is_stress_test (= word_state='pre_mastery'),
  out_priority
  ```
- **Used by:** `/api/vocab-dojo/session` ([routes/vocab_dojo.py:14-70](../../routes/vocab_dojo.py#L14-L70)).

---

### `get_exercise_session(p_user_id uuid, p_language_id smallint, p_session_size integer DEFAULT 20, p_user_theta numeric DEFAULT 0.0): TABLE(...)`

> **ABSENT LIVE (checked 2026-11-23); dropped 2026-11-17 by ADR-049.**

- **Security:** INVOKER
- **Language:** plpgsql (STABLE)
- **Description:** Daily mixed-session builder. Single SQL function returning up to `p_session_size` candidate exercises across due / learning / new / ladder / supplementary slots. Anti-repetition via the indexed `user_exercise_history` table (7-day window). Ladder content delegated to `get_ladder_session` (cap 5). Virtual jumbled-sentence picks are NOT produced here — they depend on language-specific tokenisation and are appended by the Python caller.
- **Phase 11 IRT term:** `sense_candidates.type_weight` is multiplied by `EXP(-0.5 · ((irt_difficulty − p_user_theta)/σ)²)` (σ=1.0 logit) when `irt_n_attempts ≥ 20`, else 1.0. Source: [migrations/phase11_irt_selection.sql](../../migrations/archive/phase11_irt_selection.sql). The Python wrapper computes `p_user_theta` via `irt_compute_user_theta` and passes it in.
- **Slot distribution** (40/40/20 from session_size):
  - `due_slots := ROUND(p_session_size * 0.40)`
  - `learning_slots := ROUND(p_session_size * 0.40)`
  - `new_slots := p_session_size − due − learning`
  - `ladder_cap := LEAST(5, p_session_size)`
  - Supplementary fills the remaining gap.
- **CTE pipeline:**
  1. `recent_seen` — DISTINCT `exercise_id` from `user_exercise_history` (last 7 days).
  2. `raw_senses` — `get_session_senses(user, lang, due*3, learning*3, new*3)` returns due / learning / new candidates with BKT-decay applied.
  3. `new_fallback` — `user_flashcards.state='new'` for senses missing from `raw_senses`.
  4. `senses_deduped` — collapses duplicates across buckets (prefer due > learning > new).
  5. `ladder_picks` — `get_ladder_session(user, lang, ladder_cap)`; priority bumped by +1.0 to anchor above vocab.
  6. `sense_candidates` — JOIN `exercises` for each deduped sense, attach `exercise_type_phase_weight`, exclude `recent_seen` and ladder picks.
  7. `ranked_sense_picks` — `ROW_NUMBER() OVER (PARTITION BY sense_id ORDER BY type_weight DESC, RANDOM())`.
  8. `vocab_picks_capped` — of `sense_rn = 1`, `ROW_NUMBER() OVER (PARTITION BY bucket ORDER BY type_weight DESC, RANDOM())`; keep `bucket_rn ≤ slot_allocation`.
  9. `vocab_picks` — map bucket → slot_type; priority = bucket-anchor (0.9 / 0.6 / 0.3) + 0.1 × type_weight.
  10. `supplementary_picks` — `exercises WHERE word_sense_id IS NULL AND complexity_tier = ANY(tier_window_for_p_known(avg))`; cap = `session_size − ladder − vocab`.
  11. Final UNION ALL → `ORDER BY priority DESC, RANDOM() LIMIT p_session_size`.
- **Returns TABLE** (8 columns, all prefixed `out_`):
  ```
  out_exercise_id    uuid
  out_sense_id       integer       -- NULL for supplementary picks
  out_exercise_type  text
  out_content        jsonb
  out_complexity_tier text
  out_phase          text          -- 'A'|'B'|'C'|'D'
  out_slot_type      text          -- 'due_review'|'active_learning'|'new_word'|'ladder'|'supplementary'
  out_priority       numeric
  ```
- **Used by:** `/api/exercises/session` via `ExerciseSessionService.get_or_create_daily_session()` (`services/exercise_session_service.py` (file since removed)).
- **Performance:** one round-trip per session build (vs the prior ~40 per-sense queries). Indexed lookups on `user_exercise_history(user_id, language_id, session_date, exercise_id)`, `exercises(word_sense_id, language_id)`, `exercises(complexity_tier)`.

---

