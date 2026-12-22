// Interactive figures for the articles on the learning algorithms.
{
  const { lab, nums, bars, plot, clamp, pct, rng, range, el } = Blog;
  const signed = (x) => (x > 0 ? '+' : x < 0 ? '−' : '') + Math.abs(Math.round(x));
  const up = (x) => (x > 0.5 ? 'up' : x < -0.5 ? 'down' : '');

  // ---- Matching: dual ELO ------------------------------------------------
  const expect = (u, t) => 1 / (1 + 10 ** ((t - u) / 400));
  lab('elo-lab', [
    { k: 'u', label: 'Your rating', min: 800, max: 2000, step: 10, v: 1300 },
    { k: 't', label: 'Test rating', min: 800, max: 2000, step: 10, v: 1420 },
    { k: 's', label: 'Questions right, out of 5', min: 0, max: 5, v: 4 },
    { k: 'n', label: 'Times this test was taken before', min: 0, max: 80, v: 12 },
    { k: 'h', label: 'Help used', v: 'none', opts: [['none', 'None'], ['furi', 'Reading aids'], ['pre', 'Studied its words first']] },
  ], '<div class="a"></div><div class="p"></div>', (v, o) => {
    const e = expect(v.u, v.t), d = v.s / 5 - e, ku = v.h === 'none' ? 32 : 16, kt = (v.n < 20 ? 48 : v.n < 50 ? 24 : 16) * (v.h === 'pre' ? 0.5 : 1);
    o.querySelector('.a').innerHTML = nums([[pct(e), 'score the app expects'], [pct(v.s / 5), 'score you got'], [signed(ku * d), `you: ${Math.round(clamp(v.u + ku * d, 400, 3000))}`, up(ku * d)], [signed(-kt * d), `test: ${Math.round(clamp(v.t - kt * d, 400, 3000))}`, up(-kt * d)]]);
    plot(o.querySelector('.p'), { alt: 'Expected score against the gap between your rating and the test rating', x: [-800, 800], y: [0, 1], xt: [-800, -400, 0, 400, 800], yt: [0, 0.25, 0.5, 0.75, 1], xf: signed, yf: pct, xl: 'your rating minus the test’s rating', series: [{ name: 'expected score', c: 'c2', p: range(-800, 800, 80).map((x) => [x, expect(x, 0)]) }], dot: [clamp(v.u - v.t, -800, 800), v.s / 5] });
  });

  // ---- Word knowledge: Bayesian tracing ------------------------------------
  const SRC = { comp: ['Comprehension question', 0.1, 0.25, 0.02], word: ['Word quiz after a test', 0.05, 0.25, 0.05], recall: ['Recall exercise', 0.1, 0.1, 0.08], prod: ['Typed or built answer', 0.2, 0.05, 0.1] };
  const upd = (p, ok, [, s, g, t]) => { const q = ok ? (p * (1 - s)) / (p * (1 - s) + (1 - p) * g) : (p * s) / (p * s + (1 - p) * (1 - g)); return clamp(q + (1 - q) * t, 0.02, 0.98); };
  const STATUS = (p) => (p < 0.2 ? 'unknown' : p < 0.5 ? 'encountered' : p < 0.75 ? 'learning' : p < 0.9 ? 'probably known' : 'known');
  let hist = [['word', true], ['comp', true], ['recall', false], ['recall', true]];
  lab('bkt-lab', [
    { k: 'p', label: 'How common is the word?', v: 0.35, opts: [[0.85, 'Very common'], [0.35, 'Medium'], [0.05, 'Rare']] },
    { k: 'src', label: 'Next piece of evidence', v: 'recall', opts: Object.entries(SRC).map(([k, r]) => [k, r[0]]) },
    { k: 'd', label: 'Then days without seeing it', min: 0, max: 120, v: 30 },
  ], '<div class="seg"><button class="go" data-a="1">Answer right</button><button data-a="0">Answer wrong</button><button data-a="x">Start again</button></div><div class="a"></div><div class="p"></div>', (v, o, run) => {
    o.querySelectorAll('button').forEach((b) => { b.onclick = () => { hist = b.dataset.a === 'x' ? [] : [...hist, [v.src, b.dataset.a === '1']].slice(-14); run(); }; });
    const p = [v.p]; hist.forEach(([s, ok]) => p.push(upd(p.at(-1), ok, SRC[s])));
    const now = p.at(-1), half = 30 * (1 + 0.5 * Math.log(1 + hist.length)), fade = (d) => (d <= 1 ? now : 0.1 + (now - 0.1) * 0.5 ** (d / half)), after = fade(v.d);
    o.querySelector('.a').innerHTML = nums([[pct(now), `after ${hist.length} answers: ${STATUS(now)}`], [pct(after), `after ${v.d} quiet days: ${STATUS(after)}`], [Math.round(half), 'days for half of it to fade']]);
    const n = p.length - 1, W = Math.max(n, 1);
    plot(o.querySelector('.p'), { alt: 'Chance the word is known after each answer, then fading', x: [0, W * 2], y: [0, 1], xt: [0, W, W * 2], xtf: (x) => (x === 0 ? 'start' : x === W ? 'last answer' : '120 days later'), xf: (x) => (x <= W ? `answer ${Math.round(x)}` : `day ${Math.round(((x - W) / W) * 120)}`), yt: [0, 0.2, 0.5, 0.75, 0.9, 1], yf: pct, xl: '', hline: [0.9, 'counts as known'], vline: [W + (v.d / 120) * W, ''],
      series: [{ name: 'learning', c: 'c1', dots: true, p: p.map((y, i) => [i, y]) }, { name: 'fading', c: 'c2', p: range(0, 120, 60).map((d) => [W + (d / 120) * W, fade(d)]) }] });
  });

  // ---- The ladder ------------------------------------------------------------
  const FAM = { form_recognition: ['Recognise it', 0.12], meaning_recall: ['Recall the meaning', 0.18], form_production: ['Produce the form', 0.2], collocation: ['Know its partners', 0.16], semantic_discrimination: ['Tell it from similar words', 0.16] };
  const RINGS = [[['form_recognition'], 0.5], [['meaning_recall', 'form_production', 'collocation'], 0.5], [['semantic_discrimination'], 0.65], [['form_recognition', 'meaning_recall', 'form_production', 'collocation', 'semantic_discrimination'], 0.72]];
  const fresh = () => ({ day: 1, c: Object.fromEntries(Object.keys(FAM).map((k) => [k, 0.1])), days: {}, log: 'Day 1. Answer some exercises.' });
  let L = fresh();
  lab('ladder-lab', [{ k: 'lang', label: 'Language of the word', v: 'zh', opts: [['zh', 'Chinese or Japanese'], ['en', 'English']] }],
    '<div class="r"></div><div class="f"></div><div class="seg"><button class="nx">Next day</button><button class="all">Do everything right for a month</button><button class="rs">Start again</button></div><p class="say" aria-live="polite" style="margin-top:12px"></p><div class="a"></div>', (v, o, run) => {
      const has = (f) => !(f === 'collocation' && v.lang === 'zh');
      const answer = (f, ok) => { const c = L.c[f]; L.c[f] = clamp(ok ? c + (1 - c) * 0.15 : c * (1 - 0.12), 0.02, 0.98); if (ok) (L.days[f] ||= new Set()).add(L.day); };
      const clear = RINGS.map(([fs, th]) => fs.filter(has).every((f) => L.c[f] >= th && (L.days[f]?.size || 0) >= 2));
      let ring = clear.findIndex((x) => !x); if (ring < 0) ring = 4;
      const mine = Object.entries(FAM).filter(([f]) => has(f)), total = mine.reduce((s, [f, [, w]]) => s + w * L.c[f], 0) / mine.reduce((s, [, [, w]]) => s + w, 0);
      if (ring === 4 && total < 0.88) ring = 3;
      o.querySelector('.r').innerHTML = `<div class="chips">${['Ring 1: recognise', 'Ring 2: recall and form', 'Ring 3: discriminate', 'Ring 4: all of them', 'Stress test'].map((t, i) => `<span class="${i === ring ? 'on' : i < ring ? 'ok' : ''}">${t}</span>`).join('')}</div>`;
      const f = o.querySelector('.f'); f.innerHTML = '';
      for (const [k, [name]] of Object.entries(FAM)) {
        const row = el(bars([{ name, v: L.c[k], text: pct(L.c[k]), c: has(k) ? 'c1' : 'c3' }]));
        const s = el(has(k) ? '<div class="seg" style="margin:-4px 0 12px"><button>Right</button><button>Wrong</button></div>' : '<p class="say" style="margin:-4px 0 12px">No exercise of this kind exists for this language, so it does not count.</p>');
        s.querySelectorAll('button').forEach((b, i) => { b.setAttribute('aria-label', `${name}: ${b.textContent}`); b.onclick = () => { answer(k, !i); L.log = `Day ${L.day}. ${name}: ${i ? 'wrong' : 'right'}.`; run(); }; });
        f.append(row, s);
      }
      o.querySelector('.nx').onclick = () => { L.day += 1; L.log = `Day ${L.day}. A ring needs right answers on two different days.`; run(); };
      o.querySelector('.rs').onclick = () => { L = fresh(); run(); };
      o.querySelector('.all').onclick = () => { for (let i = 0; i < 30; i += 1) { L.day += 1; Object.keys(FAM).filter(has).forEach((k) => answer(k, true)); } L.log = `Day ${L.day}. Every exercise that exists has been right for a month.`; run(); };
      o.querySelector('.say:last-of-type').textContent = L.log;
      o.querySelector('.a').innerHTML = nums([[total.toFixed(2), 'overall score', total >= 0.88 ? 'up' : ''], ['0.88', 'needed for the stress test']]);
    });

  // ---- New-word drill ------------------------------------------------------------
  const COL = ['c1', 'c2', 'c3'];
  lab('drill-lab', [
    { k: 'n', label: 'New words today', min: 3, max: 10, v: 6 },
    { k: 'day', label: 'Which meeting?', v: 0, opts: [[0, 'Day 0'], [1, 'Day 1'], [2, 'Day 2'], [3, 'Day 4']] },
    { k: 'err', label: 'Chance of a mistake', min: 0, max: 60, step: 5, v: 20, f: (x) => x + '%' },
  ], '<div class="a"></div><div class="chips"></div><p class="say">Each tile is one exercise; the number says which word it is. Tap one to follow that word.</p>', (v, o) => {
    const goal = [5, 3, 2, 2][v.day], cap = [12, 8, 6, 6][v.day], r = rng(v.n * 100 + v.day * 10 + v.err), w = Array.from({ length: v.n }, () => ({ need: goal, seen: 0, last: -99 })), seq = [];
    while (seq.length < 200) {
      const open = w.map((x, i) => [i, x]).filter(([, x]) => x.need > 0 && x.seen < cap); if (!open.length) break;
      const ready = open.filter(([, x]) => seq.length - x.last > 4), [i, x] = (ready.length ? ready : open).sort((a, b) => a[1].seen - b[1].seen || a[1].last - b[1].last)[0];
      const ok = r() * 100 >= v.err; x.need += ok ? -1 : v.day && !x.seen ? 1 : 0; x.seen += 1; x.last = seq.length; seq.push([i, ok]);
    }
    const gaps = seq.map(([i], k) => k - seq.slice(0, k).findLastIndex((q) => q[0] === i)).filter((g, k) => seq.slice(0, k).some((q) => q[0] === seq[k][0]));
    o.querySelector('.a').innerHTML = nums([[seq.length, 'exercises'], [goal, 'right answers needed per word'], [cap, 'most tries per word'], [gaps.length ? pct(gaps.filter((g) => g > 4).length / gaps.length) : '–', 'of returns come after four or more others']]);
    const box = o.querySelector('.chips'); box.innerHTML = seq.map(([i, ok]) => `<button data-i="${i}" aria-label="word ${i + 1}, ${ok ? 'right' : 'wrong'}" style="min-width:44px;padding:4px">${i + 1}${ok ? '' : ' ✗'}</button>`).join('');
    const mark = (i) => box.querySelectorAll('button').forEach((b) => b.setAttribute('aria-pressed', +b.dataset.i === i));
    box.onclick = (e) => e.target.dataset.i && mark(+e.target.dataset.i); mark(0);
  });

  // ---- Reviews: FSRS before the repair and as published, which the app now follows -------------------------------------
  const W = [0.4, 0.6, 2.4, 5.8, 4.93, 0.94, 0.86, 0.01, 1.49, 0.14, 0.94, 2.18, 0.05, 0.34, 1.26, 0.29, 2.61], E = Math.exp;
  const first = (g) => ({ S: W[g - 1], D: clamp(W[4] - (g - 3) * W[5], 1, 10) });
  const asBuilt = ({ S, D }, g, t) => {
    const R = E(-t / S), d0 = D - (g - 3) * W[6] * W[7] * (10 - D), d = clamp(W[4] * (1 - W[7]) + d0 * W[7], 1, 10);
    if (g === 1) return { D: d, S: Math.max(0.1, W[13] * d ** -W[14] * ((S + 1) ** W[15] - 1) * E((1 - R) * W[16])) };
    return { D: d, S: Math.max(S + 0.1, S * (1 + E(W[10]) * (11 - d) * S ** -W[11] * (E((1 - R) * W[12]) - 1) * (g === 4 ? W[15] : 1))) };
  };
  const published = ({ S, D }, g, t) => {
    const R = 1 / (1 + t / (9 * S)), d = clamp(W[7] * W[4] + (1 - W[7]) * (D - W[6] * (g - 3)), 1, 10);
    if (g === 1) return { D: d, S: Math.max(0.1, Math.min(S, W[11] * d ** -W[12] * ((S + 1) ** W[13] - 1) * E((1 - R) * W[14]))) };
    return { D: d, S: S * (1 + E(W[8]) * (11 - d) * S ** -W[9] * (E((1 - R) * W[10]) - 1) * (g === 2 ? W[15] : g === 4 ? W[16] : 1)) };
  };
  const next = (S) => clamp(Math.round(S), 1, 365);
  let rate = [3, 3, 3, 3, 3, 3];
  const NAME = { 1: 'Again', 2: 'Hard', 3: 'Good', 4: 'Easy' };
  lab('fsrs-lab', [], '<p class="say">Rate the card each time it comes back.</p><div class="seg" style="margin:12px 0"><button data-g="1">Again</button><button data-g="2">Hard</button><button class="go" data-g="3">Good</button><button data-g="4">Easy</button><button data-g="0">Undo</button></div><div class="chips"></div><div class="a"></div><div class="p"></div>', (v, o, run) => {
    o.querySelectorAll('[data-g]').forEach((b) => { b.onclick = () => { const g = +b.dataset.g; rate = g ? [...rate, g].slice(0, 12) : rate.slice(0, -1); if (!rate.length) rate = [3]; run(); }; });
    o.querySelector('.chips').innerHTML = rate.map((g) => `<span>${NAME[g]}</span>`).join('');
    const walk = (f) => { let c, t = 0; return rate.map((g, i) => { c = i ? f(c, g, t) : first(g); t = g === 1 ? 1 : next(c.S); return [i + 1, t]; }); };
    const a = walk(asBuilt), b = walk(published), top = Math.max(10, ...a.map((x) => x[1]), ...b.map((x) => x[1])), y = [10, 30, 60, 120, 240, 365].find((q) => q >= top);
    o.querySelector('.a').innerHTML = nums([[`${a.at(-1)[1]} days`, 'next review, before the repair', 'down'], [`${b.at(-1)[1]} days`, 'next review, by the published method, as now', 'up']]);
    plot(o.querySelector('.p'), { alt: 'Days until the next review, by review number', x: [1, Math.max(2, rate.length)], y: [0, y], xt: rate.map((_, i) => i + 1), yt: [0, y / 2, y], xf: (x) => `review ${x}`, xtf: String, yf: (d) => `${Math.round(d)} d`, xl: 'review number', series: [{ name: 'before', c: 'c1', dots: true, p: a }, { name: 'now', c: 'c2', dots: true, p: b }] });
  });
  lab('curve-lab', [{ k: 'S', label: 'Stability of the memory', min: 2, max: 60, v: 20, f: (x) => `${x} days` }], '<div class="a"></div><div class="p"></div>', (v, o) => {
    const A = (t) => E(-t / v.S), B = (t) => 1 / (1 + t / (9 * v.S));
    o.querySelector('.a').innerHTML = nums([[pct(B(v.S)), `recall on day ${v.S}, by the rule the app uses now`], [pct(A(v.S)), `recall on day ${v.S}, by the old scoring rule`, 'down']]);
    plot(o.querySelector('.p'), { alt: 'Two forgetting curves', x: [0, 120], y: [0, 1], xt: [0, 30, 60, 90, 120], yt: [0, 0.25, 0.5, 0.75, 1], xf: (x) => `day ${Math.round(x)}`, yf: pct, xl: 'days since the last review', vline: [v.S, 'due'], series: [{ name: 'now', c: 'c2', p: range(0, 120, 60).map((t) => [t, B(t)]) }, { name: 'old scoring rule', c: 'c1', p: range(0, 120, 60).map((t) => [t, A(t)]) }] });
  });

  // ---- Choosing the next test ------------------------------------------------------------
  const TESTS = [['The lost umbrella', 1180, [6.4, 5.8, 5.5, 5.1, 4.9, 6.1, 5.3, 4.4]], ['A new bakery', 1260, [6.2, 5.6, 5.2, 4.6, 4.3, 5.9, 5.0, 3.9]], ['Night trains return', 1310, [5.9, 5.1, 4.6, 4.1, 3.7, 5.4, 4.4, 3.4]], ['Why cats purr', 1340, [6.0, 5.4, 4.8, 4.2, 3.9, 5.6, 4.5, 3.2]], ['City bees', 1420, [5.8, 5.0, 4.4, 3.9, 3.5, 5.2, 4.1, 3.0]], ['The price of salt', 1560, [5.5, 4.7, 4.0, 3.5, 3.1, 4.9, 3.7, 2.8]]];
  lab('pick-lab', [
    { k: 'u', label: 'Your rating', min: 1100, max: 1600, step: 10, v: 1320 },
    { k: 'z', label: 'Your vocabulary: rarest words you half know', min: 25, max: 60, v: 44, f: (x) => (x >= 52 ? 'everyday words' : x >= 42 ? 'common words' : x >= 33 ? 'newspaper words' : 'rare words') },
  ], '<div class="b"></div><p class="say">The test with the lowest bar wins. The first part of each score is the rating gap, the second is how far its unknown words are from 15%. The six tests are examples.</p>', (v, o) => {
    const know = (z) => 1 / (1 + E(-(1.5 * (z - v.z / 10) + Math.log(0.85 / 0.15))));
    const rows = TESTS.map(([name, r, ws]) => { const unk = ws.reduce((s, z) => s + 1 - know(z), 0) / ws.length; return { name, r, unk, a: Math.abs(r - v.u) / 400, b: Math.abs(unk - 0.15) / 0.1 }; }).sort((x, y) => x.a + x.b - y.a - y.b);
    o.querySelector('.b').innerHTML = bars(rows.map((q, i) => ({ name: `<b style="text-align:start">${q.name}</b><br>rating ${q.r}, ${pct(q.unk)} unknown`, v: q.a + q.b, text: (q.a + q.b).toFixed(2), c: i ? 'c3' : 'c1' })), 5);
  });

  // ---- Study plan: Thompson sampling ------------------------------------------------------
  const SK = [['Reading', 1380, 42, 14], ['Listening', 1210, 20, 22], ['Dictation', 1290, 16, 12], ['Tones', 1330, 2, 1]];
  const gauss = (r) => Math.sqrt(-2 * Math.log(1 - r())) * Math.cos(6.283185 * r());
  const gamma = (k, r) => { const d = k - 1 / 3, c = 1 / Math.sqrt(9 * d); for (;;) { const x = gauss(r), q = (1 + c * x) ** 3; if (q > 0 && Math.log(1 - r()) < 0.5 * x * x + d - d * q + d * Math.log(q)) return d * q; } };
  const beta = (a, b, r) => { const x = gamma(a, r); return x / (x + gamma(b, r)); };
  lab('plan-lab', [
    { k: 'n', label: 'Tests this week', min: 8, max: 40, v: 20 },
    { k: 'rt', label: 'Listening answers right, of 42', min: 4, max: 40, v: 20 },
    { k: 'wk', label: 'Week number', min: 1, max: 30, v: 1 },
  ], '<div class="b"></div><p class="say x"></p>', (v, o) => {
    const mean = SK.reduce((s, q) => s + q[1], 0) / 4, lo = Math.ceil((v.n / 4) * 0.5), hi = Math.ceil((v.n / 4) * 1.5);
    const q = SK.map(([name, elo, c, w], i) => {
      if (i === 1) { c = v.rt; w = 42 - v.rt; }
      const weak = c + w < 5 ? 0.5 : 0.4 * clamp((mean - elo) / 200, 0, 1) + 0.25 * clamp(0.75 - c / (c + w), 0, 1) + 0.15, s = beta(2 + c, 2 + w, rng(v.wk * 97 + i * 13));
      return { name, c, w, s, score: Math.max(0.01, weak * (1 - s)), n: 0 };
    });
    let left = v.n; q.forEach((x) => { x.n = lo; left -= lo; });
    while (left > 0) { const x = q.filter((y) => y.n < hi).sort((a, b) => b.score / (b.n - lo + 1) - a.score / (a.n - lo + 1))[0]; if (!x) break; x.n += 1; left -= 1; }
    o.querySelector('.b').innerHTML = bars(q.map((x) => ({ name: x.name, v: x.n, text: `${x.n} tests`, c: 'c1' })), hi + 1);
    o.querySelector('.x').textContent = q.map((x) => `${x.name}: ${x.c} right, ${x.w} wrong; this week’s guess at its accuracy is ${pct(x.s)}.`).join(' ') + ` Each skill gets at least ${lo} and at most ${hi}. Example learner.`;
  });

  // ---- Placement ---------------------------------------------------------------------------
  const N = [778, 1602, 1889, 4865, 2261, 951, 365], BN = ['Rarest', 'Very rare', 'Rare', 'Uncommon', 'Common', 'Very common', 'Core'];
  lab('place-lab', [
    { k: 'a', label: 'The learner’s real level', min: 0, max: 70, v: 34, f: (x) => (x < 20 ? 'beginner' : x < 40 ? 'intermediate' : x < 56 ? 'advanced' : 'near native') },
    { k: 'g', label: 'How often they guess when unsure', min: 0, max: 100, step: 10, v: 50, f: (x) => x + '%' },
    { k: 'q', label: 'Questions asked', min: 14, max: 60, v: 45 },
    { k: 's', label: 'Another try', min: 1, max: 20, v: 1 },
  ], '<div class="a"></div><div class="p"></div><div class="b"></div>', (v, o) => {
    const T = N.reduce((s, n) => s + n, 0), k = N.map((_, i) => 1 / (1 + E(-(i - (6.2 - v.a / 10)) * 1.7))), real = N.reduce((s, n, i) => s + n * k[i], 0);
    const r = rng(v.s * 31 + v.g), b = N.map(() => ({ n: 0, c: 0, w: 0 })), path = [[], [], []];
    const stat = (x, i) => { const pc = (x.c + 0.5) / (x.n + 1.5), pw = (x.w + 0.5) / (x.n + 1.5), K = x.n ? clamp(x.c / x.n - x.w / (3 * x.n), 0, 1) : 0; return { K, V: ((pc * (1 - pc) + (pw * (1 - pw)) / 9 + (2 / 3) * pc * pw) / Math.max(1, x.n)) * (1 - x.n / N[i]) }; };
    const est = () => { let e = 0, va = 0; b.forEach((x, i) => { const s = stat(x, i); e += N[i] * s.K; va += N[i] ** 2 * s.V; }); return [e, 1.96 * Math.sqrt(va)]; };
    for (let j = 0; j < v.q; j += 1) {
      const i = j < 14 ? j % 7 : N.map((n, m) => [n * Math.sqrt(stat(b[m], m).V) / Math.sqrt(b[m].n + 1), m]).sort((x, y) => y[0] - x[0])[0][1], x = b[i];
      x.n += 1; if (r() < k[i]) x.c += 1; else if (r() * 100 < v.g) { if (r() < 0.25) x.c += 1; else x.w += 1; }
      if (j >= 13) { const [e, h] = est(); path[0].push([j + 1, e]); path[1].push([j + 1, Math.min(T, e + h)]); path[2].push([j + 1, Math.max(0, e - h)]); }
    }
    const [e, h] = est(), f = (x) => Math.round(x / 10) * 10;
    o.querySelector('.a').innerHTML = nums([[f(real).toLocaleString('en'), 'words this imaginary learner knows'], [f(e).toLocaleString('en'), 'words the check estimates'], [`± ${f(h).toLocaleString('en')}`, 'uncertainty (95%)']]);
    plot(o.querySelector('.p'), { alt: 'The estimate settling as questions are answered', x: [14, Math.max(15, v.q)], y: [0, 13000], xt: range(14, Math.max(15, v.q), 3).map(Math.round), yt: [0, 4000, 8000, 12000], xf: (x) => `question ${x}`, xtf: String, yf: (y) => Math.round(y).toLocaleString('en'), xl: 'questions answered', hline: [real, 'the truth'], h: 260, series: [{ name: 'estimate', c: 'c1', p: path[0] }, { name: 'upper limit', c: 'c3', p: path[1] }, { name: 'lower limit', c: 'c3', p: path[2] }] });
    o.querySelector('.b').innerHTML = '<p class="say" style="margin-top:12px">Where the questions went</p>' + bars(b.map((x, i) => ({ name: `${BN[i]} (${N[i].toLocaleString('en')})`, v: x.n, text: `${x.n}`, c: 'c2' })).reverse(), Math.max(...b.map((x) => x.n)));
  });

  // ---- Dual translation ----------------------------------------------------------------------
  const ERR = [['三个书 → 三本书', 'Books are counted with 本, not 个', 'accuracy', 'minor'], ['买 → 买了', 'The action is finished, so it needs 了', 'accuracy', 'major'], ['学校 → 商店', 'You wrote “school”; the text says “shop”', 'fidelity', 'major'], ['An unreadable clause', 'A reader could not follow this part', 'accuracy', 'critical']];
  const on = new Set([0, 1]);
  const band = (p, [a, b, c]) => (p <= a ? 4 : p <= b ? 3 : p <= c ? 2 : 1);
  lab('grade-lab', [], '<p class="say">Yesterday I bought three books at the shop near my home.</p><div class="s" style="display:grid;gap:8px;margin:14px 0"></div><div class="b"></div>', (v, o, run) => {
    const s = o.querySelector('.s'); s.innerHTML = '';
    ERR.forEach(([a, b, , sev], i) => { const x = el(`<button aria-pressed="${on.has(i)}" style="text-align:start"><span lang="zh-Hans">${a}</span> <span style="font-weight:400">${b}. ${sev[0].toUpperCase() + sev.slice(1)}.</span></button>`); x.onclick = () => { on.has(i) ? on.delete(i) : on.add(i); run(); }; s.append(x); });
    const E2 = [...on].map((i) => ERR[i]), W1 = { minor: 1, major: 5, critical: 25 }, W2 = { minor: 0, major: 2, critical: 25 }, sum = (d) => E2.filter((e) => e[2] === d).reduce((t, e) => t + W1[e[3]], 0), u = E2.reduce((t, e) => t + W2[e[3]], 0);
    const R = [['Accuracy: is the language correct?', sum('accuracy'), [1, 6, 15]], ['Fidelity: does it say the same?', sum('fidelity'), [1, 6, 15]], ['Understandable to a reader?', u, [2, 6, 25]]];
    o.querySelector('.b').innerHTML = bars(R.map(([name, p, t]) => ({ name: `${name}<br>${p} penalty points`, v: band(p, t), text: `${band(p, t)} of 4`, c: 'c1' })), 4);
  });
  const HINT = [['Where?', 'Something is off here: 昨天我在家附近的商店<mark>买三个书</mark>。'], ['What kind?', 'It is a counting word: the word that goes between a number and a thing.'], ['A clue', 'Think of the word for a volume. It is also the first half of 本子, notebook.'], ['The answer', '买了三<mark>本</mark>书']];
  let hint = 1;
  lab('hint-lab', [], '<div class="h"></div><div class="seg" style="margin-top:14px"><button class="go">Give me more help</button><button class="z">Start again</button></div><p class="say" style="margin-top:12px"></p>', (v, o, run) => {
    o.querySelector('.h').innerHTML = HINT.slice(0, hint).map(([t, x]) => `<p style="margin-top:10px"><b>${t}</b> <span lang="zh-Hans">${x}</span></p>`).join('');
    const [g, z] = o.querySelectorAll('button'); g.disabled = hint > 3; g.onclick = () => { hint += 1; run(); }; z.onclick = () => { hint = 1; run(); };
    o.querySelector('.say').textContent = ['', 'Fixed now, this mistake is closed.', 'Fixed now, it comes back once, a few days later.', 'Fixed now, it comes back once, a few days later.', 'Answer shown: you copy it five times, then fill random gaps, then write all of it.'][hint];
  });
}
