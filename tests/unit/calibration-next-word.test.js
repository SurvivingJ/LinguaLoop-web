/**
 * static/js/pages/calibration.js — a new word's options start clear. Answering adds `answered`
 * to the options box (CSS dims the unmarked options to half opacity); the next word must not
 * inherit it.
 */

import { describe, it, expect, afterEach, vi } from 'vitest';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

const root = join(dirname(fileURLToPath(import.meta.url)), '..', '..');
const TEMPLATE = readFileSync(join(root, 'templates/calibration.html'), 'utf8');
const SCRIPT = readFileSync(join(root, 'static/js/pages/calibration.js'), 'utf8');

function markup() {
  const content = TEMPLATE.split('{% block content %}')[1].split('{% endblock %}')[0];
  return content
    .replace(/\{#[\s\S]*?#\}/g, '')
    .replace(/\{%[\s\S]*?%\}/g, '')
    .replace(/\{\{[\s\S]*?\}\}/g, '#');
}

const item = (id, lemma) => ({
  response_id: id,
  lemma,
  mode: 'definition',
  options: [0, 1, 2, 3].map((position) => ({ position, definition: `${lemma} ${position}` })),
});

const respond = (body) => ({ ok: true, status: 200, json: async () => body });

const flush = async () => {
  for (let i = 0; i < 12; i++) await new Promise((r) => setTimeout(r, 0));
};

afterEach(() => {
  delete window.authFetch;
  delete window.LinguaI18n;
  delete window.escapeHtml;
  document.body.innerHTML = '';
});

describe('calibration: the word after an answered one', () => {
  it('starts with every option clear and clickable', async () => {
    document.body.innerHTML = '<b id="calAnswered"></b><b id="calAccuracy"></b>' + markup();
    localStorage.clear();
    localStorage.setItem('selectedLanguageId', '3');
    window.LinguaI18n = { t: (key) => key, currentLanguage: () => 'en' };
    window.escapeHtml = window.LinguaUtils.escapeHtml;
    window.authFetch = vi.fn(async (url) => {
      if (url === '/api/calibration/start') return respond({ session_id: 's1' });
      if (url.startsWith('/api/calibration/next'))
        return respond({ items: [item(1, 'first'), item(2, 'second')] });
      return respond({ is_correct: false, correct_position: 1, answered: 1, correct: 0 });
    });
    window.eval(SCRIPT);
    await flush();

    const box = document.getElementById('calOptions');
    box.querySelector('.cal-option').click();
    await flush();
    expect(box.classList.contains('answered')).toBe(true);

    document.getElementById('calNextBtn').click();
    await flush();
    expect(document.getElementById('calPrompt').textContent).toBe('second');
    expect(box.classList.contains('answered')).toBe(false);
    expect(box.querySelectorAll('.cal-option:disabled')).toHaveLength(0);
  });
});
