/**
 * pages/root-garden.js (ADR-081): families from the API payload, the branch
 * layout, and one blossom per word on the drawn tree.
 */
import { describe, it, expect, beforeAll } from 'vitest';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

const root = join(dirname(fileURLToPath(import.meta.url)), '..', '..');
const SRC = readFileSync(join(root, 'static/js/pages/root-garden.js'), 'utf8');

const PAYLOAD = {
  supported: true,
  words: [
    { id: 1, w: '海', rd: 'うみ', d: 'sea', st: 'K', p: 96 },
    { id: 3, w: '河', rd: 'かわ', d: 'river', st: 'E', p: 20 },
    { id: 2, w: 'お茶', rd: 'おちゃ', d: 'tea', st: 'L', p: 50 },
    { id: 4, w: 'たべる', rd: '', d: 'to eat', st: 'U', p: 5 },
  ],
  roots: [
    { main: '水', alt: '氵', gloss: 'water', words: [1, 0] },
    { main: '艸', alt: '艹', gloss: 'grass', words: [2] },
  ],
  rootless: 1,
};

let RG;
beforeAll(() => {
  window.__ldRootGardenNoInit = true;
  (0, eval)(SRC);
  RG = window.LinguaRootGarden;
});

describe('root garden', () => {
  it('builds families, most in bloom first, and leaves rootless words off', () => {
    const D = RG.build(PAYLOAD);
    expect(D.fams.map((f) => f.main)).toEqual(['水', '艸']);
    expect(D.fams[0].words.map((w) => w.w)).toEqual(['海', '河']);
    expect(D.words.map((w) => w.w)).toEqual(['海', '河', 'お茶']);
    expect(D.words[0].fams[0].g).toBe('water');
    expect(D.rootless).toBe(1);
  });

  it('alternates branches up the trunk', () => {
    const D = RG.build(PAYLOAD);
    const L = RG.layout(D.fams);
    expect(L.items.map((o) => o.side)).toEqual([-1, 1]);
    expect(L.H).toBeGreaterThan(L.G);
    for (const o of L.items) expect(o.cy).toBeLessThan(L.G);
  });

  it('draws one blossom per word and one sign per root', () => {
    const D = RG.build(PAYLOAD);
    const svg = RG.treeSVG(D, 2, 0, { cj: 'gt-ja', flower: 'cherry blossom', code: 'ja' });
    const host = document.createElement('div');
    host.innerHTML = svg;
    expect(host.querySelectorAll('.bl')).toHaveLength(3);
    expect(host.querySelectorAll('.plq')).toHaveLength(2);
    expect(svg).toContain('cherry blossom');
    expect(svg).not.toContain('<script');
  });

  it('every stage has its own flower', () => {
    const shapes = new Set('KPLEU'.split('').map((st) => RG.flower(st, 9)));
    expect(shapes.size).toBe(5);
  });
});
