# Design record: play-build (aym-gtm)

Date: 2026-10-20. Built with build-skill against the mechanics library (200 entries).

## Job

Design and fill one outbound play from the account book: who qualifies, who at each account gets the touch, how many start each day, and when the play stops. The caller is a GTM engineer or SDR who wants a proposed enrollment list they can approve row by row. It writes `plays/<play_id>/` files only. It declines list cleaning (data-quality), book building (account-book), signal scoring (signal-score), copywriting (outreach-draft) and today's touch list (daily-plan), and it never enrolls anyone in a real tool.

## Library queries

| Query | IDs returned |
| --- | --- |
| eligibility funnel campaign | counted-eligibility-funnel |
| campaign | counted-eligibility-funnel |
| outreach | why-now-or-weak-case, derive-state-from-append-only-log, person-and-account-send-gate |
| reactivation quiet accounts | reactivation-by-own-rhythm |
| override reasons rule | override-reasons-become-rules |
| append-only log state | derive-state-from-append-only-log |
| send gate person account | person-and-account-send-gate |
| rebuild | rebuild-keeps-user-edits, shared-context-artifact |
| signal | signal-weight-recency-expiry, red-capable-repro, test-cheap-before-production, flat-score-guard, stop-on-missing-signal, user-impact-operational-signals |
| owner | stage-card-readiness-and-ownership, stage-ownership |
| one live | strategy-ladder-first-match, promise-payoff-honesty |
| sequence | sequence-date-math-with-shift, escalate-proof-by-ambiguity |
| progress | decision-map-with-fog, three-strike-hypothesis-loop, milestone-progress-communication |
| stall | installed-toolkit-review, visible-upgrade-recovery-branch, least-scope-connection-discovery |
| duplicate | explicit-prune-and-append, extend-owning-skill-before-new, bounded-repair-reconciliation, ambiguous-write-reconciliation |
| approval / approve | plan-review-pipeline-with-eng-last, evidence-ledger-with-individual-remedy-approval, phase-gated-discovery-to-approved-spec |
| user edits | stop-at-user-owned-render-gate |
| seat, round-robin, cadence, why now, enroll, drop reasons count | no match |
| cap, consent | capability and browser-consent entries only (not this job) |

## Selected

| Mechanic | Why | Where it lives |
| --- | --- | --- |
| counted-eligibility-funnel | The play's core promise: nobody leaves without a counted reason, and the counts must add up. | `scripts/build_play.py` Funnel and `write_funnel`; `references/eligibility.md`; `funnel.md` now states the add-up check |
| person-and-account-send-gate | The book's gate already blocks people for who they are and where they work; the play must not reopen that. | Rule 6 in `references/eligibility.md`; reads `send_ok`, `call_ok` |
| strategy-ladder-first-match | Excluded, hold and live-deal accounts stay out by the book's strategy. | Rule 2 in `references/eligibility.md` |
| why-now-or-weak-case | A first touch may quote only a confirmed, dated fact, and a person opens the source first. | `trigger_fact` rules in `references/play-types.md`; "Needs you" in `report.md` |
| reactivation-by-own-rhythm | Win-back plays judge quiet by each account's own gap and apply the recent-touch rule. | Reactivation in `references/play-types.md`; rule 8 |
| override-reasons-become-rules | Manual adds and removals need reasons, and repeats become rule ideas; another owner's account is a counted drop. | `overrides.csv`, rule 3, rule ideas in `report.md` |
| derive-state-from-append-only-log | Stop outcomes, open conversations and recent touches come from the log, not stored fields. | Rules 4, 4b and 8 |
| rebuild-keeps-user-edits | Reruns keep what the user typed (`approved`, filled variables) and the seats of approved rows. | "Rows that change" in `references/eligibility.md` |
| human-ticked-draft-file (variant) | The person approves each row; the script never enrolls. | `approved` column; SKILL.md steps 4 and 6 |
| sequence-date-math-with-shift (start dates only) | Start dates skip weekends and holidays; the shift itself belongs to daily-plan. | "Start dates" in `references/eligibility.md` |
| bounded-loop (stop condition) | A play that finds nobody new for `max_quiet_runs` runs says to retire it. | `state.json` runs, report line |

## Declined

| Mechanic | Reason |
| --- | --- |
| signal-weight-recency-expiry, flat-score-guard | Owned by signal-score and daily-plan; play-build only reads their outputs. |
| explainable-weighted-score | Ranking reuses signal-score's explained score and the account tier; no new composite is built here. |
| explicit-prune-and-append, decision-map-with-fog, phase-gated-discovery-to-approved-spec | Different jobs (learning notes, planning tickets, spec interviews). |
| ambiguous-write-reconciliation, bounded-repair-reconciliation | No external writes happen here. |
| stage-card-readiness-and-ownership, stage-ownership | Process design belongs to motion-map. |
| stop-at-user-owned-render-gate, promise-payoff-honesty, escalate-proof-by-ambiguity, capability and consent entries | Unrelated domains returned by single-word matches. |

## Conflicts resolved

- One live play per person versus a new strong signal: the person stays in the running play and is listed under "reply in that thread instead". The play never stacks two sequences.
- Keeping approvals versus safety: an approved row that a rule now blocks keeps `approved=yes` with a `drop_reason` so the user sees it, and daily-plan never works a row with a `drop_reason`. A row that qualifies again needs a fresh approval.

## Gaps found and fixed in this pass

- The funnel did not state its own add-up check. `write_funnel` now writes "start minus removed equals proposed" or a loud FAILED line. Tests: `test_every_drop_counted_and_funnel_adds_up`, `test_funnel_check_flags_counts_that_do_not_add_up`.
- The report did not tell the user to open each source before the first touch when a row quotes a dated fact. It now lists those rows under "Needs you". Test: `test_trigger_fact_reads_after_i_saw`.
- Example outputs regenerated (`plays/signal-oct/funnel.md`, `report.md`; `plays/winback-q4/funnel.md`).

## Acceptance checks

`tests/test_gtm_play_build.py` (39 tests), including `test_every_drop_counted_and_funnel_adds_up`, `test_unconfirmed_fact_is_never_quoted`, `test_missing_named_leader_falls_back_and_is_reported`, `test_reactivation_skips_people_touched_recently_even_when_tagged`, `test_rerun_keeps_typed_variables`, `test_blocked_flag_stays_until_you_clear_approved`, `test_repeated_reason_becomes_a_rule_idea`, `test_stalled_play_is_reported`, `test_inputs_unchanged_and_only_play_folder_written` and `test_example_reproduces_committed_outputs`. `check_skill.py` on the skill folder.

## Open gaps

None found in this pass. Not tested: behavior in a fresh session after these edits.

## Revision 2026-10-22: quality review fixes

Source: an Oct 22, 2026 quality review of the ten skills and the fix plan that followed it. Built as a bounded revision; mechanics library topics checked first: `fit gate`, `live deal`, `send gate`, `preserve missingness`, `copy lint`, `cohort`, `holdout`, `stated default`.

Selected: staged-state-gates (stop on missing settings), skill-evaluation-needs-calibrated-holdouts (holdout idea, applied to plays), strategy-ladder-first-match (status checked again).

Changed:

- Ask, don't guess: the script refuses a play.json without `channel`, `start`, `daily_cap` or `sequence` and writes nothing; step 1 says ask and stop.
- Rule 2 also checks the account's own status (`live_deal`, `hold`, `archived`) whatever the strategy.
- Optional `holdout_share` (0 to 0.5): a stable hash of play id and account id holds accounts out, counted in the funnel.
- SKILL.md documents the 10-day default sequence length when `sequences.json` is missing.

Checks: `tests/test_gtm_play_build.py` (MissingSettingsTests, HoldoutTests, LiveDealTests); test helper now sets `daily_cap`; example outputs regenerated (one reason now says `account status live_deal`).

Second review: an AI-assisted check pass followed on Oct 22 (findings fixed below).

Second review (Oct 22) findings fixed: The holdout now runs after seat choice, so it counts the seat that would have been touched (the same unit as the worked side), and an override cannot add someone back at a held-out account. Tests: HoldoutTests.

## Revision 2026-12-16: S1 shared log vocabulary

Source: the December 2026 source-methods plan, slice S1: methods from my own outbound work (method 5, a closed task is not a touch). Built with build-skill as a bounded revision; mechanics library queries: `shared vocabulary`, `append-only log`, `state from log`, `day close`, `copied module`, `preserve missingness`, `stop outcome`, `pending`, `callback` (no match).

Selected: derive-state-from-append-only-log (the new outcomes are log rows; nothing stores a "touched" flag), glossary-code-crosscheck (one vocabulary, checked against every script that reads it by a test), preserve-missingness (a missing optional column reads as "not recorded", never as invalid). Declined: zero-unaccounted-day-close (the close change belongs to daily-plan in S3), explicit-prune-and-append (no log rewriting), decision-map-with-fog and the other single-word matches (different jobs).

Shared change (all five log skills): a new `scripts/gtm_log.py`, copied byte for byte into crm-sync, daily-plan, funnel-review, outreach-draft and play-build, holds the log columns (14 base plus optional `evidence`, `due_date`, `meeting_source`), the channels, the 21 outcomes (new: `invite_sent`, `invite_accepted`, `held`, `closed_admin`, `callback`, `out_of_office`) and one touch rule: an outbound email, call or LinkedIn row whose outcome is not `held` or `closed_admin`. A blank channel still counts as a touch, so a logging gap never makes someone look untouched. Test: `SharedCopiesTests.test_log_module_is_identical_in_every_skill`; `LogVocabularyTests` runs each log reader on its example plus one row per new value.

This skill: "not touched recently" and the reactivation rhythm use the shared touch rule, so a held or admin-closed task is not a touch. Test: `FunnelTests.test_a_held_or_admin_closed_task_is_not_a_recent_touch` (red before: both were dropped as touched within 14 days). Example outputs unchanged.

## Revision 2026-12-16: S5 seat entries for the new signal types

Source: the December 2026 source-methods plan, slice S5. `play.signal_seat_roles` gains `acquisition` and `vendor_change` (decision maker, then champion), in the script default and the example config, so a signal play on either type never falls back to the play's own `seat_order`. Test: `NewSignalSeatTests` (a play whose seat order puts the champion first still seats the decision maker for both types; red before the entries existed). Example outputs unchanged.

## Revision 2026-12-16: S6a job-change and relationship plays

Source: the December 2026 source-methods plan, slice S6a: methods from my own outbound work (10 follow a past champion to the new company once the move is sourced, 13 one primary route per account with the rest as context, and a match never proves a referral). Built with build-skill as a bounded revision; mechanics library queries: `account match`, `evidence`, `truth`, `proof registry`, `identity`.

Selected: counted-eligibility-funnel (the two new person rules are counted steps, and the add-up check still holds), why-now-or-weak-case (a move without a source is never proposed; the job-change line quotes only the sourced move), proof-registry-copy-lint (variant: the same referral word list outreach-draft checks keeps a relationship line from claiming a referral). Declined: strategy-ladder-first-match and contactability-triage (owned by account-book and data-quality).

Changed:

- Type `job_change`: `input/moves.csv`. A move with no source, or one the book cannot place (unknown person or account, or the book still has them elsewhere), goes to "Needs you". Accounts with a sourced move are in scope, newest move first. New counted rules 1b (only the person who moved) and 1c (engaged at the old account: an engaged outcome in the log on a row for that account, or a tag in `play.job_change.champion_tags`, default `champion`). `trigger_fact` is second person: "you joined <company> as <title>", with `source_url`, `source_date`, `new_title` and `old_company`.
- Type `relationship`: `input/relationships.csv`; unsourced routes go to "Needs you". One primary route per account by `play.route_priority`; `enroll.csv` gains `route` and `context` columns for this type only, so other plays' files keep their columns. `trigger_fact` is the account name plus the route detail, blanked with a "Needs you" line when it reads as a referral (`copy.referral_phrases`, falling back to the same default list).
- The example config carries `play.job_change`, `play.relationship` and `play.route_priority` (all twelve copies); icp-define's config reference names them. crm-sync's expected `state.json` fingerprint changed again.

Tests: `JobChangeTests` (5) and `RelationshipTests` (3) in `tests/test_gtm_play_build.py`, all red first on an assertion after a one-line stub that added the two type names. Example outputs unchanged. Not tested in a fresh session.

## Revision 2026-12-16: S6b event follow-up, past evaluations and the one-account sprint

Source: the December 2026 source-methods plan, slice S6b: methods from my own outbound work (11 after an event, attended, registered but absent and interested get different sequences, and the meeting is tracked apart from the event reply; 12 reopen past evaluations by their recorded outcome and revisit date, with unsure matches in an exceptions file; 19 a one-account sprint has a meeting objective and a different next step after a reply than after silence). Built with build-skill as a bounded revision; mechanics library queries: `account match`, `identity`, `stated default`, `sequence`, `day close`.

Selected: counted-eligibility-funnel (the attendance rules are counted steps; the add-up check holds), stop-on-invalid-input (an after-event play with no sequence per state, and a one-account blitz with no objective, are refused before anything is written), reactivation-by-own-rhythm (extended with a second source: recorded evaluations and their revisit dates), staged-state-gates (variant: the sprint's reply and silence branches are named before the sprint starts). Declined: zero-unaccounted-day-close (day plans for the sprint stay guidance, as the plan says), strategy-ladder-first-match (owned by account-book).

Changed:

- Event plays: `event.phase` after, with `event.attendance_file` and `event.sequences_by_attendance` (required, refused without it). Accounts with someone in the attendance file are in scope; new counted rules 1d (has an attendance record) and 1e (their state has a sequence). Each row's `sequence` comes from the person's attendance; `attendance` is a variable. The area-code rule, event cutoff and tentative hold apply to invitations only. The report says to track the meeting apart from the event reply, labelled as guidance not checked by the script.
- Reactivation: `reactivation.source` past_evaluations with `reactivation.evaluations_file`. The latest clean evaluation per account counts; an account with a future `revisit_after` is held and listed in the report notes; a row whose account is not in the book, or whose person is not in the book at that account, goes to `plays/<id>/exceptions.csv` with a `problem` column, never matched by name. `reopen_reason`, `evaluation_outcome` and `evaluation_date` fill the variables.
- Blitz: one listed account needs `objective`, refused otherwise with nothing written. The report gains "Sprint plan" with the objective and the `branches` reply and silence steps; the day plan is labelled guidance, not checked by the script.
- The example config carries the new `event` and `reactivation` defaults (all twelve copies). crm-sync's expected `state.json` fingerprint changed again.

Tests: `EventFollowUpTests` (3), `PastEvaluationTests` (3) and `SprintTests` (3) in `tests/test_gtm_play_build.py`; 8 red first on an assertion, and the two-account blitz control passed before by design. The shared live-deal chain test used a one-account blitz with no objective, which the new rule refuses; it now carries an objective. Example outputs unchanged. Not tested in a fresh session.

Fix round 1 (2026-12-16), after an independent check of S6a and S6b:

- S6b: rule 5 treats the person's own sequence in this play as this play's (the play's sequence, their attendance sequence, or the sequence on the row they approved), so a rerun of an after-event play no longer blocks approved people as "already in sequence". `event.sequences_by_attendance` refuses the same sequence for two states. Tests: `test_a_rerun_keeps_approved_people_on_their_attendance_sequence`, `test_two_attendance_states_may_not_share_a_sequence`, both red first.
- S6a: a move with no `from_account_id` goes to "Needs you" instead of letting log rows with a blank account count as past engagement; when a route note reads as a referral, `route_detail` is blanked along with `trigger_fact`. Tests: `test_a_move_with_no_old_account_goes_to_needs_you` (new, red first) and one assertion added to `test_the_trigger_line_never_claims_a_referral` (red first).

Fix round 2 (2026-12-16), after the recheck: a person approved earlier keeps the sequence on their approved row when play.json's `sequence` (or the attendance mapping) changes, with their start date, and "Needs you" says they stay on it; before, their row switched to the new sequence with the old start date, so daily-plan would have started the new sequence at step 1. Test: `SequenceChangeTests.test_a_changed_play_sequence_keeps_approved_people_on_their_own` (red first).
