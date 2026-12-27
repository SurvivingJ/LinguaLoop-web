/**
 * Seal art for the seal calendar (ADR-081), drawn as SVG.
 *
 * Every language has two seals in colours from its own culture: a full seal
 * (the whole daily session) and a part seal (at least one activity).
 *   zh  gold leaf (imperial seals) / cinnabar paste (朱砂), square, white-text
 *   ja  murasaki (紫, highest court rank) / sumi ink (墨), round
 *   es  Talavera glaze, cobalt on tin white / terracotta tile
 *   de  gold foil (Goldprägung) / blind emboss (Prägesiegel)
 * Romance languages use the Spanish pair and every other language the German
 * pair until they get their own.
 *
 * The colours are part of the art, not the theme, so they are literal here.
 */

const DEFS_ID = 'ld-seal-defs';

const DEFS = `<defs>
<filter id="ldsPress" x="-10%" y="-10%" width="120%" height="120%"><feTurbulence type="fractalNoise" baseFrequency="0.22" numOctaves="2" seed="7" result="n"/><feColorMatrix in="n" type="matrix" values="0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 -7 5.1" result="a"/><feComposite in="SourceGraphic" in2="a" operator="in" result="s"/><feTurbulence type="fractalNoise" baseFrequency="0.06" numOctaves="2" seed="2" result="w"/><feDisplacementMap in="s" in2="w" scale="2" xChannelSelector="R" yChannelSelector="G"/></filter>
<filter id="ldsEdge" x="-10%" y="-10%" width="120%" height="120%"><feTurbulence type="fractalNoise" baseFrequency="0.07" numOctaves="2" seed="4" result="w"/><feDisplacementMap in="SourceGraphic" in2="w" scale="0.9" xChannelSelector="R" yChannelSelector="G"/></filter>
<linearGradient id="ldsLeaf" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#F0D891"/><stop offset=".45" stop-color="#D2A851"/><stop offset=".7" stop-color="#E6C77A"/><stop offset="1" stop-color="#A97C2F"/></linearGradient>
<linearGradient id="ldsMura" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#6E3A80"/><stop offset="1" stop-color="#4A2156"/></linearGradient>
<linearGradient id="ldsClay" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#C9764C"/><stop offset="1" stop-color="#9E4D2C"/></linearGradient>
<linearGradient id="ldsGlaze" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#FFFDF7"/><stop offset=".6" stop-color="#F1ECE0"/><stop offset="1" stop-color="#E4DCCB"/></linearGradient>
<radialGradient id="ldsFoil" cx=".35" cy=".3" r=".8"><stop offset="0" stop-color="#F6E2A4"/><stop offset=".55" stop-color="#D4AC58"/><stop offset="1" stop-color="#9C7428"/></radialGradient>
<radialGradient id="ldsBlind" cx=".4" cy=".35" r=".75"><stop offset="0" stop-color="#FBF6EC"/><stop offset="1" stop-color="#EDE3D1"/></radialGradient>
</defs>`;

/** Names and reasons for the legend ("Why these colours"); English fallbacks for i18n keys. */
export const SEAL_INFO = {
  zh: {
    full: ['seals.zh.full', 'Gold leaf'],
    part: ['seals.zh.part', 'Cinnabar'],
    fullWhy: ['seals.zh.full_why', 'Gold leaf, the colour of imperial seals'],
    partWhy: [
      'seals.zh.part_why',
      'Cinnabar seal paste (朱砂), used on Chinese seals for 2,000 years',
    ],
  },
  ja: {
    full: ['seals.ja.full', 'Murasaki'],
    part: ['seals.ja.part', 'Sumi ink'],
    fullWhy: ['seals.ja.full_why', 'Murasaki (紫), the purple of the highest court rank'],
    partWhy: ['seals.ja.part_why', 'Sumi ink (墨), the black of calligraphy'],
  },
  es: {
    full: ['seals.es.full', 'Talavera'],
    part: ['seals.es.part', 'Terracotta'],
    fullWhy: ['seals.es.full_why', 'Talavera glaze, cobalt blue on white tin glaze'],
    partWhy: ['seals.es.part_why', 'Terracotta clay (barro cocido), pressed like a floor tile'],
  },
  de: {
    full: ['seals.de.full', 'Gold foil'],
    part: ['seals.de.part', 'Blind emboss'],
    fullWhy: ['seals.de.full_why', 'Gold foil embossing (Goldprägung), as on a formal certificate'],
    partWhy: ['seals.de.part_why', 'A blind embossed seal (Prägesiegel), as on official papers'],
  },
};

const ROMANCE = ['es', 'it', 'fr', 'pt', 'ca', 'ro'];

/** The seal style for a language code: zh, ja, es (Romance) or de (everything else). */
export function sealStyle(code) {
  const c = String(code || '').toLowerCase();
  if (c === 'zh' || c === 'ja') return c;
  return ROMANCE.indexOf(c) !== -1 ? 'es' : 'de';
}

function esc(s) {
  return String(s).replace(
    /[&<>"]/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]
  );
}

function text(style, t, col, extra) {
  const chars = Array.from(String(t || ''));
  const n = chars.length || 1;
  if (style === 'zh' || style === 'ja') {
    const fs = n === 1 ? 60 : n === 2 ? 40 : 30;
    const font = style === 'ja' ? "'Shippori Mincho','Noto Serif JP'" : "'Noto Serif SC'";
    return `<text x="50" y="${50 + fs * 0.36}" text-anchor="middle" font-family="${font},serif" font-weight="700" font-size="${fs}" fill="${col}" ${extra || ''}>${esc(t)}</text>`;
  }
  const de = style === 'de';
  const cap = de ? 30 : 34;
  const wmax = de ? 58 : 60;
  const fs = Math.min(cap, Math.round((de ? 120 : 150) / Math.max(3, n)));
  const fit =
    n * fs * 0.5 > wmax || n > 5
      ? ` textLength="${Math.min(wmax, n * fs * 0.5)}" lengthAdjust="spacingAndGlyphs"`
      : '';
  return `<text x="50" y="${50 + fs * 0.33}" text-anchor="middle" font-family="'Cormorant Garamond',serif" font-weight="600" font-size="${fs}" fill="${col}"${fit} ${extra || ''}>${esc(t)}</text>`;
}

let maskSeq = 0;

/** The SVG body (no <svg> wrapper) of one seal. */
export function sealBody(style, kind, t) {
  const full = kind === 'full';
  const id = 'ldsm' + ++maskSeq;
  if (style === 'zh') {
    return full
      ? `<mask id="${id}"><rect width="100" height="100" fill="#fff"/>${text(style, t, '#000')}</mask><g filter="url(#ldsEdge)"><rect x="9" y="9" width="82" height="82" rx="3" fill="url(#ldsLeaf)" mask="url(#${id})"/><rect x="9" y="9" width="82" height="82" rx="3" fill="none" stroke="#8E6A26" stroke-width="1" opacity=".6"/></g>`
      : `<g filter="url(#ldsPress)" fill="none"><rect x="10" y="10" width="80" height="80" rx="2.5" stroke="#B0281A" stroke-width="6"/><rect x="18" y="18" width="64" height="64" stroke="#B0281A" stroke-width="1.2" opacity=".7"/>${text(style, t, '#B0281A')}</g>`;
  }
  if (style === 'ja') {
    return full
      ? `<mask id="${id}"><rect width="100" height="100" fill="#fff"/>${text(style, t, '#000')}<circle cx="50" cy="50" r="37" fill="none" stroke="#000" stroke-width="1.6"/></mask><g filter="url(#ldsPress)"><circle cx="50" cy="50" r="42" fill="url(#ldsMura)" mask="url(#${id})"/></g>`
      : `<g filter="url(#ldsPress)"><circle cx="50" cy="50" r="40" fill="none" stroke="#2A2522" stroke-width="5"/>${text(style, t, '#2A2522')}</g>`;
  }
  if (style === 'es') {
    const corners = [
      [15, 15],
      [85, 15],
      [15, 85],
      [85, 85],
    ]
      .map(
        ([x, y]) =>
          `<path d="M${x} ${y - 5} L${x + 5} ${y} L${x} ${y + 5} L${x - 5} ${y}Z" fill="#1E4C9A"/>`
      )
      .join('');
    return full
      ? `<g filter="url(#ldsEdge)"><rect x="8" y="8" width="84" height="84" rx="7" fill="url(#ldsGlaze)" stroke="#1E4C9A" stroke-width="4"/><rect x="15" y="15" width="70" height="70" rx="4" fill="none" stroke="#1E4C9A" stroke-width="1.2"/>${corners}${text(style, t, '#1E4C9A')}<path d="M18 22 Q40 14 70 18" stroke="#fff" stroke-width="3" opacity=".7" fill="none"/></g>`
      : `<g filter="url(#ldsEdge)"><rect x="8" y="8" width="84" height="84" rx="9" fill="url(#ldsClay)"/><rect x="14" y="14" width="72" height="72" rx="6" fill="none" stroke="#7A3519" stroke-width="1.4"/><rect x="15" y="15" width="72" height="72" rx="6" fill="none" stroke="#E3976E" stroke-width=".8" opacity=".7"/>${text(style, t, '#E3976E', 'transform="translate(.9 .9)" opacity=".7"')}${text(style, t, '#6E2C12')}</g>`;
  }
  const dots = (n) =>
    Array.from({ length: n }, (_, i) => {
      const a = (i / n) * Math.PI * 2;
      return `<circle cx="${(50 + 38 * Math.cos(a)).toFixed(1)}" cy="${(50 + 38 * Math.sin(a)).toFixed(1)}" r="1.5"/>`;
    }).join('');
  const hi = full ? '#FFF3C8' : '#FFFFFF';
  const lo = full ? '#7E5A1C' : '#A39275';
  const mid = full ? '#B9913F' : '#E3D7C1';
  const base = full ? 'url(#ldsFoil)' : 'url(#ldsBlind)';
  const layer = (c, dx) =>
    `<g transform="translate(${dx} ${dx})" fill="${c}" stroke="${c}"><circle cx="50" cy="50" r="43" fill="none" stroke-width="1.6"/><circle cx="50" cy="50" r="33" fill="none" stroke-width="1"/><g stroke="none">${dots(28)}</g>${text(style, t, c, 'stroke="none"')}</g>`;
  return `<circle cx="50" cy="50" r="46" fill="${base}"/>${full ? '' : '<circle cx="50" cy="50" r="46" fill="none" stroke="#D8CBB2" stroke-width=".8"/>'}${layer(hi, -0.9)}${layer(lo, 0.9)}${layer(mid, 0)}`;
}

/** One seal as an <svg> string. withDefs embeds the gradients (for a standalone picture). */
export function sealSvg(style, kind, t, { size = '100%', withDefs = false } = {}) {
  return `<svg viewBox="0 0 100 100" width="${size}" height="${size}" aria-hidden="true" focusable="false" class="ld-sealsvg">${withDefs ? DEFS : ''}${sealBody(style, kind, t)}</svg>`;
}

/** Put the shared gradients and filters in the page once. */
export function ensureDefs(doc = document) {
  if (doc.getElementById(DEFS_ID)) return;
  const holder = doc.createElement('div');
  holder.innerHTML = `<svg id="${DEFS_ID}" width="0" height="0" style="position:absolute" aria-hidden="true" focusable="false">${DEFS}</svg>`;
  doc.body.insertBefore(holder.firstChild, doc.body.firstChild);
}

export { DEFS as SEAL_DEFS };
