/**
 * static/js/session/controller.js — with no study plan the server answers 409
 * STUDY_PLAN_REQUIRED, and the session page sends the learner to choose one.
 */

import { describe, it, expect, afterEach, vi } from 'vitest';

const flush = () => new Promise((r) => setTimeout(r, 0));
const realLocation = window.location;

async function boot({ search = '', status, errorCode }) {
  vi.resetModules();
  document.body.innerHTML = `
    <div id="sessionLoading"></div>
    <div id="sessionError" class="d-none"><span id="sessionErrorMsg"></span><button id="sessionErrorRetry"></button></div>`;
  localStorage.setItem('selectedLanguageId', '2');
  const replace = vi.fn();
  delete window.location;
  window.location = { search, replace, href: '' };
  window.authFetch = vi.fn(async () => ({
    ok: false,
    status,
    json: async () => ({ status: 'error', error_code: errorCode }),
  }));
  await import('../../static/js/session/controller.js');
  document.dispatchEvent(new Event('DOMContentLoaded'));
  for (let i = 0; i < 5; i++) await flush();
  return replace;
}

afterEach(() => {
  window.location = realLocation;
  delete window.authFetch;
  document.body.innerHTML = '';
});

const errorShown = () => !document.getElementById('sessionError').classList.contains('d-none');

describe('session with no study plan', () => {
  it('goes to the study plan page for this language', async () => {
    const replace = await boot({ status: 409, errorCode: 'STUDY_PLAN_REQUIRED' });
    expect(replace).toHaveBeenCalledWith('/study-plan?language_id=2&next=session');
    expect(errorShown()).toBe(false);
  });

  it('comes back to practice mode from practice mode', async () => {
    const replace = await boot({
      search: '?mode=practice',
      status: 409,
      errorCode: 'STUDY_PLAN_REQUIRED',
    });
    expect(replace).toHaveBeenCalledWith('/study-plan?language_id=2&next=practice');
  });

  it('shows the error card for any other failure', async () => {
    const replace = await boot({ status: 500, errorCode: 'SERVER_ERROR' });
    expect(replace).not.toHaveBeenCalled();
    expect(errorShown()).toBe(true);
  });
});
