// Light and dark. Follows the device until the reader picks one; loaded in <head> so a
// saved choice is there before the first paint. Storage may be blocked: then it lasts for the page.
(() => {
  const root = document.documentElement, KEY = 'notebook-theme';
  try { const saved = localStorage.getItem(KEY); if (saved === 'light' || saved === 'dark') root.dataset.theme = saved; } catch { /* no storage */ }
  const isDark = () => (root.dataset.theme ? root.dataset.theme === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches);
  const mount = () => {
    const box = document.createElement('div');
    box.className = 'theme'; box.setAttribute('role', 'group'); box.setAttribute('aria-label', 'Colours');
    box.innerHTML = '<button type="button" data-t="light">Light</button><button type="button" data-t="dark">Dark</button>';
    const mark = () => box.querySelectorAll('button').forEach((b) => b.setAttribute('aria-pressed', (b.dataset.t === 'dark') === isDark()));
    box.onclick = (e) => {
      const t = e.target.dataset.t; if (!t) return;
      root.dataset.theme = t; mark();
      try { localStorage.setItem(KEY, t); } catch { /* no storage */ }
    };
    matchMedia('(prefers-color-scheme: dark)').addEventListener('change', mark);
    new MutationObserver(mark).observe(root, { attributes: true, attributeFilter: ['data-theme'] });
    mark(); document.querySelector('header.top')?.append(box);
  };
  if (document.readyState === 'loading') addEventListener('DOMContentLoaded', mount); else mount();
})();
