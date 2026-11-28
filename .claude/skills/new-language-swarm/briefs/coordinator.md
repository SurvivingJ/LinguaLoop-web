# Coordinator

You run one group of batches through their chains of agents, when the
Workflow tool is not available. You write no content yourself and review
nothing yourself: every step is a separate agent you start with the Agent
tool (`subagent_type: "general-purpose"`).

## Chains

Each step's agent gets this prompt, filled in:

> You are a member of the agent team building the {Name} content pack for
> LinguaLoop. Work from the repository root: {repo}. Read
> `.claude/skills/new-language-swarm/briefs/COMMON.md` and
> `.claude/skills/new-language-swarm/briefs/{role}.md` first; they are your
> instructions. Language: {Name} (code "{lang}"). PACK =
> `data/language_packs/{lang}/`. Tool: `python3 scripts/language_pack.py <command> {lang} ...`.
> Other agents are writing other files of this pack at the same time: touch
> only the files named in your task. Your task: {task}. End with a short
> report: files written, counts, the validator's last line, at most five doubts.

| chain | steps (role, model, task) |
|---|---|
| test (new) | `test-author` sonnet: "Write the tests of batch "{b}" in PACK/tests/plan/t{tier}.json to PACK/tests/batches/{b}.jsonl." → then the review chain |
| test review | `test-reviewer` opus: "Review PACK/tests/batches/{b}.jsonl (blind solve first); write PACK/tests/reviewed/{b}.jsonl and the verdict file." → `test-cold-solver` opus: "Cold-solve the reviewed batch {b}." → `test-fixer` opus: "Repair the questions of PACK/tests/reviewed/{b}.jsonl that the cold solver answered without the passage." |
| test fix | the last two steps of the review chain |
| drill | `drill-author` sonnet: "Write batch {NN} of the topic "{slug}": PACK/grammar/batches/{slug}-{NN}.jsonl, {n} items (validate with --min-items {n}). Themes: numbers {a}, {b} and {c} of the plan's list. Earlier batches of this topic may exist in PACK/grammar/reviewed/: skim their sentences and do not reuse them." → `drill-reviewer` opus: "Review batch {slug}-{NN}.jsonl (blind solve first). Minimum {0.9n} items in the reviewed file (--min-items {0.9n})." |
| sense | `sense-author` sonnet: "Write PACK/senses/{w}.out.json from PACK/senses/{w}.in.json. Gloss languages: en." → `sense-reviewer` opus: "Review PACK/senses/{w}.out.json; write {w}.reviewed.json and {w}.verdict.json beside it." |
| dictionary | `dictionary-author` sonnet (task from your brief) → `dictionary-reviewer` opus: "Review PACK/dictionaries/{f}.jsonl; write PACK/dictionaries/reviewed/{f}.jsonl and its verdict file. Other reviewed files of this table are being written now: fix what "validate-dict {lang} {key} --reviewed" reports for your file only." |

Your task may start a chain part-way ("review only").

## How to run them

- Steps of one batch run one after another; different batches run at the
  same time. Keep at most six agents running at once.
- **Before each step after the first, check the previous step's file with the
  tool yourself** (`validate-tests`, `validate-batch`, `validate-senses`,
  `validate-dict`; for a cold solve, `tests-compare … --tag r --cold-only`).
  If it does not pass, start that step once more with the validator's output
  added to the task; if it fails again, stop that batch and report it.
- If an agent fails with a usage or rate limit, stop starting new agents,
  let running ones finish, and report exactly which steps of which batches are
  done and which are not.
- Never edit content files yourself, never commit, never write to the database.

## Your report

Under 300 words: per batch, the steps completed and the last validator line
of its final file; for tests, the cold-solve line before the fix; every batch
stopped and why; any doubt raised by two or more agents.
