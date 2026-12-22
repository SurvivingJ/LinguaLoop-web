"""A Python mirror of ``migrations/dt_next_inputs.sql`` over the in-memory fake
DB of tests/test_dual_translation_next_selection.py, so the dual-translation
tests select from the same bundle shape the route reads. The SQL itself is
checked against the live schema by tests/sql/test_dt_next_inputs.sql.
"""

import hashlib

USABLE = ('pass', 'rewritten')


def rpc_payload(t, user_id, l2, l1):
    attempts = [a for a in t.get('test_attempts', []) if a['user_id'] == user_id]
    if l2 is None:
        latest = sorted(attempts, key=lambda a: (a['created_at'], a['id']), reverse=True)
        l2 = latest[0]['language_id'] if latest else None
    if l1 is None:
        u = next((u for u in t.get('users', []) if u['id'] == user_id), None)
        l1 = (u or {}).get('native_language_id') or 2
    attempted = sorted({str(a['test_id']) for a in attempts})
    grades = {g['submission_id']: g for g in t.get('dt_grade', [])}
    passages = {p['id']: p for p in t.get('dt_passage', [])}
    hist = {}
    for s in [s for s in t.get('dt_submission', []) if s['user_id'] == user_id]:
        h = hist.setdefault(s['passage_id'], {'ls': '', 'g': False, 'lg': None, 'b': None, 'o': None, 'sk': False})
        h['ls'] = max(h['ls'], s.get('created_at') or '')
        g = grades.get(s['id'])
        if g:
            h['g'] = True
            at = g.get('created_at') or ''
            if h['lg'] is None or at >= h['lg']:
                h['lg'], h['b'] = at, g.get('overall_band')
        elif not s.get('reproduction') and s.get('l1_language_id') == l1:
            if s['id'] > (h['o'] or 0):
                h['o'], h['sk'] = s['id'], bool(s.get('skipped_at'))
    history = []
    for pid, h in hist.items():
        p = passages.get(pid)
        if p:
            history.append({'p': pid, **h, 'l2': p['l2_language_id'], 'st': p['status'],
                            't': p['source_ref_id'], 's': p.get('sentence_start'),
                            'e': p.get('sentence_end'), 'a': p['age_tier']})
    refs = [r for r in t.get('test_sentence_references', [])
            if r['l1_language_id'] == l1 and r['is_active'] and r['review_verdict'] in USABLE]
    ref_by_sentence = {r['sentence_id']: r for r in refs}
    sentences = t.get('test_sentences', [])
    cand = [x for x in t.get('tests', []) if x['is_active'] and x['language_id'] == l2 and any(
        s['test_id'] == x['id'] and s['id'] in ref_by_sentence for s in sentences)]
    tests = []
    for c in cand:
        rows = []
        for s in sorted((s for s in sentences if s['test_id'] == c['id']), key=lambda s: s['idx']):
            r = ref_by_sentence.get(s['id'])
            fresh = not c.get('transcript_hash') or s.get('transcript_hash') == c['transcript_hash']
            rows.append([s['id'], s['idx'], fresh, r is not None,
                         round(r['tightness'], 3) if r and r.get('tightness') is not None else None,
                         len(s['l2_text'])])
        tests.append({'id': c['id'], 'h': c.get('transcript_hash'), 'd': c.get('difficulty'),
                      'at': c['id'] in attempted, 'elo': c.get('_elo'), 'rows': rows,
                      'ag': [row[1] for row in rows if row[2] and row[3] and (ref_by_sentence[row[0]].get(
                          'faithful_reviews') or 0) >= 2] or None})
    ranges = [{'id': p['id'], 't': p['source_ref_id'], 's': p['sentence_start'], 'e': p['sentence_end'],
               'st': p['status'], 'a': p['age_tier']}
              for p in t.get('dt_passage', [])
              if p.get('sentence_start') is not None and p['source_ref_id'] in {c['id'] for c in cand}]
    # prefetch: first 3 tests with 2+ usable unserved sentences in the default order
    salt = len(hist)
    served = {}
    for h in history:
        if h['s'] is not None:
            served.setdefault(h['t'], set()).update(range(h['s'], h['e'] + 1))

    def rot(tid):
        return hashlib.sha256(f"{user_id}|{tid}|{salt}".encode()).hexdigest()
    ranked = [x for x in tests if sum(1 for r in x['rows'] if r[2] and r[3]
                                      and r[1] not in served.get(x['id'], set())) >= 2]
    ranked.sort(key=lambda x: (not x['at'], (x['elo'] is None, x['elo'] or 0) if not x['at'] else (0, 0),
                               rot(x['id'])))
    prefetch = {x['id'] for x in ranked[:3]}
    texts = [[s['id'], s['l2_text'], ref_by_sentence[s['id']]['l1_text']]
             for s in sentences if s['test_id'] in prefetch and s['id'] in ref_by_sentence]
    return {'l1': l1, 'l2': l2, 'salt': salt, 'attempted': attempted, 'history': history,
            'tests': tests, 'ranges': ranges, 'texts': texts}
