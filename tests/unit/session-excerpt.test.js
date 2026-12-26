/** The part of a passage a tone / pitch-accent attempt covers (static/js/session/excerpt.js). */
import { describe, it, expect } from 'vitest';
import { pickExcerpt } from '../../static/js/session/excerpt.js';

const tokens = (text) => [...text];
const opts = (start = 0) => ({
  textOf: (c) => c,
  isPlayable: (c) => /\p{Script=Han}/u.test(c),
  perMinute: 30,
  start,
});
const pick = (text, start) => {
  const t = tokens(text);
  const { from, to, next } = pickExcerpt(t, opts(start));
  const out = t.slice(from, to).join('');
  return { out, n: t.slice(from, to).filter(opts().isPlayable).length, from, to, next };
};
const sentence = (n, end = '。') => '字'.repeat(n) + end;

describe('pickExcerpt', () => {
  it('takes a passage of up to 150 characters whole', () => {
    expect(pick(sentence(75).repeat(2))).toMatchObject({ n: 150, from: 0, next: 0 });
  });

  it('ends at a sentence, with its closing quote', () => {
    const r = pick((sentence(49) + '“' + sentence(10) + '”').repeat(8));
    expect(r.n).toBeGreaterThanOrEqual(100);
    expect(r.n).toBeLessThanOrEqual(150);
    expect(r.out.endsWith('。') || r.out.endsWith('。”')).toBe(true);
    expect(r.out.split('“').length).toBe(r.out.split('”').length);
  });

  it('cuts a sentence that is too long at its commas', () => {
    const r = pick(sentence(40, '，').repeat(9) + sentence(40));
    expect(r.n).toBe(120);
    expect(r.out.endsWith('，')).toBe(true);
  });

  it('goes on where the last one ended, fills up at the end, then starts over', () => {
    const text = sentence(50).repeat(7);
    const starts = [];
    const seen = new Set();
    let start = 0;
    do {
      const r = pick(text, start);
      starts.push(r.from);
      expect(r.n).toBe(150);
      for (let i = r.from; i < r.to; i++) seen.add(i);
      start = r.next;
    } while (start);
    expect(starts).toEqual([0, 153, 204]);
    expect(seen.size).toBe(text.length);
  });

  it('gives a usable range for text without any sentence end', () => {
    expect(pick('字'.repeat(400)).n).toBe(400);
  });
});
