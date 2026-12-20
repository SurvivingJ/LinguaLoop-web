/* Dual Translation — error profile (TASK-611; plain-language rebuild 2026-12-12).
 *
 * GET /api/dual-translation/profile ->
 *   { entries: [{ subtype, l1_language, l2_language, count, severity_rank,
 *                 remediation_status, trend, title, what, text_lang, word_level }] }
 * GET /api/dual-translation/profile/<l2>/<subtype> (on first open of a type) ->
 *   { title, what, tip, lang, word_level, mistakes: [...], words: [...],
 *     examples: [...], from_your_tests: [...] }   (services/dual_translation/profile_view.py)
 *
 * One section per study language. Each mistake type is a card with a plain name and
 * one line on what it means; tapping it shows the learner's own mistakes with the
 * correction, the words to learn (word-level types), correct examples and sentences
 * from tests they have done. Types seen once are folded away; sorted ones are listed
 * last. severity_rank is never shown (the page tracks a shrinking profile, not a score).
 */
(function () {
  'use strict';

  const el = {};
  const LANG_NAME = { en: 'English', zh: 'Chinese', ja: 'Japanese' };

  function tr(key, params) {
    return window.LinguaI18n && window.LinguaI18n.t ? window.LinguaI18n.t(key, params) : key;
  }

  // The translation, or `fallback` (with {params} filled) when the key is missing.
  function label(key, fallback, params) {
    const v = tr(key, params);
    if (v == null || v === key) {
      return String(fallback).replace(/\{(\w+)\}/g, (m, k) =>
        params && k in params ? params[k] : m
      );
    }
    return v;
  }

  function escapeHtml(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function humanize(slug) {
    if (!slug) return '';
    return String(slug)
      .replace(/_/g, ' ')
      .replace(/^\w/, (c) => c.toUpperCase());
  }

  function langAttr(code) {
    return code ? ' lang="' + escapeHtml(code) + '"' : '';
  }

  // Server offsets count code points; wrap each [start, end) range in <tag>. A zero-width
  // range is a caret where something is missing.
  function markup(text, ranges, tag) {
    const chars = Array.from(String(text || ''));
    const marks = (ranges || [])
      .filter((r) => Array.isArray(r) && r.length === 2 && r[1] >= r[0])
      .map((r) => [Math.max(0, r[0] | 0), Math.min(chars.length, r[1] | 0)])
      .sort((a, b) => a[0] - b[0] || a[1] - b[1]);
    let html = '';
    let pos = 0;
    marks.forEach((r) => {
      if (r[0] < pos) return;
      html += escapeHtml(chars.slice(pos, r[0]).join(''));
      if (r[1] > r[0])
        html += '<' + tag + '>' + escapeHtml(chars.slice(r[0], r[1]).join('')) + '</' + tag + '>';
      else html += '<span class="dtp-gap" aria-hidden="true">‸</span>';
      pos = r[1];
    });
    return html + escapeHtml(chars.slice(pos).join(''));
  }

  async function init() {
    cacheEls();
    try {
      if (window.LinguaI18n && window.LinguaI18n.init) {
        await window.LinguaI18n.init();
      }
    } catch (e) {
      /* i18n is best-effort; fall back to embedded defaults */
    }
    document.querySelectorAll('[data-dt-t]').forEach(function (node) {
      node.textContent = label(node.dataset.dtT, node.textContent);
    });
    await load();
  }

  function cacheEls() {
    [
      'dtpLoading',
      'dtpError',
      'dtpEmpty',
      'dtpResolvedBanner',
      'dtpActiveLabel',
      'dtpActiveList',
      'dtpResolvedSection',
      'dtpResolvedList',
    ].forEach(function (id) {
      const key = id.charAt(3).toLowerCase() + id.slice(4);
      el[key] = document.getElementById(id);
    });
  }

  async function load() {
    let resp;
    try {
      resp = await window.authFetch('/api/dual-translation/profile');
    } catch (e) {
      return showError(
        label('dual_translation.profile.error_load', "Couldn't load your error profile.")
      );
    }
    if (!resp || !resp.ok) {
      return showError(
        label('dual_translation.profile.error_load', "Couldn't load your error profile.") +
          (resp ? ' (' + resp.status + ')' : '')
      );
    }
    const data = await resp.json();
    el.loading.style.display = 'none';
    render(data.entries || []);
  }

  function showError(message) {
    el.loading.style.display = 'none';
    el.error.textContent = message;
    el.error.style.display = 'block';
  }

  function render(entries) {
    if (!entries.length) {
      el.empty.style.display = 'block';
      return;
    }
    // Server order is severity_rank DESC; grouping keeps that order inside each group.
    const active = entries.filter((e) => e.remediation_status !== 'resolved');
    const resolved = entries.filter((e) => e.remediation_status === 'resolved');
    const langs = [];
    active.forEach((e) => {
      if (langs.indexOf(e.l2_language) < 0) langs.push(e.l2_language);
    });

    if (resolved.length) {
      el.resolvedBanner.style.display = 'flex';
      el.resolvedBanner.textContent =
        '🎉 ' +
        label('dual_translation.profile.resolved_banner', '{count} sorted', {
          count: resolved.length,
        });
    }

    if (active.length) {
      el.activeLabel.style.display = 'block';
      el.activeList.innerHTML = langs
        .map((code) =>
          languageBlock(
            code,
            active.filter((e) => e.l2_language === code),
            langs.length > 1
          )
        )
        .join('');
    }

    if (resolved.length) {
      el.resolvedSection.style.display = 'block';
      el.resolvedList.innerHTML = resolved.map((e) => buildCard(e, true)).join('');
    }

    document.querySelectorAll('.dtp-type').forEach(function (card) {
      card.addEventListener('toggle', function () {
        if (card.open) openDetail(card);
      });
    });
  }

  function languageName(code) {
    return label(
      'dual_translation.profile.lang.' + code,
      LANG_NAME[code] || String(code || '').toUpperCase()
    );
  }

  // One study language: the types seen more than once, then the ones seen once, folded.
  function languageBlock(code, entries, withHeading) {
    const main = entries.filter((e) => (e.count | 0) > 1);
    const once = entries.filter((e) => (e.count | 0) <= 1);
    let html = '<section class="dtp-lang" data-l2="' + escapeHtml(code) + '">';
    if (withHeading)
      html += '<h2 class="dtp-lang-name">' + escapeHtml(languageName(code)) + '</h2>';
    html += '<div class="ld-rowlist">' + main.map((e) => buildCard(e, false)).join('') + '</div>';
    if (once.length) {
      html +=
        '<details class="dtp-once"><summary>' +
        escapeHtml(
          label('dual_translation.profile.seen_once', 'Seen once ({n})', { n: once.length })
        ) +
        '</summary><div class="ld-rowlist">' +
        once.map((e) => buildCard(e, false)).join('') +
        '</div></details>';
    }
    return html + '</section>';
  }

  // Status -> tag colour, and the plain words shown for it.
  const STATUS_TAG = {
    resolved: 'ld-tag--ok',
    drilling: 'ld-tag--brand',
    queued: 'ld-tag--brand',
    watching: '',
  };
  const STATUS_TEXT = {
    watching: 'Keeping an eye on it',
    queued: 'Coming up in your practice',
    drilling: 'In your practice',
    resolved: 'Sorted',
  };

  function statusLabel(status) {
    return label(
      'dual_translation.profile.status.' + status,
      STATUS_TEXT[status] || humanize(status)
    );
  }

  // "Fewer than before" / "More than before": never a percentage that reads as a score.
  function trendText(trend) {
    if (!trend || trend.delta_pct == null) return '';
    if (trend.delta_pct === 0)
      return label('dual_translation.profile.trend_flat', 'About the same as before');
    return trend.delta_pct < 0
      ? label('dual_translation.profile.trend_down', 'Fewer than before')
      : label('dual_translation.profile.trend_up', 'More than before');
  }

  function countText(n) {
    return (n | 0) <= 1
      ? label('dual_translation.profile.count_one', 'Once recently')
      : label('dual_translation.profile.count_many', '{n} times recently', { n: n | 0 });
  }

  function buildCard(entry, withLanguage) {
    const status = entry.remediation_status || 'watching';
    const tag = STATUS_TAG[status] === undefined ? '' : STATUS_TAG[status];
    const trend = trendText(entry.trend);
    const trendCls =
      !entry.trend || entry.trend.delta_pct == null
        ? ''
        : entry.trend.delta_pct < 0
          ? 'down'
          : entry.trend.delta_pct > 0
            ? 'up'
            : 'flat';
    const meta =
      escapeHtml(countText(entry.count)) +
      (trend
        ? ' · <span class="dtp-trend ' + trendCls + '">' + escapeHtml(trend) + '</span>'
        : '') +
      (withLanguage ? ' · ' + escapeHtml(languageName(entry.l2_language)) : '');
    return (
      '<details class="dtp-type status-' +
      escapeHtml(status) +
      '" data-l2="' +
      escapeHtml(entry.l2_language || '') +
      '" data-subtype="' +
      escapeHtml(entry.subtype || '') +
      '">' +
      '<summary class="dtp-card ld-trow">' +
      '<div class="dtp-card-main ld-trow__mid">' +
      '<b class="dtp-subtype"' +
      langAttr(entry.text_lang) +
      '>' +
      escapeHtml(entry.title || humanize(entry.subtype)) +
      '</b>' +
      (entry.what
        ? '<span class="dtp-what"' +
          langAttr(entry.text_lang) +
          '>' +
          escapeHtml(entry.what) +
          '</span>'
        : '') +
      '<small class="dtp-meta">' +
      meta +
      '</small>' +
      '</div>' +
      '<span class="dtp-status ld-tag ' +
      tag +
      '">' +
      escapeHtml(statusLabel(status)) +
      '</span>' +
      '</summary>' +
      '<div class="dtp-detail" aria-live="polite"></div>' +
      '</details>'
    );
  }

  // ---------------------------------------------------------------- detail

  async function openDetail(card) {
    const box = card.querySelector('.dtp-detail');
    if (!box || card.dataset.loaded === '1' || card.dataset.loading === '1') return;
    card.dataset.loading = '1';
    box.innerHTML =
      '<p class="dtp-detail-note">' +
      escapeHtml(label('dual_translation.profile.loading', 'Loading…')) +
      '</p>';
    let data = null;
    try {
      const resp = await window.authFetch(
        '/api/dual-translation/profile/' +
          encodeURIComponent(card.dataset.l2) +
          '/' +
          encodeURIComponent(card.dataset.subtype)
      );
      if (resp && resp.ok) data = await resp.json();
    } catch (e) {
      data = null;
    }
    card.dataset.loading = '';
    if (!data) {
      box.innerHTML =
        '<button type="button" class="dtp-retry ld-btn">' +
        escapeHtml(
          label('dual_translation.profile.detail_error', "Couldn't load this. Try again")
        ) +
        '</button>';
      box.querySelector('.dtp-retry').addEventListener('click', function () {
        openDetail(card);
      });
      return;
    }
    card.dataset.loaded = '1';
    card._detail = data;
    box.innerHTML = detailHtml(data, card.dataset.l2);
    box.addEventListener('click', function (e) {
      const btn = e.target.closest && e.target.closest('.dtp-move');
      if (btn && !btn.disabled) moveWord(card, btn);
    });
  }

  function wordGroupHtml(words, group, head, L2) {
    if (!words.length) return '';
    const move =
      group === 'new'
        ? label('dual_translation.profile.move_mixed', 'I knew it, I mixed them up')
        : label('dual_translation.profile.move_new', 'It was new to me');
    return (
      head +
      '<p class="dtp-detail-note">' +
      escapeHtml(
        group === 'new'
          ? label('dual_translation.profile.new_words_what', 'Words you didn’t know yet.')
          : label(
              'dual_translation.profile.mixed_words_what',
              'Words you know but used in the wrong place.'
            )
      ) +
      '</p><ul class="dtp-words dtp-words--' +
      group +
      '">' +
      words
        .map(function (w) {
          const ids = (w.error_ids || []).join(',');
          return (
            '<li><span' +
            L2 +
            '><del>' +
            escapeHtml(w.wrote) +
            '</del> → <b>' +
            escapeHtml(w.use) +
            '</b></span>' +
            (w.times > 1
              ? ' <span class="dtp-times">' +
                escapeHtml(label('dual_translation.profile.times', '×{n}', { n: w.times | 0 })) +
                '</span>'
              : '') +
            (ids
              ? ' <button type="button" class="dtp-move ld-btn" data-ids="' +
                escapeHtml(ids) +
                '" data-to="' +
                (group === 'new' ? 'mixed' : 'new') +
                '">' +
                escapeHtml(move) +
                '</button>'
              : '') +
            '</li>'
          );
        })
        .join('') +
      '</ul>'
    );
  }

  // Move one word to the other group: save the answer, then redraw the open detail.
  async function moveWord(card, btn) {
    const data = card._detail;
    const ids = String(btn.dataset.ids || '')
      .split(',')
      .map(Number)
      .filter((n) => n > 0);
    const to = btn.dataset.to;
    if (!data || !ids.length || (to !== 'new' && to !== 'mixed')) return;
    btn.disabled = true;
    let ok = false;
    try {
      const resp = await window.authFetch('/api/dual-translation/word-known', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ error_ids: ids, answer: to }),
      });
      ok = !!(resp && resp.ok);
    } catch (e) {
      ok = false;
    }
    if (!ok) {
      btn.disabled = false;
      btn.textContent = label('dual_translation.profile.move_error', "Couldn't save. Try again");
      return;
    }
    (data.words || []).forEach(function (w) {
      if ((w.error_ids || []).join(',') === ids.join(',')) w.group = to;
    });
    card.querySelector('.dtp-detail').innerHTML = detailHtml(data, card.dataset.l2);
  }

  function heading(key, fallback) {
    return '<h3 class="dtp-h">' + escapeHtml(label(key, fallback)) + '</h3>';
  }

  function detailHtml(d, l2) {
    const L2 = langAttr(l2);
    const L1 = langAttr(d.lang);
    let html = '';
    if (d.tip) html += '<p class="dtp-tip"' + L1 + '>💡 ' + escapeHtml(d.tip) + '</p>';

    const mistakes = Array.isArray(d.mistakes) ? d.mistakes : [];
    html += heading('dual_translation.profile.your_mistakes', 'Your mistakes');
    if (!mistakes.length) {
      html +=
        '<p class="dtp-detail-note">' +
        escapeHtml(label('dual_translation.profile.no_mistakes', 'No recent examples to show.')) +
        '</p>';
    } else {
      html +=
        '<ul class="dtp-mistakes">' +
        mistakes
          .map(function (m) {
            const times =
              m.times > 1
                ? ' <span class="dtp-times">' +
                  escapeHtml(label('dual_translation.profile.times', '×{n}', { n: m.times | 0 })) +
                  '</span>'
                : '';
            const mine = m.missing
              ? ''
              : '<div class="dtp-pair dtp-mine"><span class="dtp-tag">' +
                escapeHtml(label('dual_translation.profile.you_wrote', 'You wrote')) +
                times +
                '</span><span class="dtp-sent"' +
                L2 +
                '>' +
                markup(m.learner_sentence, m.learner_marks, 'del') +
                '</span></div>';
            const better =
              '<div class="dtp-pair dtp-better"><span class="dtp-tag">' +
              escapeHtml(
                m.missing
                  ? label('dual_translation.profile.left_out', 'You left out')
                  : label('dual_translation.profile.better', 'Better')
              ) +
              (m.missing ? times : '') +
              '</span><span class="dtp-sent"' +
              L2 +
              '>' +
              markup(m.corrected_sentence, m.corrected_marks, 'b') +
              '</span></div>';
            const why = m.explanation
              ? '<p class="dtp-why"' + L1 + '>' + escapeHtml(m.explanation) + '</p>'
              : '';
            return '<li>' + mine + better + why + '</li>';
          })
          .join('') +
        '</ul>';
    }

    const words = Array.isArray(d.words) ? d.words : [];
    if (d.word_level && words.some((w) => w.group)) {
      // Wrong-word mistakes: words the learner did not know, and words they mixed up. The
      // grader's guess places each word; the learner's answer moves it (POST /word-known).
      html += wordGroupHtml(
        words.filter((w) => w.group !== 'mixed'),
        'new',
        heading('dual_translation.profile.new_words', 'New words'),
        L2
      );
      html += wordGroupHtml(
        words.filter((w) => w.group === 'mixed'),
        'mixed',
        heading('dual_translation.profile.mixed_words', 'Mixed-up words'),
        L2
      );
    } else if (d.word_level && words.length) {
      html +=
        heading('dual_translation.profile.words', 'Words to learn') +
        '<ul class="dtp-words">' +
        words
          .map(function (w) {
            return (
              '<li><span' +
              L2 +
              '><del>' +
              escapeHtml(w.wrote) +
              '</del> → <b>' +
              escapeHtml(w.use) +
              '</b></span>' +
              (w.times > 1
                ? ' <span class="dtp-times">' +
                  escapeHtml(label('dual_translation.profile.times', '×{n}', { n: w.times | 0 })) +
                  '</span>'
                : '') +
              '</li>'
            );
          })
          .join('') +
        '</ul>';
    }

    const examples = Array.isArray(d.examples) ? d.examples : [];
    if (examples.length) {
      html +=
        heading('dual_translation.profile.examples', 'Correct examples') +
        '<ul class="dtp-examples">' +
        examples
          .map(function (x) {
            return (
              '<li><span class="dtp-sent"' +
              L2 +
              '>' +
              markup(x.text, x.marks, 'b') +
              '</span>' +
              (x.gloss
                ? '<span class="dtp-gloss"' +
                  langAttr(x.gloss_lang) +
                  '>' +
                  escapeHtml(x.gloss) +
                  '</span>'
                : '') +
              (x.not
                ? '<span class="dtp-not">' +
                  escapeHtml(label('dual_translation.profile.not', 'Not')) +
                  ': <s' +
                  L2 +
                  '>' +
                  escapeHtml(x.not) +
                  '</s></span>'
                : '') +
              '</li>'
            );
          })
          .join('') +
        '</ul>';
    }

    const fromTests = Array.isArray(d.from_your_tests) ? d.from_your_tests : [];
    if (fromTests.length) {
      html +=
        heading('dual_translation.profile.from_tests', "From tests you've done") +
        '<ul class="dtp-examples">' +
        fromTests
          .map(function (x) {
            return (
              '<li><span class="dtp-sent"' +
              L2 +
              '>' +
              markup(x.text, x.marks, 'b') +
              '</span>' +
              (x.gloss
                ? '<span class="dtp-gloss"' +
                  langAttr(x.gloss_lang) +
                  '>' +
                  escapeHtml(x.gloss) +
                  '</span>'
                : '') +
              '</li>'
            );
          })
          .join('') +
        '</ul>';
    }
    return html;
  }

  document.addEventListener('DOMContentLoaded', init);
})();
