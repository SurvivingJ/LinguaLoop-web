/**
 * ADR-078: "I already know this word" on the prestudy page.
 *
 * - Preview: the popover marks a word known. It leaves the drill, is treated as
 *   fully known (KNOWN_P), and Undo is a local action: nothing is sent until the
 *   prime starts.
 * - Prime: the dock's "I already know this word" drops the word's remaining items
 *   and sends the mark at once.
 * - A failed send keeps the mark pending and the next flush sends it again.
 * - The evidence request names the marked words (marked_known_sense_ids), and the
 *   unknown-share snapshot and plan mode never move.
 */

import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

const root = process.cwd();
const template = readFileSync(join(root, 'templates/test_prestudy.html'), 'utf8');
const pageMarkup = template.split('{% block content %}')[1].split('{% endblock %}')[0];

const ok = (body) => ({ ok: true, status: 200, json: async () => body });
const flush = async (n = 5) => {
  for (let i = 0; i < n; i++) await new Promise((r) => setTimeout(r, 0));
};
const sense = (lemma, reading, def, freq) => ({
  lemma,
  pos: 'noun',
  freq,
  reading,
  glosses: { 2: { def, ex: null } },
});

function payload() {
  return {
    status: 'success',
    test: {
      id: 't1',
      slug: 'cats',
      title: '猫',
      language_id: 3,
      transcript: '猫が犬と鳥。',
      audio_url: null,
      vocab_sense_ids: [11, 12, 13],
      vocab_token_map: [
        ['猫', 11],
        ['が', null],
        ['犬', 12],
        ['と', null],
        ['鳥', 13],
        ['。', null],
      ],
      furigana_payload: null,
      pinyin_payload: null,
    },
    questions: [],
    senses: {
      11: sense('猫', 'ねこ', 'cat', 4.0),
      12: sense('犬', 'いぬ', 'dog', 4.0),
      13: sense('鳥', 'とり', 'bird', 4.0),
    },
    // 11 and 12 are drilled; 13 is known
    knowledge: {
      11: { p: 0.1, status: 'unknown', n: 2 },
      12: { p: 0.2, status: 'unknown', n: 2 },
      13: { p: 0.95, status: 'known', n: 9 },
    },
    exercises: {},
    has_exercises: [],
    gloss_language_id: 2,
    ability_zipf: 5.0,
  };
}

describe('prestudy: I already know this word', () => {
  let calls;
  let knownReply;
  let warn;
  let L;

  async function boot() {
    calls = [];
    window.authFetch = vi.fn((url, opts) => {
      calls.push({
        url,
        method: (opts && opts.method) || 'GET',
        body: opts && opts.body ? JSON.parse(opts.body) : null,
      });
      if (url === '/api/tests/cats/prestudy') return Promise.resolve(ok(payload()));
      if (url.endsWith('/prestudy/session'))
        return Promise.resolve(ok({ status: 'success', session_id: 's1' }));
      if (url.endsWith('/prestudy/known')) return knownReply(url, opts);
      if (url.endsWith('/prestudy/evidence')) return Promise.resolve(ok({ data: {} }));
      return Promise.reject(new Error('unexpected request ' + url));
    });
    vi.resetModules();
    await import('../../static/js/prestudy/prestudy.js');
    L = window.LinguaPrestudy;
    if (document.readyState === 'loading') document.dispatchEvent(new Event('DOMContentLoaded'));
    await flush();
    expect(document.getElementById('psMain').hidden).toBe(false);
  }
  const knownCalls = () => calls.filter((c) => c.url.endsWith('/prestudy/known'));
  const header = () => JSON.parse(document.getElementById('psQuizMode').textContent.split('|')[1]);
  const tok = (sid) => document.querySelector(`.ps-tok[data-sid="${sid}"]`);
  function openWord(sid) {
    tok(sid).click();
    return document.getElementById('psPopKnown');
  }
  const startPrime = async () => {
    document.getElementById('psNextStep').click();
    await flush();
  };

  beforeEach(() => {
    warn = vi.spyOn(console, 'warn').mockImplementation(() => {});
    window.happyDOM.setURL('http://localhost/test/cats/prestudy');
    document.body.innerHTML = pageMarkup;
    window.LinguaI18n = {
      t: (k, p) => (p ? `${k}|${JSON.stringify(p)}` : k),
      init: () => Promise.resolve(),
    };
    window.scrollTo = () => {};
    knownReply = () => Promise.resolve(ok({ data: { saved: true, sense_ids: [11] } }));
  });
  afterEach(() => {
    warn.mockRestore();
    delete window.authFetch;
    delete window.LinguaI18n;
  });

  it('KNOWN_P is the "known" band, above the drill line', () => {
    return boot().then(() => {
      expect(L.KNOWN_P).toBe(0.9);
      expect(L.isDrilled(L.KNOWN_P, false)).toBe(false);
    });
  });

  it('marks a word known in the preview: it leaves the drill and nothing is sent yet', async () => {
    await boot();
    openWord(11).click();
    await flush();
    expect(knownCalls()).toEqual([]);
    await startPrime();
    // 12 is the only drilled word left: its 5 stages
    expect(header()).toEqual({ words: 1, items: 5 });
  });

  it('starting the prime sends the pending marks once', async () => {
    await boot();
    openWord(11).click();
    await startPrime();
    expect(knownCalls()).toHaveLength(1);
    expect(knownCalls()[0].body).toEqual({ sense_ids: [11] });
    // the sent mark has no Undo any more: a tag instead
    document.getElementById('psPopClose').click();
    tok(11).click();
    expect(document.getElementById('psPopKnown')).toBeNull();
    expect(document.getElementById('psPop').textContent).toContain('prestudy.pop_known_tag');
  });

  it('Undo in the preview restores the word and sends nothing', async () => {
    await boot();
    openWord(11).click();
    const undo = openWord(11);
    expect(undo.textContent).toContain('prestudy.pop_known_undo');
    undo.click();
    await startPrime();
    expect(header()).toEqual({ words: 2, items: 10 });
    expect(knownCalls()).toEqual([]);
  });

  it('a word the stored estimate already calls known offers no button', async () => {
    await boot();
    expect(openWord(13)).toBeNull();
  });

  it('a known word cannot also be added to the study list', async () => {
    await boot();
    openWord(11).click();
    tok(11).click();
    expect(document.getElementById('psPopAdd')).toBeNull();
  });

  it('marks a word known inside the prime: its items go and the mark is sent at once', async () => {
    await boot();
    await startPrime();
    expect(header()).toEqual({ words: 2, items: 10 });
    const know = document.getElementById('psKnow');
    expect(know.hidden).toBe(false);
    know.click();
    await flush();
    expect(header()).toEqual({ words: 1, items: 5 });
    expect(knownCalls()).toHaveLength(1);
    expect(knownCalls()[0].body.sense_ids).toHaveLength(1);
  });

  it('a failed send stays pending and goes out again with the next flush', async () => {
    knownReply = () => Promise.resolve({ ok: false, status: 503, json: async () => ({}) });
    await boot();
    openWord(11).click();
    await startPrime();
    expect(knownCalls()).toHaveLength(1);
    // the prime's own mark flushes everything still pending, 11 included
    knownReply = () => Promise.resolve(ok({ data: { saved: true, sense_ids: [] } }));
    document.getElementById('psKnow').click();
    await flush();
    expect(knownCalls()).toHaveLength(2);
    expect(knownCalls()[1].body.sense_ids).toContain(11);
  });

  it('a send the server reports as not saved stays pending', async () => {
    knownReply = () => Promise.resolve(ok({ data: { saved: false, sense_ids: [] } }));
    await boot();
    openWord(11).click();
    await startPrime();
    expect(knownCalls()).toHaveLength(1);
    expect(warn).toHaveBeenCalled();
  });

  it('drills only as many words as the daily session asked for (ADR-093)', async () => {
    window.happyDOM.setURL('http://localhost/test/cats/prestudy?words=1&return=session');
    await boot();
    await startPrime();
    expect(header()).toEqual({ words: 1, items: 5 });
  });

  it('the unknown-share snapshot behind the plan mode does not move', async () => {
    await boot();
    const before = document.getElementById('psChips').textContent;
    openWord(11).click();
    openWord(12).click();
    // chips show the snapshot taken at open (2 of 3 unknown), not a recomputed share
    expect(document.getElementById('psChips').textContent).toContain(
      'prestudy.unknown_share|{"pct":67}'
    );
    expect(before).toContain('prestudy.unknown_share|{"pct":67}');
  });
});
