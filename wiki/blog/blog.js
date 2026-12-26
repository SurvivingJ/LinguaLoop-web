// Small helpers shared by every interactive figure on the blog. No libraries.
const Blog = (() => {
  const el = (html) => { const t = document.createElement('template'); t.innerHTML = html.trim(); return t.content.firstChild; };
  const clamp = (x, a, b) => Math.min(b, Math.max(a, x));
  const pct = (x, d = 0) => (x * 100).toFixed(d) + '%';
  const labs = {};

  // controls: {k,label,min,max,step,v,f} is a slider; {k,label,opts:[[value,text]],v} is a set of buttons
  function lab(id, controls, body, draw) {
    labs[id] = (host) => {
      const v = {}, box = el('<div class="ctl"></div>'), out = el('<div class="out"></div>');
      out.innerHTML = body;
      const run = () => draw(v, out, run);
      for (const c of controls) {
        v[c.k] = c.v;
        if (c.opts) {
          const f = el(`<fieldset><legend>${c.label}</legend><div class="seg"></div></fieldset>`);
          c.opts.forEach(([val, text]) => {
            const b = el(`<button type="button" aria-pressed="${val === c.v}">${text}</button>`);
            b.onclick = () => { v[c.k] = val; f.querySelectorAll('button').forEach((x) => x.setAttribute('aria-pressed', x === b)); run(); };
            f.lastChild.append(b);
          });
          box.append(f);
        } else {
          const f = c.f || String, i = `${id}-${c.k}`;
          const l = el(`<label for="${i}"><span>${c.label}<output>${f(c.v)}</output></span><input type="range" id="${i}" min="${c.min}" max="${c.max}" step="${c.step || 1}" value="${c.v}"></label>`);
          l.querySelector('input').oninput = (e) => { v[c.k] = +e.target.value; l.querySelector('output').textContent = f(v[c.k]); run(); };
          box.append(l);
        }
      }
      if (controls.length) host.append(box);
      host.append(out);
      run();
    };
  }
  const start = () => {
    document.querySelectorAll('table.stack').forEach((t) => { const h = [...t.rows[0].cells].map((c) => c.textContent); t.querySelectorAll('tbody tr').forEach((r) => [...r.cells].forEach((c, i) => { c.dataset.l ||= h[i]; })); });
    for (const id in labs) { const h = document.getElementById(id); if (h) labs[id](h); }
  };

  const nums = (list) => `<div class="nums">${list.map(([n, t, c]) => `<div class="${c || ''}"><b>${n}</b>${t}</div>`).join('')}</div>`;
  const bars = (list, max = 1) => `<div class="bars">${list.map((r) => `<div title="${r.name.replace(/<[^>]+>/g, ' ').trim()}: ${r.text}"><span>${r.name}</span><div class="t"><i style="width:${clamp(r.v / max, 0, 1) * 100}%;${r.c ? `background:var(--${r.c})` : ''}"></i>${r.mark == null ? '' : `<u style="left:${(r.mark / max) * 100}%"></u>`}</div><b>${r.text}</b></div>`).join('')}</div>`;

  // plot(host, {x:[a,b], y:[a,b], xt:[ticks], yt:[ticks], xf, yf, xl, series:[{name,c,p:[[x,y]],step}], dot:[x,y], vline, hline:[y,text], h})
  function plot(host, spec) {
    host._spec = spec;
    if (!host._svg) {
      host.innerHTML = '<div class="leg"></div><svg class="plot" role="img"></svg><div class="tip"></div>';
      host._svg = host.querySelector('svg');
      host._ro = new ResizeObserver(() => paint(host)); host._ro.observe(host);
      const move = (e) => {
        const s = host._spec, g = host._g; if (!g) return;
        const r = host._svg.getBoundingClientRect(), x = clamp(g.ix(e.clientX - r.left), s.x[0], s.x[1]);
        const near = (p) => p.reduce((a, b) => (Math.abs(b[0] - x) < Math.abs(a[0] - x) ? b : a));
        host.querySelector('.cross')?.setAttribute('d', `M${g.X(x)} ${g.top}V${g.bot}`);
        host.querySelector('.tip').textContent = `${(s.xf || String)(near(s.series[0].p)[0])}: ` + s.series.filter((q) => q.p.length).map((q) => `${q.name} ${(s.yf || String)(near(q.p)[1])}`).join(' · ');
      };
      host._svg.addEventListener('pointermove', move); host._svg.addEventListener('pointerdown', move);
    }
    paint(host);
  }
  function paint(host) {
    const s = host._spec, W = host.clientWidth; if (!W) return;
    const H = s.h || 280, L = 46, R = 14, T = 12, B = 44;
    const X = (x) => L + ((x - s.x[0]) / (s.x[1] - s.x[0])) * (W - L - R), Y = (y) => H - B - ((y - s.y[0]) / (s.y[1] - s.y[0])) * (H - T - B);
    host._g = { X, ix: (px) => s.x[0] + ((px - L) / (W - L - R)) * (s.x[1] - s.x[0]), top: T, bot: H - B };
    const xf = s.xf || String, yf = s.yf || String;
    const xt = W < 420 && s.xt.length > 5 ? s.xt.filter((_, i) => i % 2 === 0) : s.xt;
    let o = s.yt.map((t) => `<path d="M${L} ${Y(t)}H${W - R}" stroke="var(--line)"/><text x="${L - 8}" y="${Y(t) + 4}" text-anchor="end">${yf(t)}</text>`).join('');
    o += xt.map((t, i) => `<text x="${X(t)}" y="${H - B + 19}" text-anchor="${s.xtf && i === xt.length - 1 ? 'end' : 'middle'}">${(s.xtf || xf)(t)}</text>`).join('');
    o += `<text x="${(L + W - R) / 2}" y="${H - 5}" text-anchor="middle">${s.xl || ''}</text>`;
    if (s.hline) o += `<path d="M${L} ${Y(s.hline[0])}H${W - R}" stroke="var(--ink)" stroke-dasharray="5 4"/><text class="tx halo" x="${W - R}" y="${Y(s.hline[0]) - 6}" text-anchor="end">${s.hline[1]}</text>`;
    if (s.vline) o += `<path d="M${X(s.vline[0])} ${T}V${H - B}" stroke="var(--ink)" stroke-dasharray="5 4"/><text class="tx" x="${X(s.vline[0]) + 6}" y="${T + 12}">${s.vline[1]}</text>`;
    s.series.forEach((q) => {
      if (!q.p.length) return;
      const d = q.p.map(([x, y], i) => (i ? (q.step ? `H${X(x)}V${Y(clamp(y, ...s.y))}` : `L${X(x)} ${Y(clamp(y, ...s.y))}`) : `M${X(x)} ${Y(clamp(y, ...s.y))}`)).join('');
      o += `<path d="${d}" fill="none" stroke="var(--${q.c})" stroke-width="2.5" stroke-linejoin="round"/>`;
      if (q.dots) o += q.p.map(([x, y]) => `<circle cx="${X(x)}" cy="${Y(clamp(y, ...s.y))}" r="4.5" fill="var(--${q.c})" stroke="var(--surface)" stroke-width="2"/>`).join('');
    });
    if (s.dot) o += `<circle cx="${X(s.dot[0])}" cy="${Y(s.dot[1])}" r="8" fill="var(--c1)" stroke="var(--surface)" stroke-width="3"/>`;
    o += '<path class="cross" stroke="var(--ink2)" d=""/>';
    host._svg.setAttribute('height', H); host._svg.setAttribute('viewBox', `0 0 ${W} ${H}`); host._svg.setAttribute('aria-label', s.alt || s.xl || 'chart');
    host._svg.innerHTML = o;
    host.querySelector('.leg').innerHTML = s.series.length > 1 ? s.series.map((q) => `<span><i style="background:var(--${q.c})"></i>${q.name}</span>`).join('') : '';
  }
  // Repeatable random numbers, so a figure shows the same thing for the same settings
  function rng(seed) { let a = seed >>> 0; return () => { a = (a + 0x6d2b79f5) | 0; let t = Math.imul(a ^ (a >>> 15), 1 | a); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; }; }
  const range = (a, b, n) => Array.from({ length: n + 1 }, (_, i) => a + ((b - a) * i) / n);
  return { el, clamp, pct, lab, start, nums, bars, plot, rng, range };
})();
