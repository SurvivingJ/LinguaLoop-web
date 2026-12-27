#!/usr/bin/env python
"""Write, review and upload the explanations shown after a test, with headless Claude (TASK-1392).

The result screen shows ``questions.answer_explanation`` under each question. For every question of an
active test that has none: a writer (Sonnet) says in English what in the passage makes the answer right, one
call per test; the text is checked by code (``find_problems``); a second Claude that did not write it reviews
it against the passage and gives a corrected text where it is wrong. Texts with a problem go back to the
writer, up to ``MAX_ROUNDS`` times. A question whose stored answer the passage does not support is listed
for a person and not uploaded. No hosted model API is called (services/claude_cli_client.py).

    python scripts/write_test_explanations.py prepare --run-dir RUN [--language zh]
    python scripts/write_test_explanations.py run     --run-dir RUN [--workers 6] [--limit N]
    python scripts/write_test_explanations.py report  --run-dir RUN
    python scripts/write_test_explanations.py export  --run-dir RUN --file data/test_explanations/DATE.json
    python scripts/write_test_explanations.py upload  (--run-dir RUN | --file FILE) [--apply]

Resumable: one JSON file per test under ``--run-dir``. ``upload`` fills empty fields only.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from services import language_registry  # noqa: E402

LANG = {lang.code: lang.id for lang in language_registry.all_languages()}
NAME = {1: 'Chinese', 2: 'English', 3: 'Japanese'}
WRITER, REVIEWER = 'sonnet', 'sonnet'
MAX_ROUNDS = 3
MIN_CHARS, MAX_CHARS = 25, 420
STOP_AFTER_FAILURES = 6          # in a row: a usage limit, not one bad test

RULES = """Rules for an explanation:
- Plain English for a language learner, 1 to 3 short sentences, at most 60 words.
- Say what in the passage makes the answer right. Quote the deciding words of the passage exactly, in curly
  quotes “ ”, and say what they mean in English when the passage is not in English.
- When another option is tempting, say in a few words why it is wrong. Name an option by its content, never by a
  letter, number or position: the app shuffles them.
- Only facts from the passage. Do not say "the correct answer is" and do not repeat the question."""

WRITE_SYSTEM = ('You write short, exact explanations for reading and listening comprehension questions. '
                'Answer with one JSON object and nothing else.')
REVIEW_SYSTEM = ('You are a strict reviewer of explanations for comprehension questions. You did not write them. '
                 'Report real problems only and never invent errors. Answer with one JSON object and nothing else.')


# ---------------------------------------------------------------- pure helpers (tests/test_write_test_explanations.py)

def _squash(text: str) -> str:
    return re.sub(r'[\W_]+', '', str(text or '')).lower()


def find_problems(text: str, test: dict, question: dict) -> list[str]:
    """What code can tell is wrong with one explanation."""
    text = str(text or '').strip()
    if not MIN_CHARS <= len(text) <= MAX_CHARS:
        return [f'must be {MIN_CHARS} to {MAX_CHARS} characters, is {len(text)}']
    problems = []
    if re.search(r'\b(?:[Oo]ption|[Cc]hoice|[Aa]nswer)s?\s+(?:[A-D]\b|\d|one\b|two\b|three\b|four\b)', text) or re.search(
            r'\b(?:first|second|third|fourth|last)\s+(?:option|choice|answer)\b', text, re.I):
        problems.append('names an option by letter, number or position')
    prose = re.sub(r'“[^”]*”', '', text)
    letters = [c for c in prose if c.isalpha()]
    if not letters or sum(c.isascii() for c in letters) / len(letters) < 0.8:
        problems.append('must be in English outside the quotes')
    source = _squash(' '.join([test['transcript'], question['text'], *question['choices']]))
    for quote in re.findall(r'“([^”]*)”', text):
        native = test['language_id'] == LANG['en'] or re.search(r'[\u3040-\u30ff\u3400-\u9fff]', quote)
        for piece in re.split(r'…+|\.{3,}', quote):
            if native and len(_squash(piece)) > 1 and _squash(piece) not in source:
                problems.append(f'“{piece}” is not in the passage, the question or the options')
    return problems


def write_prompt(test: dict, questions: list[dict], feedback: dict[int, list[str]]) -> str:
    items = [{'n': q['n'], 'question': q['text'], 'options': q['choices'], 'answer': q['answer']} for q in questions]
    out = (f'{RULES}\n\nPassage ({NAME[test["language_id"]]}):\n<passage>\n{test["transcript"]}\n</passage>\n\n'
           f'Questions, each with its right answer:\n{json.dumps(items, ensure_ascii=False, indent=1)}\n\n')
    if feedback:
        out += ('Your earlier explanations of these questions had problems. Write them again without them:\n'
                + json.dumps(feedback, ensure_ascii=False, indent=1) + '\n\n')
    return out + ('Return {"items": [{"n": 1, "explanation": "...", "supported": true}]}, one entry per question. '
                  '"supported" is false when the passage does not support the given answer, or supports another option '
                  'at least as well.')


def review_prompt(test: dict, questions: list[dict], texts: dict[int, str]) -> str:
    items = [{'n': q['n'], 'question': q['text'], 'options': q['choices'], 'answer': q['answer'],
              'explanation': texts[q['n']]} for q in questions]
    return (f'{RULES}\n\nPassage ({NAME[test["language_id"]]}):\n<passage>\n{test["transcript"]}\n</passage>\n\n'
            f'Explanations to review:\n{json.dumps(items, ensure_ascii=False, indent=1)}\n\n'
            'For each, check: is every statement true of the passage, is the translation right, does it show why the '
            'answer is right, and does it keep the rules? A matter of taste is not a problem. Return {"items": [{"n": 1, '
            '"problem": null, "supported": true}]}, one entry per question; "problem" is a short description when '
            'something is wrong. "supported" is false when the passage does not support the given answer, or supports '
            'another option at least as well.')


def parse_items(raw: str, wanted: set[int]) -> dict[int, dict]:
    """``{n: entry}`` of a model's answer; raises ValueError unless every question is there."""
    start, end = raw.find('{'), raw.rfind('}')
    if start < 0 or end < start:
        raise ValueError('no JSON object')
    entries = json.loads(raw[start:end + 1])['items']
    if len(entries) == len(wanted) == 1:         # asked about one question, models number it 1
        return {next(iter(wanted)): entries[0]}
    items = {int(i['n']): i for i in entries}
    if set(items) != wanted:
        raise ValueError(f'expected questions {sorted(wanted)}, got {sorted(items)}')
    return items


# ---------------------------------------------------------------- one test

def ask(model: str, system: str, prompt: str) -> str:
    from services.claude_cli_client import ClaudeCliClient
    out = ClaudeCliClient(model=model).chat.completions.create(
        model=model, timeout=300, messages=[{'role': 'system', 'content': system}, {'role': 'user', 'content': prompt}])
    return out.choices[0].message.content


def explain(test: dict, ask=ask) -> None:
    """Fill ``test['done']`` {n: text}, ``['unsupported']`` [n] and ``['failed']`` {n: problems}."""
    todo = {q['n']: q for q in test['questions']}
    feedback: dict[int, list[str]] = {}
    done, unsupported = {}, []
    for _ in range(MAX_ROUNDS):
        questions = list(todo.values())
        written = parse_items(ask(WRITER, WRITE_SYSTEM, write_prompt(test, questions, feedback)), set(todo))
        texts, feedback = {}, {}
        for n, entry in written.items():
            text = ' '.join(str(entry.get('explanation') or '').split())
            problems = find_problems(text, test, todo[n])
            if entry.get('supported') is False:
                unsupported.append(n)
                todo.pop(n)
            elif problems:
                feedback[n] = [f'Your text: {text}', *problems]
            else:
                texts[n] = text
        if texts:
            reviewed = parse_items(ask(REVIEWER, REVIEW_SYSTEM, review_prompt(
                test, [todo[n] for n in texts], texts)), set(texts))
            for n, entry in reviewed.items():
                if entry.get('supported') is False:
                    unsupported.append(n)
                    todo.pop(n)
                elif entry.get('problem'):
                    feedback[n] = [f'Your text: {texts[n]}', str(entry['problem'])]
                else:
                    done[n] = texts[n]
                    todo.pop(n)
        if not todo:
            break
    test.update(done=done, unsupported=sorted(unsupported), failed={n: feedback.get(n, []) for n in todo})


# ---------------------------------------------------------------- stages

def _files(run_dir: Path) -> list[Path]:
    return sorted((run_dir / 'tests').glob('*.json'))


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding='utf-8'))


def _save(path: Path, data: dict) -> None:
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')
    tmp.replace(path)


def _db():
    from services.supabase_factory import SupabaseFactory, get_supabase_admin
    SupabaseFactory.initialize()
    return get_supabase_admin()


def prepare(args) -> None:
    from services.pagination import fetch_all
    db = _db()

    def rows():
        query = (db.table('questions').select('id, test_id, question_text, choices, answer, '
                                              'tests!inner(language_id, transcript, is_active)')
                 .is_('answer_explanation', 'null').eq('tests.is_active', True).order('id'))
        return query.eq('tests.language_id', LANG[args.language]) if args.language else query

    tests: dict[str, dict] = {}
    for r in fetch_all(rows):
        t = tests.setdefault(r['test_id'], {'test_id': r['test_id'], 'language_id': r['tests']['language_id'],
                                            'transcript': r['tests']['transcript'] or '', 'questions': []})
        t['questions'].append({'n': len(t['questions']) + 1, 'id': r['id'], 'text': r['question_text'],
                               'choices': r['choices'], 'answer': r['answer']})
    (args.run_dir / 'tests').mkdir(parents=True, exist_ok=True)
    new = 0
    for t in tests.values():
        path = args.run_dir / 'tests' / f'{t["test_id"]}.json'
        if t['transcript'] and not path.exists():
            _save(path, t)
            new += 1
    print(f'{new} tests prepared, {sum(len(t["questions"]) for t in tests.values())} questions without an explanation')


def run(args) -> None:
    todo = [p for p in _files(args.run_dir) if 'done' not in _load(p)][:args.limit]
    in_a_row = 0

    def one(path: Path) -> None:
        nonlocal in_a_row
        if in_a_row >= STOP_AFTER_FAILURES:
            return
        test = _load(path)
        try:
            explain(test)
        except Exception as exc:
            in_a_row += 1
            print(f'{path.stem}: {str(exc)[:200]}', flush=True)
            return
        in_a_row = 0
        _save(path, test)

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for i, _ in enumerate(pool.map(one, todo), start=1):
            if i % 25 == 0:
                print(f'{i}/{len(todo)}', flush=True)
    report(args)


def report(args) -> None:
    count: Counter = Counter()
    for path in _files(args.run_dir):
        t = _load(path)
        if 'done' not in t:
            count['tests to do'] += 1
            continue
        count['tests finished'] += 1
        count['explanations'] += len(t['done'])
        count['answer not supported'] += len(t['unsupported'])
        count['no good text found'] += len(t['failed'])
    print(dict(count))


def finished(run_dir: Path) -> dict[str, str]:
    """``{question id: text}`` of a run, less the texts that fail today's checks."""
    out = {}
    for path in _files(run_dir):
        t = _load(path)
        by_n = {str(q['n']): q for q in t['questions']}
        for n, text in t.get('done', {}).items():
            problems = find_problems(text, t, by_n[n])
            if problems:
                print(f'left out {by_n[n]["id"]}: {problems[0]}')
            else:
                out[by_n[n]['id']] = text
    return out


def export(args) -> None:
    texts = finished(args.run_dir)
    args.file.parent.mkdir(parents=True, exist_ok=True)
    args.file.write_text(json.dumps(texts, ensure_ascii=False, indent=0, sort_keys=True) + '\n', encoding='utf-8')
    print(f'{len(texts)} explanations in {args.file}')


def upload(args) -> None:
    rows = list((_load(args.file) if args.file else finished(args.run_dir)).items())
    print(f'{len(rows)} explanations to upload{"" if args.apply else " (dry run: add --apply)"}')
    if not args.apply:
        return
    db = _db()

    def write(row) -> int:
        return len(db.table('questions').update({'answer_explanation': row[1]}).eq('id', row[0])
                   .is_('answer_explanation', 'null').execute().data or [])

    with ThreadPoolExecutor(max_workers=8) as pool:
        print(f'{sum(pool.map(write, rows))} written')


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('stage', choices=('prepare', 'run', 'report', 'export', 'upload'))
    parser.add_argument('--run-dir', type=Path)
    parser.add_argument('--file', type=Path, help='export writes it; upload reads it in place of --run-dir')
    parser.add_argument('--language', choices=sorted(LANG))
    parser.add_argument('--workers', type=int, default=6)
    parser.add_argument('--limit', type=int)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    if not args.run_dir and not (args.stage == 'upload' and args.file):
        parser.error('--run-dir is required')
    if args.stage == 'export' and not args.file:
        parser.error('export needs --file')
    {'prepare': prepare, 'run': run, 'report': report, 'export': export, 'upload': upload}[args.stage](args)


if __name__ == '__main__':
    main()
