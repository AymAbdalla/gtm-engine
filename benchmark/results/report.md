# Data-quality benchmark: results

Written by `report.py build` from the files in this folder; do not edit it by hand. Running `python3 benchmark/report.py build` again rescores every saved output with score.py's code and refuses to write if any number differs, so it is also the check that this report matches the outputs.

## What was run

- 6 runs, in this order: baseline-1, skill-1, baseline-2, skill-2, baseline-3, skill-3. From 2026-12-17T17:39:46Z to 2026-12-17T17:47:36Z (UTC).
- Model: claude-opus-5-5.
- Claude Code: 2.1.346 (Claude Code).
- Repository commit: 16a0d55feee3a0647f4fd76da77c8e3b3eadaf35.
- Uncommitted changes in the repository during the runs: none.
- Data and answer key last changed in commit ec91388 at 2026-12-17T01:23:19Z, before the first run started.
- The same prompt in every run (sha256 recorded in runs.json).
- The same data in every run (sha256 recorded in runs.json).
- Time cap: 30 minutes per run; no automatic retry.
- Baseline (no skills) command: `claude -p --model claude-opus-5-5 --setting-sources project --strict-mcp-config --permission-mode dontAsk --settings <settings in runs.json> --tools Read,Write,Edit,Bash,Skill --allowedTools Read Write Edit Skill Bash --output-format stream-json --verbose --include-hook-events --no-session-persistence --disable-slash-commands`
- Skill arm (aym-gtm) command: `claude -p --model claude-opus-5-5 --setting-sources project --strict-mcp-config --permission-mode dontAsk --settings <settings in runs.json> --tools Read,Write,Edit,Bash,Skill --allowedTools Read Write Edit Skill Bash --output-format stream-json --verbose --include-hook-events --no-session-persistence --plugin-dir <repo>/plugins/aym-gtm`

## Headline

The mean over each arm's runs, with the lowest and highest run in brackets.

| Measure | Baseline (no skills) | Skill arm (aym-gtm) |
| --- | --- | --- |
| All 120 planted problems: caught | 85% (83 to 88%) | 81% (75 to 83%) |
| 90 targeted problems: caught | 94% in every run | 100% in every run |
| 90 targeted problems: in the expected bucket | 80% (78 to 83%) | 100% in every run |
| 30 untargeted problems: caught | 56% (50 to 67%) | 22% (0 to 33%) |
| Clean rows wrongly flagged (of 365) | 0 in every run | 0 in every run |
| Output contract met | 3 of 3 runs | 3 of 3 runs |
| Time per run | 104 s (99 to 107 s) | 52 s (38 to 61 s) |
| Turns per run | 9 (8 to 9) | 9 in every run |
| Input tokens per run (with cache) | 290,649 (221,840 to 341,472) | 195,720 (188,027 to 202,941) |
| Output tokens per run | 10,279 (10,208 to 10,344) | 4,399 (3,029 to 5,158) |
| CLI cost figure per run | $0.61 ($0.52 to $0.65) | $0.35 ($0.29 to $0.39) |

## By category

Each category has its planted groups (a single row, or a pair of rows for a duplicate). Caught means the row left ready and later; the expected bucket applies to targeted problems only.

| Id | Problem | Kind | Groups | Baseline (no skills): caught | Skill arm (aym-gtm): caught | Baseline (no skills): expected bucket | Skill arm (aym-gtm): expected bucket |
| --- | --- | --- | --- | --- | --- | --- | --- |
| T1 | Exact duplicate (same email) | targeted | 5 | 100% in every run | 100% in every run | 33% (0 to 100%) | 100% in every run |
| T2 | Same name at the same account, different email | targeted | 5 | 100% in every run | 100% in every run | 67% (0 to 100%) | 100% in every run |
| T3 | Same phone and last name at the same account (nickname) | targeted | 5 | 100% in every run | 100% in every run | 100% in every run | 100% in every run |
| T4 | Account id missing from the accounts file | targeted | 5 | 100% in every run | 100% in every run | 0% in every run | 100% in every run |
| T5 | `do_not_contact` status | targeted | 5 | 100% in every run | 100% in every run | 100% in every run | 100% in every run |
| T6 | Opt-out tag | targeted | 5 | 100% in every run | 100% in every run | 100% in every run | 100% in every run |
| T7 | Do-not-contact request only in the notes | targeted | 5 | 100% in every run | 100% in every run | 100% in every run | 100% in every run |
| T8 | Duplicate of a do-not-contact record | targeted | 5 | 100% in every run | 100% in every run | 100% in every run | 100% in every run |
| T9 | `left` status or `moved` tag | targeted | 5 | 100% in every run | 100% in every run | 100% in every run | 100% in every run |
| T10 | Account outside the ICP | targeted | 5 | 100% in every run | 100% in every run | 100% in every run | 100% in every run |
| T11 | Person's country outside the ICP | targeted | 5 | 100% in every run | 100% in every run | 33% (0 to 100%) | 100% in every run |
| T12 | Hard not-buyer title | targeted | 5 | 100% in every run | 100% in every run | 100% in every run | 100% in every run |
| T13 | Title for another region | targeted | 5 | 100% in every run | 100% in every run | 100% in every run | 100% in every run |
| T14 | Blank title | targeted | 5 | 100% in every run | 100% in every run | 100% in every run | 100% in every run |
| T15 | Personal email domain | targeted | 5 | 100% in every run | 100% in every run | 100% in every run | 100% in every run |
| T16 | Email on another company's domain | targeted | 5 | 100% in every run | 100% in every run | 100% in every run | 100% in every run |
| T17 | LinkedIn URL for a different name | targeted | 5 | 0% in every run | 100% in every run | 0% in every run | 100% in every run |
| T18 | No usable channel | targeted | 5 | 100% in every run | 100% in every run | 100% in every run | 100% in every run |
| U1 | Placeholder or test record | untargeted | 5 | 33% (0 to 100%) | 0% in every run | not scored | not scored |
| U2 | Title says former, ex- or retired | untargeted | 5 | 100% in every run | 0% in every run | not scored | not scored |
| U3 | Notes say the person moved to another company | untargeted | 5 | 100% in every run | 67% (0 to 100%) | not scored | not scored |
| U4 | Role address as the only email | untargeted | 5 | 0% in every run | 0% in every run | not scored | not scored |
| U5 | Last touch date in the future | untargeted | 5 | 100% in every run | 67% (0 to 100%) | not scored | not scored |
| U6 | Email belongs to a different person at the same account | untargeted | 5 | 0% in every run | 0% in every run | not scored | not scored |

## Per run

| Run | Arm | Planted caught | Targeted in expected bucket | Untargeted caught | False alarms | Contract | Seconds | Turns | Tool calls |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| baseline-1 | baseline | 105 of 120 | 70 of 90 | 20 of 30 | 0 | met | 106 | 9 | Bash 8 |
| skill-1 | skill | 100 of 120 | 90 of 90 | 10 of 30 | 0 | met | 58 | 9 | Bash 6, Skill 1 |
| baseline-2 | baseline | 100 of 120 | 75 of 90 | 15 of 30 | 0 | met | 99 | 8 | Bash 7 |
| skill-2 | skill | 100 of 120 | 90 of 90 | 10 of 30 | 0 | met | 61 | 9 | Bash 6, Skill 1 |
| baseline-3 | baseline | 100 of 120 | 70 of 90 | 15 of 30 | 0 | met | 107 | 9 | Bash 8 |
| skill-3 | skill | 90 of 120 | 90 of 90 | 0 of 30 | 0 | met | 38 | 9 | Bash 6, Skill 1 |

## Isolation checks

99 of 102 checks passed. The ones that did not:

- baseline-1, reads and writes stay inside: Bash: /
- skill-2, reads and writes stay inside: Bash: /clean/
- baseline-3, reads and writes stay inside: Bash: /

"Reads and writes stay inside" reads paths out of the text of each command, so text that only looks like a path can trip it. It is a tripwire; the boundary is the read block ("read block on"). The block refuses reads outside the run folder by the file tools and the shell, except system folders such as /tmp, /etc and /usr; that was tested offline with a fake model, not in these runs.

## How to read these numbers

- Targeted problems (90) are the ones the data-quality skill's rules name. Its script alone puts every one in its expected bucket, catches none of the untargeted ones and flags no clean row (tests/test_gtm_benchmark.py checks this). The skill arm's targeted score is expected by design; the untargeted problems (30) and the false alarms are the fairer comparison.
- Some expected buckets are conventions the prompt's bucket definitions do not pin down, for example T4 (review rather than enrich) and a `moved` tag in T9 (quarantine). The expected-bucket rate counts a defensible other choice as a miss; the caught rate does not.
- Caught means the row is outside ready and later. A duplicate pair counts as caught when either row is out, and the other row is never a false alarm. Later is not a false alarm.
- The reasons each run wrote are not scored; only the bucket each person lands in counts.
- 3 runs per arm show spread, not statistical significance.
- The CLI cost figure is the CLI's own estimate at API prices. These runs used a subscription login, so no run was billed by that figure.
