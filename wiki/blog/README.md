---
title: LinguaDojo notebook (interactive articles)
type: overview
status: complete
last_updated: 2026-12-22
---

# LinguaDojo notebook

Nineteen interactive articles in plain language: how the app looks, how its learning algorithms work, and how it is built, each with its trade-offs. Open [index.html](index.html) in a browser. The articles describe the app on 2026-12-22, known faults included; the wiki pages they name are the reference when the two differ.

| Article | Part | In one line |
|---|---|---|
| [A learner’s day](a-learners-day.html) | Design | You open one link and work. The app decides what comes next, mixes it, and remembers where you stopped. |
| [Ink and lacquer](ink-and-lacquer.html) | Design | The look is paper, ink and one red seal. Most of the work went into something you should not notice: the page stays still. |
| [Fair matches](fair-matches.html) | Learning algorithms | Chess players have ratings, so that a computer can find each of them a good opponent. Here your opponent is a text. |
| [Do you know this word?](do-you-know-this-word.html) | Learning algorithms | The app never knows. It holds a probability for every meaning you have met, and changes its mind with each answer. |
| [The word ladder](the-word-ladder.html) | Learning algorithms | Recognising a word, recalling it and using it are different abilities. The ladder trains them in that order, and does not let one stand in for another. |
| [Meeting a new word](meeting-a-new-word.html) | Learning algorithms | New words used to get one exercise a day. That was too little to hold on to. Now each one gets a short, dense start. |
| [When to see a word again](when-to-see-it-again.html) | Learning algorithms | The best moment for a review is just before you forget. The app uses a well-known method to find it. For a long time it had copied that method wrong. |
| [Choosing the next test](choosing-the-next-test.html) | Learning algorithms | A test can match your level and still be full of words you have never seen. So the app asks two questions about each candidate. |
| [Planning the week](planning-the-week.html) | Learning algorithms | More time for weak skills sounds simple. The hard part is a skill you have hardly tried: is it weak, or just unknown? |
| [How many words do you know?](how-many-words.html) | Learning algorithms | Nobody can ask you about 12,000 words. Around fifty good questions are enough for an honest estimate, if it comes with its own margin of error. |
| [Translate and repair](translate-and-repair.html) | Learning algorithms | You read a passage in your own language and write it in the one you study. The app finds your mistakes, and then does not tell you the answer. |
| [How it fits together](how-it-fits-together.html) | How it is built | One server, one database, some files, and a few services that do what they are best at. Follow a request and you have seen most of it. |
| [Rules in the database](rules-in-the-database.html) | How it is built | Much of what the app decides is written in SQL and runs inside Postgres. It is the most unusual choice in the project. |
| [The content factory](the-content-factory.html) | How it is built | Every passage, question and exercise is written by language models. None of it is written while you wait, and none of it is trusted without a check. |
| [Half a gigabyte](half-a-gigabyte.html) | How it is built | The database plan allows 500 MB. On 17 November 2026 it held 523. What followed was a good lesson in what a database is for. |
| [Making it fast](making-it-fast.html) | How it is built | The server runs in California, the database in Sydney. Nearly every slow page comes down to that one sentence. |
| [Who may do what](who-may-do-what.html) | How it is built | The safest door is the one that does not exist. The browser used to have a door to the database. Now it has none. |
| [While you sleep](while-you-sleep.html) | How it is built | Some work suits nobody’s study time. A small timetable takes care of it, most of it within one hour. |
| [What was left out](what-was-left-out.html) | How it is built | You learn at least as much about a program from what was removed as from what is there. This one has removed a lot. |

## Files

- `*.html`: one file per article, plus `index.html`. Edit them directly.
- `blog.css`: the look (Dojo theme of [[decisions/ADR-081-ink-and-lacquer-redesign]], light and dark).
- `theme.js`: the Light / Dark switch at the top of every page. It follows the device until you choose, then remembers.
- `blog.js`: sliders, bars and line charts, without libraries. `labs-learning.js` and `labs-building.js`: the figures, one `lab('id', …)` per figure.
- `bundle.py`: joins everything into one page for publishing (`python wiki/blog/bundle.py OUT_DIR`).

The formulas in the figures are copies of the app's own. **When a formula changes, change its figure too.** `when-to-see-it-again.html` and `the-word-ladder.html` tell of faults repaired in December 2026 (TASK-1368, TASK-1369, TASK-1371 in [[tasklist/fixes-2026-12-22.tasks]]). The figures say so when they simulate or simplify: the drill order, the plan's random draws and the placement's question choice follow the app's rules but not its exact code.

The only outside request is Google Fonts; without it the pages fall back to system fonts. The blog is not part of the live website.

## Related Pages

- [[overview/project]], [[overview/project.tech]]
- [[algorithms/elo-ranking]], [[algorithms/vocabulary-ladder]], [[algorithms/practice-unified-score]]
