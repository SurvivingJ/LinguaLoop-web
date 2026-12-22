// Interactive figures for the articles on design and engineering.
{
  const { lab, nums, bars, plot, clamp, pct, rng, range, el } = Blog;

  // ---- A learner's day -------------------------------------------------------
  const KIND = { L: ['Listening', 'c1'], R: ['Reading', 'c2'], D: ['Dictation', 'c3'], P: ['Practice', 'ink2'] };
  lab('day-lab', [
    { k: 'L', label: 'Listening tests', min: 0, max: 6, v: 3 }, { k: 'R', label: 'Reading tests', min: 0, max: 6, v: 2 }, { k: 'D', label: 'Dictations', min: 0, max: 4, v: 1 },
    { k: 'P', label: 'Minutes of word practice', min: 0, max: 40, step: 5, v: 25 },
  ], '<ol class="q" style="list-style:none;padding:0;margin:0;max-width:none;display:grid;grid-template-columns:repeat(auto-fill,minmax(112px,1fr));gap:8px"></ol><p class="say" style="margin-top:14px"></p>', (v, o) => {
    const left = { L: v.L, R: v.R, D: v.D }, tests = []; let last = '';
    while (left.L + left.R + left.D) { const c = Object.keys(left).filter((k) => left[k]).sort((a, b) => left[b] - left[a]), k = c.find((x) => x !== last) || c[0]; left[k] -= 1; tests.push(k); last = k; }
    const ch = []; for (let m = v.P; m > 0; m -= 10) ch.push(Math.min(10, m));
    const q = tests.map((k) => [k]), step = (tests.length + 1) / (ch.length + 1);
    ch.map((m, i) => [Math.round(step * (i + 1)), m]).reverse().forEach(([at, m]) => q.splice(at, 0, ['P', m]));
    o.querySelector('.q').innerHTML = q.map(([k, m], i) => `<li style="margin:0;border-radius:10px;border:1px solid var(--line);border-top:6px solid var(--${KIND[k][1]});padding:9px 12px;font-size:14.5px"><b>${i + 1}</b><br>${KIND[k][0]}${m ? `, ${m} min` : ''}</li>`).join('') || '<li>Nothing planned today.</li>';
    o.querySelector('.say').textContent = `${tests.length} tests and ${ch.length} practice breaks. The order stays the same when you reload the page.`;
  });
  lab('cost-lab', [
    { k: 'n', label: 'New words per day', min: 0, max: 50, v: 10 }, { k: 's', label: 'Seconds per review', min: 8, max: 30, v: 20 },
  ], '<div class="a"></div>', (v, o) => {
    o.querySelector('.a').innerHTML = nums([[v.n * 30, 'new words in a month'], [Math.round(v.n * 17), 'exercises a day they will cause'], [Math.round((v.n * 17 * v.s) / 60), 'minutes a day, about a month from now', v.n * 17 * v.s > 1800 ? 'down' : '']]);
  });

  // ---- Themes ------------------------------------------------------------------
  const TH = {"Dojo": [["#f5eee2", "#ffffff", "#231d18", "#6b6157", "#e0d3bc", "#bd3920", "#fff3e6", "#8e6410"], ["#14110f", "#1a1613", "#ede6da", "#a89e91", "#2e2824", "#f06a4a", "#14110f", "#e8c777"]], "Still Water": [["#eef5f2", "#ffffff", "#13302c", "#4e6b65", "#c6dad2", "#27766d", "#fff3e6", "#1f6359"], ["#0e1918", "#122120", "#e4efec", "#93ada7", "#22403c", "#6fc7b8", "#0e1918", "#a6dccd"]], "Midnight": [["#eff1f8", "#ffffff", "#141a2e", "#525b78", "#cbd1e3", "#3a54b4", "#fff3e6", "#2c3a6c"], ["#0d101b", "#121626", "#e7eaf3", "#9aa2bb", "#262c42", "#8fa4f0", "#0d101b", "#d7dff0"]], "Sakura": [["#faf1f4", "#ffffff", "#2a1620", "#7a5566", "#eacfd9", "#b43c75", "#fff3e6", "#86325a"], ["#180e14", "#1f1219", "#f3e6ec", "#bc9aaa", "#3a2430", "#ee86b2", "#180e14", "#f4c6d3"]], "Forest": [["#f1f5ec", "#ffffff", "#14241a", "#566b5c", "#cedac3", "#2f7d46", "#fff3e6", "#4f5c18"], ["#0e1510", "#131c15", "#e6efe6", "#9ab09e", "#25362a", "#7cc892", "#0e1510", "#d9cc86"]], "Inkstone & Vermilion": [["#f5f2ea", "#ffffff", "#0e1116", "#4a4843", "#dad3c3", "#b5331e", "#fff3e6", "#2a2926"], ["#131417", "#18191d", "#eceae5", "#a3a19a", "#2e3036", "#e8674e", "#131417", "#e8e4da"]]};
  const lum = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16) / 255).map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4)).reduce((s, c, i) => s + c * [0.2126, 0.7152, 0.0722][i], 0);
  const con = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
  lab('theme-lab', [
    { k: 't', label: 'Theme', v: 'Dojo', opts: Object.keys(TH).map((k) => [k, k]) }, { k: 'm', label: 'Appearance', v: 0, opts: [[0, 'Light'], [1, 'Dark']] },
    { k: 'w', label: 'Screen', v: 'task', opts: [['task', 'A task'], ['tabs', 'A normal page']] },
  ], '<div class="two" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(270px,100%),1fr));gap:28px;align-items:center"><div class="ph"></div><div class="b"></div></div>', (v, o) => {
    const [bg, su, ink, ink2, line, br, bi, gold] = TH[v.t][v.m], card = (x) => `<div style="background:${su};border:1px solid ${line};border-radius:14px;padding:14px">${x}</div>`, task = v.w === 'task';
    const opt = (t, s) => `<div style="border:1.5px solid ${s ? br : line};border-radius:12px;padding:10px 14px;background:${su};margin-top:8px">${t}</div>`;
    o.querySelector('.ph').innerHTML = `<div style="width:min(290px,100%);margin:auto;border:9px solid #0b0908;border-radius:38px;overflow:hidden;background:${bg};color:${ink};height:540px;display:flex;flex-direction:column;font-size:14.5px;line-height:1.4">
      <div style="padding:18px 16px 10px;display:flex;gap:10px;align-items:center">${task ? `<b style="font-weight:600;color:${ink2}">‹ Today</b><b style="margin:auto">Practice</b><span style="color:${gold}">4 of 9</span>` : `<b style="font:600 25px var(--fd)">Today</b><span class="seal" style="background:${br};color:${bi};box-shadow:none;margin-inline-start:auto;font-size:17px">道</span>`}</div>
      <div style="flex:1;padding:8px 16px;overflow:hidden">${task ? card(`<span style="color:${ink2}">Which word fits?</span><div lang="zh-Hans" style="font-size:22px;line-height:1.6;margin-top:6px">他每天<span style="color:${gold}">＿＿</span>去上班。</div>`) + opt('<span lang="zh-Hans">骑车</span>', 1) + opt('<span lang="zh-Hans">下雨</span>') + opt('<span lang="zh-Hans">结账</span>') + opt('<span lang="zh-Hans">生日</span>') : card(`<b style="font:600 22px var(--fd)">Good evening</b><div style="color:${ink2};margin:4px 0 14px">9 things to do, about 30 minutes</div><div style="background:${br};color:${bi};border-radius:12px;padding:12px;text-align:center;font-weight:700">Start session</div>`) + ['Review, 18 words due', 'Learn new, 4 of 10', 'Tests, 2 left'].map((x) => `<div style="border-bottom:1px solid ${line};padding:13px 4px">${x}</div>`).join('')}</div>
      ${task ? `<div style="padding:12px 16px 20px;background:${su};border-top:1px solid ${line}"><div style="background:${br};color:${bi};border-radius:14px;padding:13px;text-align:center;font-weight:700">Check</div></div>` : `<div style="display:flex;justify-content:space-around;padding:12px 6px 20px;background:${su};border-top:1px solid ${line};font-size:13px;font-weight:700"><span style="color:${br}">Today</span>${['Practice', 'Tests', 'Me'].map((x) => `<span style="color:${ink2}">${x}</span>`).join('')}</div>`}</div>`;
    o.querySelector('.b').innerHTML = '<p class="say">Contrast of each text colour, measured now. The build refuses to write a theme below 4.5.</p>' + bars([['Main text on page', ink, bg], ['Quiet text on page', ink2, bg], ['Button label', bi, br], ['Accent on card', br, su], ['Gold on card', gold, su]].map(([name, a, b]) => ({ name, v: con(a, b), mark: 4.5, text: con(a, b).toFixed(1), c: 'c2' })), 18);
  });

  // ---- Architecture: follow a request ---------------------------------------------
  const BOX = { phone: [20, 150, 'Your phone', 'pages and scripts'], app: [300, 150, 'Flask server', '1 process, 16 threads'], db: [600, 60, 'Postgres', 'data and rules'], auth: [600, 150, 'Login service', 'checks who you are'], store: [600, 240, 'File storage', 'exercise text'], r2: [300, 280, 'Audio store', 'spoken files'], llm: [300, 20, 'Language model', 'grading only'] };
  const TRIP = {
    test: ['Hand in a test', [['phone', 'app', 'Your five answers go to the server with your login token. The page never had the right answers.'], ['app', 'auth', 'Is the token real? The result is remembered for 60 seconds.'], ['app', 'db', 'One call to one database function. It marks the answers, moves your rating and the test’s, updates your words and saves the attempt, all or nothing.'], ['db', 'app', 'The function returns the finished result.'], ['app', 'phone', 'You see the score, the right answers and your new rating.']]],
    sess: ['Open today’s session', [['phone', 'app', 'The page asks for today’s plan.'], ['app', 'db', 'Six reads. It used to be twenty, one after another.'], ['app', 'app', 'Python mixes tests and practice into one order that stays the same all day.'], ['app', 'store', 'Practice needs exercise text. It lives in files, one per word, read side by side and then kept in memory.'], ['app', 'phone', 'The list arrives and the first task opens.']]],
    audio: ['Play a listening test', [['phone', 'app', 'The page asks for the test and gets its text and an audio address.'], ['phone', 'r2', 'The phone fetches the sound file straight from the audio store. The server is not involved.']]],
    dt: ['Check a translation', [['phone', 'app', 'Your translation goes to the server.'], ['app', 'app', 'Identical to the reference? Then full marks, no model needed.'], ['app', 'llm', 'Otherwise one question to a language model: list the mistakes, quote each one, say how serious.'], ['app', 'db', 'Python finds every quote in your text, works out the marks itself, and saves everything in one transaction.'], ['app', 'phone', 'You get up to three things to fix, with hints instead of answers.']]],
  };
  let step = 0, trip = '';
  lab('arch-lab', [{ k: 't', label: 'What do you want to follow?', v: 'test', opts: Object.entries(TRIP).map(([k, t]) => [k, t[0]]) }], '<div class="scroll"><svg viewBox="0 0 780 360" style="min-width:600px;width:100%;display:block" role="img" aria-label="Map of the parts of the app and the path of a request"></svg></div><p class="tx" aria-live="polite" style="min-height:5em;margin:12px 0;font-size:18px"></p><div class="seg"><button class="bk">Back</button><button class="go">Next step</button></div>', (v, o, run) => {
    if (trip !== v.t) { trip = v.t; step = 0; }
    const S = TRIP[v.t][1], [a, b, text] = S[step], C = (k) => [BOX[k][0] + 80, BOX[k][1] + 32];
    const edge = (p, q, hot) => { const [x1, y1] = C(p), [x2, y2] = C(q), side = Math.abs(x2 - x1) > 40, sx = Math.sign(x2 - x1); const P = side ? [x1 + sx * 82, y1, x2 - sx * 86, y2] : [x1, y1 + Math.sign(y2 - y1) * 34, x2, y2 - Math.sign(y2 - y1) * 40]; return `<path d="M${P[0]} ${P[1]}L${P[2]} ${P[3]}" stroke="var(--${hot ? 'c1' : 'line'})" stroke-width="${hot ? 4 : 2}" ${hot ? 'marker-end="url(#ah)"' : ''}/>`; };
    const all = [['phone', 'app'], ['phone', 'r2'], ['app', 'db'], ['app', 'auth'], ['app', 'store'], ['app', 'llm']];
    o.querySelector('svg').innerHTML = `<defs><marker id="ah" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="4.5" markerHeight="4.5" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="var(--c1)"/></marker></defs>${all.map((e) => edge(e[0], e[1])).join('')}${a === b ? '' : edge(a, b, 1)}${Object.entries(BOX).map(([k, [x, y, t, s]]) => { const h = k === a || k === b; return `<rect x="${x}" y="${y}" width="160" height="64" rx="12" fill="var(--${h ? 'brand' : 'soft'})"/><text x="${x + 80}" y="${y + 28}" text-anchor="middle" style="font-weight:700;font-size:15px;fill:var(--${h ? 'on' : 'ink'})">${t}</text><text x="${x + 80}" y="${y + 47}" text-anchor="middle" style="fill:var(--${h ? 'on' : 'ink2'})">${s}</text>`; }).join('')}`;
    const sc = o.querySelector('.scroll'); sc.scrollLeft = ((C(a)[0] + C(b)[0]) / 2 / 780) * sc.scrollWidth - sc.clientWidth / 2;
    o.querySelector('.tx').textContent = `${step + 1} of ${S.length}. ${text}`;
    const [bk, go] = o.querySelectorAll('.seg button'); bk.disabled = !step; bk.onclick = () => { step -= 1; run(); }; go.textContent = step === S.length - 1 ? 'From the start' : 'Next step'; go.onclick = () => { step = (step + 1) % S.length; run(); };
  });
  const SIZE = [['Tests', 89.8], ['Services: the rules', 78.2], ['Browser scripts', 48.0], ['Operator scripts', 43.8], ['Styles', 19.8], ['Web addresses', 6.9], ['Server start-up', 1.0]];
  lab('size-lab', [], '', (v, o) => { o.innerHTML = bars(SIZE.map(([name, x]) => ({ name, v: x, text: `${x.toFixed(1)}k`, c: 'c2' })), 90); });

  // ---- Rules in the database ---------------------------------------------------------
  lab('race-lab', [
    { k: 'how', label: 'Who does the sum?', v: 'py', opts: [['py', 'The server: read, add, write'], ['sql', 'One database function']] },
    { k: 'gap', label: 'Second answer arrives after', min: 0, max: 800, step: 50, v: 150, f: (x) => x + ' ms' },
  ], '<div class="g"></div><div class="a"></div>', (v, o) => {
    const RT = 200, W = 1300, seg = (t, l, c, n) => `<i style="position:absolute;left:${(t / W) * 100}%;width:${(l / W) * 100 - 0.4}%;top:0;bottom:0;background:var(--${c});border-radius:6px;color:#fff;font:600 13px/36px var(--fb);text-align:center;overflow:hidden;white-space:nowrap">${n}</i>`;
    const row = (n, h) => `<p style="font-size:14.5px;margin-top:10px">${n}</p><div style="position:relative;height:36px;background:var(--soft);border-radius:6px">${h}</div>`;
    let a, b, end;
    if (v.how === 'py') { a = seg(0, RT, 'c2', 'read 10') + seg(RT, RT, 'c1', 'write 11'); const seen = v.gap >= 2 * RT ? 11 : 10; b = seg(v.gap, RT, 'c2', `read ${seen}`) + seg(v.gap + RT, RT, 'c1', `write ${seen + 1}`); end = seen + 1; }
    else { const wait = Math.max(0, 20 - v.gap); a = seg(0, RT, 'c1', 'add 1'); b = seg(v.gap, RT + wait, 'c1', 'add 1'); end = 12; }
    o.querySelector('.g').innerHTML = row('First answer', a) + row('Second answer', b);
    o.querySelector('.a').innerHTML = nums([[end, 'saved total; it started at 10', end === 12 ? 'up' : 'down'], ['12', 'the right total'], [v.how === 'py' ? '400 ms' : '200 ms', 'time per answer']]);
  });

  // ---- Content factory ------------------------------------------------------------------
  const STAGE = [['Topic', 'A topic waits in a queue with a language and a target level.'], ['Passage', 'A model writes the passage in the language, with a level description and a list of words to prefer.'], ['Level check', 'A separate decision model reads the finished passage and says which of six levels it really is. The passage is filed under that level, not the one that was asked for.'], ['Questions', 'Five questions of set kinds: detail, main idea, inference, word in context.'], ['Answer judge', 'Is the marked answer really supported by the passage? A decision model gives a probability; below 0.30 the question is thrown away and written again.'], ['Voice', 'A speech service records the text. The file goes to the audio store.'], ['Words', 'The passage is cut into words, and each word is linked to the right meaning in the dictionary. This is what lets a test teach you words.']];
  let st = 4;
  lab('stage-lab', [], '<div class="seg"></div><p class="d" aria-live="polite" style="margin-top:16px;font-size:18px;min-height:4.8em"></p>', (v, o, run) => {
    o.querySelector('.seg').innerHTML = STAGE.map(([t], i) => `<button aria-pressed="${i === st}">${i + 1}. ${t}</button>`).join('');
    o.querySelectorAll('button').forEach((b, i) => { b.onclick = () => { st = i; run(); }; }); o.querySelector('.d').textContent = STAGE[st][1];
  });
  const JR = rng(7), DOT = Array.from({ length: 160 }, (_, i) => { const good = i < 120; const x = good ? 1 - Math.abs((JR() + JR() - 1) * 0.42) * (JR() < 0.12 ? 2 : 1) : Math.abs((JR() + JR() - 1) * 0.4) * (JR() < 0.15 ? 1.9 : 1); return [clamp(x, 0.01, 0.99), good, JR()]; });
  lab('judge-lab', [
    { k: 'lo', label: 'Throw away below', min: 5, max: 90, step: 5, v: 30, f: (x) => (x / 100).toFixed(2) }, { k: 'hi', label: 'Accept from', min: 10, max: 95, step: 5, v: 60, f: (x) => (x / 100).toFixed(2) },
  ], '<svg class="plot" height="190" role="img" aria-label="Simulated questions by judge probability"></svg><div class="leg"><span><i style="background:var(--c2)"></i>sound question</span><span><i style="background:var(--c1)"></i>faulty question (ringed)</span></div><div class="a"></div><p class="say">These 160 questions are simulated, to show how the two limits trade against each other.</p>', (v, o) => {
    const s = o.querySelector('svg'), lo = v.lo / 100, hi = Math.max(lo, v.hi / 100), draw = () => { const W = s.clientWidth || 600, X = (x) => 8 + x * (W - 16); s.setAttribute('viewBox', `0 0 ${W} 190`);
      s.innerHTML = `<rect x="${X(lo)}" width="${X(hi) - X(lo)}" y="0" height="160" fill="var(--soft)"/>${DOT.map(([x, g, y]) => `<circle cx="${X(x)}" cy="${12 + y * 136}" r="5" fill="${g ? 'var(--c2)' : 'var(--surface)'}" stroke="${g ? 'var(--surface)' : 'var(--c1)'}" stroke-width="${g ? 1 : 3}"/>`).join('')}<text x="8" y="180">0: not supported</text><text x="${W - 8}" y="180" text-anchor="end">1: supported</text>`; };
    s._draw = draw; if (!s._ro) { s._ro = new ResizeObserver(() => s._draw()); s._ro.observe(s); } draw();
    const n = (f) => DOT.filter(f).length;
    o.querySelector('.a').innerHTML = nums([[n(([x, g]) => !g && x >= hi), 'faulty questions let through', 'down'], [n(([x, g]) => g && x < lo), 'sound questions thrown away', 'down'], [n(([x]) => x >= lo && x < hi), 'kept, but queued for a person']]);
  });
  const EX = [['Match the definition', 27124], ['Spot the wrong sentence', 26515], ['Similar words', 26068], ['Fill the gap, choose', 25271], ['Fill the gap, type', 25258], ['Characters to pinyin', 7423], ['Pinyin to characters', 7420], ['Tones', 7414], ['Particles', 6137], ['Other, 13 kinds', 24410]];
  lab('ex-lab', [], '', (v, o) => { o.innerHTML = bars(EX.map(([name, n]) => ({ name, v: n, text: n.toLocaleString('en'), c: 'c2' })), 27124); });

  // ---- Storage ----------------------------------------------------------------------------
  lab('store-lab', [
    { k: 'n', label: 'Words with exercises', min: 0, max: 30, v: 14, f: (x) => `${x},000` }, { k: 'w', label: 'Exercise text lives in', v: 'db', opts: [['db', 'The database'], ['file', 'Files']] },
  ], '<div class="b"></div><div class="a"></div>', (v, o) => {
    const each = v.w === 'db' ? 23 : 8, mb = Math.round((v.n * 1000 * each) / 1000), t = 216 + mb;
    o.querySelector('.b').innerHTML = bars([{ name: 'Everything else', v: 216, text: '216 MB', c: 'c3' }, { name: 'Exercises', v: mb, text: `${mb} MB`, c: 'c2' }, { name: 'Total, limit marked', v: t, text: `${t} MB`, c: 'c1', mark: 500 }], 920);
    o.querySelector('.a').innerHTML = nums([[`${each} KB`, 'of database per word'], [t > 500 ? 'Over' : 'Fits', `the 500 MB limit of the free plan`, t > 500 ? 'down' : 'up'], [(Math.floor((500 - 216) / each * 10) / 10).toFixed(1) + 'k', 'words before it is full']]);
  });

  // ---- Speed -----------------------------------------------------------------------------------
  lab('speed-lab', [
    { k: 'rt', label: 'One trip to the database', min: 2, max: 500, step: 2, v: 200, f: (x) => x + ' ms' }, { k: 'n', label: 'Trips one page needs', min: 1, max: 30, v: 20 },
  ], '<div class="b"></div><p class="say">Only waiting time on the network is counted. “Bundled” means the reads that belong together are joined, as the session page was: 20 trips became 6.</p>', (v, o) => {
    const b = Math.max(1, Math.round(v.n * 0.3)), R = [['One after another', v.n], ['Four at a time', Math.ceil(v.n / 4)], ['Bundled', b], ['Bundled, two at a time', Math.ceil(b / 2)]], s = (x) => (x >= 1000 ? `${(x / 1000).toFixed(1)} s` : `${x} ms`);
    o.querySelector('.b').innerHTML = bars(R.map(([name, k]) => ({ name, v: k * v.rt, text: s(k * v.rt), c: 'c1' })), Math.max(v.n * v.rt, 1));
  });

  // ---- Security -----------------------------------------------------------------------------------
  const ATK = [
    ['Make myself an admin', 'Stopped by the database', 'The public key that every browser has can neither read nor write a single table. In the October audit this door was open: a learner could edit their own account row.'],
    ['Read the answers before the test', 'Stopped by the server', 'Test pages are sent without the right answers. They come back only with your result.'],
    ['Slip a script into a page', 'Stopped by the browser', 'Every page carries a rule: run only scripts from our own address, or ones stamped with a random number made for this one request.'],
    ['Send ten thousand requests', 'Slowed by the server', 'Each account has limits, tighter where a language model costs money. The counters live in memory, which works because there is one process.'],
    ['Steal a login from someone’s phone', 'Partly covered', 'The long-lived login is in a cookie scripts cannot read. The short one, good for about an hour, is still in browser storage. Moving it is planned.'],
    ['Claim every drill answer was right', 'Not stopped', 'In practice drills the browser marks the answer and tells the server. A learner can fool their own progress, not anyone else’s. Accepted for now.'],
  ];
  let at = 0;
  lab('attack-lab', [], '<div class="seg"></div><h3 style="margin-top:20px"></h3><p style="margin-top:6px;min-height:6.4em"></p>', (v, o, run) => {
    o.querySelector('.seg').innerHTML = ATK.map(([t], i) => `<button aria-pressed="${i === at}">${t}</button>`).join('');
    o.querySelectorAll('button').forEach((b, i) => { b.onclick = () => { at = i; run(); }; }); o.querySelector('h3').textContent = ATK[at][1]; o.querySelector('p').textContent = ATK[at][2];
  });

  // ---- Nights ---------------------------------------------------------------------------------------
  const JOB = [[220, 'Tidy model logs', 'Sundays: moves call logs older than three days into files'], [230, 'Group translation mistakes', 'Turns the day’s mistakes into a profile'], [240, 'Refit exercise difficulty', 'Works out how hard each exercise really is'], [245, 'Measure times', 'How long each kind of exercise takes people'], [247, 'Measure activities', 'The same, for whole activities'], [250, 'Check the models', 'Calls each language model once, to catch retired ones'], [255, 'Fill content gaps', 'Makes exercises for words that lack a kind'], [260, 'Match word lists', 'Links learners’ word lists to new tests'], [265, 'Photograph progress', 'One row per learner and day, for the growth chart'], [270, 'Close old placements', 'Ends vocabulary checks left open for a day'], [1380, 'Plan the week', 'Sundays: new weekly plan for everyone']];
  const PLACE = [['UTC', 'UTC'], ['Australia/Sydney', 'Sydney'], ['Asia/Tokyo', 'Tokyo'], ['Europe/London', 'London'], ['America/Los_Angeles', 'California']];
  lab('night-lab', [{ k: 'z', label: 'Show the clock of', v: 'Australia/Sydney', opts: PLACE }], '<table class="stack"><thead><tr><th>Time</th><th>Job</th><th>What it does</th></tr></thead><tbody></tbody></table><p class="say" style="margin-top:12px">Times are for late December. One more job runs every hour: it finishes uploaded words whose exercises are ready.</p>', (v, o) => {
    const f = new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit', timeZone: v.z });
    o.querySelector('tbody').innerHTML = JOB.map(([m, n, d]) => `<tr><td data-l="Time"><b>${f.format(new Date(Date.UTC(2026, 11, 27, 0, m)))}</b></td><td data-l="Job">${n}</td><td data-l="What it does">${d}</td></tr>`).join('');
  });
}
