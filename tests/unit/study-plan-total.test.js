/**
 * The study plan page's "Total across languages" adds every plan the learner has,
 * also of languages whose tab was not opened.
 */
import { describe, it, expect, vi } from 'vitest';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

const root = process.cwd();
const source = readFileSync(join(root, 'static/js/pages/study-plan.js'), 'utf8');

// The page is a closed <script>: run its own updateTotalTally on a given state.
const body = source.match(/ {2}function updateTotalTally\(\) \{[\s\S]*?\n {2}\}\n/)[0];
const total = (state) => {
  document.body.innerHTML = '<span id="totalTally"></span>';
  const T = vi.fn((key, p) => `${key}:${p.minutes}`);
  new Function('state', 'T', `${body}; updateTotalTally();`)(state, T);
  return document.getElementById('totalTally');
};

describe('total across languages', () => {
  it('counts plans whose tab was never opened', () => {
    const el = total({
      dailyMinutesByLang: { 1: 30, 3: 45 },
      plansByLang: { 1: { plan: { daily_minutes: 30 } } },
    });
    expect(el.textContent).toBe('study_plan.total_tally:75');
    expect(el.classList.contains('warn')).toBe(false);
  });

  it('uses the plan just saved on the page over the figure read at load', () => {
    const el = total({
      dailyMinutesByLang: { 1: 30, 3: 45 },
      plansByLang: { 1: { plan: { daily_minutes: 60 } }, 2: { plan: null } },
    });
    expect(el.textContent).toBe('study_plan.total_tally:105');
    expect(el.classList.contains('warn')).toBe(true);
  });
});
