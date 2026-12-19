/**
 * js/seals (ADR-081): the seal art per language, the month grid, the press
 * that happens once per seal, and the month-end picture.
 */
import { describe, it, expect, beforeEach } from 'vitest';

window.__ldSealCalendarNoInit = true;
const art = await import('../../static/js/seals/seal-art.js');
const cal = await import('../../static/js/seals/seal-calendar.js');

const DEC = {
  month: '2026-12',
  today: '2026-12-19',
  days_in_month: 31,
  first_weekday: 1,
  complete: false,
  days: [
    { date: '2026-12-16', kind: 'full', word: 'お茶', glyph: '茶', how: 'learnt' },
    { date: '2026-12-19', kind: 'part', word: null, glyph: null, how: null },
  ],
};

beforeEach(() => localStorage.clear());

describe('seal art', () => {
  it('gives every language a style', () => {
    expect(art.sealStyle('zh')).toBe('zh');
    expect(art.sealStyle('ja')).toBe('ja');
    expect(art.sealStyle('es')).toBe('es');
    expect(art.sealStyle('it')).toBe('es');
    expect(art.sealStyle('de')).toBe('de');
    expect(art.sealStyle('en')).toBe('de');
  });

  it('draws a full and a part seal for each style', () => {
    for (const style of ['zh', 'ja', 'es', 'de']) {
      for (const kind of ['full', 'part']) {
        const svg = art.sealSvg(style, kind, '茶');
        expect(svg.startsWith('<svg viewBox="0 0 100 100"')).toBe(true);
        expect(svg).toContain('茶');
        expect(art.SEAL_INFO[style][kind]).toHaveLength(2);
      }
    }
    expect(art.sealSvg('zh', 'full', '<b>')).not.toContain('<b>');
  });
});

describe('month grid', () => {
  it('lays out blanks, seals and today', () => {
    const lang = { glyph: '日', name: 'Japanese' };
    const host = document.createElement('div');
    host.innerHTML = cal.gridHTML(DEC, { style: 'ja', lang });
    expect(host.querySelectorAll('.seal-grid__h')).toHaveLength(7);
    expect(host.querySelectorAll('.is-empty')).toHaveLength(1); // 1 Dec 2026 is a Tuesday
    const seals = host.querySelectorAll('.has-seal');
    expect(seals).toHaveLength(2);
    expect(seals[0].classList.contains('is-full')).toBe(true);
    expect(seals[0].textContent).toContain('茶');
    expect(seals[1].classList.contains('is-today')).toBe(true);
    expect(seals[1].textContent).toContain('日'); // no word that day: the language's glyph
  });

  it('a past month marks no today', () => {
    const host = document.createElement('div');
    host.innerHTML = cal.gridHTML(DEC, { style: 'zh', lang: null, past: true });
    expect(host.querySelector('.is-today')).toBeNull();
  });
});

describe('press, sound and scroll', () => {
  it('presses a seal once, and again when it turns full', () => {
    const part = { date: '2026-12-19', kind: 'part' };
    expect(cal.takeNewPress('ja', part)).toBe(true);
    expect(cal.takeNewPress('ja', part)).toBe(false);
    expect(cal.takeNewPress('ja', { date: '2026-12-19', kind: 'full' })).toBe(true);
    expect(cal.takeNewPress('ja', { date: '2026-12-19', kind: 'full' })).toBe(false);
    expect(cal.takeNewPress('zh', part)).toBe(true); // per language
    expect(cal.takeNewPress('ja', null)).toBe(false);
  });

  it('the sound switch is remembered', () => {
    expect(cal.soundOn()).toBe(true);
    cal.setSound(false);
    expect(cal.soundOn()).toBe(false);
    cal.setSound(true);
    expect(cal.soundOn()).toBe(true);
  });

  it('steps back a month across the year', () => {
    expect(cal.monthBefore('2027-01')).toBe('2026-12');
    expect(cal.monthBefore('2026-12')).toBe('2026-11');
  });

  it('draws the month-end picture as one SVG', () => {
    const svg = cal.scrollPictureSVG(DEC, { style: 'zh', lang: null, title: 'December 2026' });
    expect(svg.startsWith('<svg xmlns="http://www.w3.org/2000/svg"')).toBe(true);
    expect(svg).toContain('December 2026');
    expect(svg).toContain('ldsLeaf');
  });
});
