"""Write, check and upload exercise explanations with headless Claude (TASK-1237).

For each exercise that has no explanation in the learner's language:

1. a writer (Sonnet) fills the prompt the app uses (``exercise_explanations.build_prompt``);
2. a second Claude answers the exercise WITHOUT the answer key ("blind"); a different
   answer puts the exercise on a list for a person to judge;
3. a reviewer (Opus) that did not write the text lists its problems with replacement
   text. The fixes are applied and the new text is reviewed again from the start, until
   a review finds nothing major and the automatic checks (``find_problems``) pass.

No hosted model API is called: every call is ``claude -p`` (services/claude_cli_client.py).

Stages (all resumable; one JSON file per exercise under ``--run-dir``):

    python scripts/write_explanations_headless.py prepare --run-dir RUN --language zh --on-ladder
    python scripts/write_explanations_headless.py run     --run-dir RUN
    python scripts/write_explanations_headless.py report  --run-dir RUN
    python scripts/write_explanations_headless.py upload  --run-dir RUN            # dry run
    python scripts/write_explanations_headless.py upload  --run-dir RUN --apply

``upload`` writes one Storage file per word and kind. Files are never overwritten, so a
word is uploaded only when every one of its exercises is finished. ``hold.json`` in the
run directory ({exercise_id: reason}) keeps a word back; ``accept.json`` ({exercise_id:
reason}) lets one through whose blind answer differed.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from services import exercise_explanations as xe  # noqa: E402
from services import language_registry  # noqa: E402
from services import explanation_files as xf  # noqa: E402

LANG = {lang.code: lang.id for lang in language_registry.all_languages()}
TL = {1: 'Chinese', 2: 'English', 3: 'Japanese'}
NL = 2                          # files are written for readers of English
WRITER, REVIEWER = 'sonnet', 'opus'
MAX_ROUNDS = 5
STOP_AFTER_FAILURES = 6         # in a row: a usage limit, not one bad exercise

WRITER_EXTRA = ('\n\nPut curly quotes “ ” around every {tl} word you quote. Never refer to a sentence '
                'or option by its number or position: the app shuffles them.')
REVIEW_SYSTEM = ('You are a strict bilingual reviewer of {tl} grammar explanations for '
                 'English-speaking learners. You did not write them. Report real problems only, '
                 'and never invent errors.')


# ---------------------------------------------------------------------------
# Pure helpers (tests/test_write_explanations_headless.py)
# ---------------------------------------------------------------------------

def tidy(text: str, language_id: int) -> str:
    """One quote style: curly quotes, and no corner brackets in Chinese."""
    text = str(text or '')
    if language_id == 1:
        text = text.replace('「', '“').replace('」', '”')
    out, opening = [], True
    for ch in text:
        if ch == '"':
            out.append('“' if opening else '”')
            opening = not opening
        else:
            out.append(ch)
    return ' '.join(''.join(out).split())


_VERDICT = re.compile(r'^\W*(correct|incorrect|wrong|error|right)\b\s*[.:,;!–—-]', re.I)
_POSITION = re.compile(r'\b(sentence|option)s? (\d|one|two|three|four)\b|'
                       r'\b(first|second|third|fourth|last) (sentence|option)\b', re.I)
_LEAK = re.compile(r"teacher['’]s note|answer key|reviewer|item tag|error tag|automatic check|"
                   r'```|\*\*|\[(CORRECT|ERROR|WRONG)\]', re.I)
_KANA = re.compile(r'[\u3041-\u3096\u30a1-\u30fa]')


def find_problems(item: dict, entries: list[dict]) -> list[dict]:
    """What a program can see is wrong: [{sentence, field, problem}]."""
    out = []

    def add(i, field, problem):
        out.append({'sentence': i, 'field': field, 'problem': problem})

    units = item['units']
    if len(entries) != len(units):
        return [{'sentence': 1, 'field': 'explanation', 'problem': 'wrong number of entries'}]
    spot = item['type'] == xe.SPOT
    for i, (unit, e) in enumerate(zip(units, entries), 1):
        for field in ('meaning', 'explanation'):
            text = str(e.get(field) or '')
            if not text.strip():
                add(i, field, 'empty')
                continue
            if len(text) >= xe._CAP[field]:
                add(i, field, f'too long: the app cuts it at {xe._CAP[field]} characters')
            if _VERDICT.match(text):
                add(i, field, 'begins with a verdict; the app already shows it')
            if _POSITION.search(text):
                add(i, field, 'refers to a sentence or option by position; the app shuffles them')
            if _LEAK.search(text):
                add(i, field, 'contains text from the instructions, or markdown')
            if item['language_id'] == 1 and _KANA.search(text):
                add(i, field, 'contains Japanese kana')
            if text.count('“') != text.count('”'):
                add(i, field, 'unbalanced quotation marks')
        if xe._script_family(str(e.get('explanation') or '')) != 'latin':
            add(i, 'explanation', 'not written in English')
        correction = str(e.get('correction') or '').strip()
        if spot and unit['is_correct'] is False:
            if not correction:
                add(i, 'correction', 'missing')
            elif correction == str(unit['text']).strip():
                add(i, 'correction', 'the same as the wrong sentence')
        elif correction:
            add(i, 'correction', 'only the wrong sentence of a spot-the-error item has one')
    return out


def apply_fixes(entries: list[dict], issues: list[dict], language_id: int,
                majors_only: bool = False) -> int:
    """Put the reviewer's replacement texts into ``entries``; how many were used."""
    used = 0
    for issue in issues:
        field, fix = issue.get('field'), str(issue.get('fix') or '').strip()
        if majors_only and issue.get('severity') != 'major':
            continue
        try:
            entry = entries[int(issue.get('sentence')) - 1]
        except (TypeError, ValueError, IndexError):
            continue
        if field not in ('meaning', 'explanation', 'correction') or not fix:
            continue
        if field == 'correction' and entry.get('is_correct') is not False:
            continue
        entry[field] = fix if field == 'correction' else tidy(fix, language_id)
        used += 1
    return used


def key_of(item: dict) -> list[int]:
    """Numbers of the units the learner must pick."""
    pick_wrong = item['type'] == xe.SPOT
    return [i for i, u in enumerate(item['units'], 1)
            if (u['is_correct'] is False) == pick_wrong]


def ready_senses(items: list[dict], results: dict, blind: dict, hold: dict,
                 accept: dict) -> tuple[dict, dict]:
    """((language, sense, kind) -> entries for its file, the same key -> why not)."""
    groups = defaultdict(list)
    for item in items:
        groups[(item['language_id'], item['sense_id'], xe.file_kind(item['type']))].append(item)
    ready, blocked = {}, {}
    for key, group in groups.items():
        why = []
        body = {}
        for item in group:
            eid, res = item['id'], results.get(item['id'])
            if eid in hold:
                why.append(f'{eid}: held: {hold[eid]}')
            elif not res or res.get('status') != 'ok':
                why.append(f'{eid}: not finished')
            elif eid not in blind:
                why.append(f'{eid}: no blind answer')
            elif blind[eid]['answer'] != key_of(item) and eid not in accept:
                why.append(f'{eid}: blind answer differs')
            elif find_problems(item, res['entries']):
                why.append(f'{eid}: automatic check failed')
            else:
                body[eid] = {
                    'content_version': item['content_version'], 'model': f'claude-cli/{WRITER}',
                    'payload': {'sentences': [
                        {k: e.get(k) for k in ('text', 'is_correct', 'meaning', 'explanation',
                                               'correction')} for e in res['entries']],
                        'prompt_version': xe.prompt_version(item['type'])}}
        if why:
            blocked[key] = why
        else:
            ready[key] = body
    return ready, blocked


# ---------------------------------------------------------------------------
# Files of a run
# ---------------------------------------------------------------------------

def _read(path: str, default):
    try:
        with open(path, encoding='utf-8') as fh:
            return json.load(fh)
    except FileNotFoundError:
        return default


def _write(path: str, data) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f'{path}.{threading.get_ident()}.tmp'
    with open(tmp, 'w', encoding='utf-8') as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def _read_dir(path: str) -> dict:
    if not os.path.isdir(path):
        return {}
    return {n[:-5]: _read(os.path.join(path, n), None) for n in os.listdir(path)
            if n.endswith('.json')}


# ---------------------------------------------------------------------------
# prepare
# ---------------------------------------------------------------------------

def _db():
    from services.supabase_factory import SupabaseFactory, get_supabase_admin
    SupabaseFactory.initialize()
    return get_supabase_admin()


def prepare(args) -> int:
    from scripts import prewrite_exercise_explanations as pw
    from scripts import prewrite_explanations_anthropic_batch as batch
    from services.exercise_content import store
    db, lang = _db(), LANG[args.language]
    if args.sense_ids:
        senses = sorted({int(s) for s in args.sense_ids.split(',')})
    else:
        rows = pw.fetch_all(lambda: db.table('user_word_ladder').select('user_id, sense_id')
                            .order('user_id').order('sense_id'))
        senses = sorted({int(r['sense_id']) for r in rows})
    rows = pw.list_items(db, lang, sorted(xe.TYPES), senses)
    have = {kind: batch.existing_senses(lang, NL, kind, version)
            for kind, version in (('p', xe.PROMPT_VERSION), ('o', xe.OPTION_PROMPT_VERSION))}
    todo = [r for r in rows if int(r['word_sense_id']) not in have[xe.file_kind(r['exercise_type'])]]
    keys = sorted({(int(r['word_sense_id']), int(r['content_version'] or 0)) for r in todo})

    def fetch(key):
        for _ in range(4):
            got = store.fetch_sense(lang, *key)
            if got is not None:
                return key, got
            time.sleep(1)
        return key, None

    with ThreadPoolExecutor(8) as pool:
        content = dict(pool.map(fetch, keys))
    spot = sorted({int(r['word_sense_id']) for r in todo if r['exercise_type'] == xe.SPOT})
    corrections = batch.corrections_for(db, spot, print)
    counts, items = Counter(), []
    unreadable = {k[0] for k, v in content.items() if v is None}
    for r in todo:
        sid, etype = int(r['word_sense_id']), r['exercise_type']
        version = int(r['content_version'] or 0)
        body = (content.get((sid, version)) or {}).get(str(r['id']))
        if sid in unreadable or body is None:
            unreadable.add(sid)
            continue
        units = xe.sentences_of(body, etype)
        if units is None:
            counts['not explainable'] += 1
        elif xe.stored_entries(units, NL, etype) is not None:
            counts['own English notes'] += 1
        else:
            items.append({
                'id': str(r['id']), 'language_id': lang, 'sense_id': sid, 'type': etype,
                'content_version': version, 'content': {k: v for k, v in body.items() if k != 'hant'},
                'units': [{**u, 'is_correct': u.get('is_correct') is not False} for u in units],
                'corrected': pw.match_correction(corrections.get(sid, []), body)
                if etype == xe.SPOT else None})
    items = [i for i in items if i['sense_id'] not in unreadable]
    kept = [i for i in _read(os.path.join(args.run_dir, 'items.json'), [])
            if i['id'] not in {n['id'] for n in items}]
    _write(os.path.join(args.run_dir, 'items.json'), kept + items)
    print(f'{len(rows)} exercises of {len(senses)} words; to write: {len(items)}; '
          f'skipped: {dict(counts)}; unreadable words: {sorted(unreadable)}')
    print(Counter(i['type'] for i in items))
    return 0


# ---------------------------------------------------------------------------
# run
# ---------------------------------------------------------------------------

_client = None


def _ask(user: str, system: str, model: str, name: str):
    """One JSON answer from ``claude -p``, from the model asked for.

    Not through ``call_llm``: with a forced provider it ignores the model it is given and
    serves ``CLAUDE_CLI_MODEL``, so writer and reviewer would be the same model."""
    global _client
    from services.claude_cli_client import ClaudeCliClient
    from services.llm_service import clean_json_response
    if _client is None:
        _client = ClaudeCliClient()
    last = None
    for attempt in range(3):
        if attempt:
            time.sleep(3 * attempt)
        try:
            response = _client.chat.completions.create(
                model=f'claude-cli:{model}', timeout=240, response_format={'type': 'json_object'},
                messages=[{'role': 'system', 'content': system}, {'role': 'user', 'content': user}])
            answer = json.loads(clean_json_response(response.choices[0].message.content))
        except Exception as exc:
            last = exc
            continue
        served = response.envelope.get('modelUsage') or {}
        if not any(model in m for m in served):
            raise RuntimeError(f'{name}: asked for {model}, served by {sorted(served)}')
        return answer
    raise RuntimeError(f'{name}: {last}')


def _writer_prompt(item: dict) -> tuple[str, str]:
    return xe.build_prompt(item['units'], item['language_id'], NL, item['type'],
                           item['content'].get('target_word'), item['corrected'], item['content'])


def write_entries(item: dict) -> list[dict]:
    system, user = _writer_prompt(item)
    user += WRITER_EXTRA.format(tl=TL[item['language_id']])
    for _ in range(3):
        entries = xe.parse(_ask(user, system, WRITER, 'write'), item['units'], NL, item['type'],
                           item['corrected'])
        if entries is not None:
            for e in entries:
                e['meaning'] = tidy(e['meaning'], item['language_id'])
                e['explanation'] = tidy(e['explanation'], item['language_id'])
            return entries
    raise RuntimeError('the writer gave no usable answer three times')


def review(item: dict, entries: list[dict], found: list[dict]) -> list[dict]:
    tl = TL[item['language_id']]
    body = '\n'.join(
        f"{i}. [{'CORRECT' if e['is_correct'] else 'WRONG'}] {e['text']}\n"
        f"   meaning: {e['meaning']}\n   explanation: {e['explanation']}"
        + (f"\n   correction: {e['correction']}" if e.get('correction') else '')
        for i, e in enumerate(entries, 1))
    brief = _writer_prompt(item)[1].split('\n\nReturn only JSON')[0]
    checks = ''
    if found:
        checks = ('\nA program found these problems. Report each one as major, with a fix:\n'
                  + '\n'.join(f"- {p['sentence']}, {p['field']}: {p['problem']}" for p in found) + '\n')
    user = f"""Another writer explained a {tl} exercise to an English-speaking learner. This was the writer's brief:

<brief>
{brief}
</brief>

Notes and corrected sentences inside the brief can themselves be wrong. A bad corrected sentence is reported with field "correction" and a fix, also when it comes from the brief. This is the writer's text, shown to the learner after answering:

<text>
{body}
</text>
{checks}
Check every line slowly:
A. "meaning": accurate, complete, and what the brief asks for. For a wrong sentence it is a literal translation that keeps only the real mistake visible.
B. "explanation": is every claim about {tl} true, with no rule stated more widely than it holds? Does it name the real mistake? Would a learner understand it?
C. "correction" (if any): natural, fixes the mistake, changes nothing else.
D. Nothing depends on the order of the sentences or options: the app shuffles them.
The exercise's own sentences and answers cannot be changed; if one of them is bad, report it with field "exercise" and no fix. Every other fix must match the sentences as they are.

Severity: "major" = teaches something false or misleading, a wrong translation, a wrong or unnatural correction. "minor" = clumsy, or could be clearer.
Return only JSON: {{"issues": [{{"sentence": 1, "field": "meaning|explanation|correction|exercise", "severity": "major|minor", "problem": "...", "fix": "the complete replacement text"}}]}}. An empty list when nothing is wrong."""
    answer = _ask(user, REVIEW_SYSTEM.format(tl=tl), REVIEWER, 'review')
    if not isinstance(answer, dict) or not isinstance(answer.get('issues'), list):
        raise RuntimeError('the reviewer gave no issue list')
    return [i for i in answer['issues'] if isinstance(i, dict)]


def check_until_clean(item: dict, entries: list[dict]) -> dict:
    rounds = []
    for n in range(MAX_ROUNDS):
        found = find_problems(item, entries)
        issues = review(item, entries, found)
        rounds.append(issues)
        text = [i for i in issues if i.get('field') != 'exercise']
        major = [i for i in text if i.get('severity') == 'major']
        if not found and not major and (n > 0 or not text):
            return {'status': 'ok', 'entries': entries, 'rounds': rounds}
        # Every fix in the first round; after that only what is really wrong, or
        # two reviewers could trade wordings for ever.
        apply_fixes(entries, text, item['language_id'], majors_only=n > 0 and not found)
    return {'status': 'stuck', 'entries': entries, 'rounds': rounds}


def blind_answer(item: dict) -> dict:
    tl = TL[item['language_id']]
    listing = '\n'.join(f"{i}. {u['text']}" for i, u in enumerate(item['units'], 1))
    c = item['content']
    if item['type'] == xe.SPOT:
        task = (f'Below are {tl} sentences. Give the number of every sentence that contains a grammar '
                'or word-use error a careful native speaker would correct.')
    elif item['type'] == xe.PICK:
        task = (f"Below are {tl} sentences with the word “{c.get('target_word')}”. Give the number of "
                'every sentence that uses this word correctly and naturally.')
    elif item['type'] == xe.RELATION:
        task = (f"Give the number of every option that is {'an antonym' if c.get('relation') == 'antonym' else 'a synonym'} "
                f"of the {tl} word “{c.get('word') or c.get('target_word')}”.")
    else:
        task = (f"{tl} sentence: {c.get('sentence_with_blank')}\n"
                + (f"Word: {c.get('base_form') or c.get('target_word')}. " if item['type'] == xe.FORM else '')
                + (f"Form asked for: {c.get('form_label')}. " if item['type'] == xe.FORM and c.get('form_label') else '')
                + 'Give the number of every option that fills the blank correctly and naturally.')
    raw = _ask(f'{task}\n\n{listing}\n\nReturn only JSON: {{"answer": [1], "why": "one sentence"}}',
               f'You are an educated native speaker and teacher of {tl}.', REVIEWER, 'blind')
    return {'answer': sorted({int(x) for x in raw['answer']}), 'why': str(raw.get('why') or '')}


def run(args) -> int:
    items = _read(os.path.join(args.run_dir, 'items.json'), [])
    done_dir, blind_dir = (os.path.join(args.run_dir, d) for d in ('done', 'blind'))
    done, blind = _read_dir(done_dir), _read_dir(blind_dir)
    todo = [i for i in items if i['id'] not in done or i['id'] not in blind][:args.limit or None]
    print(f'{len(items)} exercises, {len(todo)} to do', flush=True)
    lock, state = threading.Lock(), {'row': 0, 'n': 0}
    start = time.time()

    def job(item):
        eid = item['id']
        if state['row'] >= STOP_AFTER_FAILURES:
            return
        try:
            if eid not in blind:
                _write(os.path.join(blind_dir, f'{eid}.json'), blind_answer(item))
            if eid not in done:
                draft_path = os.path.join(args.run_dir, 'draft', f'{eid}.json')
                entries = _read(draft_path, None)
                if entries is None:
                    entries = write_entries(item)
                    _write(draft_path, entries)
                _write(os.path.join(done_dir, f'{eid}.json'), check_until_clean(item, entries))
            with lock:
                state['row'] = 0
                state['n'] += 1
                if state['n'] % 20 == 0:
                    print(f"{state['n']}/{len(todo)} after {time.time() - start:.0f} s", flush=True)
        except Exception as exc:
            with lock:
                state['row'] += 1
            print(f'FAILED {eid}: {str(exc)[:300]}', flush=True)

    with ThreadPoolExecutor(args.workers) as pool:
        list(pool.map(job, todo))
    stopped = state['row'] >= STOP_AFTER_FAILURES
    print(f"END {state['n']} finished{'; stopped after repeated failures' if stopped else ''}", flush=True)
    return 1 if stopped else 0


# ---------------------------------------------------------------------------
# report and upload
# ---------------------------------------------------------------------------

def _state(run_dir: str):
    path = lambda name: os.path.join(run_dir, name)  # noqa: E731
    return (_read(path('items.json'), []), _read_dir(path('done')), _read_dir(path('blind')),
            _read(path('hold.json'), {}), _read(path('accept.json'), {}))


def report(args) -> int:
    items, done, blind, hold, accept = _state(args.run_dir)
    ready, blocked = ready_senses(items, done, blind, hold, accept)
    print(f'{len(items)} exercises; {len(done)} written and reviewed; files ready {len(ready)}, '
          f'blocked {len(blocked)}')
    print('rounds:', dict(Counter(len(r['rounds']) for r in done.values())),
          'status:', dict(Counter(r['status'] for r in done.values())))
    for key, why in sorted(blocked.items()):
        print(key, '; '.join(why))
    return 0


def upload(args) -> int:
    items, done, blind, hold, accept = _state(args.run_dir)
    ready, blocked = ready_senses(items, done, blind, hold, accept)
    print(f'{len(ready)} files ready, {len(blocked)} words held back')
    if not args.apply:
        print('dry run: nothing uploaded (add --apply)')
        return 0
    db, live = _db(), {}
    ids = [i['id'] for i in items]
    for n in range(0, len(ids), 100):
        for r in (db.table('exercises').select('id, content_version').eq('is_active', True)
                  .in_('id', ids[n:n + 100]).execute().data or []):
            live[str(r['id'])] = int(r['content_version'] or 0)
    counts = Counter()
    for (lang, sense, kind), body in sorted(ready.items()):
        if any(live.get(eid) != e['content_version'] for eid, e in body.items()):
            counts['changed since prepare'] += 1
            continue
        version = next(iter(body.values()))['payload']['prompt_version']
        counts[xf.write_file(lang, sense, NL, version, body, kind)] += 1
    print(dict(counts))
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('stage', choices=['prepare', 'run', 'report', 'upload'])
    ap.add_argument('--run-dir', required=True)
    ap.add_argument('--language', choices=sorted(LANG), default='zh')
    ap.add_argument('--on-ladder', action='store_true', help='words on any learner\'s ladder')
    ap.add_argument('--sense-ids', default='', help='comma list, in place of --on-ladder')
    ap.add_argument('--workers', type=int, default=4)
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--apply', action='store_true', help='upload: really write the files')
    return ap


def main(argv=None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    if args.stage == 'prepare' and not (args.on_ladder or args.sense_ids):
        ap.error('prepare needs --on-ladder or --sense-ids')
    return {'prepare': prepare, 'run': run, 'report': report, 'upload': upload}[args.stage](args)


if __name__ == '__main__':
    raise SystemExit(main())
