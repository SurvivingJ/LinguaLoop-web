-- Prompts for the translation question check (services/translation_questions.py).
--
-- translation_uniqueness_judge     answer_ok, and a rating, "tense_only" and "natural" per wrong option.
--                                  5 = good wrong option, 1 = also correct. DO NOT INVERT:
--                                  the caller keeps only the options rated 5.
-- tl_nl_translation_generation     new wrong options, and a new answer when it gets a dash.
--
-- Apply BEFORE deploying the code: the older versions do not return all of
-- these, and the check stores nothing without them. Nothing else reads these rows.
-- Re-runnable. To undo, set is_active back on the previous version of each row.
-- Languages: 1 = Chinese, 2 = English, 3 = Japanese (the language of the sentence).

BEGIN;

UPDATE public.prompt_templates SET is_active = false, updated_at = now()
 WHERE task_name = 'translation_uniqueness_judge' AND language_id = 1 AND version <> 4 AND is_active;
INSERT INTO public.prompt_templates
    (task_name, language_id, version, is_active, model, provider, description, template_text)
VALUES ('translation_uniqueness_judge', 1, 4, true, 'qwen/qwen3.7-plus', 'openrouter',
        'Translation question check, 2026-12-23. Read by services/translation_questions.py.',
$PROMPT$你要审查一道翻译选择题是否公平。题目给出中文原句，学习者从几个译文中选出正确的一个。

中文原句：{tl_sentence}
标为正确的译文：{correct_translation}
译文所用语言：{nl_language}

标为错误的译文：
{candidates_numbered}

请判断四件事。

一、answer_ok：标为正确的译文是否准确。意思准确、表达自然为 true；误译、漏译、夹杂未翻译的词，或读起来不通，为 false。

二、rating：每个标为错误的译文，有多明显地不是原句的可接受译文。以中文原句为准，不以标为正确的译文为准。
5 ＝ 明显不可接受：事件、参与者、否定、数量、原因或情态变了，或误译了关键词。
4 ＝ 大概不可接受：很接近，但称职的双语者会判它错。
3 ＝ 有争议，可以勉强辩护。
2 ＝ 大概也可以接受。
1 ＝ 完全可以接受，意思与原句相同。
方向不要弄反：高分表示它是合格的错误选项，低分表示它其实也对。
与标为正确的译文相比，只改了时态、体、单复数或冠词的，一律给 1 或 2，不论原句有没有“了、过、在”：汉语大多不标明这些，这种差别不能用来判学习者错。评分前先问自己：除去这些，事件、参与者、数量、原因、肯定否定有没有变？没有变，就是 1 或 2。换词、换语序、换语体而意思不变，也给 1 或 2。

三、tense_only：把每个标为错误的译文与标为正确的译文相比，暂时不管时态、体、单复数、冠词，以及附加的时间说法（如 yesterday、for years、in the future、since last year）。剩下的内容如果讲的仍是同一件事，为 true；如果谁、做什么、对象、数量、程度、原因、条件或肯定否定有实质不同，为 false。例如“People will use wood”对“People use wood”为 true，“People use stone”为 false。每个选项都要单独判断。

四、natural：每个标为错误的译文，单独读来是否是通顺、合理的句子。有语法错误、自相矛盾（例如过去的时间配将来时），或者不看中文就能排除，为 false；否则为 true。只看句子本身，不因为它译错了而给 false。

只输出一个 JSON 对象，每个编号都要有。理由用中文，不超过二十字：
{{"answer_ok": true, "1": {{"rating": 5, "tense_only": false, "natural": true, "reason": "主语和宾语颠倒"}}, "2": {{"rating": 1, "tense_only": true, "natural": true, "reason": "只差时态"}}}}$PROMPT$)
ON CONFLICT (task_name, language_id, version) DO UPDATE
   SET template_text = EXCLUDED.template_text, model = EXCLUDED.model, provider = EXCLUDED.provider,
       description = EXCLUDED.description, is_active = true, updated_at = now();

UPDATE public.prompt_templates SET is_active = false, updated_at = now()
 WHERE task_name = 'translation_uniqueness_judge' AND language_id = 2 AND version <> 3 AND is_active;
INSERT INTO public.prompt_templates
    (task_name, language_id, version, is_active, model, provider, description, template_text)
VALUES ('translation_uniqueness_judge', 2, 3, true, 'google/gemini-3.5-flash-lite', 'openrouter',
        'Translation question check, 2026-12-23. Read by services/translation_questions.py.',
$PROMPT$Check whether a multiple-choice translation question is fair. The learner reads an English sentence and picks its translation from several options.

English sentence: {tl_sentence}
Option marked correct: {correct_translation}
Options are written in: {nl_language}

Options marked wrong:
{candidates_numbered}

Decide four things.

1. "answer_ok": is the option marked correct an accurate translation? true when the meaning is right and it reads naturally. false when it mistranslates, leaves something out, contains untranslated words or reads badly.

2. "rating": for each option marked wrong, how clearly it is NOT an acceptable translation. Judge against the English sentence, not against the option marked correct.
5 = clearly not acceptable: the event, who did it, a negation, a quantity, a cause or a key word is changed.
4 = probably not acceptable: close, but a competent bilingual reader would call it wrong.
3 = arguable.
2 = probably also acceptable.
1 = fully acceptable: it means the same as the English sentence.
Mind the direction: a high rating means it works as a wrong option, a low rating means it is in fact also right. An option that differs from the correct one only in tense, aspect, number or articles always gets 1 or 2, because that difference must not cost a learner the mark. Before rating, ask: leaving those aside, did the event, the people, the quantity, the cause or a negation change? If not, it is 1 or 2. Different wording, word order or register with the same meaning also gets 1 or 2.

3. "tense_only": compare each option marked wrong with the option marked correct. Set aside tense, aspect, number, articles and added time words such as "yesterday", "for years", "曾经", "正在", "将", "已经". true if what is left still says the same thing. false if who, what, to whom, how many, how much, why, on what condition, or yes or no is really different. For example 人们将使用木头 against 人们使用木头 is true, and 人们使用石头 is false. Decide this separately for every option.

4. "natural": does each option marked wrong read, on its own, as a fluent and sensible sentence? false when it is ungrammatical, contradicts itself, or can be ruled out without reading the English. Do not answer false merely because it is a wrong translation.

Return one JSON object and nothing else, with an entry for every number. Reasons in English, 12 words at most:
{{"answer_ok": true, "1": {{"rating": 5, "tense_only": false, "natural": true, "reason": "swaps cause and effect"}}, "2": {{"rating": 1, "tense_only": false, "natural": true, "reason": "same meaning, different word order"}}}}$PROMPT$)
ON CONFLICT (task_name, language_id, version) DO UPDATE
   SET template_text = EXCLUDED.template_text, model = EXCLUDED.model, provider = EXCLUDED.provider,
       description = EXCLUDED.description, is_active = true, updated_at = now();

UPDATE public.prompt_templates SET is_active = false, updated_at = now()
 WHERE task_name = 'translation_uniqueness_judge' AND language_id = 3 AND version <> 4 AND is_active;
INSERT INTO public.prompt_templates
    (task_name, language_id, version, is_active, model, provider, description, template_text)
VALUES ('translation_uniqueness_judge', 3, 4, true, 'google/gemini-3.5-flash-lite', 'openrouter',
        'Translation question check, 2026-12-23. Read by services/translation_questions.py.',
$PROMPT$翻訳の選択問題が公平かどうかを確認してください。学習者は日本語の原文を読み、いくつかの訳文から正しいものを一つ選びます。

日本語の原文：{tl_sentence}
正解とされている訳文：{correct_translation}
訳文の言語：{nl_language}

誤りとされている訳文：
{candidates_numbered}

次の四つを判断します。

一、answer_ok：正解とされている訳文は正確か。意味が正しく自然なら true。誤訳、訳し漏れ、訳していない語の混入、不自然な文なら false。

二、rating：誤りとされている各訳文が、原文の訳としてどれほど明らかに受け入れられないか。正解の訳文ではなく、日本語の原文と比べます。
5 ＝ 明らかに受け入れられない。出来事、参与者、否定、数量、原因、可能・義務などが変わっている、または重要な語を誤訳している。
4 ＝ おそらく受け入れられない。近いが、両言語に通じた人なら誤りとする。
3 ＝ 議論の余地がある。
2 ＝ おそらく受け入れられる。
1 ＝ 完全に受け入れられる。原文と同じ意味である。
向きを逆にしないでください。高い点は誤答として使えること、低い点は実はそれも正しいことを表します。
正解の訳文と比べて、時制、相、単数・複数、冠詞、省略された語の補い方だけが違うものは、必ず 1 か 2 にします。その違いで学習者を誤りにしてはいけないからです。採点の前に、それらを除いて、出来事、参与者、数量、原因、肯定・否定が変わっているかを確かめてください。変わっていなければ 1 か 2 です。言い換えただけで意味が同じものも 1 か 2 です。

三、tense_only：誤りとされている各訳文を正解の訳文と比べ、時制、相、単数・複数、冠詞と、付け足された時の表現（yesterday、for years、in the future など）を除いて考えます。残りが同じ事柄を述べているなら true。誰が、何を、誰に、数量、程度、原因、条件、肯定・否定のどれかが実際に違うなら false。たとえば People use wood に対する People will use wood は true、People use stone は false です。選択肢ごとに判断してください。

四、natural：誤りとされている各訳文は、それだけを読んで自然で筋の通った文か。文法の誤りや矛盾があるもの、日本語を読まなくても除外できるものは false、それ以外は true。誤訳であることだけを理由に false にしないでください。

JSON オブジェクトを一つだけ出力し、すべての番号を含めてください。理由は日本語で三十字以内：
{{"answer_ok": true, "1": {{"rating": 5, "tense_only": false, "natural": true, "reason": "主語と目的語が逆"}}, "2": {{"rating": 1, "tense_only": false, "natural": true, "reason": "語順が違うだけで同じ意味"}}}}$PROMPT$)
ON CONFLICT (task_name, language_id, version) DO UPDATE
   SET template_text = EXCLUDED.template_text, model = EXCLUDED.model, provider = EXCLUDED.provider,
       description = EXCLUDED.description, is_active = true, updated_at = now();

UPDATE public.prompt_templates SET is_active = false, updated_at = now()
 WHERE task_name = 'tl_nl_translation_generation' AND language_id = 1 AND version <> 2 AND is_active;
INSERT INTO public.prompt_templates
    (task_name, language_id, version, is_active, model, provider, description, template_text)
VALUES ('tl_nl_translation_generation', 1, 2, true, 'qwen/qwen3.7-plus', 'openrouter',
        'Translation question check, 2026-12-23. Read by services/translation_questions.py.',
$PROMPT$为中文学习者编写一道翻译选择题的选项。学习者读中文原句，选出正确的译文。

中文原句：{tl_sentence}
译文所用语言：{nl_language}
已有的正确译文：{correct_translation}

如果“已有的正确译文”是一个短横线，请先写出准确、自然的译文，放在 answer 里；否则把它原样放在 answer 里。

然后写五个错误译文，放在 wrong 里。每一个都必须：
一、意思确实与原句不同。改变一处实质内容：谁做的、对谁做的、做了什么、是否发生、数量、原因与结果、条件，或误解原句里的一个词。五个各改不同的地方。
二、不靠时态、单复数或冠词来区分。汉语常不标明这些，只差这些的译文其实也对。
三、本身是通顺、合理、语法正确的句子。不看中文就看不出它是错的，不写荒唐或自相矛盾的内容。
四、长度、语气和句式与正确译文接近，不能让正确译文显得特别长或特别具体。

所有译文都用 {nl_language} 写，不要使用星号等标记。只输出一个 JSON 对象：
{{"answer": "...", "wrong": ["...", "...", "...", "...", "..."]}}$PROMPT$)
ON CONFLICT (task_name, language_id, version) DO UPDATE
   SET template_text = EXCLUDED.template_text, model = EXCLUDED.model, provider = EXCLUDED.provider,
       description = EXCLUDED.description, is_active = true, updated_at = now();

UPDATE public.prompt_templates SET is_active = false, updated_at = now()
 WHERE task_name = 'tl_nl_translation_generation' AND language_id = 2 AND version <> 2 AND is_active;
INSERT INTO public.prompt_templates
    (task_name, language_id, version, is_active, model, provider, description, template_text)
VALUES ('tl_nl_translation_generation', 2, 2, true, 'qwen/qwen3.7-plus', 'openrouter',
        'Translation question check, 2026-12-23. Read by services/translation_questions.py.',
$PROMPT$Write the options for a multiple-choice translation question for learners of English. The learner reads the English sentence and picks its translation.

English sentence: {tl_sentence}
Options are written in: {nl_language}
Existing correct translation: {correct_translation}

If the existing correct translation is a single dash, first write an accurate, natural translation into {nl_language} and put it in "answer". Translate every word that has an ordinary equivalent. Otherwise copy the existing translation into "answer" unchanged.

Then write five wrong translations in "wrong". Every one must:
1. Really mean something different from the English sentence. Change one point of substance: who did it, to whom, what happened, whether it happened, a quantity, cause and effect, a condition, or the sense of one word a learner could misread. Change a different point in each.
2. Not differ only in tense, number or articles.
3. Be a fluent, sensible, grammatical sentence on its own. Nobody should be able to rule it out without reading the English, so nothing absurd or contradictory.
4. Match the correct translation in length, tone and structure, so that the correct one does not stand out.

Write every translation in {nl_language}, with no asterisks or other markup. Return one JSON object and nothing else:
{{"answer": "...", "wrong": ["...", "...", "...", "...", "..."]}}$PROMPT$)
ON CONFLICT (task_name, language_id, version) DO UPDATE
   SET template_text = EXCLUDED.template_text, model = EXCLUDED.model, provider = EXCLUDED.provider,
       description = EXCLUDED.description, is_active = true, updated_at = now();

UPDATE public.prompt_templates SET is_active = false, updated_at = now()
 WHERE task_name = 'tl_nl_translation_generation' AND language_id = 3 AND version <> 2 AND is_active;
INSERT INTO public.prompt_templates
    (task_name, language_id, version, is_active, model, provider, description, template_text)
VALUES ('tl_nl_translation_generation', 3, 2, true, 'qwen/qwen3.7-plus', 'openrouter',
        'Translation question check, 2026-12-23. Read by services/translation_questions.py.',
$PROMPT$日本語学習者向けの翻訳選択問題の選択肢を作ってください。学習者は日本語の原文を読み、正しい訳文を選びます。

日本語の原文：{tl_sentence}
訳文の言語：{nl_language}
既存の正しい訳文：{correct_translation}

「既存の正しい訳文」が横棒一本だけなら、まず正確で自然な訳文を書いて answer に入れます。そうでなければ、既存の訳文をそのまま answer に入れます。

次に、誤った訳文を五つ書いて wrong に入れます。どれも次の条件を満たすこと。
一、原文と意味が本当に違う。誰がしたか、誰に対してか、何をしたか、起きたかどうか、数量、原因と結果、条件、または原文の一語の取り違えのうち、一か所の内容を変える。五つとも違うところを変える。
二、単数・複数、冠詞、省略された語の補い方だけの違いにしない。日本語はそれらを示さないことが多く、そうした訳は実は正しい。
三、それだけで読んで自然で、筋が通り、文法的に正しい文である。日本語を読まなければ誤りと分からないようにし、ばかげた内容や矛盾は書かない。
四、長さ、調子、文の形を正しい訳文にそろえ、正しい訳文だけが目立たないようにする。

訳文はすべて {nl_language} で書き、アスタリスクなどの記号は使わないでください。JSON オブジェクトを一つだけ出力します：
{{"answer": "...", "wrong": ["...", "...", "...", "...", "..."]}}$PROMPT$)
ON CONFLICT (task_name, language_id, version) DO UPDATE
   SET template_text = EXCLUDED.template_text, model = EXCLUDED.model, provider = EXCLUDED.provider,
       description = EXCLUDED.description, is_active = true, updated_at = now();

COMMIT;
