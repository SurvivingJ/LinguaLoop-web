#!/usr/bin/env python3
"""Rewrite the wrong choices of live questions whose right answer is clearly the longest.

A question is flagged by the same rule the generator's validator uses
(question_validator.answer_length_error): the right answer is longer than every wrong
choice by more than 20% AND by at least 2 characters, counting letters, digits and CJK
characters only (spaces and punctuation are ignored). Only questions of active tests are
considered. The question text, the answer, its slot and the explanation never change:
only the three wrong choices are rewritten.

    PYTHONPATH=. python scripts/regenerate_long_answer_distractors.py                 # dry run: count + samples
    PYTHONPATH=. python scripts/regenerate_long_answer_distractors.py --samples 20 --language 2
    PYTHONPATH=. python scripts/regenerate_long_answer_distractors.py --preview 2     # LLM calls for 2 per language, no DB write
    PYTHONPATH=. python scripts/regenerate_long_answer_distractors.py --apply --limit 50 --out run1.jsonl
    PYTHONPATH=. python scripts/regenerate_long_answer_distractors.py --restore run1.jsonl [--apply]

Each candidate set is accepted only if: it has three distinct choices, none equal to the
answer; the answer is no longer clearly longest; no new choice is more than 1.3x the
answer's length
(MAX_OVERSHOOT, so the cue is not just inverted); and, unless --no-judge, the
distractor-plausibility judge rejects none of them. Up to --attempts tries per question.

--apply writes one UPDATE per question, after re-reading the row and skipping it if its
choices or answer changed since the scan. Every write is recorded in --out (JSONL with
the old and new choices), which --restore uses to put the old choices back.

Note: question_attempt_results.selected_answer keeps the text learners picked, so past
attempts at a rewritten question still show the old wrong choice they chose.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import random
import sys
from collections import Counter
from dataclasses import dataclass, field

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts._common import paginate  # noqa: E402

from pydantic import BaseModel, Field  # noqa: E402

from services.test_generation.agents.question_validator import (  # noqa: E402
    answer_length_error,
    choice_length,
)

logger = logging.getLogger('regenerate_long_answer_distractors')

PAGE = 500
TEST_CHUNK = 100
MAX_OVERSHOOT = 1.3
MAX_TOKENS = 4000  # room for a reasoning model's thinking; caps what OpenRouter reserves
LANGUAGE_NAMES = {1: 'Chinese', 2: 'English', 3: 'Japanese'}
# The models the live question templates use per language (prompt_templates, Dec 2026).
DEFAULT_MODELS = {1: 'qwen/qwen3.7-plus', 2: 'google/gemini-3.5-flash-lite', 3: 'qwen/qwen3.7-plus'}


class DistractorSet(BaseModel):
    distractors: list[str] = Field(description='Exactly three wrong choices')


@dataclass
class Candidate:
    id: str
    test_id: str
    language_id: int
    question_text: str
    choices: list[str]
    answer: str
    question_type_id: int | None = None
    answer_len: int = 0
    longest_other: int = 0
    extra: dict = field(default_factory=dict)

    @property
    def answer_index(self) -> int:
        return [c.strip() for c in self.choices].index(self.answer.strip())

    @property
    def wrong(self) -> list[str]:
        return [c for i, c in enumerate(self.choices) if i != self.answer_index]


def _answer_text(raw) -> str:
    if isinstance(raw, str):
        return raw
    return '' if raw is None else str(raw)


def flag(row: dict, language_id: int) -> Candidate | None:
    """A Candidate when the row breaks the length rule, else None."""
    choices = row.get('choices')
    answer = _answer_text(row.get('answer')).strip()
    if not isinstance(choices, list) or not answer:
        return None
    choices = [str(c) for c in choices]
    if sum(1 for c in choices if c.strip() == answer) != 1:
        return None
    if answer_length_error(answer, choices) is None:
        return None
    others = [c for c in choices if c.strip() != answer]
    return Candidate(
        id=row['id'], test_id=row['test_id'], language_id=language_id,
        question_text=row.get('question_text') or '', choices=choices, answer=answer,
        question_type_id=row.get('question_type_id'),
        answer_len=choice_length(answer),
        longest_other=max(choice_length(c) for c in others),
    )


def scan(db, *, language_id: int | None = None) -> tuple[list[Candidate], int, dict]:
    """Every flagged question of an active test, the number scanned, and test_id -> test."""
    tests: dict[str, dict] = {}
    start = 0
    while True:
        q = db.table('tests').select('id, language_id, transcript, title').eq('is_active', True)
        if language_id is not None:
            q = q.eq('language_id', language_id)
        rows = q.order('id').range(start, start + PAGE - 1).execute().data or []
        for r in rows:
            tests[r['id']] = r
        if len(rows) < PAGE:
            break
        start += PAGE

    flagged: list[Candidate] = []
    scanned = 0
    ids = sorted(tests)
    for i in range(0, len(ids), TEST_CHUNK):
        chunk = ids[i:i + TEST_CHUNK]
        for r in paginate(lambda: db.table('questions')
                          .select('id, test_id, question_text, choices, answer, question_type_id')
                          .in_('test_id', chunk).order('id')):
            scanned += 1
            c = flag(r, int(tests[r['test_id']]['language_id']))
            if c:
                flagged.append(c)
    flagged.sort(key=lambda c: (c.language_id, c.test_id, c.id))
    return flagged, scanned, tests


def build_prompt(c: Candidate, passage: str) -> str:
    lang = LANGUAGE_NAMES.get(c.language_id, 'the passage language')
    target = c.answer_len
    lo, hi = max(1, round(target * 0.85)), round(target * 1.15)
    wrong = '\n'.join(f'- {w}' for w in c.wrong)
    return f"""You are fixing a multiple-choice reading-comprehension question. Its correct
answer is much longer than the wrong choices, so learners can guess it by length alone.
Write three NEW wrong choices. Keep the question and the correct answer exactly as they are.

Rules:
1. Write in {lang}, in the same grammatical form and register as the correct answer.
2. Each wrong choice must be about as long as the correct answer: {lo} to {hi} characters,
   counting letters, digits and CJK characters only (spaces and punctuation do not count).
   The correct answer has {target}.
3. Each wrong choice must be clearly wrong according to the passage, yet plausible to a
   learner who skimmed it: use the passage's own subject, people and details.
4. Never a paraphrase of the correct answer, never partly correct, never a choice that is
   also true. The three must differ from each other.
5. The old wrong choices below show the kinds of mistake intended; you may keep their idea
   but make them longer and more specific.

PASSAGE:
{passage}

QUESTION: {c.question_text}
CORRECT ANSWER: {c.answer}
OLD WRONG CHOICES:
{wrong}

Return JSON: {{"distractors": ["...", "...", "..."]}}"""


def check(c: Candidate, distractors: list[str]) -> str | None:
    """Why a candidate set is not acceptable, or None."""
    ds = [(d or '').strip() for d in distractors]
    if len(ds) != 3 or any(not d for d in ds):
        return 'need exactly three non-empty choices'
    if len({d for d in ds}) != 3:
        return 'choices repeat'
    if any(d == c.answer.strip() for d in ds):
        return 'a choice equals the answer'
    new_choices = merge(c, ds)
    err = answer_length_error(c.answer, new_choices)
    if err:
        return err
    longest = max(choice_length(d) for d in ds)
    if longest > MAX_OVERSHOOT * max(1, c.answer_len):
        return f'a new choice is much longer than the answer ({longest} vs {c.answer_len})'
    return None


def merge(c: Candidate, distractors: list[str]) -> list[str]:
    """New choices: the answer keeps its slot, the wrong slots take the new text in order."""
    out, it = [], iter(distractors)
    for i, old in enumerate(c.choices):
        out.append(old if i == c.answer_index else next(it))
    return out


def judge(db, c: Candidate, passage: str, distractors: list[str], type_codes: dict) -> str | None:
    from services.exercise_generation.judges.base import batch_mode
    from services.exercise_generation.judges.distractor_plausibility import (
        judge_distractor_plausibility,
    )
    # batch_mode: a judge that cannot run raises JudgeUnavailable instead of
    # failing open, so an outage never passes unjudged choices.
    with batch_mode():
        outcomes = judge_distractor_plausibility(
            db=db, passage=passage, question_text=c.question_text, answer=c.answer,
            distractors=distractors, language_id=c.language_id,
            type_code=type_codes.get(c.question_type_id, ''),
        )
    bad = [(d, o) for d, o in zip(distractors, outcomes) if o.verdict == 'reject']
    if bad:
        d, o = bad[0]
        return f'judge rejected {d!r}: {o.reason}'
    return None


def regenerate(db, c: Candidate, passage: str, *, model: str, attempts: int,
               use_judge: bool, type_codes: dict) -> tuple[list[str] | None, list[str]]:
    """(new choices or None, reasons for each failed attempt)."""
    from services.exercise_generation.judges.base import JudgeUnavailable
    from services.llm_service import call_llm
    reasons: list[str] = []
    prompt = build_prompt(c, passage)
    for n in range(attempts):
        try:
            out = call_llm(prompt, model=model, schema=DistractorSet, temperature=0.7,
                           max_tokens=MAX_TOKENS,
                           seed=random.randint(1, 1 << 30), pipeline='maintenance',
                           task_name='regenerate_long_answer_distractors',
                           artifact_id=c.id)
            ds = [d.strip() for d in out.distractors]
        except Exception as e:  # one bad call should not end the run
            reasons.append(f'attempt {n + 1}: call failed: {_short(e)}')
            continue
        why = check(c, ds)
        if why is None and use_judge:
            try:
                why = judge(db, c, passage, ds, type_codes)
            except JudgeUnavailable as e:
                reasons.append(f'attempt {n + 1}: judge unavailable: {_short(e)}')
                return None, reasons
        if why is None:
            return merge(c, ds), reasons
        reasons.append(f'attempt {n + 1}: {why}')
        prompt = build_prompt(c, passage) + f'\n\nA previous try was refused: {why}. Fix that.'
    return None, reasons


def _short(e: Exception) -> str:
    text = str(e).split(' To increase', 1)[0]  # OpenRouter's 402 text ends in a key URL
    return text[:200]


def _type_codes(db) -> dict:
    rows = db.table('dim_question_types').select('id, type_code').execute().data or []
    return {r['id']: r['type_code'] for r in rows}


def write_one(db, c: Candidate, new_choices: list[str]) -> str:
    """'written' or why it was skipped. Re-reads the row first."""
    rows = (db.table('questions').select('choices, answer').eq('id', c.id)
            .limit(1).execute().data or [])
    if not rows:
        return 'skipped: row gone'
    if rows[0]['choices'] != c.choices or _answer_text(rows[0]['answer']).strip() != c.answer:
        return 'skipped: row changed since scan'
    db.table('questions').update({'choices': new_choices}, returning='minimal').eq('id', c.id).execute()
    return 'written'


def restore(db, path: str, apply: bool) -> Counter:
    stats: Counter = Counter()
    with open(path, encoding='utf-8') as fh:
        for line in fh:
            rec = json.loads(line)
            if rec.get('status') != 'written':
                continue
            rows = (db.table('questions').select('choices').eq('id', rec['id'])
                    .limit(1).execute().data or [])
            if not rows or rows[0]['choices'] != rec['new_choices']:
                stats['skipped: changed since run'] += 1
                continue
            if apply:
                db.table('questions').update({'choices': rec['old_choices']}, returning='minimal').eq('id', rec['id']).execute()
                stats['restored'] += 1
            else:
                stats['would restore'] += 1
    return stats


def show(c: Candidate, new: list[str] | None = None) -> str:
    lines = [f'{c.id}  lang={c.language_id}  answer {c.answer_len} vs longest wrong {c.longest_other}',
             f'  Q: {c.question_text}']
    for i, ch in enumerate(c.choices):
        mark = '*' if i == c.answer_index else ' '
        lines.append(f'  {mark} [{choice_length(ch):>3}] {ch}')
        if new is not None and i != c.answer_index:
            lines.append(f'    -> [{choice_length(new[i]):>3}] {new[i]}')
    return '\n'.join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--language', type=int, help='language_id only (1 zh, 2 en, 3 ja)')
    ap.add_argument('--samples', type=int, default=3, help='samples per language in the dry run')
    ap.add_argument('--preview', type=int, default=0,
                    help='generate new choices for N flagged questions per language and print them; no DB write')
    ap.add_argument('--apply', action='store_true', help='write (with --limit) or restore')
    ap.add_argument('--limit', type=int, help='questions to rewrite with --apply')
    ap.add_argument('--attempts', type=int, default=3)
    ap.add_argument('--model', help='override the per-language default model')
    ap.add_argument('--no-judge', action='store_true', help='skip the distractor-plausibility judge (--preview only)')
    ap.add_argument('--out', default='long_answer_distractors.jsonl', help='JSONL record of writes')
    ap.add_argument('--restore', metavar='JSONL', help='put back the old choices from a run record')
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format='%(levelname)s %(message)s')

    from services.supabase_factory import SupabaseFactory, get_supabase_admin
    SupabaseFactory.initialize()
    db = get_supabase_admin()
    if db is None:
        print('No service-role client: set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY.')
        return 2

    if args.restore:
        stats = restore(db, args.restore, args.apply)
        print(dict(stats) or 'nothing to restore', '' if args.apply else '(dry run: add --apply)')
        return 0

    flagged, scanned, tests = scan(db, language_id=args.language)
    by_lang = Counter(c.language_id for c in flagged)
    print(f'Scanned {scanned} questions of {len(tests)} active tests; flagged {len(flagged)}.')
    for lang, n in sorted(by_lang.items()):
        print(f'  language {lang} ({LANGUAGE_NAMES.get(lang, "?")}): {n}')

    if args.apply and args.no_judge:
        print('--no-judge is for --preview only: the judge is what rejects a new wrong '
              'choice that is also true.')
        return 2
    if args.apply and not args.limit:
        print('--apply needs --limit N (run a small batch first).')
        return 2

    if not args.apply and not args.preview:
        rng = random.Random(0)
        for lang in sorted(by_lang):
            pool = [c for c in flagged if c.language_id == lang]
            for c in rng.sample(pool, min(args.samples, len(pool))):
                print(show(c))
        print('\nDry run: nothing generated, nothing written.')
        return 0

    type_codes = _type_codes(db) if not args.no_judge else {}
    if args.apply:
        todo = flagged[:args.limit]
    else:  # a spread: the first N of each language
        todo = [c for lang in sorted(by_lang)
                for c in [x for x in flagged if x.language_id == lang][:args.preview]]
    stats: Counter = Counter()
    out = open(args.out, 'a', encoding='utf-8') if args.apply else None
    try:
        for c in todo:
            passage = tests[c.test_id].get('transcript') or ''
            model = args.model or DEFAULT_MODELS.get(c.language_id, DEFAULT_MODELS[2])
            new, reasons = regenerate(db, c, passage, model=model, attempts=args.attempts,
                                      use_judge=not args.no_judge, type_codes=type_codes)
            if new is None:
                stats['failed'] += 1
                print(show(c), '\n  FAILED:', '; '.join(reasons))
                status = 'failed'
            elif args.apply:
                status = write_one(db, c, new)
                stats[status] += 1
            else:
                status = 'preview'
                stats['preview ok'] += 1
                print(show(c, new))
            if out:
                out.write(json.dumps({'id': c.id, 'status': status, 'answer': c.answer,
                                      'old_choices': c.choices, 'new_choices': new,
                                      'reasons': reasons}, ensure_ascii=False) + '\n')
                out.flush()
    finally:
        if out:
            out.close()
    print(dict(stats))
    return 0


if __name__ == '__main__':
    sys.exit(main())
