---
title: Removed Database Tables
type: schema-tech
status: deprecated
prose_page: ../../database/schema.md
last_updated: 2026-12-22
---

# Removed Database Tables

Definitions of tables that no longer exist, moved unchanged out of [[database/schema.tech]] on 2026-12-22. All were dropped on 2026-09-22 by `migrations/archive_unused_modules_2026_09_21.sql`, except `language_model_config` (dropped 2026-05-05). Nothing here describes the live database.

### `dim_grammar_patterns` — ARCHIVED & DROPPED 2026-09-22

> Exported to `archive/modules/grammar-patterns-2026-09-21.zip`; dropped by `migrations/archive_unused_modules_2026_09_21.sql` (applied 2026-09-22). No code reads it. Section kept for history.
Grammar pattern definitions for exercise generation.

| Column | Type | Nullable | Default | Notes |
|--------|------|----------|---------|-------|
| `id` | integer | NO | nextval('dim_grammar_patterns_id_seq') | PK |
| `pattern_code` | text | NO | | UNIQUE |
| `pattern_name` | text | NO | | |
| `description` | text | NO | | |
| `user_facing_description` | text | NO | | |
| `example_sentence` | text | NO | | |
| `example_sentence_en` | text | YES | | |
| `language_id` | integer | NO | | FK -> dim_languages |
| `complexity_tier` | text | NO | | CHECK: T1-T6 |
| `category` | text | NO | | CHECK: tense/aspect/voice/particles/word_order/modality/clause_structure/conjugation/honorifics/measure_words/complement |
| `is_active` | boolean | NO | true | |
| `created_at` | timestamptz | NO | now() | |

- **Primary Key:** `dim_grammar_patterns_pkey (id)`
- **Unique:** `dim_grammar_patterns_pattern_code_key (pattern_code)`
- **Indexes:** `idx_grammar_patterns_active (is_active WHERE is_active=true)`, `idx_grammar_patterns_language (language_id)`, `idx_grammar_patterns_tier (complexity_tier)`
- **Foreign Keys:** `language_id` -> `dim_languages.id`
- **RLS:** Enabled (Phase 6). Policies: authenticated read, service_role full access.
- **Referenced by:** exercises

---

### ~~`language_model_config`~~ — **DROPPED 2026-05-05**

This table was scaffolded by Phase 4 (2026-04-15) to normalise per-language LLM model assignments away from the growing `dim_languages.*_model` columns, but no code ever read from it. The 2026-05-05 model-routing refactor took a different approach: **`prompt_templates.model` is now the single source of truth** (one row per `(task_name, language_id, version)`, plus a `model` and `provider` column). Both the legacy `dim_languages.*_model` columns and this entire table were dropped by [`migrations/drop_dim_languages_model_columns.sql`](../../migrations/drop_dim_languages_model_columns.sql) and are confirmed absent in the live schema as of 2026-05-12.

The `get_model_for_task(p_task_key text, p_language_id smallint)` RPC still exists in the live DB but its query path is now via `prompt_templates`; verify the SQL body if relying on it.

---

### `question_type_distributions` — ARCHIVED & DROPPED 2026-09-22

> Exported to `archive/db_backups/stage1-unused-tables-2026-09-21.zip`; dropped by `migrations/archive_unused_modules_2026_09_21.sql` (applied 2026-09-22). No code reads it. Section kept for history.
Defines which question types to generate for each difficulty level (1-9).

| Column | Type | Nullable | Default | Notes |
|--------|------|----------|---------|-------|
| `id` | integer | NO | nextval() | PK |
| `difficulty` | integer | NO | | UNIQUE. CHECK: 1-9 |
| `question_type_1` | varchar | NO | | FK -> dim_question_types.type_code |
| `question_type_2` | varchar | NO | | FK -> dim_question_types.type_code |
| `question_type_3` | varchar | NO | | FK -> dim_question_types.type_code |
| `question_type_4` | varchar | NO | | FK -> dim_question_types.type_code |
| `question_type_5` | varchar | NO | | FK -> dim_question_types.type_code |
| `created_at` | timestamptz | YES | now() | |
| `updated_at` | timestamptz | YES | now() | |

- **Primary Key:** `question_type_distributions_pkey (id)`
- **Unique:** `question_type_distributions_difficulty_key (difficulty)`
- **Foreign Keys:** All five `question_type_N` columns -> `dim_question_types.type_code`
- **RLS:** Disabled

---

## 4. Conversation System

Tables for the persona-driven conversation generation pipeline.

---

### `conversation_domains` — ARCHIVED & DROPPED 2026-09-22

> Exported to `archive/modules/conversations-2026-09-21.zip`; dropped by `migrations/archive_unused_modules_2026_09_21.sql` (applied 2026-09-22). No code reads it. Section kept for history.
Conversation topic domains linked to content categories.

| Column | Type | Nullable | Default | Notes |
|--------|------|----------|---------|-------|
| `id` | integer | NO | nextval() | PK |
| `category_id` | integer | YES | | FK -> categories |
| `domain_name` | text | NO | | |
| `description` | text | YES | | |
| `keywords` | text[] | YES | '{}' | |
| `suitable_registers` | text[] | YES | '{}' | |
| `suitable_relationship_types` | text[] | YES | '{}' | |
| `parent_domain` | text | YES | | |
| `is_active` | boolean | NO | true | |
| `created_at` | timestamptz | NO | now() | |

- **Primary Key:** `conversation_domains_pkey (id)`
- **Indexes:** `idx_conv_domains_active (is_active WHERE is_active=true)`
- **Foreign Keys:** `category_id` -> `categories.id`
- **RLS:** Disabled
- **Referenced by:** scenarios

---

### `personas` — ARCHIVED & DROPPED 2026-09-22

> Exported to `archive/modules/conversations-2026-09-21.zip`; dropped by `migrations/archive_unused_modules_2026_09_21.sql` (applied 2026-09-22). No code reads it. Section kept for history.
Character profiles for conversation generation.

| Column | Type | Nullable | Default | Notes |
|--------|------|----------|---------|-------|
| `id` | integer | NO | nextval() | PK |
| `name` | text | NO | | |
| `language_id` | integer | NO | | FK -> dim_languages |
| `age` | integer | YES | | CHECK: 18-80 |
| `gender` | text | YES | | |
| `nationality` | text | YES | | |
| `occupation` | text | YES | | |
| `archetype` | text | NO | | |
| `personality` | jsonb | NO | '{}' | |
| `register` | text | YES | | CHECK: formal/semi-formal/informal |
| `expertise_domains` | text[] | YES | '{}' | |
| `relationship_types` | text[] | YES | '{}' | |
| `system_prompt` | text | NO | | |
| `generation_method` | text | NO | | CHECK: llm/template |
| `is_active` | boolean | NO | true | |
| `created_at` | timestamptz | NO | now() | |

- **Primary Key:** `personas_pkey (id)`
- **Indexes:** `idx_personas_active (is_active WHERE is_active=true)`, `idx_personas_archetype (archetype)`, `idx_personas_language (language_id)`, `idx_personas_register (register)`
- **Foreign Keys:** `language_id` -> `dim_languages.id`
- **RLS:** Disabled
- **Referenced by:** persona_pairs (persona_a_id, persona_b_id)

---

### `persona_pairs` — ARCHIVED & DROPPED 2026-09-22

> Exported to `archive/modules/conversations-2026-09-21.zip`; dropped by `migrations/archive_unused_modules_2026_09_21.sql` (applied 2026-09-22). No code reads it. Section kept for history.
Pre-computed compatible pairs of personas for conversations.

| Column | Type | Nullable | Default | Notes |
|--------|------|----------|---------|-------|
| `id` | integer | NO | nextval() | PK |
| `persona_a_id` | integer | NO | | FK -> personas |
| `persona_b_id` | integer | NO | | FK -> personas |
| `compatibility_score` | numeric | YES | 0.50 | |
| `relationship_type` | text | YES | | |
| `dynamic_label` | text | YES | | |
| `suitable_domains` | text[] | YES | '{}' | |
| `created_at` | timestamptz | NO | now() | |

- **Primary Key:** `persona_pairs_pkey (id)`
- **Unique:** `persona_pairs_persona_a_id_persona_b_id_key (persona_a_id, persona_b_id)`
- **Indexes:** `idx_pairs_persona_a (persona_a_id)`, `idx_pairs_persona_b (persona_b_id)`
- **Foreign Keys:** `persona_a_id` -> `personas.id`, `persona_b_id` -> `personas.id`
- **RLS:** Disabled
- **Referenced by:** conversations, conversation_generation_queue

---

### `scenarios` — ARCHIVED & DROPPED 2026-09-22

> Exported to `archive/modules/conversations-2026-09-21.zip`; dropped by `migrations/archive_unused_modules_2026_09_21.sql` (applied 2026-09-22). No code reads it. Section kept for history.
Conversation scenario templates with context and constraints.

| Column | Type | Nullable | Default | Notes |
|--------|------|----------|---------|-------|
| `id` | integer | NO | nextval() | PK |
| `domain_id` | integer | NO | | FK -> conversation_domains |
| `language_id` | integer | NO | | FK -> dim_languages |
| `title` | text | NO | | |
| `context_description` | text | NO | | |
| `goals` | jsonb | NO | '{}' | |
| `required_register` | text | YES | | |
| `required_relationship_type` | text | YES | | |
| `complexity_tier` | text | YES | | CHECK: T1-T6 |
| `keywords` | text[] | YES | '{}' | |
| `suitable_archetypes` | text[] | YES | '{}' | |
| `cultural_note` | text | YES | | |
| `generation_method` | text | NO | | CHECK: llm/template |
| `is_validated` | boolean | NO | false | |
| `is_active` | boolean | NO | true | |
| `created_at` | timestamptz | NO | now() | |

- **Primary Key:** `scenarios_pkey (id)`
- **Indexes:** `idx_scenarios_active (is_active WHERE is_active=true)`, `idx_scenarios_domain (domain_id)`, `idx_scenarios_language (language_id)`, `idx_scenarios_tier (complexity_tier)`
- **Foreign Keys:** `domain_id` -> `conversation_domains.id`, `language_id` -> `dim_languages.id`
- **RLS:** Disabled
- **Referenced by:** conversations, conversation_generation_queue

---

### `conversations` — ARCHIVED & DROPPED 2026-09-22

> Exported to `archive/modules/conversations-2026-09-21.zip`; dropped by `migrations/archive_unused_modules_2026_09_21.sql` (applied 2026-09-22). No code reads it. Section kept for history.
Generated conversations (multi-turn dialogue) between persona pairs.

| Column | Type | Nullable | Default | Notes |
|--------|------|----------|---------|-------|
| `id` | uuid | NO | gen_random_uuid() | PK |
| `scenario_id` | integer | NO | | FK -> scenarios |
| `persona_pair_id` | integer | NO | | FK -> persona_pairs |
| `language_id` | integer | NO | | FK -> dim_languages |
| `model_used` | text | NO | | |
| `temperature` | numeric | NO | | |
| `turn_count` | integer | NO | | |
| `turns` | jsonb | NO | | Array of dialogue turns |
| `corpus_features` | jsonb | YES | '{}' | Extracted linguistic features |
| `quality_score` | numeric | YES | | |
| `passed_qc` | boolean | NO | false | |
| `generation_batch_id` | uuid | YES | | |
| `is_active` | boolean | NO | true | |
| `created_at` | timestamptz | NO | now() | |

- **Primary Key:** `conversations_pkey (id)`
- **Indexes:** `idx_conv_active (is_active WHERE is_active=true)`, `idx_conv_batch (generation_batch_id)`, `idx_conv_language (language_id)`, `idx_conv_pair (persona_pair_id)`, `idx_conv_passed_qc (passed_qc)`, `idx_conv_scenario (scenario_id)`, `idx_conv_turns_gin (turns GIN)`
- **Foreign Keys:** `scenario_id` -> `scenarios.id`, `persona_pair_id` -> `persona_pairs.id`, `language_id` -> `dim_languages.id`
- **RLS:** Disabled
- **Referenced by:** exercises

---

### `conversation_generation_queue` — ARCHIVED & DROPPED 2026-09-22

> Exported to `archive/modules/conversations-2026-09-21.zip`; dropped by `migrations/archive_unused_modules_2026_09_21.sql` (applied 2026-09-22). No code reads it. Section kept for history.
Queue for scheduling conversation generation jobs.

| Column | Type | Nullable | Default | Notes |
|--------|------|----------|---------|-------|
| `id` | uuid | NO | gen_random_uuid() | PK |
| `scenario_id` | integer | NO | | FK -> scenarios |
| `persona_pair_id` | integer | NO | | FK -> persona_pairs |
| `language_id` | integer | NO | | FK -> dim_languages |
| `status_id` | integer | NO | 1 | FK -> dim_status |
| `conversations_generated` | integer | YES | 0 | |
| `error_log` | text | YES | | |
| `created_at` | timestamptz | NO | now() | |
| `processed_at` | timestamptz | YES | | |

- **Primary Key:** `conversation_generation_queue_pkey (id)`
- **Indexes:** `idx_conv_queue_lang (language_id)`, `idx_conv_queue_status (status_id)`
- **Foreign Keys:** `scenario_id` -> `scenarios.id`, `persona_pair_id` -> `persona_pairs.id`, `language_id` -> `dim_languages.id`, `status_id` -> `dim_status.id`
- **RLS:** Disabled

---

### `vocabulary_review_queue` — ARCHIVED & DROPPED 2026-09-22

> Exported to `archive/db_backups/stage1-unused-tables-2026-09-21.zip`; dropped by `migrations/archive_unused_modules_2026_09_21.sql` (applied 2026-09-22). No code reads it. Section kept for history.
Admin review queue for vocabulary items flagged during generation or validation.

| Column | Type | Nullable | Default | Notes |
|--------|------|----------|---------|-------|
| `id` | bigint | NO | GENERATED ALWAYS AS IDENTITY | PK |
| `vocab_id` | integer | NO | | FK -> dim_vocabulary |
| `sense_id` | integer | YES | | FK -> dim_word_senses |
| `issue_type` | text | NO | | CHECK: validation_failed/duplicate_suspected/definition_unclear/offensive_content/llm_error |
| `proposed_definition` | text | YES | | |
| `failure_reason` | text | YES | | |
| `context_sentence` | text | YES | | |
| `status` | text | YES | 'pending' | CHECK: pending/reviewing/resolved/dismissed |
| `reviewed_by` | uuid | YES | | FK -> users |
| `resolution_notes` | text | YES | | |
| `resolved_at` | timestamptz | YES | | |
| `created_at` | timestamptz | YES | now() | |

- **Primary Key:** `vocabulary_review_queue_pkey (id)`
- **Indexes:** `idx_review_status (status WHERE status='pending')`
- **Foreign Keys:** `vocab_id` -> `dim_vocabulary.id`, `sense_id` -> `dim_word_senses.id`, `reviewed_by` -> `users.id`
- **RLS:** Enabled

---

### `collocation_packs` — ARCHIVED & DROPPED 2026-09-22

> Exported to `archive/modules/language-packs-2026-09-21.zip`; dropped by `migrations/archive_unused_modules_2026_09_21.sql` (applied 2026-09-22). No code reads it. Section kept for history.
Themed packs of collocations for study.

| Column | Type | Nullable | Default | Notes |
|--------|------|----------|---------|-------|
| `id` | bigint | NO | nextval() | PK |
| `pack_name` | text | NO | | |
| `description` | text | YES | '' | |
| `language_id` | integer | NO | | FK -> dim_languages |
| `tags` | text[] | YES | '{}' | |
| `source_type` | text | YES | 'corpus' | |
| `pack_type` | text | YES | 'topic' | CHECK: author/genre/topic/style |
| `total_items` | integer | YES | 0 | |
| `difficulty_range` | text | YES | | |
| `is_public` | boolean | YES | true | |
| `created_at` | timestamptz | YES | now() | |

- **Primary Key:** `collocation_packs_pkey (id)`
- **Foreign Keys:** `language_id` -> `dim_languages.id`
- **RLS:** Disabled
- **Referenced by:** pack_collocations, user_pack_selections, pack_style_items

---

### `pack_collocations` — ARCHIVED & DROPPED 2026-09-22

> Exported to `archive/modules/language-packs-2026-09-21.zip`; dropped by `migrations/archive_unused_modules_2026_09_21.sql` (applied 2026-09-22). No code reads it. Section kept for history.
Junction table: collocation pack <-> collocation.

| Column | Type | Nullable | Default | Notes |
|--------|------|----------|---------|-------|
| `id` | bigint | NO | nextval() | PK |
| `pack_id` | bigint | NO | | FK -> collocation_packs |
| `collocation_id` | bigint | NO | | FK -> corpus_collocations |

- **Primary Key:** `pack_collocations_pkey (id)`
- **Unique:** `pack_collocations_pack_id_collocation_id_key (pack_id, collocation_id)`
- **Indexes:** `idx_pack_collocations_collocation (collocation_id)`, `idx_pack_collocations_pack (pack_id)`
- **Foreign Keys:** `pack_id` -> `collocation_packs.id`, `collocation_id` -> `corpus_collocations.id`
- **RLS:** Disabled

---

### `user_pack_selections` — ARCHIVED & DROPPED 2026-09-22

> Exported to `archive/modules/language-packs-2026-09-21.zip`; dropped by `migrations/archive_unused_modules_2026_09_21.sql` (applied 2026-09-22). No code reads it. Section kept for history.
Tracks which collocation packs a user has selected. Rebuilt in Phase 2: user_id fixed from text to uuid, composite PK, proper FKs, RLS enabled.

| Column | Type | Nullable | Default | Notes |
|--------|------|----------|---------|-------|
| `user_id` | uuid | NO | | FK -> users ON DELETE CASCADE |
| `pack_id` | bigint | NO | | FK -> collocation_packs ON DELETE CASCADE |
| `created_at` | timestamptz | YES | now() | |

- **Primary Key:** `(user_id, pack_id)` (composite)
- **Foreign Keys:** `user_id` -> `users.id` ON DELETE CASCADE, `pack_id` -> `collocation_packs.id` ON DELETE CASCADE
- **RLS:** Enabled (Phase 2). Policies: users manage own selections, service_role full access.

---

### `style_pack_items` — ARCHIVED & DROPPED 2026-09-22

> Exported to `archive/modules/language-packs-2026-09-21.zip`; dropped by `migrations/archive_unused_modules_2026_09_21.sql` (applied 2026-09-22). No code reads it. Section kept for history.
Individual learnable items extracted from a style profile. Each row represents one characteristic feature (n-gram, sentence pattern, syntactic feature, discourse marker) that can be turned into exercises.

| Column | Type | Nullable | Default | Notes |
|--------|------|----------|---------|-------|
| `id` | bigint | NO | nextval() | PK |
| `corpus_source_id` | bigint | NO | | FK -> corpus_sources ON DELETE CASCADE |
| `language_id` | integer | NO | | FK -> dim_languages |
| `item_type` | text | NO | | CHECK: frequent_ngram/characteristic_ngram/sentence_pattern/syntactic_feature/discourse_pattern/vocabulary_item |
| `item_text` | text | NO | | The characteristic text (n-gram, POS template, feature label, marker) |
| `item_data` | jsonb | YES | '{}' | Type-specific metadata (example sentences, frequency, keyness) |
| `frequency` | integer | YES | 0 | Raw occurrence count in source |
| `keyness_score` | float | YES | 0.0 | Statistical distinctiveness vs reference corpus |
| `sort_order` | integer | YES | 0 | Display ordering within a pack |
| `created_at` | timestamptz | YES | now() | |

- **Primary Key:** `style_pack_items_pkey (id)`
- **Indexes:** `idx_style_pack_items_source_type (corpus_source_id, item_type)`
- **Foreign Keys:** `corpus_source_id` -> `corpus_sources.id` ON DELETE CASCADE, `language_id` -> `dim_languages.id`
- **RLS:** Disabled
- **Referenced by:** pack_style_items, exercises

---

### `pack_style_items` — ARCHIVED & DROPPED 2026-09-22

> Exported to `archive/modules/language-packs-2026-09-21.zip`; dropped by `migrations/archive_unused_modules_2026_09_21.sql` (applied 2026-09-22). No code reads it. Section kept for history.
Junction table: collocation pack <-> style item. Links style items into packs (pack_type='style').

| Column | Type | Nullable | Default | Notes |
|--------|------|----------|---------|-------|
| `id` | bigint | NO | nextval() | PK |
| `pack_id` | bigint | NO | | FK -> collocation_packs ON DELETE CASCADE |
| `style_item_id` | bigint | NO | | FK -> style_pack_items ON DELETE CASCADE |

- **Primary Key:** `pack_style_items_pkey (id)`
- **Unique:** `pack_style_items_pack_id_style_item_id_key (pack_id, style_item_id)`
- **Foreign Keys:** `pack_id` -> `collocation_packs.id` ON DELETE CASCADE, `style_item_id` -> `style_pack_items.id` ON DELETE CASCADE
- **RLS:** Disabled

---

## 7. Mystery System (removed)

Multi-scene narrative mysteries with comprehension questions and ELO matching.

> **Removed.** Tables dropped 2026-09-22; the feature was removed from the codebase 2026-11-23 (TASK-1227). The `dim_test_types` rows `mystery` (id 8) and `listening_lab` (id 12), `questions.pool_source` and the `mystery_*` prompt rows are also gone live (checked 2026-11-23). The sections below are history only.

---

### `mysteries` — ARCHIVED & DROPPED 2026-09-22

> Exported to `archive/modules/mysteries-2026-09-21.zip`; dropped by `migrations/archive_unused_modules_2026_09_21.sql` (applied 2026-09-22). No code reads it. Section kept for history.
Master mystery records (multi-scene listening/reading puzzles).

| Column | Type | Nullable | Default | Notes |
|--------|------|----------|---------|-------|
| `id` | uuid | NO | gen_random_uuid() | PK |
| `slug` | text | NO | | UNIQUE |
| `language_id` | integer | NO | | FK -> dim_languages |
| `difficulty` | integer | NO | | CHECK: 1-9 |
| `title` | text | NO | | |
| `premise` | text | NO | | |
| `suspects` | jsonb | NO | '[]' | |
| `solution_suspect` | text | NO | | |
| `solution_reasoning` | text | NO | | |
| `archetype` | text | YES | | |
| `target_vocab_ids` | integer[] | YES | '{}' | |
| `vocab_sense_ids` | integer[] | YES | '{}' | |
| `generation_model` | text | YES | 'gpt-4' | |
| `gen_user` | uuid | NO | | FK -> users |
| `is_active` | boolean | YES | true | |
| `total_attempts` | integer | YES | 0 | |
| `created_at` | timestamptz | YES | now() | |
| `updated_at` | timestamptz | YES | now() | |

- **Primary Key:** `mysteries_pkey (id)`
- **Unique:** `mysteries_slug_key (slug)`
- **Indexes:** `idx_mysteries_active (is_active WHERE is_active=true)`, `idx_mysteries_difficulty (difficulty)`, `idx_mysteries_language (language_id)`
- **Foreign Keys:** `language_id` -> `dim_languages.id`, `gen_user` -> `users.id`
- **RLS:** Enabled
- **Referenced by:** mystery_scenes, mystery_attempts, mystery_progress, mystery_skill_ratings

---

### `mystery_scenes` — ARCHIVED & DROPPED 2026-09-22

> Exported to `archive/modules/mysteries-2026-09-21.zip`; dropped by `migrations/archive_unused_modules_2026_09_21.sql` (applied 2026-09-22). No code reads it. Section kept for history.
Individual scenes within a mystery (1-5 per mystery).

| Column | Type | Nullable | Default | Notes |
|--------|------|----------|---------|-------|
| `id` | uuid | NO | gen_random_uuid() | PK |
| `mystery_id` | uuid | NO | | FK -> mysteries |
| `scene_number` | integer | NO | | CHECK: 1-5 |
| `title` | text | NO | | |
| `transcript` | text | NO | | |
| `audio_url` | text | YES | | |
| `clue_text` | text | NO | | |
| `clue_type` | text | YES | 'evidence' | |
| `is_finale` | boolean | YES | false | |
| `target_words` | jsonb | YES | | |
| `created_at` | timestamptz | YES | now() | |

- **Primary Key:** `mystery_scenes_pkey (id)`
- **Unique:** `mystery_scenes_mystery_id_scene_number_key (mystery_id, scene_number)`
- **Indexes:** `idx_mystery_scenes_mystery (mystery_id)`
- **Foreign Keys:** `mystery_id` -> `mysteries.id`
- **RLS:** Enabled
- **Referenced by:** mystery_questions

---

### `mystery_questions` — ARCHIVED & DROPPED 2026-09-22

> Exported to `archive/modules/mysteries-2026-09-21.zip`; dropped by `migrations/archive_unused_modules_2026_09_21.sql` (applied 2026-09-22). No code reads it. Section kept for history.
Questions attached to mystery scenes.

| Column | Type | Nullable | Default | Notes |
|--------|------|----------|---------|-------|
| `id` | uuid | NO | gen_random_uuid() | PK |
| `scene_id` | uuid | NO | | FK -> mystery_scenes |
| `question_text` | text | NO | | |
| `choices` | jsonb | NO | | |
| `answer` | jsonb | NO | | |
| `answer_explanation` | text | YES | | |
| `question_type_id` | integer | YES | | FK -> dim_question_types |
| `sense_ids` | integer[] | YES | | |
| `is_deduction` | boolean | YES | false | Whether this is a deduction question |
| `created_at` | timestamptz | YES | now() | |

- **Primary Key:** `mystery_questions_pkey (id)`
- **Indexes:** `idx_mystery_questions_scene (scene_id)`
- **Foreign Keys:** `scene_id` -> `mystery_scenes.id`, `question_type_id` -> `dim_question_types.id`
- **RLS:** Enabled

---

### `mystery_progress` — ARCHIVED & DROPPED 2026-09-22

> Exported to `archive/modules/mysteries-2026-09-21.zip`; dropped by `migrations/archive_unused_modules_2026_09_21.sql` (applied 2026-09-22). No code reads it. Section kept for history.
User progress through a mystery (save state).

| Column | Type | Nullable | Default | Notes |
|--------|------|----------|---------|-------|
| `id` | uuid | NO | gen_random_uuid() | PK |
| `user_id` | uuid | NO | | FK -> users |
| `mystery_id` | uuid | NO | | FK -> mysteries |
| `current_scene` | integer | NO | 1 | |
| `scene_responses` | jsonb | YES | '{}' | |
| `notebook_state` | jsonb | YES | '{"clues":[],"suspects":[]}' | |
| `mode` | text | NO | 'reading' | CHECK: reading/listening |
| `started_at` | timestamptz | YES | now() | |
| `updated_at` | timestamptz | YES | now() | |
| `completed_at` | timestamptz | YES | | |

- **Primary Key:** `mystery_progress_pkey (id)`
- **Unique:** `mystery_progress_user_id_mystery_id_key (user_id, mystery_id)`
- **Indexes:** `idx_mystery_progress_user (user_id)`
- **Foreign Keys:** `user_id` -> `users.id`, `mystery_id` -> `mysteries.id`
- **RLS:** Enabled

---

### `mystery_skill_ratings` — ARCHIVED & DROPPED 2026-09-22

> Exported to `archive/modules/mysteries-2026-09-21.zip`; dropped by `migrations/archive_unused_modules_2026_09_21.sql` (applied 2026-09-22). No code reads it. Section kept for history.
Per-mystery ELO ratings (analogous to test_skill_ratings).

| Column | Type | Nullable | Default | Notes |
|--------|------|----------|---------|-------|
| `id` | uuid | NO | gen_random_uuid() | PK |
| `mystery_id` | uuid | NO | | UNIQUE. FK -> mysteries |
| `elo_rating` | integer | YES | 1400 | CHECK: 400-3000 |
| `volatility` | numeric | YES | 1.0 | |
| `total_attempts` | integer | YES | 0 | |
| `created_at` | timestamptz | YES | now() | |
| `updated_at` | timestamptz | YES | now() | |

- **Primary Key:** `mystery_skill_ratings_pkey (id)`
- **Unique:** `mystery_skill_ratings_mystery_id_key (mystery_id)`
- **Foreign Keys:** `mystery_id` -> `mysteries.id`
- **RLS:** Enabled

---

### `mystery_attempts` — ARCHIVED & DROPPED 2026-09-22

> Exported to `archive/modules/mysteries-2026-09-21.zip`; dropped by `migrations/archive_unused_modules_2026_09_21.sql` (applied 2026-09-22). No code reads it. Section kept for history.
Records each user mystery completion with ELO snapshots.

| Column | Type | Nullable | Default | Notes |
|--------|------|----------|---------|-------|
| `id` | uuid | NO | gen_random_uuid() | PK |
| `user_id` | uuid | NO | | FK -> users |
| `mystery_id` | uuid | NO | | FK -> mysteries |
| `language_id` | integer | NO | | FK -> dim_languages |
| `test_type_id` | integer | NO | | FK -> dim_test_types |
| `score` | integer | NO | | CHECK >= 0 |
| `total_questions` | integer | NO | | CHECK > 0 |
| `percentage` | real | YES | GENERATED (score/total_questions * 100) | |
| `user_elo_before` | integer | NO | | |
| `user_elo_after` | integer | NO | | |
| `mystery_elo_before` | integer | NO | | |
| `mystery_elo_after` | integer | NO | | |
| `attempt_number` | integer | YES | 1 | |
| `is_first_attempt` | boolean | YES | true | |
| `idempotency_key` | uuid | YES | | |
| `created_at` | timestamptz | YES | now() | |

- **Primary Key:** `mystery_attempts_pkey (id)`
- **Indexes:** `idx_mystery_attempts_mystery (mystery_id)`, `idx_mystery_attempts_user (user_id)`
- **Foreign Keys:** `user_id` -> `users.id`, `mystery_id` -> `mysteries.id`, `language_id` -> `dim_languages.id`, `test_type_id` -> `dim_test_types.id`
- **RLS:** Enabled

---

## 8. Organization System

Multi-tenant organization support for schools/businesses.

---

### `organizations` — ARCHIVED & DROPPED 2026-09-22

> Exported to `archive/db_backups/stage1-unused-tables-2026-09-21.zip`; dropped by `migrations/archive_unused_modules_2026_09_21.sql` (applied 2026-09-22). No code reads it. Section kept for history.
Organization records with subscription tiers and token pools.

| Column | Type | Nullable | Default | Notes |
|--------|------|----------|---------|-------|
| `id` | uuid | NO | gen_random_uuid() | PK |
| `name` | text | NO | | |
| `slug` | text | NO | | UNIQUE |
| `subscription_tier_id` | smallint | NO | | FK -> dim_subscription_tiers |
| `max_users` | integer | YES | | |
| `token_pool` | integer | YES | 0 | CHECK >= 0 |
| `is_active` | boolean | YES | true | |
| `created_at` | timestamptz | YES | now() | |
| `updated_at` | timestamptz | YES | now() | |

- **Primary Key:** `organizations_pkey (id)`
- **Unique:** `organizations_slug_key (slug)`
- **Indexes:** `idx_organizations_active (is_active WHERE is_active=true)`, `idx_organizations_slug (slug)`
- **Foreign Keys:** `subscription_tier_id` -> `dim_subscription_tiers.id`
- **RLS:** Enabled
- **Referenced by:** users, tests, organization_members

---

### `organization_members` — ARCHIVED & DROPPED 2026-09-22

> Exported to `archive/db_backups/stage1-unused-tables-2026-09-21.zip`; dropped by `migrations/archive_unused_modules_2026_09_21.sql` (applied 2026-09-22). No code reads it. Section kept for history.
Junction table: organization <-> user with role.

| Column | Type | Nullable | Default | Notes |
|--------|------|----------|---------|-------|
| `organization_id` | uuid | NO | | FK -> organizations |
| `user_id` | uuid | NO | | FK -> users |
| `role` | text | NO | 'student' | CHECK: student/teacher/admin/owner |
| `joined_at` | timestamptz | YES | now() | |

- **Primary Key:** `organization_members_pkey (organization_id, user_id)`
- **Indexes:** `idx_org_members_org (organization_id)`, `idx_org_members_user (user_id)`
- **Foreign Keys:** `organization_id` -> `organizations.id`, `user_id` -> `users.id`
- **RLS:** Enabled

---

### `flagged_content` — ARCHIVED & DROPPED 2026-09-22

> Exported to `archive/db_backups/stage1-unused-tables-2026-09-21.zip`; dropped by `migrations/archive_unused_modules_2026_09_21.sql` (applied 2026-09-22). No code reads it. Section kept for history.
AI-generated content flagged by safety checks.

| Column | Type | Nullable | Default | Notes |
|--------|------|----------|---------|-------|
| `id` | uuid | NO | gen_random_uuid() | PK |
| `user_id` | uuid | YES | | FK -> users |
| `content_hash` | text | NO | | |
| `content_type` | text | NO | | |
| `flagged_categories` | jsonb | YES | | |
| `created_at` | timestamptz | YES | now() | |

- **Primary Key:** `flagged_content_pkey (id)`
- **Foreign Keys:** `user_id` -> `users.id`
- **RLS:** Enabled

---

