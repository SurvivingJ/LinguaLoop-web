-- ============================================================================
-- dim_vocabulary.usually_kana: a Japanese word written in kana, so the word check asks no reading
-- Date: 2026-12-26. Applied live 2026-12-27. ADR-092.
-- ============================================================================
-- The headword of する, ある or とても is 為る, 有る, 迚も. The page shows the usual spelling, so after a
-- right meaning the word check asked for the reading of a kanji form nobody writes. Such a word
-- now needs its meaning only, like every word whose headword is kana (テレビ, とても); those get the
-- field too, so it says for every word whether the reading question is skipped. The function still
-- recognises a kana headword by itself, for rows added by code from before the field.
--
-- Rows: every kana-only Japanese headword, and 232 with kanji. That list is every headword we have whose usual spelling is
-- kana only (data/lexicon/ja_usual_spelling.tsv). New words get the field when they are created
-- (services/vocabulary/usual_spelling.vocab_fields). Answers already stored keep their own reading_exempt flag.
-- Undo: vocab_usually_kana_rollback.sql

BEGIN;

ALTER TABLE public.dim_vocabulary ADD COLUMN usually_kana boolean NOT NULL DEFAULT false;
COMMENT ON COLUMN public.dim_vocabulary.usually_kana IS
  'Japanese: the word is written in kana (テレビ) or normally is although its headword has kanji (為る = する), so its reading is not asked.';

UPDATE public.dim_vocabulary SET usually_kana = true
 WHERE language_id = 3 AND (lemma ~ '^[ぁ-ゟァ-ヿー・]+$' OR lemma = ANY (ARRAY[
    'お喋り', 'お洒落', 'ジャガ芋', '一寸', '丁度', '下さい', '下さる', '与る', '中々',
    '丸で', '予め', '事', '仕舞う', '付ける', '伯母さん', '伸し掛かる', '但し', '何で',
    '何とか', '何れ', '何故', '余り', '余所', '侭', '俄', '偶', '偶々', '傾らか',
    '僅か', '先ず', '兎', '其々', '兼ねる', '凄い', '凡そ', '出来る', '出鱈目',
    '分かる', '切っ掛け', '剥く', '剥す', '勿論', '匙', '却って', '又', '取り分け',
    '古里', '只', '可愛い', '可愛そう', '可成', '可笑しい', '叱る', '呉れる', '呑気',
    '呟く', '咥える', '唯', '嘗て', '嘸', '囀り', '因る', '塵', '大体', '大凡',
    '大蒜', '奇麗', '奴', '如何に', '寛ぐ', '寧ろ', '居る', '屑', '屡', '嵩む',
    '延いては', '強か', '従兄弟', '御免', '御握り', '御袋', '御覧', '御陰', '微か',
    '忽ち', '急度', '恐らく', '愈', '態々', '態と', '成す', '成る', '成る程', '所為',
    '折角', '拠る', '括弧', '拵える', '持て成す', '振り仮名', '捏ねる', '捩る', '捲る',
    '捻る', '掛かる', '掛ける', '掠れる', '掻く', '摘み', '撒く', '撥ねる', '敢えて',
    '斯様', '既に', '旨い', '易しい', '暫く', '更々', '更に', '最早', '有り難い',
    '有る', '有難い', '林檎', '柚子', '栗鼠', '梯子', '楔', '極く', '樫', '欠伸',
    '止す', '正に', '殆ど', '段々', '沢山', '流石', '温い', '溜まる', '滓', '漕ぐ',
    '漲る', '漸く', '漸と', '澱粉', '為', '為さる', '為す', '為る', '無い', '無くす',
    '無くなる', '無し', '煤', '物凄い', '狡い', '独りでに', '玉蜀黍', '瑞々しい', '生姜',
    '疎ら', '癌', '発条', '益々', '直ぐ', '相応しい', '真っ直ぐ', '確り', '程',
    '積り', '筈', '粗', '精々', '縺れ', '縺れる', '繋ぐ', '繋げる', '纏う', '纏まり',
    '纏まる', '纏める', '胡瓜', '臍', '良く', '良し', '若し', '苺', '萎れる', '葉書',
    '葡萄', '薔薇', '藍', '蜜柑', '蜾蠃', '蝋燭', '行成', '西瓜', '見なす', '言わば',
    '訳', '詰まり', '諺', '謎謎', '貰う', '踵', '躊躇い', '躓く', '軈て', '軋む',
    '辿る', '迚も', '退く', '逞しい', '逸れる', '遂に', '遣り取り', '遣り甲斐', '遣る',
    '遥か', '酷い', '銘々', '間も無く', '雛', '頂く', '飛び切り', '飽くまで', '餅',
    '餡', '餡こ', '鬱', '鼠', '齎す'
 ]));

CREATE OR REPLACE FUNCTION public.calibration_placement_reading_exempt(
    p_lemma text, p_word_language_id smallint)
RETURNS boolean
LANGUAGE sql STABLE PARALLEL SAFE
SET search_path = public, pg_temp
AS $$
    SELECT CASE
        WHEN p_word_language_id = 1 THEN false
        WHEN p_word_language_id = 3 THEN coalesce(p_lemma ~ '^[ぁ-ゟァ-ヿー・]+$', false)
            OR EXISTS (SELECT 1 FROM dim_vocabulary v
                        WHERE v.language_id = 3 AND v.lemma = p_lemma AND v.usually_kana)
        ELSE true
    END;
$$;

REVOKE ALL ON FUNCTION public.calibration_placement_reading_exempt(text, smallint) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.calibration_placement_reading_exempt(text, smallint) TO service_role;

COMMIT;
