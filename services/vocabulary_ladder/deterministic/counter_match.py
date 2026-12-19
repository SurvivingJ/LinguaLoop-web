"""
``counter_match`` — JA counters (助数詞) as ladder L4 (TASK-530).

The Japanese half of the measure-word pair. Structurally identical to
``classifier_match`` — same index, same group-based distractors, same
multi-acceptable handling — and deliberately so: the two languages pose the
same problem, and there is no reason for the learner-facing item or the code
behind it to differ.

One Japanese-specific wrinkle: counters fuse phonologically with the numeral
(一本 = いっぽん, not いちほん; 一皿 = ひとさら). The item is built around the
counter *form*, with the dictionary's readings carried alongside:
``option_readings`` (the bare counter), ``option_numeral_readings`` (一 + each
option, from ``dim_counters.numeral_readings["1"]``, falling back to いち +
reading) and ``stem_reading`` (一 + the key), so the front end can show what
the phrase actually sounds like without this generator modelling rendaku.

Like ``classifier_match``, it skips nouns whose key is a container counter
(杯/缶/瓶/袋 — several would be correct) or whose counters are all
collective/part measures, and never offers a counter paired with the noun in
any row as a distractor.

When the noun is absent from the counter dictionary this emits nothing — not a
``particle_selection`` item. The §6.10 fallback is a *routing* decision owned
by the capability matrix; emitting a different type from here would make the
matrix a lie about what produced the row.
"""

from __future__ import annotations

import random

from services.vocabulary_ladder.deterministic import SenseContext, Skip, register
from services.vocabulary_ladder.deterministic.dictionaries import get_index

_TYPE = 'counter_match'


@register(_TYPE)
def build(ctx: SenseContext, skips: list[Skip]) -> list[dict]:
    index = get_index(ctx.db, 'counter', ctx.language_id)
    if not index.is_loaded:
        skips.append(Skip(_TYPE, 'counter dictionary unavailable'))
        return []

    answers = index.answers_for(ctx.lemma, ctx.sense_id)
    if not answers:
        skips.append(Skip(
            _TYPE, f'{ctx.lemma!r} is not in the counter dictionary'))
        return []

    # A noun counted only by collective/part measures has no individual
    # counter to ask about (COLLECTIVE_FORMS['counter'] is empty for now).
    if index.only_collective(answers):
        skips.append(Skip(
            _TYPE,
            f'{ctx.lemma!r} only takes collective/part counters '
            f'({", ".join(w.form for w in answers)})',
        ))
        return []

    key = answers[0]
    # A container key (コーヒー一杯) has rivals that are just as right (一缶/
    # 一瓶), so the item would have more than one correct option.
    if index.is_container_key(key):
        skips.append(Skip(
            _TYPE,
            f'counter {key.form!r} for {ctx.lemma!r} is a container '
            f'({key.group_label}); other containers would also be correct',
        ))
        return []

    rng = random.Random(f'{_TYPE}:{ctx.sense_id}:{ctx.variant}')
    distractors = index.distractors_for(
        answers, count=3, rng=rng, lemma=ctx.lemma)
    if len(distractors) < 3:
        skips.append(Skip(
            _TYPE,
            f'only {len(distractors)} group distractors for counter '
            f'{answers[0].form!r}',
        ))
        return []

    options = [key.form] + [d.form for d in distractors]
    rng.shuffle(options)

    return [{
        'schema_version': 2,
        'word': ctx.lemma,
        'pronunciation': ctx.pronunciation or '',
        'stem': f'{ctx.lemma}を一___',
        'options': options,
        'correct_answer': key.form,
        'accepted_answers': [w.form for w in answers],
        'option_readings': {
            w.form: w.reading for w in [*answers, *distractors] if w.reading
        },
        # 一 + counter as actually pronounced (一本 いっぽん, 一皿 ひとさら).
        'stem_reading': key.numeral_reading('1'),
        'option_numeral_readings': {
            w.form: r for w in [*answers, *distractors]
            if (r := w.numeral_reading('1'))
        },
        'semantic_label': key.semantic_label,
        'distractor_group': key.group_label,
    }]
