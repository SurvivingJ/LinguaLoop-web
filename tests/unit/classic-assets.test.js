/**
 * static/js/session/classic_assets.js — the session's classic scripts
 * (prestudy graders, exercise renderers, repair sheet) load on first use,
 * not on every /session visit.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest';

async function freshLoader() {
  vi.resetModules();
  return import('../../static/js/session/classic_assets.js');
}

function setUrls(urls) {
  document.head.innerHTML =
    '<script type="application/json" id="session-asset-urls">' +
    JSON.stringify(urls) +
    '</script>';
}

describe('ensureClassicAsset', () => {
  beforeEach(() => {
    document.head.innerHTML = '';
    delete window.LinguaPrestudy;
    delete window.DTRepairSheet;
  });

  it('resolves without loading when no URLs are configured (tests, other pages)', async () => {
    const { ensureClassicAsset } = await freshLoader();
    await ensureClassicAsset('prestudy');
    expect(document.head.querySelector('script[src]')).toBeNull();
  });

  it('loads the script once, then reuses the global', async () => {
    setUrls({ prestudy: '/static/js/prestudy/prestudy.js?v=abc' });
    const { ensureClassicAsset } = await freshLoader();
    const first = ensureClassicAsset('prestudy');
    const second = ensureClassicAsset('prestudy');
    const tags = document.head.querySelectorAll('script[src]');
    expect(tags).toHaveLength(1);
    expect(tags[0].src).toContain('/static/js/prestudy/prestudy.js?v=abc');
    window.LinguaPrestudy = {};
    tags[0].dispatchEvent(new Event('load'));
    await Promise.all([first, second]);
    await ensureClassicAsset('prestudy');
    expect(document.head.querySelectorAll('script[src]')).toHaveLength(1);
  });

  it('loads the repair sheet stylesheet alongside its script', async () => {
    setUrls({
      dtRepairSheet: '/static/js/dt-repair-sheet.js?v=abc',
      dtRepairCss: '/static/css/dt-repair.css?v=def',
    });
    const { ensureClassicAsset } = await freshLoader();
    const pending = ensureClassicAsset('dtRepair');
    const script = document.head.querySelector('script[src]');
    const link = document.head.querySelector('link[rel="stylesheet"]');
    expect(script.src).toContain('dt-repair-sheet.js?v=abc');
    expect(link.href).toContain('dt-repair.css?v=def');
    window.DTRepairSheet = {};
    script.dispatchEvent(new Event('load'));
    link.dispatchEvent(new Event('load'));
    await pending;
  });

  it('resolves (never rejects) when the load fails, and allows a retry', async () => {
    setUrls({ prestudy: '/static/js/prestudy/prestudy.js?v=abc' });
    const { ensureClassicAsset } = await freshLoader();
    const pending = ensureClassicAsset('prestudy');
    document.head.querySelector('script[src]').dispatchEvent(new Event('error'));
    await pending; // callers degrade, as with a failed deferred script
    const retry = ensureClassicAsset('prestudy');
    expect(document.head.querySelectorAll('script[src]')).toHaveLength(2);
    window.LinguaPrestudy = {};
    document.head.querySelectorAll('script[src]')[1].dispatchEvent(new Event('load'));
    await retry;
  });
});
