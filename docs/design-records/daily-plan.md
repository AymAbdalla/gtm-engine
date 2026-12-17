# Design record: daily-plan (aym-gtm)

Date: 2026-10-20. Built with build-skill against the mechanics library (200 entries).

## Job

Turn approved enrollments, sequence templates and the activity log into today's work file, place calls in the prospect's legal hours, and close the day so every planned card is accounted for. The caller works touches by hand. It writes `plan/` files only. It declines building plays (play-build), writing copy (outreach-draft), syncing with a CRM (crm-sync) and reporting results (funnel-review), and it never sends, dials or enrolls.

## Library queries

| Query | IDs returned |
| --- | --- |
| sequence | sequence-date-math-with-shift, escalate-proof-by-ambiguity |
| business day | sequence-date-math-with-shift |
| missed | sequence-date-math-with-shift, learner-knowledge-ledger |
| priority | flat-score-guard |
| day close | zero-unaccounted-day-close |
| weighted | explainable-weighted-score |
| score | gather-first-score-later, flat-score-guard, multidimensional-risk, explainable-weighted-score |
| log | explicit-prune-and-append, least-scope-connection-discovery, procedure-over-session-log, derive-state-from-append-only-log |
| state | state-machine-for-resumable-engine-setup, idempotent-state-with-atomic-replace, derive-state-from-append-only-log, motion-uses-feedback-and-interruption, preview-save-publish-separation, plan-review-pipeline-with-eng-last |
| account | zero-unaccounted-day-close, person-and-account-send-gate, signal-weight-recency-expiry, strategy-ladder-first-match, reactivation-by-own-rhythm, identity-not-import-receipt |
| missing | preserve-missingness, test-observed-failure-before-fix, closed-roster-integrity, health-coverage-normalization, review-finding-truth-and-action, stop-on-invalid-input |
| stale | explicit-prune-and-append, plan-review-pipeline-with-eng-last, exact-target-readback, live-interface-schema-first |
| user's | gather-first-score-later, delivered-surface-visual-review, stop-at-user-owned-render-gate, milestone-progress-communication, exact-write-preview, path-state-edit-fence |
| preserve | faithful-export, platform-specific-adaptation, explicit-edit-maps, stable-state-identities, editable-evidence-lineage, conditional-cleanup |
| queue, time zone, calendar, commitment, reply, rerun, nudge, skip, corrupt, future | no match |
| stop | red-capable-repro and other generic stop entries (not this job) |

## Selected

| Mechanic | Why | Where it lives |
| --- | --- | --- |
| sequence-date-math-with-shift | The heart of the plan: business days, holidays, the overdue shift, skipped-not-missed steps, stop rules and the account-wide reply stop. | `references/sequence-math.md`; sequence code in `scripts/plan_day.py` |
| derive-state-from-append-only-log | The worked step and every stop come from `log/activity.csv`, never from a stored next-due field. | `references/sequence-math.md` |
| flat-score-guard | Extra touches must not look ranked when the scores carry no signal. | "Flat-score guard" in `references/queue.md` |
| explainable-weighted-score | The extra-touch score uses weights from `gtm.json`, and each card now shows the parts behind its score. | "The score" in `references/queue.md`; `card_md` |
| zero-unaccounted-day-close | The close marks every card done, skipped with a reason or no record, lists commitments and seeds tomorrow. | `--close` mode; SKILL.md |
| person-and-account-send-gate | Extra touches and steps respect the book's email, call and LinkedIn gates, with the same checks applied for an older book. | "Who is eligible" in `references/queue.md` |
| why-now-or-weak-case | "No prep line, no dial", and a card that quotes a dated fact now shows the source to open first. | `references/queue.md`, `references/sequence-math.md`; `quoted_source` |
| preserve-missingness | A future or offset-less timestamp is reported as a data problem; an unknown last touch is not treated as old or new. | `references/sequence-math.md`, `references/call-blocks.md` |
| exact-target-readback (variant) | Calls are placed only around busy times read from the calendar file, with UTC offsets, never from a free/busy guess. | `references/call-blocks.md` |
| rebuild-keeps-user-edits (variant) | A same-day rerun keeps the user's `skip_reason`, outcomes and added columns, and lists entries whose card is gone. | SKILL.md rerun rule |

## Declined

| Mechanic | Reason |
| --- | --- |
| idempotent-state-with-atomic-replace | daily-plan keeps no state of its own between runs; each plan file is rewritten whole from inputs. |
| strategy-ladder-first-match, reactivation-by-own-rhythm, signal-weight-recency-expiry | Decided upstream by account-book, play-build and signal-score; read only. |
| exact-write-preview, preview-save-publish-separation | No writes to any outside system happen here. |
| learner-knowledge-ledger, explicit-prune-and-append, multidimensional-risk, gather-first-score-later, stop-at-user-owned-render-gate and other single-word matches | Different jobs. |

## Conflicts resolved

- Display order versus who gets the slot: slots go by prep line, then call before LinkedIn, then score; the block order only arranges the page. A callable buyer is never pushed out by a LinkedIn-only person.
- Reruns versus user edits: the plan is regenerated, but the user's entries are merged back by card key, and orphaned entries are listed rather than dropped.

## Gaps found and fixed in this pass

- Cards showed only a total score. Each card now shows the parts (value times weight), hidden when the scores are flat. Test: `test_score_shows_its_parts`. Example `expected/2026-10-20.md` regenerated.
- A card quoting the enrollment's dated fact did not show its source. Cards now carry `source` with a line to open it before the touch. Test: `test_quoted_fact_shows_its_source_to_open`.

## Acceptance checks

`tests/test_gtm_daily_plan.py` (35 tests), including `test_business_days_skip_weekends_and_holidays`, `test_overdue_step_is_planned_today_with_a_shift_note`, `test_reply_stops_the_person_and_the_whole_account`, `test_flat_scores_fall_back_to_the_fact_ladder`, `test_callable_buyer_beats_a_linkedin_only_person_at_the_same_account`, `test_lasting_stop_outcomes_end_every_touch`, `test_rerun_keeps_skip_reasons_and_your_own_columns`, `test_close_accounts_for_every_card` and `test_example_matches_expected_and_inputs_are_untouched`. `check_skill.py` on the skill folder.

## Open gaps

None found in this pass. Not tested: behavior in a fresh session after these edits.

## Revision 2026-10-22: quality review fixes

Source: an Oct 22, 2026 quality review of the ten skills and the fix plan that followed it. Built as a bounded revision; mechanics library topics checked first: `fit gate`, `live deal`, `send gate`, `preserve missingness`, `copy lint`, `cohort`, `holdout`, `stated default`.

Selected: staged-state-gates, person-and-account-send-gate (status checked again).

Changed:

- Sequence steps and extra touches stop at any account whose status is `live_deal`, `hold` or `archived`, whatever the book's strategy.
- `has_deal` left the default tie-break order (code and example config).
- Ask, don't guess: `--today` is optional; with none, the plan uses today in `daily.user_timezone` and says so at the top.
- "Do first" names `no_prep` cards correctly; "legal hours" became "default calling window" with a note on stricter state rules; the Report lists `plan/<date>-unmatched.csv`.

Checks: `tests/test_gtm_daily_plan.py` (LiveDealTests, StatedDefaultTests); `tests/test_gtm_shared.py` live-deal chain; example expected files unchanged.

Second review: an AI-assisted check pass followed on Oct 22 (findings fixed below).

## Revision 2026-10-24: no time-zone data

Found by an independent review of the connected demo: a stock Windows Python has `zoneinfo` but no time-zone data, and `utc_offset` then returned nothing instead of using the built-in table. It now falls back to `FALLBACK_TZ` whenever a zone lookup fails. Test: `NoTimeZoneDatabaseTests`.

Second review (Oct 24): with no `--today` and an unknown zone, the script crashed (`datetime + None`); it now stops with the same clear error as with `--today`. On a Python with no time-zone data, that error says so and suggests `pip install tzdata`. Tests: `NoTimeZoneDatabaseTests`.

## Revision 2026-12-16: S1 shared log vocabulary

Source: the December 2026 source-methods plan, slice S1: methods from my own outbound work (method 5, a closed task is not a touch). Built with build-skill as a bounded revision; mechanics library queries: `shared vocabulary`, `append-only log`, `state from log`, `day close`, `copied module`, `preserve missingness`, `stop outcome`, `pending`, `callback` (no match).

Selected: derive-state-from-append-only-log (the new outcomes are log rows; nothing stores a "touched" flag), glossary-code-crosscheck (one vocabulary, checked against every script that reads it by a test), preserve-missingness (a missing optional column reads as "not recorded", never as invalid). Declined: zero-unaccounted-day-close (the close change belongs to daily-plan in S3), explicit-prune-and-append (no log rewriting), decision-map-with-fog and the other single-word matches (different jobs).

Shared change (all five log skills): a new `scripts/gtm_log.py`, copied byte for byte into crm-sync, daily-plan, funnel-review, outreach-draft and play-build, holds the log columns (14 base plus optional `evidence`, `due_date`, `meeting_source`), the channels, the 21 outcomes (new: `invite_sent`, `invite_accepted`, `held`, `closed_admin`, `callback`, `out_of_office`) and one touch rule: an outbound email, call or LinkedIn row whose outcome is not `held` or `closed_admin`. A blank channel still counts as a touch, so a logging gap never makes someone look untouched. Test: `SharedCopiesTests.test_log_module_is_identical_in_every_skill`; `LogVocabularyTests` runs each log reader on its example plus one row per new value.

This skill: the outcome list comes from `gtm_log.py`, so the six new outcomes are no longer "unknown outcome; ignored". Behavior for them arrives in S3. Test: `LogVocabularyTests.test_daily_plan_knows_every_new_value`. Example expected files unchanged.

## Revision 2026-12-16: S3 states (LinkedIn, callbacks, closed tasks, call topic)

Source: the December 2026 source-methods plan, slice S3: methods from my own outbound work (5 a closed task is not a touch, 7 LinkedIn state, 8 an agreed callback holds the call, 20 a call card carries the first email's topic). Built with build-skill as a bounded revision; mechanics library queries: `day close`, `sequence`, `state from log`, `append-only log`, `pending`, `callback` (no match), `send gate`.

Selected: derive-state-from-append-only-log (LinkedIn state and open callbacks are worked out from log rows each run; nothing stores them), sequence-date-math-with-shift (a held step stays due and gets the usual overdue note; a callback moves a call step to its date), zero-unaccounted-day-close (a held or admin-closed card ends as skipped with its reason, never done), person-and-account-send-gate (a callback card still passes the stop, owner, account-status and call checks). Declined: decision-map-with-fog and the other single-word `pending` matches (different jobs); no library entry covers callbacks, so that rule is an original design recorded here.

Changed:

- A `held` or `closed_admin` row no longer works a step or counts as a recent touch; the step stays due.
- LinkedIn: from the log (`invite_sent` with no later `invite_accepted` is pending; `invite_accepted` is connected) or the book's optional `linkedin_state`. A step with `linkedin_action: invite` is skipped with "invite pending since <date>" or "already connected on LinkedIn ... send a message, not an invite". A pending invite skips the step and the sequence moves on, rather than waiting, so an invite that is never accepted cannot stall the sequence. Steps without `linkedin_action` are unchanged.
- Callbacks: the latest `callback` row with a `due_date` holds sequence call steps and extra-touch calls until the date ("Calls held for a callback"); on the date the sequence call step is planned with "callback agreed for <date>", or a callback card is planned first in the day. A later `opt_out`, `not_interested`, `wrong_person`, `left` or `booked` row cancels it, and a later call answers it. A callback with no usable date is a data problem.
- The close counts a card whose only log rows are `held` or `closed_admin` as skipped with "held, not done" or "closed as admin, not done" and the row's note; a later real touch on the same card still makes it done.
- A call card for someone already emailed in the sequence shows "opening topic": the first email's date, the subject the template step would fill (labelled as the template's, because the log does not keep the sent subject) and its angle. New plan CSV column `topic`.

Example expected files regenerated. Every diff line: `2026-10-20.csv` gains the `topic` column after `body` (header plus one empty cell on each of the nine rows), and Hollis Brandt's step 2 call row carries "first email on 2026-10-19: template subject 'Brightmill month end', angle trigger" (from log row a007 and the sequence's step 1 subject); `2026-10-20.md` gains that one "opening topic" line on the same card; `2026-10-20-close.md` is unchanged.

Tests: `LinkedInStateTests`, `CallbackTests`, `ClosedTaskTests` and `CallTopicTests` in `tests/test_gtm_daily_plan.py`, each red first on an assertion, then green. Not tested in a fresh session.
