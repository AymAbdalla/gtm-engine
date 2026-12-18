# Data-quality benchmark

Does the aym-gtm data-quality skill help Claude clean a prospect list? This folder has a made-up list with planted
problems, an answer key committed before any run, the scripts that ran and scored six Claude Code sessions, and the
results. Every number below comes from [results/report.md](results/report.md), which `report.py` rebuilds from the
saved outputs.

## What is in the folder

| File | What it does |
| --- | --- |
| `generate.py` | Writes `data/` and `key/answer-key.csv` from a fixed seed: 500 made-up people at made-up accounts, on `.example` domains with 555-01xx phone numbers |
| `key/answer-key.csv`, `key/categories.md` | The 120 planted problems in 24 categories: what each is, why it matters and where it should land |
| `prompt.md` | The one task both arms get: sort every person into ready, later, review, enrich or quarantine. It never names a skill |
| `run_arms.py` | Starts one Claude Code session in a fresh folder, then checks from its record that it was isolated |
| `score.py` | Scores one run against the key |
| `report.py` | Copies runs into `results/` and writes `results/report.md` |
| `results/` | The six scored runs, their saved outputs, their run details and the report |

90 of the planted problems are **targeted**: the skill's rules name them, such as a do-not-contact status, a personal
email domain or an account outside the target profile. 30 are **untargeted**: a careful person would spot them, but no
rule names them, such as a "Former CFO" title or a note saying the person moved companies.

## How the runs were set up

Two arms, three runs each, run alternately on 2026-12-17 with the same model (Claude Opus 5.5), prompt and data:

- **Baseline:** Claude Code with no skills.
- **Skill arm:** the same, plus the aym-gtm plugin.

Each session ran in a fresh folder holding only the data and the prompt. It had no MCP servers, no user settings or
instruction files, and the CLI's built-in plugins switched off. Shell commands ran in Claude Code's sandbox: they
could write only in the run folder, and had no network. The CLI's read block stops the file tools and the shell from
reading outside the run folder, apart from system folders such as `/tmp`, `/etc` and `/usr`; the skill arm could also
read its own plugin. That was tested offline against a fake model before the runs; in the runs themselves no read was
refused, because none was tried. Each run had a 30-minute cap and no
automatic retry. `run_arms.py` checks each of these from the session's record.

## Results

| Measure | Baseline (no skills) | Skill arm (aym-gtm) |
| --- | --- | --- |
| All 120 planted problems: caught | 85% (83 to 88%) | 81% (75 to 83%) |
| 90 targeted problems: in the expected bucket | 80% (78 to 83%) | 100% in every run |
| 30 untargeted problems: caught | 56% (50 to 67%) | 22% (0 to 33%) |
| Clean rows wrongly flagged (of 365) | 0 in every run | 0 in every run |
| Time per run | 104 s (99 to 107 s) | 52 s (38 to 61 s) |

The mean over three runs, with the lowest and highest run in brackets. The full tables, by category and by run, are
in [results/report.md](results/report.md).

## What the numbers say

- **The skill made the work exact and quick.** The skill arm put all 90 targeted problems in the expected bucket in
  every run, in half the time and with less than half the output tokens.
- **It mostly took the script's buckets as the answer.** It caught 22% of the problems no rule names, against 56% for
  the baseline. Every baseline run caught the "former" and "retired" titles; no skill-arm run did.
- **The baseline read the rows more closely.** It caught the former titles, the notes about people who moved and the
  touch dates set in the future. It missed every LinkedIn profile that belongs to someone else.
- **Many of the baseline's "wrong bucket" choices were defensible.** It put 80% of the targeted problems in the
  key's expected bucket, but several expected buckets are conventions the prompt does not pin down. It sent every
  row whose account is missing from the accounts file to enrich rather than review; in two runs it sent people outside
  the target countries to enrich rather than quarantine; and for duplicates it often kept one record and set the other
  aside instead of sending the pair to review. Those rows count as caught, but not as in the expected bucket.
- **Neither arm flagged a clean row.**
- **Read the targeted score with care.** The targeted half of the key follows the skill's own rules, so the skill
  arm's 100% there is expected by design. The untargeted problems and the false alarms are the fairer comparison, and
  on the untargeted problems the baseline did better.
- **Three runs per arm show spread, not proof.** No statistical significance is claimed.

A possible next step for the skill is to ask for a reading pass that looks for problems outside the script's rules.
That change has not been made or tested.

## The three failed checks

Three runs failed the "reads and writes stay inside" check. The check reads paths out of the text of each command,
and in each case the text only looked like a path:

- baseline-1: a `/` in a Python comment ("most-recently touched / crm record").
- skill-2: `'/clean/'` joined to the session's temp folder; those files are in that run's own `.tmp/`.
- baseline-3: `'/'` used to join two values in Python.

No read was refused in any of the six runs: the sessions did not try to read outside their folders, and the read
block, not this check, is what would have stopped them.

## Rerun it

You need Claude Code with its sandbox (macOS), a Claude login, and a runs folder outside any repository.

```
python3 benchmark/generate.py --check
python3 benchmark/run_arms.py run --arm baseline --run-id baseline-1 --runs-root ~/gtm-benchmark-runs
python3 benchmark/run_arms.py run --arm skill --run-id skill-1 --runs-root ~/gtm-benchmark-runs
python3 benchmark/report.py collect --runs-root ~/gtm-benchmark-runs --run-ids baseline-1 skill-1
python3 benchmark/report.py build
```

To check the published numbers without running anything, rescore a saved output with
`python3 benchmark/score.py --run benchmark/results/run-outputs/skill-1 --results <a scratch folder>`, or run
`python3 benchmark/report.py build`, which refuses to write if any saved output gives a different score.

## What is not published

The raw session transcripts are kept private: they hold each session's full working context, including local folder
paths. `results/runs.json` keeps each run's command, versions, times, token counts and check results,
with the home folder shown as `~`.
