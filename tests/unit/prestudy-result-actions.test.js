/**
 * Result-screen prestudy actions (static/js/prestudy/prestudy-links.js
 * renderResultActions): Produce is offered only when it can succeed.
 * E2E finding 2026-11-16: "Translate a passage from this test" was offered on
 * tests with no usable reference window, and Produce then answered 422 NO_WINDOW.
 */

import { describe, it, expect, beforeAll, beforeEach, vi } from 'vitest';

let L;
beforeAll(async () => {
  await import('../../static/js/prestudy/prestudy-links.js');
  L = window.LinguaPrestudyLinks;
});

beforeEach(() => {
  sessionStorage.clear();
  document.body.innerHTML = '<div id="c"></div>';
  delete window.authFetch;
});

const box = () => document.getElementById('c');
const links = () => Array.from(box().querySelectorAll('a')).map((a) => a.textContent);
const PRODUCE = 'Translate a passage from this test (about 5 min)';
const FOLLOWUP = 'Review the words you missed (about 2 min)';

describe('renderResultActions', () => {
  it('offers the follow-up whenever answers were wrong', () => {
    L.renderResultActions(box(), { slug: 's', type: 'reading', wrong: 2, produceAvailable: false });
    expect(links()).toEqual([FOLLOWUP]);
  });

  it('offers Produce after a clean prestudied attempt only when it is available', () => {
    L.renderResultActions(box(), {
      slug: 's',
      type: 'reading',
      wrong: 0,
      prestudied: true,
      produceAvailable: true,
    });
    expect(links()).toEqual([PRODUCE]);
    document.body.innerHTML = '<div id="c"></div>';
    const el = L.renderResultActions(box(), {
      slug: 's',
      type: 'reading',
      wrong: 0,
      prestudied: true,
      produceAvailable: false,
    });
    expect(links()).toEqual([]);
    // the half-weight note still shows
    expect(el.textContent).toContain('half weight');
  });

  it('uses the value the submit response carried, without a request (TASK-992)', () => {
    window.authFetch = vi.fn();
    L.renderResultActions(box(), {
      slug: 's',
      type: 'reading',
      wrong: 0,
      prestudied: true,
      produceAvailable: true,
    });
    expect(links()).toEqual([PRODUCE]);
    expect(window.authFetch).not.toHaveBeenCalled();
  });

  it('ignores a flag an earlier page left, so a changed language cannot mislead (TASK-995)', async () => {
    sessionStorage.setItem('prestudy_produce_ok:s', JSON.stringify({ ok: true, at: Date.now() }));
    window.authFetch = vi.fn(async () => ({
      ok: true,
      json: async () => ({ produce_available: false }),
    }));
    const el = L.renderResultActions(box(), {
      slug: 's',
      type: 'reading',
      wrong: 0,
      prestudied: true,
    });
    await el.ready;
    expect(window.authFetch).toHaveBeenCalledTimes(1);
    expect(links()).toEqual([]);
  });

  it('asks the server once when nothing is known', async () => {
    window.authFetch = vi.fn(async () => ({
      ok: true,
      json: async () => ({ status: 'success', produce_available: true }),
    }));
    const el = L.renderResultActions(box(), {
      slug: 'a b',
      type: 'listening',
      wrong: 0,
      prestudied: true,
    });
    expect(links()).toEqual([]);
    await el.ready;
    expect(window.authFetch).toHaveBeenCalledWith('/api/tests/a%20b/prestudy/produce-available');
    expect(links()).toEqual([PRODUCE]);
  });

  it('shows nothing when the server says no or fails', async () => {
    window.authFetch = vi.fn(async () => ({ ok: false, json: async () => ({}) }));
    const el = L.renderResultActions(box(), {
      slug: 's',
      type: 'reading',
      wrong: 0,
      prestudied: true,
    });
    await el.ready;
    expect(links()).toEqual([]);
  });
});
