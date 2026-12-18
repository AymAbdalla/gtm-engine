# Design record: account-book (aym-gtm)

Date: 2026-10-20. Built with build-skill against the mechanics library (200 entries). Status: built, tested, three review rounds, design record written after the first build and checked against it.

## Job

A GTM engineer needs one working record per person (the prospect book) and per account (the account book) that can be rebuilt from sources without losing hand edits, with a gate that says who may be emailed, called or messaged and why not, one strategy per account, buying-group coverage, a CRM fixes list and a stable top-accounts list. Files only. It declines cleaning lists (data-quality), scoring signals (signal-score), filling plays (play-build) and syncing with the CRM (crm-sync).

## Library queries

| Query | Returned |
| --- | --- |
| `rebuild` | rebuild-keeps-user-edits, shared-context-artifact |
| `edit` | two-tier-post-edit-and-stop-documentation, path-state-edit-fence, parallelize-independent-slices, editorial-rules-need-calibration, explicit-edit-maps, rebuild-keeps-user-edits |
| `send` | channel-verdict-fail-closed, human-ticked-draft-file, person-and-account-send-gate |
| `strategy` | strategy-ladder-first-match |
| `focus list`, `stable` | sticky-top-list-with-challengers (plus baseline-snapshot-not-moving-target, stable-state-identities, stable-task-outcome-evaluation for `stable`) |
| `top` | red-capable-repro, bounded-design-review-and-context-modes, override-reasons-become-rules, machine-checkable-quality-bar, rate-with-sample-and-interval, summary-keeps-severity |
| `conflict` | authority-and-scope, parallelize-independent-slices, surface-source-conflicts |
| `buying` | signal-weight-recency-expiry, reactivation-by-own-rhythm |
| `gate` | staged-state-gates, health-coverage-normalization, review-receipt-and-delta-rereview, investigate-cause-before-fix, phase-gated-discovery-to-approved-spec, cheap-preview-gate |
| `committee`, `lane`, `time zone`, `merge` | no match |
| `export` | faithful-export |
| `--id` reads | explainable-weighted-score, stage-ownership, preserve-missingness |

Buying-group lanes and roles, the "pain stays a hypothesis" rule and area-code time zones have no library entry; they come from the author's own outbound method.

## Selected

| Mechanic | Why | Where it lives |
| --- | --- | --- |
| rebuild-keeps-user-edits | The book is edited by hand and rebuilt from sources; edits must survive every rebuild. `.built/` stores last source values, not the last book (the entry's counterexample). | `scripts/build_book.py`, `references/merge-rules.md` |
| person-and-account-send-gate | Email quality alone lets competitors and non-buyers through. One gate per channel combines person and account reasons, each recorded; exports list who was left out. | `build_book.py` send, follow-up, call and LinkedIn gates; `references/send-gate.md` |
| strategy-ladder-first-match | Every account gets exactly one next play with a reason; a manual override sticks. | `build_book.py` strategy ladder; `references/strategy.md` |
| sticky-top-list-with-challengers | A focus list must stay stable to be worked, while better candidates are still reported. | `scripts/rank_accounts.py` |
| explainable-weighted-score | Top-list points show a one-line reason for each part; weights live in `gtm.json` `ranking`. | `rank_accounts.py` `points()` |
| surface-source-conflicts | Ambiguous names and source-side status changes are logged to `conflicts.csv`, not silently resolved. | `build_book.py`, `references/merge-rules.md` |
| preserve-missingness | A blank source value never erases a known one; an approximate time zone is labeled as such. | `build_book.py`, tests below |

## Declined

| Mechanic | Reason |
| --- | --- |
| channel-verdict-fail-closed | data-quality's verify mode does this; the book reads its result as `input/verified.csv`. |
| override-reasons-become-rules | play-build's job; the book keeps overrides but does not mine them. |
| authority-and-scope | The book's source precedence (`book.sources`) already settles which source wins; no extra mechanism needed. |
| faithful-export, stage-ownership, staged-state-gates, others above | Wrong job (visual export, process roles, build stages). |

## Acceptance checks

- `tests/test_gtm_account_book.py` (25 tests), including `test_edits_survive_three_rebuilds`, `test_blank_source_then_new_value_updates_the_book`, `test_gate_blocks_accounts_and_people_we_must_not_email`, `test_linkedin_gate_blocks_the_same_people_and_needs_a_profile`, `test_any_reply_at_the_account_stops_followups`, `test_ladder_first_match_wins`, `test_sticky_list_reports_challengers`, `test_live_deals_and_user_relationships_are_never_ranked`, `test_example_rebuild_matches_its_readme`.
- Three independent review rounds and two fresh-session trials (2026-10-20).

## Gaps

- None found against the selected mechanics in this pass.
- Not built (original method, no library entry): verifying buying-group contacts riskiest first, capped per account. Proposal: an optional `verify_order` column in the book ranking contacts by staleness and defects, if wanted.

## Revision 2026-10-22: quality review fixes

Source: an Oct 22, 2026 quality review of the ten skills and the fix plan that followed it. Built as a bounded revision; mechanics library topics checked first: `fit gate`, `live deal`, `send gate`, `preserve missingness`, `copy lint`, `cohort`, `holdout`, `stated default`.

Selected: strategy-ladder-first-match (reordered), person-and-account-send-gate (fit added), preserve-missingness.

Changed:

- Strategy ladder: live is rule 3, above re-engage. An account with an open deal is never contacted, even after a past reply. The old test expecting re-engage was changed to live (requirement change).
- Gate: out-of-ICP accounts are held (`outside the ICP: ...`); unknown fit blocks every channel with `fit unknown: enrich first`.
- `input/account-updates.csv` (from crm-sync) overlays status, owner and relationship as source values; an open deal sets `live_deal` even over a hand edit.
- Ready also needs the roles in `book.ready_requires_roles` (default decision maker).
- Ranking adds ICP fit points (`ranking.fit_points`, default sweet spot 5, segment match 2, in band 0) so a great fit beats a well-staffed poor fit.

Checks: `tests/test_gtm_account_book.py` (live-deal probe, AccountUpdateTests, FitRankingAndReadinessTests); `tests/test_gtm_shared.py` probe and live-deal chain.

Second review: an AI-assisted check pass followed on Oct 22 (findings fixed below).

Second review (Oct 22) findings fixed: A manual `strategy_override` no longer beats the blocking rules (parent decides, excluded, hold, outside the ICP, archived, live deal); the reason says the override was not applied. `status` is compared without case. Test: StrategyTests.

## Revision 2026-10-24: connected demo

SKILL.md now names the people-updates handoff from crm-sync (`input/crm-updates.csv`, listed first in `book.sources`), which the connected demo (`demo/run_demo.py`) runs end to end.

SKILL.md also names `input/verified.csv` as data-quality's `verified/book.csv`, which carries the verification result into `email_status` (test: `VerificationReachesTheBookTests`).

## Revision 2026-10-24: the verified list decides email status

Found by a second independent review of the connected demo: book sources merge first non-blank value wins, and the default order puts the researched list before the verified list, so a researched "verified" beat the vendor's "invalid". The verified source now decides `email_status` and `email_score` for everyone it checked, whatever its place in `book.sources`; if the book's email is not the address that was checked (for example the CRM changed it), the status becomes `unverified`. Documented in `references/merge-rules.md`. Test: `VerificationReachesTheBookTests` (real default order, a researched "verified", and a CRM email change).

## Revision 2026-10-25: verification applied after edits

Found by a third review: the rule ran before `reconcile`, so a hand-edited email kept the old "verified" and cleared the gate, and a hand-set status beat every later vendor result. The verified source's results now ride along with the merged row and `enforce_verification` runs again on the finished row, after edits: the email must be the address checked and the result `verified`, an edit can only make it stricter, and each overruled edit goes to `conflicts.csv`. Two results keep the worse; a blank is `unverified`. The verified source is named by path (`book.verified_source`, default `input/verified.csv`, or data-quality's `verified/book.csv` listed directly), not by file name. Tests: `VerificationAuthorityTests` in `tests/test_gtm_shared.py`.

## Revision 2026-12-16: S8 lanes touched against lanes covered

Source: the December 2026 source-methods plan, slice S8: methods from my own outbound work (18 an account touched once is not covered: compare the buying-group lanes outbound has touched with the lanes it has a contact in). Built with build-skill as a bounded revision; mechanics library queries: `coverage`, `lanes touched`, `buying group coverage` (no match), `buying group`, `multithread` (no match), `append-only log`, `copied module`, `glossary code crosscheck`, `preserve missingness`.

Selected: derive-state-from-append-only-log (lanes touched are worked out from the activity log on every build; nothing stores a "touched" flag in the book), glossary-code-crosscheck (account-book does not carry the shared `gtm_log.py`, so it keeps a short copy of the shared touch rule and a test checks it against `gtm_log.is_touch` for every channel, direction and outcome), preserve-missingness (with no log the two columns stay blank, never "none", and the report says the check did not run). Declined: market-size-bands-with-noise and the other `coverage` matches (market or test coverage, a different meaning), reactivation-by-own-rhythm and sequence-date-math-with-shift (play-build's and daily-plan's jobs), explicit-prune-and-append (the log is read only).

Changed (the build calls are in the plan's Decisions during build, S8 lines):

- When `log/activity.csv` exists, `book/accounts.csv` gains `lanes_touched` (lanes where someone in the buying group has a touch in the log, by the shared touch rule) and `lanes_untouched` (lanes with a contact and no touch). A touch counts for the account the person is at in the book; a row naming another account, an unknown person, or a blank, unreadable or future date is skipped and counted.
- `book/accounts.md` gains a "Touched but not covered" list: accounts with at least one touched lane and at least one untouched lane, with both lists, and one line saying how many log rows were used and skipped.
- With no log, both columns stay blank and `accounts.md` says lanes touched were not checked. A log missing a needed column is treated the same way, naming the column.
- Accounts where outbound is off (excluded, hold, live deal) keep their columns but are never flagged: advising more lanes there would contradict the send gate.
- The build's printed summary gains `touched_not_covered` (a count, or "not checked").

Tests: `LaneTouchTests` (4) in `tests/test_gtm_account_book.py`. Three were red first on an assertion (the touch-rule check after a stub that returned None: 414 subtests); the outbound-off test was added after the rule existed and shown to fail against a saved copy with the rule removed, then the copy was restored with a clean diff. Existing account-book tests unchanged. The account-book example has no log, so it shows "not checked"; the connected demo reads 54 touch rows and flags nothing, because its one account touched in a single lane has a live deal. 473 GTM tests pass on Python 3.9.6 and 3.13.14; `check_skill.py` ok.

Fresh-worker run (a helper this chat started, Claude Sonnet through the Claude Code agent tool, so a helper review, not an independent check): the example workspace plus a six-row log written for this test, with the expected facts written first (Northpine Logistics, Ironleaf Freight and Maplecrest Clinics flagged with their lanes; 4 rows used; 1 skipped for a date after today; a held row neither used nor skipped). It ran the build once (exit 0) and reported exactly those facts; the `accounts.md` and `accounts.csv` it wrote match them. It paused over "Lanes missing: ops" next to "untouched tech" and then explained the difference correctly from the report's own wording, so the wording was left as is.
