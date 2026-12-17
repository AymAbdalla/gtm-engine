# Design record: funnel-review (aym-gtm)

Date: 2026-10-20. Built with build-skill against the mechanics library (200 entries).

## Job

Report what is working in outbound with honest numbers: fixed formulas, rates on the right base with sample sizes and ranges, why meetings moved, pre-registered opener and message tests, a quota model, and at most three actions. The caller reviews a week or a month. It reads files and writes `funnel/` reports only. It declines CRM pipeline and forecast work (left to the sales plugin), planning the day (daily-plan) and building plays (play-build).

## Library queries

| Query | IDs returned |
| --- | --- |
| rate | separate-report-and-repair-modes, rate-with-sample-and-interval, milestone-to-transferable-article, deterministic-first-graph-enrichment, motion-uses-feedback-and-interruption, source-trace-for-claims |
| sample, interval | rate-with-sample-and-interval |
| denominator | reach-based-denominator |
| test | confirm-test-seams, bounded-test-evidence-modes, preregistered-single-variable-test, editorial-rules-need-calibration, skill-authoring-as-release-process, test-cheap-before-production |
| variable | preregistered-single-variable-test |
| bridge, period | volume-rate-mix-bridge |
| causal | measurement-versus-causality |
| comparable | analytics-lineage, measurement-versus-causality |
| lineage | analytics-lineage, simple-workbook-with-lineage, editable-evidence-lineage, claim-vs-measurement-lineage, verify-license-and-lineage |
| cohort, analytics | analytics-lineage |
| measure | skill-evaluation-needs-calibrated-holdouts, stable-task-outcome-evaluation, measurement-versus-causality, start-simple-measure-before-complexity, measure-keep-or-revert, measure-model-acceptance |
| missing, zero | preserve-missingness (plus test and integrity entries), zero-unaccounted-day-close |
| target, action, metric | mixed entries; none beyond the ones selected |
| segment, confidence, quota, benchmark, keep or revert | no match |

## Selected

| Mechanic | Why | Where it lives |
| --- | --- | --- |
| rate-with-sample-and-interval | Small BDR samples must not read as reliable rates: n, Wilson range, rule of three, anecdote label, N of M. | `references/formulas.md`; `rate_cell`, `wilson` |
| reach-based-denominator | Each segment rate uses only who that segment could reach; wider totals are context; a rate far above benchmark now raises "Check the base". | `references/formulas.md`; `base_alarms` |
| volume-rate-mix-bridge | Explains why meetings moved with parts that add up exactly, new segments on their own line. | `references/explaining-movement.md` |
| preregistered-single-variable-test | Opener and message tests are written before results, split by a stable hash, one variable, a minimum per arm. | `references/tests-and-quota.md` |
| measurement-versus-causality | Several changes in one period credit none; count confidence is separate from cause confidence. | `references/explaining-movement.md` |
| analytics-lineage | Every report opens with the periods, inputs, rows used and excluded, and the floors, and every rate names its numerator and base. | "Scope and limits" in the report |
| claim-vs-measurement-lineage, source-trace-for-claims | Every claim carries a label: measured, observed pattern or inference. | `references/formulas.md` labels |
| preserve-missingness | Future, blank and unknown rows are excluded and reported; an unmeasured rate makes the quota "unknown", never a guess. | `references/formulas.md`, `references/tests-and-quota.md` |
| measure-keep-or-revert | Email angles are kept after the minimum if they beat the others, else rewritten once, then cut. | `references/tests-and-quota.md` |

## Declined

| Mechanic | Reason |
| --- | --- |
| start-simple-measure-before-complexity, measure-model-acceptance, skill-evaluation-needs-calibrated-holdouts, stable-task-outcome-evaluation | Model and skill evaluation, not funnel reporting. |
| editable-evidence-lineage, simple-workbook-with-lineage | Workbook delivery; this skill writes Markdown and CSV. |
| zero-unaccounted-day-close | Belongs to daily-plan. |
| separate-report-and-repair-modes and other single-word hits | Different jobs; funnel-review is report-only by design. |

## Conflicts resolved

- "Exactly three actions" versus honesty: the report gives at most three, each with its number and size, and never pads; with nothing qualifying it says "Nothing needs to change".
- Approved rows that play-build later blocked: they still own touches made before the block, but a live approved row in another play wins for attribution.

## Gaps found and fixed in this pass

- The config had a `benchmarks` slot and the reference promised a wrong-base warning, but the script never checked it. `base_alarms` now lists any measured rate at `funnel.benchmark_alarm_factor` (default 10) times its benchmark under "Check the base". Test: `test_rate_far_above_benchmark_asks_to_check_the_base`. New script default `benchmark_alarm_factor` (not yet in the shared `gtm.json`; the lead adds it when the sections are next merged).

## Acceptance checks

`tests/test_gtm_funnel_review.py` (28 tests), including `test_counts_and_rates_follow_the_written_formulas`, `test_wilson_interval_matches_known_values`, `test_zero_events_use_the_rule_of_three`, `test_denominator_rule_per_segment`, `test_volume_rate_and_mix_add_up_exactly`, `test_leader_only_when_every_arm_has_the_minimum`, `test_at_most_three_actions_each_with_a_size` and `test_example_matches_the_expected_report`. `check_skill.py` on the skill folder.

## Open gaps

None found in this pass. Not tested: behavior in a fresh session after these edits.

## Revision 2026-10-22: quality review fixes

Source: an Oct 22, 2026 quality review of the ten skills and the fix plan that followed it. Built as a bounded revision; mechanics library topics checked first: `fit gate`, `live deal`, `send gate`, `preserve missingness`, `copy lint`, `cohort`, `holdout`, `stated default`.

Selected: analytics-lineage (cohorts), rate-with-sample-and-interval, skill-evaluation-needs-calibrated-holdouts (holdout comparison).

Changed:

- Default period: `--period-days` defaults to 30.
- "Booked from earlier touches" in the headline, kept out of the rate (`funnel.lag_lookback_days`, default 30).
- Cohort table by first-touch week with a maturation window (`funnel.cohort_maturation_days`, default 21; `cohort_weeks` 8), also in the metrics CSV.
- Play holdouts: worked vs holdout meeting rates with ranges, from play-build's holdout rows.
- The log format is described inside the skill (`references/formulas.md`).

Checks: `tests/test_gtm_funnel_review.py` (LagAndCohorts, HoldoutLift); example expected report and metrics refreshed.

Second review: an AI-assisted check pass followed on Oct 22 (findings fixed below).

## Revision 2026-12-16: S1 shared log vocabulary

Source: the December 2026 source-methods plan, slice S1: methods from my own outbound work (method 5, a closed task is not a touch). Built with build-skill as a bounded revision; mechanics library queries: `shared vocabulary`, `append-only log`, `state from log`, `day close`, `copied module`, `preserve missingness`, `stop outcome`, `pending`, `callback` (no match).

Selected: derive-state-from-append-only-log (the new outcomes are log rows; nothing stores a "touched" flag), glossary-code-crosscheck (one vocabulary, checked against every script that reads it by a test), preserve-missingness (a missing optional column reads as "not recorded", never as invalid). Declined: zero-unaccounted-day-close (the close change belongs to daily-plan in S3), explicit-prune-and-append (no log rewriting), decision-map-with-fog and the other single-word matches (different jobs).

Shared change (all five log skills): a new `scripts/gtm_log.py`, copied byte for byte into crm-sync, daily-plan, funnel-review, outreach-draft and play-build, holds the log columns (14 base plus optional `evidence`, `due_date`, `meeting_source`), the channels, the 21 outcomes (new: `invite_sent`, `invite_accepted`, `held`, `closed_admin`, `callback`, `out_of_office`) and one touch rule: an outbound email, call or LinkedIn row whose outcome is not `held` or `closed_admin`. A blank channel still counts as a touch, so a logging gap never makes someone look untouched. Test: `SharedCopiesTests.test_log_module_is_identical_in_every_skill`; `LogVocabularyTests` runs each log reader on its example plus one row per new value.

This skill: channels, directions and outcomes come from `gtm_log.py`. Touches, dials, people touched, the bridge, cohorts, the per-channel quota table and "booked from earlier touches" all use the shared touch rule, so a `held` or `closed_admin` row is never a touch or a dial; those rows get their own line under the headline table ("Not touches, kept out of every count"). `callback` counts as a connect and not a conversation (the prospect answered). Test: `LogVocabularyTests.test_funnel_counts_held_and_closed_rows_as_no_touch_and_lists_them` (red before: no own line). Example expected report and metrics unchanged.

## Revision 2026-12-16: S7 honesty rules (exposure, reported counts, variants, opens)

Source: the December 2026 source-methods plan, slice S7: methods from my own outbound work (5 the report line for a closed task, already in place from S1; 14 exposure is not sourcing, opens are never intent, and when two reports disagree the rate is left out; 15 flag unused and weak message variants, compared over the same dates). Built with build-skill as a bounded revision; mechanics library queries: `attribution` (no match), `sourced versus exposed`, `exposure`, `opens are not intent`, `intent`, `conflicting reports`, `reconcile two counts`, `unused variant`, `weak variant`, `same period comparison` (no match), `keep or revert`, `rate with sample`, `preserve missingness`.

Selected: measurement-versus-causality (a meeting that came inbound, by introduction or through a partner is not credited to the outbound work that touched the person earlier), authority-and-scope (when the log and another report give different counts for the same sequence and dates, neither is chosen; the rate is left out and both counts are shown), why-now-or-weak-case (its rule that intent data is timing only, carried to email opens: an `opened` row is refused with its own reason), rate-with-sample-and-interval (a variant is judged only with a measured rate, and "clearly below" needs non-overlapping ranges), measure-keep-or-revert (weak variants are the candidates to rewrite or cut; the cut itself stays the user's decision), preserve-missingness (a missing `meeting_source` reads as not recorded, so the booking counts as usual). Declined: file-based-two-way-sync (crm-sync's job; here the other report is only compared, never merged), preregistered-single-variable-test (already used by the tests section; the variant list is a period review, not a test, and names no winner), support-level-prompt-variants and simplify-preserving-behavior (different meanings of "variant").

Changed (built as planned; the build calls are in the plan's Decisions during build, S7 lines):

- A `booked` row whose `meeting_source` is in `funnel.exposed_meeting_sources` (default inbound, introduction, partner) is kept out of every count (bookings, replies, plays, holdouts, cohorts, quota) and shown on its own line, "exposed before, not sourced", with how many of those people were touched first.
- Optional `funnel/reported.csv` (`sequence, metric, count, from, to`): reply counts from another report, compared with the log for the same sequence (blank means every sequence) and dates. A difference above `funnel.count_tolerance` (default 2) leaves that scope's reply rate out and shows both counts; a disagreeing row whose dates overlap a review period leaves that period's headline reply rate out too (first built for exact-period, every-sequence rows only; widened after the fresh-worker run below showed the example's headline repeating the disputed counts).
- A Variants section: sequence steps, email angles and call openers with no sends this period (known from the prior period or a running test) are listed as unused; ones with a measured rate below the period's rate for the same measure, same dates only, are listed as weak, with whether they are clearly below everyone else.
- An `opened` outcome is excluded with the reason "opens are not intent".
- Weak variants and disagreeing counts have their own sections, not actions; the action list is unchanged.
- The example config carries the two new defaults (all twelve copies); icp-define's config reference names them; crm-sync's expected `state.json` fingerprint changed again. The example gained `funnel/reported.csv` (one agreeing count, one disagreeing), and its expected report gained the Reported counts and Variants sections. After the overlap rule (second bullet), the current headline reply rate is left out for seq-signal and the metrics file's current overall reply_rate row loses its rate and range with the same label; the actions did not change.

Tests: `Exposure` (1), `ReportedCounts` (2), `Variants` (2) and `Opens` (1) in `tests/test_gtm_funnel_review.py`, all six red first on an assertion, then green. 469 GTM tests pass on Python 3.9.6 and 3.13.14; `check_skill.py` ok.

Fresh-worker run (a helper this chat started, Claude Sonnet through the Claude Code agent tool, so a helper review, not an independent check): given only the skill path, a copy of the example workspace without `expected/`, and the request "review my outbound funnel for the 30 days ending 2026-10-20". It ran the script once (exit 0), wrote only the two funnel files, and its report matched the facts written before the run: seq-signal 15 reported against 11 in the log and left out, seq-reactivation agreeing, the unused and weak lists, no exposed meetings, nothing sent. Its two files were byte-identical to the expected files at that time. It pointed out that the headline repeated the disputed counts; that led to the overlap rule above. Not rerun after the fix; the example test covers the new headline line.

Check round 1 (2026-12-16): the independent check of S7 and S8 at 2e7ec3c passed with four consider findings, and all four were taken. No new library lookup: finding 3 extends authority-and-scope (a disputed count is not rated), and findings 1 and 2 are input checks.

- A reported count that is not a finite number (`inf`, `nan`) is listed as "not compared: the count is not a whole number" instead of stopping the review.
- `funnel.exposed_meeting_sources` must be a list of text and `funnel.count_tolerance` a number, 0 or more. Anything else stops the review with an error naming the setting, before any file is written. A lone string is refused rather than wrapped in a list, because a string such as "inbound, partner" would become one source that matches nothing and quietly credit those meetings to outbound again.
- When the current period's headline reply rate is left out, email variants are not judged weak: the variant's rate and the period's rate both count the disputed replies, the same reader trap the fresh-worker run found in the headline. The Variants section says so; call variants count conversations, not replies, and are still judged. The example's weak table loses its two email rows and gains that line, and the Reported counts note no longer lists variants among the figures that still count the log.
- The sentence above about the example's headline and metrics file is corrected.

Tests: one more in `ReportedCounts`, one more in `Variants`, and a new `ConfigChecks` test (six bad settings and one good one), all red first on assertions (the review stopped on `inf` and `nan`; `['bad', 'A'] != ['A']`; exit 0 instead of 2 for five settings and a TypeError crash for `"2"`), then green. 476 GTM tests pass on Python 3.9.6 and 3.13.14; `check_skill.py` ok. No fresh-worker rerun for this round; the example test covers the changed report lines.
