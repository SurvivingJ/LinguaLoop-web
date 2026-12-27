/**
 * Root garden (templates/root_garden.html, ADR-081): the learner's words as one
 * tree, one branch per root, a blossom per word. Ported from the prototype
 * James picked on 18 Dec ("one tree").
 *
 * Data: GET /api/knowledge/root-garden?language_id=L (services/root_garden.py)
 *   { supported, words: [{ id, w, rd, d, st, p }], roots: [{ main, alt, gloss, words: [i] }], rootless }
 * Stages: K known (full bloom), P probably known (opening), L learning (bud),
 * E encountered (closed bud), U not known yet (leaf bud).
 *
 * The ten biggest roots grow on the tree; "Grow more" adds ten at a time (only
 * the new branches animate); the rest wait as chips under "Roots still
 * underground". Tap a blossom for its word, a root sign for its branch.
 *
 * Pure helpers are exported on window.LinguaRootGarden for tests.
 */
(function () {
  'use strict';

  const ORDER = 'KPLEU';
  const STAGE = {
    K: ['garden.stage.K', 'In full bloom', 'garden.stage.K_sub', 'Known'],
    P: ['garden.stage.P', 'Opening', 'garden.stage.P_sub', 'Probably known'],
    L: ['garden.stage.L', 'In bud', 'garden.stage.L_sub', 'Learning'],
    E: ['garden.stage.E', 'Closed bud', 'garden.stage.E_sub', 'Seen in a test or reading'],
    U: ['garden.stage.U', 'Leaf bud', 'garden.stage.U_sub', 'Not known yet'],
  };
  const FLOWER = {
    zh: ['garden.flower.zh', 'plum blossom'],
    ja: ['garden.flower.ja', 'cherry blossom'],
    es: ['garden.flower.es', 'orange blossom'],
    de: ['garden.flower.de', 'linden blossom'],
  };
  const STEP = 10;

  function t(key, fallback, params) {
    const i18n = window.LinguaI18n;
    let s = fallback;
    if (i18n && typeof i18n.t === 'function') {
      const v = i18n.t(key, params);
      if (v && v !== key) return v;
    }
    if (params) s = s.replace(/\{(\w+)\}/g, (_, k) => (k in params ? params[k] : ''));
    return s;
  }

  function esc(s) {
    return String(s == null ? '' : s).replace(
      /[&<>"]/g,
      (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]
    );
  }

  function reducedMotion() {
    try {
      return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    } catch {
      return false;
    }
  }

  // ---- data -------------------------------------------------------------

  /** The API payload as families (roots) with their word objects, each word knowing its families. */
  function build(payload) {
    const words = (payload.words || []).map(function (w) {
      return Object.assign({}, w, { fams: [] });
    });
    const fams = (payload.roots || []).map(function (r) {
      const f = { main: r.main, alt: r.alt || '', g: r.gloss || '', words: [] };
      (r.words || []).forEach(function (i) {
        const w = words[i];
        if (!w) return;
        f.words.push(w);
        w.fams.push(f);
      });
      f.words.sort(function (a, b) {
        return ORDER.indexOf(a.st) - ORDER.indexOf(b.st) || b.p - a.p;
      });
      return f;
    });
    const onTree = words.filter(function (w) {
      return w.fams.length;
    });
    return { fams: fams, words: onTree, rootless: payload.rootless || 0 };
  }

  // ---- drawing ------------------------------------------------------------

  function petals(s, rr, fill, stroke, op) {
    return [0, 72, 144, 216, 288]
      .map(function (a) {
        const r = (a * Math.PI) / 180;
        const x = (rr * Math.sin(r)).toFixed(1);
        const y = (-rr * Math.cos(r)).toFixed(1);
        return (
          `<ellipse cx="${x}" cy="${y}" rx="${(s * 0.5).toFixed(1)}" ry="${(s * 0.62).toFixed(1)}" ` +
          `transform="rotate(${a} ${x} ${y})" fill="${fill}" stroke="${stroke}" stroke-width=".7"${op ? ` opacity="${op}"` : ''}/>`
        );
      })
      .join('');
  }

  function flower(st, s) {
    if (st === 'K') {
      return (
        petals(s, s * 0.55, 'var(--tr-bl)', 'var(--tr-bls)') +
        `<circle r="${(s * 0.3).toFixed(1)}" fill="var(--tr-blc)"/>` +
        [0, 1, 2, 3, 4]
          .map(function (k) {
            const r = ((k * 72 + 36) * Math.PI) / 180;
            return `<circle cx="${(s * 0.42 * Math.sin(r)).toFixed(1)}" cy="${(-s * 0.42 * Math.cos(r)).toFixed(1)}" r=".9" fill="var(--tr-blc)"/>`;
          })
          .join('')
      );
    }
    if (st === 'P') {
      return (
        petals(s * 0.85, s * 0.42, 'var(--tr-bl)', 'var(--tr-bls)', '.85') +
        `<circle r="${(s * 0.26).toFixed(1)}" fill="var(--tr-blc)"/>`
      );
    }
    if (st === 'L') {
      return (
        `<path d="M0 ${s * 0.7} C${-s * 0.8} ${s * 0.2} ${-s * 0.55} ${-s * 0.7} 0 ${-s * 0.8} C${s * 0.55} ${-s * 0.7} ${s * 0.8} ${s * 0.2} 0 ${s * 0.7}Z" fill="var(--tr-bl)" stroke="var(--tr-bls)" stroke-width=".8"/>` +
        `<path d="M0 ${s * 0.7} C${-s * 0.2} ${s * 0.1} ${-s * 0.1} ${-s * 0.5} 0 ${-s * 0.8}" stroke="var(--tr-bls)" stroke-width=".7" fill="none"/>` +
        `<path d="M${-s * 0.55} ${s * 0.55} Q0 ${s * 1.05} ${s * 0.55} ${s * 0.55}" stroke="var(--tr-leaf)" stroke-width="${(s * 0.22).toFixed(1)}" fill="none" stroke-linecap="round"/>`
      );
    }
    if (st === 'E') {
      return (
        `<ellipse rx="${(s * 0.38).toFixed(1)}" ry="${(s * 0.6).toFixed(1)}" fill="var(--tr-bl)" stroke="var(--tr-bls)" stroke-width=".8"/>` +
        `<path d="M${-s * 0.42} ${s * 0.25} Q0 ${s * 0.95} ${s * 0.42} ${s * 0.25}" fill="var(--tr-leaf)"/>`
      );
    }
    return `<path d="M0 ${s * 0.6} C${-s * 0.5} ${s * 0.2} ${-s * 0.4} ${-s * 0.4} 0 ${-s * 0.65} C${s * 0.4} ${-s * 0.4} ${s * 0.5} ${s * 0.2} 0 ${s * 0.6}Z" fill="var(--tr-leaf)" stroke="var(--tr-leaf2)" stroke-width=".7"/>`;
  }

  function icon(st) {
    return `<svg viewBox="-12 -12 24 24" aria-hidden="true">${flower(st, 9)}</svg>`;
  }

  /** Where each branch's crown sits: alternating sides, climbing the trunk. */
  function layout(fams) {
    const X0 = 180;
    const cur = { '-1': -70, 1: -118 };
    const items = [];
    fams.forEach(function (f, i) {
      const n = f.words.length;
      const r = Math.min(78, 15 + 11.5 * Math.sqrt(n));
      const side = i % 2 ? 1 : -1;
      const cy = cur[side] - r - 26;
      cur[side] = cy - r;
      const off = Math.min(180 - r - 6, 52 + r * 1.15);
      items.push({ f: f, i: i, n: n, r: r, side: side, cx: X0 + side * off, cy: cy, off: off });
    });
    const top = Math.min(cur[-1], cur[1]);
    const G = -top + 34;
    const H = G + 64;
    items.forEach(function (o) {
      o.cy += G;
      o.ay = Math.min(G - 36, o.cy + o.r * 0.55 + 12);
    });
    const topY = items.length
      ? Math.min.apply(
          null,
          items.map(function (o) {
            return o.cy;
          })
        ) + 10
      : G - 60;
    return { items: items, G: G, H: H, X0: X0, topY: topY };
  }

  function treeSVG(D, shown, grownTo, ctx) {
    const fams = D.fams.slice(0, shown);
    const L = layout(fams);
    const items = L.items;
    const G = L.G;
    const H = L.H;
    const X0 = L.X0;
    const topY = L.topY;
    const rm = reducedMotion();
    const tw = function (y) {
      return 4 + 13 * ((y - topY) / (G - topY || 1));
    };
    const nWords = new Set(
      fams.reduce(function (a, f) {
        return a.concat(f.words);
      }, [])
    ).size;
    const cj = ctx.cj;
    let s = `<svg viewBox="0 0 360 ${H.toFixed(0)}" role="group" aria-label="${esc(
      t('garden.tree_label', 'Your tree: {roots} root branches, {words} words', {
        roots: fams.length,
        words: nWords,
      })
    )}">`;
    s +=
      '<defs><radialGradient id="gtglow"><stop offset="0" stop-color="var(--tr-moon)" stop-opacity=".5"/>' +
      '<stop offset="1" stop-color="var(--tr-moon)" stop-opacity="0"/></radialGradient></defs>' +
      '<circle cx="300" cy="70" r="70" fill="url(#gtglow)"/><circle cx="300" cy="70" r="22" fill="var(--tr-moon)" opacity=".9"/>';
    s += `<path d="M0 ${G} Q90 ${G - 6} 180 ${G} T360 ${G} V${H} H0Z" fill="var(--tr-soil)"/><path d="M0 ${G} Q90 ${G - 6} 180 ${G} T360 ${G}" stroke="var(--tr-leaf2)" stroke-width="3" fill="none"/>`;
    s += `<g stroke="var(--tr-bark)" fill="none" stroke-linecap="round" opacity=".75"><path d="M172 ${G + 2} c-14 12 -50 16 -86 22" stroke-width="4"/><path d="M188 ${G + 2} c12 14 42 20 80 22" stroke-width="4"/><path d="M180 ${G + 4} c-2 14 4 26 0 40" stroke-width="3"/><path d="M120 ${G + 20} c-12 4 -24 12 -34 22" stroke-width="2"/><path d="M240 ${G + 22} c14 4 26 12 34 20" stroke-width="2"/></g>`;
    s += `<text x="14" y="${H - 14}" font-size="11.5" fill="var(--ink-2)" font-family="var(--f-body)">${esc(ctx.flower)}</text>`;
    s += `<path class="trunk" style="transform-origin:180px ${G}px" d="M${X0 - 24} ${G + 2} C${X0 - 12} ${G - 40} ${X0 - 20} ${(G + topY) / 2} ${X0 - 4} ${topY} L${X0 + 4} ${topY} C${X0 + 4} ${(G + topY) / 2} ${X0 + 14} ${G - 40} ${X0 + 24} ${G + 2}Z" fill="var(--tr-bark)"/>`;
    s += `<path class="trunk" style="transform-origin:180px ${G}px" d="M${X0 - 6} ${G - 10} C${X0 - 4} ${G - 80} ${X0 - 3} ${(G + topY) / 2} ${X0 - 1} ${topY + 30}" stroke="var(--tr-bark2)" stroke-width="2" fill="none" opacity=".6"/>`;
    items.forEach(function (o) {
      const f = o.f;
      const i = o.i;
      const n = o.n;
      const r = o.r;
      const side = o.side;
      const cx = o.cx;
      const cy = o.cy;
      const ay = o.ay;
      const base = i >= grownTo && !rm ? (grownTo > 0 ? 0.1 : 0.9) + (i - grownTo) * 0.35 : 0;
      const ax = X0 + (side * tw(ay)) / 2;
      const sw = (3 + Math.sqrt(n) * 1.5).toFixed(1);
      const bx = cx - side * r * 0.25;
      const by = cy + r * 0.25;
      s += `<g class="crown" data-i="${i}" style="transform-origin:${ax.toFixed(0)}px ${ay.toFixed(0)}px;animation-duration:${(6 + (i % 4) * 1.3).toFixed(1)}s;animation-delay:-${(i * 1.7).toFixed(1)}s">`;
      s += `<path class="br" pathLength="1" style="--d:${base.toFixed(2)}s" d="M${ax.toFixed(1)} ${ay.toFixed(1)} Q${(X0 + side * o.off * 0.55).toFixed(1)} ${(ay - 6).toFixed(1)} ${bx.toFixed(1)} ${by.toFixed(1)}" stroke="var(--tr-bark)" stroke-width="${sw}" fill="none" stroke-linecap="round"/>`;
      const c = (r - 9) / Math.sqrt(n + 0.4);
      const bs = Math.max(5.5, Math.min(11, c * 0.62));
      const pos = f.words.map(function (w, k) {
        const a = k * 2.39996 + i;
        const rad = c * Math.sqrt(k + 0.5);
        return [cx + rad * Math.cos(a), cy + rad * Math.sin(a) * 0.86];
      });
      let twigs = '';
      let leaves = '';
      pos.forEach(function (p, k) {
        if (k % 2 === 0)
          twigs += `<path d="M${bx.toFixed(1)} ${by.toFixed(1)} L${p[0].toFixed(1)} ${p[1].toFixed(1)}"/>`;
        const a = k * 2.39996 + i + 1.2;
        const rad = c * Math.sqrt(k + 1) * 1.02;
        const lx = cx + rad * Math.cos(a);
        const ly = cy + rad * Math.sin(a) * 0.86;
        leaves += `<ellipse cx="${lx.toFixed(1)}" cy="${ly.toFixed(1)}" rx="${(bs * 0.95).toFixed(1)}" ry="${(bs * 0.42).toFixed(1)}" transform="rotate(${((a * 57.3) % 180).toFixed(0)} ${lx.toFixed(1)} ${ly.toFixed(1)})" fill="var(${k % 3 ? '--tr-leaf' : '--tr-leaf2'})" opacity=".85"/>`;
      });
      s += `<g class="fol" style="--d:${(base + 0.5).toFixed(2)}s"><g stroke="var(--tr-bark)" stroke-width="1.3" fill="none" opacity=".8">${twigs}</g>${leaves}</g>`;
      const hr = Math.max(bs + 2, Math.min(22, c * 0.8));
      f.words.forEach(function (w, k) {
        const x = pos[k][0];
        const y = pos[k][1];
        const label = `${w.w}, ${w.d}, ${t(STAGE[w.st][2], STAGE[w.st][3]).toLowerCase()}`;
        s += `<g class="bl" role="button" tabindex="0" data-f="${i}" data-w="${k}" aria-label="${esc(label)}" transform="translate(${x.toFixed(1)} ${y.toFixed(1)})"><circle class="hit" r="${hr.toFixed(1)}"/><g class="bud" style="--d:${(base + 0.75 + k * 0.035).toFixed(2)}s"><g class="fl">${flower(w.st, bs)}</g></g></g>`;
      });
      const px = X0 + side * 38;
      const py = ay + 21;
      const wd = 48;
      const plqLabel = t('garden.root_label', 'Root {root}, {gloss}, {n} words', {
        root: f.main,
        gloss: f.g,
        n: n,
      });
      s += `<g class="plq" role="button" tabindex="0" data-f="${i}" aria-label="${esc(plqLabel)}" style="--d:${(base + 0.35).toFixed(2)}s"><rect x="${(px - wd / 2).toFixed(1)}" y="${(py - 15).toFixed(1)}" width="${wd}" height="30" rx="9" fill="var(--surface)" stroke="var(--card-line)" stroke-width="1.2"/><text x="${(px - wd / 2 + 8).toFixed(1)}" y="${(py + 1).toFixed(1)}" dominant-baseline="central" class="${cj}" font-size="19" fill="var(--accent-text, var(--brand))">${esc(f.main)}</text><text x="${(px + wd / 2 - 7).toFixed(1)}" y="${(py + 1).toFixed(1)}" text-anchor="end" dominant-baseline="central" font-size="11" font-weight="700" fill="var(--ink-2)" font-family="var(--f-body)">${n}</text></g></g>`;
    });
    return s + '</svg>';
  }

  // ---- page ---------------------------------------------------------------

  const state = { D: null, shown: STEP, grown: 0, ctx: null };

  function bodyHTML(anim) {
    const D = state.D;
    const ctx = state.ctx;
    const shown = Math.min(state.shown, D.fams.length);
    if (anim) state.grown = 0;
    const grownTo = state.grown;
    const W = D.words;
    const count = function (stages) {
      return W.filter(function (w) {
        return stages.indexOf(w.st) !== -1;
      }).length;
    };
    const rest = D.fams.slice(shown);
    const stat = (n, key, fb) => `<div><b>${n}</b><span>${esc(t(key, fb))}</span></div>`;
    let m =
      '<div class="gt-stats">' +
      stat(W.length, 'garden.stat_words', 'words on the tree') +
      stat(D.fams.length, 'garden.stat_roots', 'roots') +
      stat(count('KP'), 'garden.stat_bloom', 'in bloom') +
      stat(count('LEU'), 'garden.stat_bud', 'still in bud') +
      '</div>';
    m += `<div class="gt-leg">${ORDER.split('')
      .map((k) => `<i>${icon(k)}${esc(t(STAGE[k][0], STAGE[k][1]))}</i>`)
      .join('')}</div>`;
    const petalsHTML = reducedMotion()
      ? ''
      : Array.from({ length: 7 }, function (_, k) {
          return `<i style="left:${8 + k * 13 + ((k * 37) % 9)}%;animation-duration:${11 + ((k * 7) % 6)}s;animation-delay:-${(k * 2.3).toFixed(1)}s"></i>`;
        }).join('');
    m += `<div class="gt-box${grownTo < shown ? ' grow' : ''}" id="gtbox">${treeSVG(D, shown, grownTo, ctx)}<div class="gt-petals" aria-hidden="true">${petalsHTML}</div></div>`;
    const more = shown < D.fams.length;
    m +=
      '<div class="gt-more"><p>' +
      esc(
        more
          ? t(
              'garden.showing',
              'Showing the {shown} biggest roots of {total}. The rest are still underground, below.',
              {
                shown: shown,
                total: D.fams.length,
              }
            )
          : t('garden.all_shown', 'All {total} roots are on the tree.', { total: D.fams.length })
      ) +
      ' ' +
      esc(
        t('garden.tap_hint', 'Tap a blossom for its word, or a root sign for the whole branch.')
      ) +
      '</p>' +
      (more
        ? `<button type="button" class="ld-btn" data-gt="more">${esc(
            t('garden.grow_more', 'Grow {n} more branches', {
              n: Math.min(STEP, D.fams.length - shown),
            })
          )}</button>`
        : '') +
      `<button type="button" class="ld-btn ld-btn--ghost" data-gt="replay">${esc(t('garden.replay', 'Watch it grow again'))}</button></div>`;
    if (rest.length) {
      m += `<h2 class="ld-h2">${esc(t('garden.underground', 'Roots still underground'))}</h2><div class="gt-rest">`;
      m += rest
        .map(function (f, j) {
          const label = `${f.main}, ${f.g}, ${f.words.length}`;
          return `<button type="button" data-gtf="${shown + j}" aria-label="${esc(label)}"><b class="${ctx.cj}">${esc(f.main)}</b><span>${f.words.length}</span></button>`;
        })
        .join('');
      m += '</div>';
    }
    let foot = t(
      'garden.foot',
      'A word with two characters sits on both of their roots, so it can grow on two branches.'
    );
    if (ctx.code === 'ja')
      foot +=
        ' ' +
        t('garden.foot_kana', 'Words written only in kana have no root and stay off the tree.');
    m += `<p class="gt-foot">${esc(foot)}</p>`;
    state.grown = shown;
    return m;
  }

  function wordHTML(fi, k) {
    const D = state.D;
    const cj = state.ctx.cj;
    const w = D.fams[fi].words[k];
    const chips = w.fams
      .map(function (F) {
        const i = D.fams.indexOf(F);
        return `<button type="button" data-gtfam="${i}"><b class="${cj}">${esc(F.main)}</b>${esc(F.g)} · ${F.words.length}</button>`;
      })
      .join('');
    return (
      closeButton() +
      `<div class="gt-pw"><span class="big ${cj}" id="gtpoph">${esc(w.w)}</span><div>${w.rd ? `<div class="rd">${esc(w.rd)}</div>` : ''}<div class="mean">${esc(w.d)}</div></div></div>` +
      `<div class="gt-stg">${icon(w.st)}<div>${esc(t(STAGE[w.st][0], STAGE[w.st][1]))}<small>${esc(t(STAGE[w.st][2], STAGE[w.st][3]))}</small></div></div>` +
      `<div class="gt-meter" role="img" aria-label="${esc(t('garden.sure', 'The app is {p}% sure you know this word.', { p: w.p }))}"><i style="width:${w.p}%"></i></div>` +
      `<p>${esc(t('garden.sure', 'The app is {p}% sure you know this word.', { p: w.p }))}</p>` +
      `<h4>${esc(w.fams.length > 1 ? t('garden.on_branches', 'On these branches') : t('garden.on_branch', 'On this branch'))}</h4>` +
      `<div class="gt-chips">${chips}</div>`
    );
  }

  function famHTML(fi) {
    const D = state.D;
    const cj = state.ctx.cj;
    const f = D.fams[fi];
    const total = f.words.length;
    const inBloom = f.words.filter(function (w) {
      return w.st === 'K' || w.st === 'P';
    }).length;
    const col = {
      K: 'var(--accent-text, var(--brand))',
      P: 'var(--tr-bl)',
      L: 'var(--tr-bls)',
      E: 'var(--tr-leaf)',
      U: 'var(--tr-leaf2)',
    };
    const bar = ORDER.split('')
      .map(function (k) {
        const n = f.words.filter(function (w) {
          return w.st === k;
        }).length;
        return n
          ? `<i style="width:${((n / total) * 100).toFixed(1)}%;background:${col[k]}"></i>`
          : '';
      })
      .join('');
    const sub =
      t('garden.root', 'Root {root}', { root: f.main }) +
      (f.alt ? ', ' + t('garden.also_written', 'also written {alt}', { alt: f.alt }) : '');
    const list = f.words
      .map(function (w, k) {
        return `<li><button type="button" data-gtfw="${fi}:${k}">${icon(w.st)}<span class="w ${cj}">${esc(w.w)}</span><span class="m">${esc(w.d)}</span></button></li>`;
      })
      .join('');
    return (
      closeButton() +
      `<div class="gt-fam"><span class="seal2 ${cj}" aria-hidden="true">${esc(f.main)}</span><div><h3 id="gtpoph">${esc(f.g || f.main)}</h3><small>${esc(sub)}</small></div></div>` +
      `<div class="gt-sbar" aria-hidden="true">${bar}</div>` +
      `<p>${esc(t('garden.in_bloom_of', '{n} of {total} words in bloom', { n: inBloom, total: total }))}${
        fi >= state.shown ? ' · ' + esc(t('garden.still_underground', 'still underground')) : ''
      }</p>` +
      `<ul class="gt-wl">${list}</ul>`
    );
  }

  function closeButton() {
    return `<button type="button" class="gt-x" data-gtclose aria-label="${esc(t('common.close', 'Close'))}"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/></svg></button>`;
  }

  // ---- pop-up ---------------------------------------------------------------

  let lastFocus = null;
  let openedAt = null;

  function overlay() {
    let ov = document.getElementById('gtov');
    if (!ov) {
      document.body.insertAdjacentHTML(
        'beforeend',
        '<div class="gt-ov" id="gtov" hidden><div class="gt-pop" id="gtpop" role="dialog" aria-modal="true" aria-labelledby="gtpoph"></div></div>'
      );
      ov = document.getElementById('gtov');
    }
    return ov;
  }

  function burst(x, y) {
    if (reducedMotion()) return;
    const g = document.getElementById('gtree');
    const c = g ? getComputedStyle(g).getPropertyValue('--tr-bl').trim() : '';
    for (let k = 0; k < 7; k++) {
      const p = document.createElement('i');
      p.className = 'gt-burst';
      p.style.left = x + 'px';
      p.style.top = y + 'px';
      if (c) p.style.background = c;
      document.body.appendChild(p);
      const a = (k / 7) * Math.PI * 2;
      const d = 40 + (k % 3) * 14;
      if (p.animate) {
        const an = p.animate(
          [
            { transform: 'translate(-50%,-50%) rotate(0) scale(1)', opacity: 1 },
            {
              transform: `translate(${Math.cos(a) * d - 5}px,${Math.sin(a) * d - 4}px) rotate(${200 + k * 30}deg) scale(.4)`,
              opacity: 0,
            },
          ],
          { duration: 700, easing: 'cubic-bezier(.2,.7,.3,1)' }
        );
        an.onfinish = function () {
          p.remove();
        };
      } else p.remove();
    }
  }

  function openPop(html, from) {
    const ov = overlay();
    const pop = document.getElementById('gtpop');
    const was = !ov.hidden;
    if (!was) lastFocus = document.activeElement;
    pop.innerHTML = html;
    ov.hidden = false;
    let x = window.innerWidth / 2;
    let y = window.innerHeight / 2;
    if (from && from.getBoundingClientRect) {
      const b = from.getBoundingClientRect();
      if (b.width || b.height) {
        x = b.left + b.width / 2;
        y = b.top + b.height / 2;
      }
    }
    openedAt = [x, y];
    if (pop.animate) {
      const r = pop.getBoundingClientRect();
      const ox = x - r.left;
      const oy = y - r.top;
      if (reducedMotion()) pop.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 160 });
      else if (was)
        pop.animate(
          [
            { opacity: 0.3, transform: 'translateY(8px)' },
            { opacity: 1, transform: 'none' },
          ],
          {
            duration: 260,
            easing: 'ease-out',
          }
        );
      else {
        pop.style.transformOrigin = `${ox}px ${oy}px`;
        pop.animate(
          [
            {
              clipPath: `circle(0px at ${ox}px ${oy}px)`,
              transform: 'scale(.55) rotate(-6deg)',
              opacity: 0.3,
            },
            {
              clipPath: `circle(140% at ${ox}px ${oy}px)`,
              transform: 'scale(1) rotate(0)',
              opacity: 1,
            },
          ],
          { duration: 560, easing: 'cubic-bezier(.2,.85,.25,1)' }
        );
        ov.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 300 });
      }
    }
    if (!was && from) burst(x, y);
    const close = pop.querySelector('[data-gtclose]');
    if (close) close.focus({ preventScroll: true });
  }

  function closePop() {
    const ov = document.getElementById('gtov');
    if (!ov || ov.hidden) return false;
    const pop = document.getElementById('gtpop');
    const done = function () {
      ov.hidden = true;
      pop.innerHTML = '';
      if (lastFocus && document.contains(lastFocus)) lastFocus.focus({ preventScroll: true });
    };
    if (pop.animate && !reducedMotion() && openedAt) {
      const r = pop.getBoundingClientRect();
      const ox = openedAt[0] - r.left;
      const oy = openedAt[1] - r.top;
      const a = pop.animate(
        [
          { clipPath: `circle(140% at ${ox}px ${oy}px)`, opacity: 1 },
          { clipPath: `circle(0px at ${ox}px ${oy}px)`, opacity: 0.4 },
        ],
        { duration: 320, easing: 'cubic-bezier(.5,0,.75,0)' }
      );
      ov.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 320 });
      a.onfinish = done;
    } else done();
    return true;
  }

  function redraw(anim) {
    const g = document.getElementById('gtree');
    if (g) g.innerHTML = bodyHTML(anim);
  }

  function onClick(e) {
    const el = e.target;
    if (!el.closest) return;
    const ov = document.getElementById('gtov');
    if (ov && !ov.hidden && (el === ov || el.closest('[data-gtclose]'))) {
      closePop();
      return;
    }
    if (!state.D) return;
    const btn = el.closest('[data-gt]');
    if (btn) {
      if (btn.dataset.gt === 'more') {
        state.shown = Math.min(state.D.fams.length, state.shown + STEP);
        const y = window.scrollY;
        redraw(false);
        window.scrollTo(0, y);
      } else {
        redraw(true);
      }
      return;
    }
    const bl = el.closest('.gtree .bl');
    if (bl) return openPop(wordHTML(+bl.dataset.f, +bl.dataset.w), bl);
    const pq = el.closest('.gtree .plq');
    if (pq) return openPop(famHTML(+pq.dataset.f), pq);
    const rb = el.closest('[data-gtf]');
    if (rb) return openPop(famHTML(+rb.dataset.gtf), rb);
    const fw = el.closest('[data-gtfw]');
    if (fw) {
      const parts = fw.dataset.gtfw.split(':');
      return openPop(wordHTML(+parts[0], +parts[1]), fw);
    }
    const fm = el.closest('[data-gtfam]');
    if (fm) {
      const fi = +fm.dataset.gtfam;
      openPop(famHTML(fi), fm);
      const crown = document.querySelector(`#gtree .crown[data-i="${fi}"]`);
      if (crown) {
        crown.classList.remove('hl');
        void crown.getBoundingClientRect();
        crown.classList.add('hl');
      }
    }
  }

  function onKey(e) {
    const ov = document.getElementById('gtov');
    if (e.key === 'Escape' && ov && !ov.hidden) {
      e.stopImmediatePropagation();
      closePop();
      return;
    }
    const g = e.target.closest && e.target.closest('.gtree .bl,.gtree .plq');
    if (g && (e.key === 'Enter' || e.key === ' ')) {
      e.preventDefault();
      g.dispatchEvent(new MouseEvent('click', { bubbles: true }));
    }
    if (e.key === 'Tab' && ov && !ov.hidden) {
      const f = Array.from(document.getElementById('gtpop').querySelectorAll('button'));
      if (!f.length) return;
      const first = f[0];
      const last = f[f.length - 1];
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    }
  }

  function show(id) {
    ['gtLoading', 'gtError', 'gtEmpty'].forEach(function (x) {
      const el = document.getElementById(x);
      if (el) el.classList.toggle('d-none', x !== id);
    });
    const tree = document.getElementById('gtree');
    if (tree) tree.classList.toggle('d-none', id !== 'gtree');
  }

  async function load() {
    const id = parseInt(localStorage.getItem('selectedLanguageId'), 10);
    const lang = id && window.LinguaLanguages ? window.LinguaLanguages.find(id) : null;
    const code = lang ? lang.code : '';
    const sub = document.getElementById('gtSubtitle');
    if (sub && lang) sub.textContent = lang.name;
    if (!id) {
      show('gtEmpty');
      return;
    }
    show('gtLoading');
    let payload;
    try {
      const res = await window.authFetch('/api/knowledge/root-garden?language_id=' + id);
      if (!res || !res.ok) throw new Error('status ' + (res && res.status));
      payload = await res.json();
    } catch {
      show('gtError');
      return;
    }
    if (!payload.supported) {
      document.getElementById('gtEmptyTitle').textContent = t(
        'garden.stems_title',
        'Stems are coming'
      );
      document.getElementById('gtEmptyBody').textContent = t(
        'garden.stems_body',
        'The tree grows from characters for now. For {lang} it will group words that share a stem.',
        { lang: lang ? lang.name : '' }
      );
      show('gtEmpty');
      return;
    }
    state.D = build(payload);
    if (!state.D.fams.length) {
      show('gtEmpty');
      return;
    }
    const flowerName = FLOWER[code] || FLOWER.zh;
    state.ctx = {
      code: code,
      cj: code === 'ja' ? 'gt-ja' : 'gt-zh',
      flower: t(flowerName[0], flowerName[1]),
    };
    state.shown = STEP;
    const tree = document.getElementById('gtree');
    tree.innerHTML = bodyHTML(true);
    show('gtree');
  }

  window.LinguaRootGarden = { build: build, layout: layout, flower: flower, treeSVG: treeSVG };

  if (window.__ldRootGardenNoInit) return;
  document.addEventListener('click', onClick, true);
  document.addEventListener('keydown', onKey);
  document.addEventListener('DOMContentLoaded', function () {
    const retry = document.getElementById('gtRetry');
    if (retry) retry.addEventListener('click', load);
    load();
  });
})();
