// "Due by exercise type" on the Practice page: how many overdue words wait at each
// step of the ladder, by the exercise each word gets next. The counts come from
// practice_due_breakdown (GET /api/study-session/word-stats?scope=practice), which
// reads the same list the review rounds serve. Pure functions, no DOM.

const num = (v) => Math.max(0, Number(v) || 0);

const typeName = (code, t) =>
  t(
    `exercises.type.${code}`,
    null,
    String(code)
      .replace(/_/g, ' ')
      .replace(/\b\w/g, (c) => c.toUpperCase())
  );

/** Rows in ladder order, then new-word drill reviews and flashcards. */
export function dueRows(due, t) {
  if (!due) return [];
  const rows = (due.ladder || []).map((r) => ({
    step: r.ladder_level,
    label: typeName(r.exercise_type, t),
    words: num(r.words),
  }));
  rows.push(
    {
      icon: 'fa-seedling',
      label: t('session.due.drill', null, 'New-word drill'),
      words: num(due.drill),
    },
    {
      icon: 'fa-clone',
      label: t('session.sheet.flashcards', null, 'Flashcards'),
      words: num(due.flashcards),
    }
  );
  return rows.filter((r) => r.words > 0);
}

/** HTML for the list; '' until the counts are known. */
export function renderDue(due, { t, esc }) {
  if (!due) return '';
  const rows = dueRows(due, t);
  const total = rows.reduce((s, r) => s + r.words, 0);
  const words =
    total === 1
      ? t('session.due.total_one', null, '1 word')
      : t('session.due.total', { n: total }, `${total} words`);
  const head =
    `<div class="session-sheet__head"><span>${esc(t('session.due.title', null, 'Reviews due, by exercise'))}</span>` +
    `<span class="ld-num">${total ? esc(words) : ''}</span></div>`;
  if (!total) {
    return `${head}<p class="ld-small ld-muted mb-0">${esc(t('session.due.none', null, 'All caught up. Nothing is due right now.'))}</p>`;
  }
  const max = Math.max(...rows.map((r) => r.words));
  const badge = (r) => {
    if (r.icon) return `<i class="fas ${r.icon}" aria-hidden="true"></i>`;
    const step = t('session.due.step', { n: r.step }, `Ladder step ${r.step}`);
    return `<span aria-hidden="true">${esc(String(r.step))}</span><span class="visually-hidden">${esc(step)}: </span>`;
  };
  return (
    head +
    `<ul class="session-sheet__list">${rows
      .map(
        (r) =>
          `<li class="session-due__row"><span class="session-due__step">${badge(r)}</span>` +
          `<span class="session-due__label">${esc(r.label)}` +
          `<span class="session-due__bar" aria-hidden="true"><i style="width:${Math.round((r.words / max) * 100)}%"></i></span></span>` +
          `<b class="ld-num">${esc(String(r.words))}</b></li>`
      )
      .join('')}</ul>`
  );
}
