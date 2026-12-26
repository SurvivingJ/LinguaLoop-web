/**
 * static/js/session/players/flashcards.js — the next card shows as soon as a
 * rating is given; review POSTs are queued (in order, retried) and all sent
 * before the block completes.
 */

import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import { mount, prefetch } from '../../static/js/session/players/flashcards.js';

const flush = () => new Promise((r) => setTimeout(r, 0));

const CARDS = [
  { card_id: 'c1', lemma: '木', definition: 'tree' },
  { card_id: 'c2', lemma: '水', definition: 'water' },
];

let reviewImpl;
let reviews;
let dueCalls;

beforeEach(() => {
  reviews = [];
  dueCalls = 0;
  reviewImpl = async () => ({ ok: true });
  window.authFetch = vi.fn(async (url, opts) => {
    if (url.startsWith('/api/flashcards/due')) {
      dueCalls++;
      return { ok: true, json: async () => ({ data: { cards: CARDS } }) };
    }
    reviews.push(JSON.parse(opts.body));
    return reviewImpl(url, opts);
  });
  window.showToast = vi.fn();
});

afterEach(() => {
  delete window.authFetch;
  delete window.showToast;
  document.body.innerHTML = '';
  vi.useRealTimers();
  vi.restoreAllMocks();
});

async function setup(item = { kind: 'flashcards', cards: 15 }) {
  const c = document.createElement('div');
  document.body.appendChild(c);
  const ctx = { item, languageId: 2, onComplete: vi.fn(), onSkip: vi.fn() };
  mount(c, ctx);
  await flush();
  await flush();
  const rate = (value) => {
    c.querySelector('[data-fc-reveal]').click();
    c.querySelector(`[data-fc-rating="${value}"]`).click();
  };
  return { c, ctx, rate };
}

describe('flashcards player: loading', () => {
  it("asks for the block's own cards only, prefetched or not", async () => {
    await setup({ kind: 'flashcards', cards: 10 });
    expect(window.authFetch).toHaveBeenCalledWith('/api/flashcards/due?language_id=2&limit=10');
    window.authFetch.mockClear();
    await prefetch({ kind: 'flashcards', cards: 10 }, { languageId: 2, current: null });
    expect(window.authFetch).toHaveBeenCalledWith('/api/flashcards/due?language_id=2&limit=10');
  });
});

describe('flashcards player: unavailable state', () => {
  it('links "Open page" to the working /flashcards route', async () => {
    window.authFetch = vi.fn(async () => ({ ok: false, status: 500, json: async () => ({}) }));
    const { c } = await setup();
    const link = c.querySelector('a.ld-btn--ghost');
    expect(link).not.toBeNull();
    expect(link.getAttribute('href')).toBe('/flashcards');
  });
});

describe('flashcards player', () => {
  it('shows the next card before the review POST returns', async () => {
    let release;
    reviewImpl = () => new Promise((r) => (release = () => r({ ok: true })));
    const { c, ctx, rate } = await setup();
    expect(c.querySelector('h2').textContent).toBe('木');
    rate(3);
    // Synchronously on the next card, with the POST still pending.
    expect(c.querySelector('h2').textContent).toBe('水');
    await flush();
    expect(reviews).toEqual([{ card_id: 'c1', rating: 3 }]);
    expect(ctx.onComplete).not.toHaveBeenCalled();
    release();
    await flush();
  });

  it('flushes every review, in order, before completing the block', async () => {
    const releases = [];
    reviewImpl = () => new Promise((r) => releases.push(() => r({ ok: true })));
    const { ctx, rate } = await setup();
    rate(3);
    rate(1);
    await flush();
    // Last card rated, but the block is not complete until the saves land.
    expect(ctx.onComplete).not.toHaveBeenCalled();
    expect(reviews).toHaveLength(1);
    releases[0]();
    await flush();
    expect(reviews.map((r) => r.card_id)).toEqual(['c1', 'c2']);
    expect(ctx.onComplete).not.toHaveBeenCalled();
    releases[1]();
    await flush();
    expect(ctx.onComplete).toHaveBeenCalledWith({ reviewed: 2 });
  });

  it('retries a failed review and still completes, reporting the loss', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {});
    const { ctx, rate } = await setup();
    vi.useFakeTimers();
    let attempts = 0;
    reviewImpl = async (url, opts) => {
      const body = JSON.parse(opts.body);
      if (body.card_id === 'c1') {
        attempts++;
        return { ok: false, status: 500 };
      }
      return { ok: true };
    };
    rate(3);
    rate(4);
    await vi.advanceTimersByTimeAsync(5000);
    expect(attempts).toBe(3);
    expect(window.showToast).toHaveBeenCalledTimes(1);
    expect(ctx.onComplete).toHaveBeenCalledWith({ reviewed: 1 });
  });

  it('shows when each rating brings the card back, from its own schedule', async () => {
    window.authFetch = vi.fn(async () => ({
      ok: true,
      json: async () => ({
        data: { cards: [{ ...CARDS[0], next_days: [1, 15, 29, 67] }, CARDS[1]] },
      }),
    }));
    const { c } = await setup();
    const gaps = () => [...c.querySelectorAll('.fc-rate small')].map((n) => n.textContent);
    c.querySelector('[data-fc-reveal]').click();
    expect(gaps()).toEqual(['1 day', '15 days', '29 days', '67 days']);
    c.querySelector('[data-fc-rating="3"]').click();
    c.querySelector('[data-fc-reveal]').click();
    // No schedule from the server: no made-up times.
    expect(gaps()).toEqual(['', '', '', '']);
  });

  it('uses a prefetched due list instead of loading again', async () => {
    const item = {
      kind: 'flashcards',
      cards: 1,
      prefetch: Promise.resolve({ ok: true, data: { data: { cards: CARDS } } }),
    };
    const { c } = await setup(item);
    expect(dueCalls).toBe(0);
    expect('prefetch' in item).toBe(false);
    expect(c.querySelector('p').textContent).toContain('1 of 1');
  });

  it('an empty deck completes the block', async () => {
    window.authFetch = vi.fn(async () => ({
      ok: true,
      json: async () => ({ data: { cards: [] } }),
    }));
    const { ctx } = await setup();
    expect(ctx.onComplete).toHaveBeenCalledWith({ reviewed: 0 });
  });
});

describe('flashcards player: what the two sides show', () => {
  const shown = async (card) => {
    CARDS.splice(0, 2, card);
    const { c } = await setup();
    const back = c.querySelector('#fcBack');
    return {
      front: c.querySelector('[data-fc-card]').textContent.replace(back.textContent, ''),
      back,
    };
  };
  let kept;
  beforeEach(() => (kept = CARDS.slice()));
  afterEach(() => CARDS.splice(0, CARDS.length, ...kept));

  it('keeps the reading for the back, with the recording', async () => {
    const play = vi.fn(() => Promise.resolve());
    const urls = [];
    vi.stubGlobal('Audio', function (url) {
      urls.push(url);
      this.play = play;
    });
    const { front, back } = await shown({
      card_id: 'c1',
      lemma: '木',
      pronunciation: 'mù',
      definition: 'tree',
      audio_url: '/mu.mp3',
    });
    expect(front).toContain('木');
    expect(front).not.toContain('mù');
    expect(back.textContent).toContain('mù');
    back.querySelector('[data-fc-audio]').click();
    expect(urls).toEqual(['/mu.mp3']);
    expect(play).toHaveBeenCalledOnce();
    vi.unstubAllGlobals();
  });

  it('has no listen button without a recording', async () => {
    const { back } = await shown({ card_id: 'c1', lemma: '木', definition: 'tree' });
    expect(back.querySelector('[data-fc-audio]')).toBeNull();
  });

  it('labels a definition that is not translated', async () => {
    const { back } = await shown({
      card_id: 'c1',
      lemma: '环境',
      definition: '周围的自然条件',
      definition_untranslated: true,
      main_gloss: 'environment',
    });
    expect(back.textContent).toContain('Main meaning: environment');
    expect(back.textContent).toContain('not translated yet');
    expect(back.querySelector('.fc-player__def').textContent).not.toContain('周围');
  });
});
