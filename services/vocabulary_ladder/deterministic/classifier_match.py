"""
``classifier_match`` — ZH classifiers as ladder L4 (TASK-528).

Chinese concrete nouns have no morphology, so ``morphology_slot`` — L4 for
English and Japanese — has nothing to work with. The capability matrix routes
ZH ``concrete`` L4 to this type instead, which asks the productive question
Chinese actually poses: which classifier does this noun take?

The standalone classifier drill is untouched. What is new is that these items
carry ``sense_id`` and ``ladder_level=4``, so answering one feeds
``form_production`` family confidence through ``ladder_record_attempt`` like
any other ladder exercise. The drill trains classifiers as a topic; this trains
*this noun's* classifier as part of learning the noun.

Nouns absent from the dictionary produce nothing and say so — the matrix's
``requires: classifier_dict`` token cannot be evaluated at planning time, so
the skip has to happen here. Two more cases skip rather than ship an item with
two right answers: a container key (一杯咖啡 — 瓶/壶/盒 would be right too), and
a noun whose only classifiers are collective/part measures (群, 串, 瓣, …).
Distractors never include a classifier paired with the noun in any row.
"""

from __future__ import annotations

import random

from services.vocabulary_ladder.deterministic import SenseContext, Skip, register
from services.vocabulary_ladder.deterministic.dictionaries import get_index

_TYPE = 'classifier_match'


@register(_TYPE)
def build(ctx: SenseContext, skips: list[Skip]) -> list[dict]:
    index = get_index(ctx.db, 'classifier', ctx.language_id)
    if not index.is_loaded:
        skips.append(Skip(_TYPE, 'classifier dictionary unavailable'))
        return []

    answers = index.answers_for(ctx.lemma, ctx.sense_id)
    if not answers:
        skips.append(Skip(
            _TYPE, f'{ctx.lemma!r} is not in the classifier dictionary'))
        return []

    # A noun counted only by collective/part measures (一群羊, 一串葡萄) has
    # no individual classifier to ask about.
    if index.only_collective(answers):
        skips.append(Skip(
            _TYPE,
            f'{ctx.lemma!r} only takes collective, part or vague classifiers '
            f'({", ".join(w.form for w in answers)})',
        ))
        return []

    key = answers[0]
    # A container key (一杯咖啡) has rivals that are just as right (一瓶/一壶/
    # 一盒咖啡), so the item would have more than one correct option.
    if index.is_container_key(key):
        skips.append(Skip(
            _TYPE,
            f'classifier {key.form!r} for {ctx.lemma!r} is a container '
            f'({key.group_label}); other containers would also be correct',
        ))
        return []

    rng = random.Random(f'{_TYPE}:{ctx.sense_id}:{ctx.variant}')
    distractors = index.distractors_for(
        answers, count=3, rng=rng, lemma=ctx.lemma)
    if len(distractors) < 3:
        skips.append(Skip(
            _TYPE,
            f'only {len(distractors)} group distractors for classifier '
            f'{answers[0].form!r}',
        ))
        return []

    options = [key.form] + [d.form for d in distractors]
    rng.shuffle(options)

    return [{
        'schema_version': 2,
        'word': ctx.lemma,
        'pronunciation': ctx.pronunciation or '',
        # The stem is a measure phrase with the classifier blanked, which is
        # how the structure is actually used — asking "which classifier?" in
        # the abstract tests recall of a table, not of the language.
        'stem': f'一___{ctx.lemma}',
        'options': options,
        'correct_answer': key.form,
        # Multi-acceptable is normal (书 takes 本 and 册). The grader must
        # accept any of these, not only the primary.
        'accepted_answers': [w.form for w in answers],
        'option_readings': {
            w.form: w.reading for w in [*answers, *distractors] if w.reading
        },
        'semantic_label': key.semantic_label,
        'distractor_group': key.group_label,
    }]
