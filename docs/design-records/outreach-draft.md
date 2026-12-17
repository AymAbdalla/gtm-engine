# Design record: outreach-draft (aym-gtm)

Date: 2026-10-20. Built with build-skill against the mechanics library (200 entries). Status: built, tested, two review rounds, design record written after the first build and checked against it.

## Job

A GTM engineer needs first touches and sequence steps drafted into a dated file a person reviews and sends by hand, each draft checked by a script against the copy rules, a proof registry of approved claims and a sourced, dated "why now" fact. A ticked "sent" box records that a person sent it. The skill never sends, enrolls or writes to a mailbox or CRM. It declines choosing accounts (signal-score, account-book), filling plays (play-build) and cleaning lists (data-quality).

## Library queries

| Query | Returned |
| --- | --- |
| `copy` | proof-registry-copy-lint |
| `proof` | proof-boundaries, escalate-proof-by-ambiguity, proof-registry-copy-lint |
| `draft` | human-ticked-draft-file, skill-authoring-as-release-process |
| `prose` | edit-prose-with-specific-checks |
| `test` | confirm-test-seams, bounded-test-evidence-modes, preregistered-single-variable-test, editorial-rules-need-calibration, skill-authoring-as-release-process, test-cheap-before-production |
| `variable` | preregistered-single-variable-test |
| `message` | message-to-destination-consistency, preregistered-single-variable-test |
| `claim` | cold-start-demo-script, report-simplification-delta, evidence-adjacent-delivery, evidence-classes, proof-registry-copy-lint, input-scope-bounds-completeness |
| `one primary` | many-options-then-user-choice |
| `angle` | no match |
| `--id` reads | why-now-or-weak-case, one-primary-action, machine-checkable-quality-bar, derive-state-from-append-only-log |

## Selected

| Mechanic | Why | Where it lives |
| --- | --- | --- |
| proof-registry-copy-lint | Outbound copy must not invent claims: registry with VERIFIED, SLOT and QUARANTINED; a script checks word band, one question, dashes, links, banned phrases, variables, subject rules and that every number is backed. | `scripts/lint_copy.py`, `references/copy-rules.md`, `references/proof-registry.md` |
| human-ticked-draft-file | Every send stays a person's action; drafts go to a dated file with a sent checkbox, and the tick is recorded as a sent status. | `references/drafts-format.md`; new `scripts/record_sent.py` |
| why-now-or-weak-case | A first touch needs one sourced, dated fact; intent is never mentioned; no fact means "weak case", not invented urgency. | SKILL.md step 2, `lint_copy.py` first-touch checks |
| derive-state-from-append-only-log | Sends must reach the shared activity log so daily-plan, crm-sync and funnel-review compute state from it. | `scripts/record_sent.py` appends one row per ticked draft, idempotent by activity id |
| preregistered-single-variable-test | Each draft carries one angle tag so funnel-review can test angles later; this skill never calls a winner. | SKILL.md step 3 and Boundaries, `references/angles.md` |
| one-primary-action | One ask per message: exactly one question, and the email ends on it. | `lint_copy.py` question rule |
| editorial-rules-need-calibration | Hard rules are a house style and editable in `gtm.json` `copy`; the word band below the minimum is a note, not a failure. | `gtm.json` `copy`, `lint_copy.py` notes |

## Declined

| Mechanic | Reason |
| --- | --- |
| edit-prose-with-specific-checks | stop-slop is installed separately for prose; duplicating its rules here would drift. The copy lint covers outbound-specific rules only. |
| message-to-destination-consistency | Outreach has no landing page; the linked source is checked by the person before the first touch. |
| machine-checkable-quality-bar | Its adopted form is the test-weakening scan in check-this and implement-this. |
| proof-boundaries, escalate-proof-by-ambiguity | About evidence stages in engineering reports, not sales claims. |
| many-options-then-user-choice | Angle rotation across a batch already gives the user options without a separate choice step. |

## Acceptance checks

- `tests/test_gtm_outreach_draft.py` (26 tests), including `test_slot_and_quarantined_proof_fail`, `test_unbacked_number_fails`, `test_first_touch_needs_source`, `test_exactly_one_question_and_ends_on_it`, `test_subject_line_is_checked`, `test_verified_proof_without_source_fails`, `test_missing_default_proof_file_runs_with_empty_registry`, and the new `test_ticked_draft_becomes_one_sent_row_and_reruns_add_nothing`, `test_exact_send_time_and_dry_run`, `test_send_time_without_offset_is_refused`.
- Example lint run on `assets/example/outreach/drafts/2026-11-02.md`.
- Two independent review rounds and two fresh-session trials (2026-10-20).

## Gap found and fixed

- human-ticked-draft-file says the tick becomes a sent status on the next run. Nothing did that: a ticked draft never reached `log/activity.csv`, so daily-plan, crm-sync and funnel-review could not see the send. Added `scripts/record_sent.py` (append-only, idempotent by `draft-<file>-<id>`, `--dry-run`, `--sent-at`; otherwise noon on `--today` in the user's time zone with "send time approximate" in the notes). Documented as SKILL.md step 8 and in `references/drafts-format.md`; three tests.

## Open gaps

- On Python 3.8 there is no time zone database, so `record_sent.py` needs `--utc-offset=-04:00` or `--sent-at` there.

## Revision 2026-10-22: quality review fixes

Source: an Oct 22, 2026 quality review of the ten skills and the fix plan that followed it. Built as a bounded revision; mechanics library topics checked first: `fit gate`, `live deal`, `send gate`, `preserve missingness`, `copy lint`, `cohort`, `holdout`, `stated default`.

Selected: proof-registry-copy-lint (extended), separate-decide-from-execute (PASS is a check result, not permission).

Changed:

- Truth checks: intent words fail; spelled-out numbers must be backed; seller-claim phrases with no proof and fact words missing from `why_now` make a draft NEEDS_HUMAN; the greeting must match the heading's first name.
- Book gate: when `book/people.csv` exists, a draft for someone not cleared on that channel fails (`--book`).
- Word lists live in `gtm.json` `copy` as editable defaults.
- SKILL.md says what the checker cannot prove, who owns the opt-out and address footer, and the description names the `log/activity.csv` write.

Checks: `tests/test_gtm_outreach_draft.py` TruthChecks (the review's two probe drafts); example batch verdicts unchanged; test fixture heading and one greeting aligned to Dana.

Second review: an AI-assisted check pass followed on Oct 22 (findings fixed below).

Second review (Oct 22) findings fixed: Fewer false alarms: a hyphen joins words ("two-minute", "year-round"), `copy.number_ok_phrases` skips "first/second half", bare "looking into" left the intent list, and the greeting check allows short forms, a few nicknames, accents and "Hi there". A wrong accented name is still caught. Tests: TruthChecks.

## Revision 2026-10-24: connected demo

Found by the connected demo (`demo/run_demo.py`): a sourced date such as `2026-10-05` did not back "October 5" in the message, because numbers were compared as text. A sourced ISO date now backs its day only where the message writes it next to the same month ("October 5" for 2026-10-05); every other number still needs an exact source, so "5 days" stays unbacked. An independent review caught a first version that compared all numbers without leading zeros, which let a bare "5" through; a second review found the date's month and year still backed bare numbers ("10 days", "2026") and that any word starting like a month counted as one. Now the date's parts never back a bare number: only the whole date written as a date ("October 5", "Oct. 5th", "October 5, 2026" or the ISO date itself) is backed, with real month names only. Test: `test_a_sourced_date_backs_its_day_without_the_leading_zero`.

`record_sent.py` now asks for `--utc-offset` instead of crashing when the machine has no time-zone data (a stock Windows Python). Test: `RecordSentWithoutTimeZoneData`.

Third review (Oct 25): a date the source writes in words ("October 5") or with a time ("2026-10-05T10:00") now counts as a date, so its parts no longer back loose numbers. Known limit: "May 5 minutes" next to a May 5 source reads as the date. `record_sent.py` now names a time zone it cannot use. Tests: `test_a_sourced_date_backs_its_day_without_the_leading_zero`, `RecordSentWithoutTimeZoneData`.

## Revision 2026-12-16: S1 shared log vocabulary

Source: the December 2026 source-methods plan, slice S1: methods from my own outbound work (method 5, a closed task is not a touch). Built with build-skill as a bounded revision; mechanics library queries: `shared vocabulary`, `append-only log`, `state from log`, `day close`, `copied module`, `preserve missingness`, `stop outcome`, `pending`, `callback` (no match).

Selected: derive-state-from-append-only-log (the new outcomes are log rows; nothing stores a "touched" flag), glossary-code-crosscheck (one vocabulary, checked against every script that reads it by a test), preserve-missingness (a missing optional column reads as "not recorded", never as invalid). Declined: zero-unaccounted-day-close (the close change belongs to daily-plan in S3), explicit-prune-and-append (no log rewriting), decision-map-with-fog and the other single-word matches (different jobs).

Shared change (all five log skills): a new `scripts/gtm_log.py`, copied byte for byte into crm-sync, daily-plan, funnel-review, outreach-draft and play-build, holds the log columns (14 base plus optional `evidence`, `due_date`, `meeting_source`), the channels, the 21 outcomes (new: `invite_sent`, `invite_accepted`, `held`, `closed_admin`, `callback`, `out_of_office`) and one touch rule: an outbound email, call or LinkedIn row whose outcome is not `held` or `closed_admin`. A blank channel still counts as a touch, so a logging gap never makes someone look untouched. Test: `SharedCopiesTests.test_log_module_is_identical_in_every_skill`; `LogVocabularyTests` runs each log reader on its example plus one row per new value.

This skill: `record_sent.py` takes its columns from `gtm_log.py`. A new log starts with all 17 columns; an existing log keeps its own header, extra columns included. Test: `RecordSent.test_a_new_log_gets_every_column_and_an_old_log_keeps_its_own` (red before: a new log had 14 columns).

## Revision 2026-12-16: S2 truth and evidence checks

Source: the December 2026 source-methods plan, slice S2: methods from my own outbound work (1 history only on record, 2 sender check, 3 one finding per reader level, 4 teaser offer, 6 evidence for a recorded send, 13 a relationship match never proves a referral). Built with build-skill as a bounded revision; mechanics library queries: `proof registry`, `lint`, `truth`, `evidence`, `identity`, `account match`, `send gate`, `first-party evidence`.

Selected: proof-registry-copy-lint (history and referral claims join the claim checks; a referral needs a VERIFIED registry entry like any other seller claim), person-and-account-send-gate (the sender check adds the account and email domain on top of the book's gate), identity-not-import-receipt (variant: a ticked box, like a receipt, is not proof of a send; the message id or link is), review-finding-truth-and-action (each new failure names what to do). Declined: evidence-ledger-with-individual-remedy-approval and evidence-before-uncertainty (different jobs), strategy-ladder-first-match and file-based-two-way-sync (owned by account-book and crm-sync).

Changed:

- `copy.history_phrases` (we spoke, as we discussed, your evaluation, reconnect...): a draft that mentions an earlier conversation or evaluation fails unless it has `history_source` and a past `history_date` (`YYYY-MM-DD`). The history date may back that date in the message. "I mentioned" is left out of the list on purpose: it points at the sender's own earlier message in the thread.
- Sender check, when the book exists: the draft's `account_id` must be the person's book account; for email, the person's address must be on that account's `domain` or `other_domains` (read from `book/accounts.csv` next to the book; subdomains count). An account with no domain needs a human. No accounts file gives a batch note, not a silent pass.
- `copy.referral_phrases` (referred me, suggested I reach out, introduced us, mutual connection...): without `referral_proof` the draft needs a human; a `referral_proof` that is not a VERIFIED registry entry with a source and date fails. A separate field keeps it off the one proof line.
- New default angle `teaser_offer`, with guidance (one sourced observation, a yes or no offer of a short breakdown, research only after a yes). The tag is checked; holding the research is labelled "not checked by the script". Guidance for one finding with a different question per reader level, also labelled.
- `record_sent.py`: with `outreach.require_sent_ref` (default true) a ticked draft is recorded only with `sent_ref`, written to `evidence`; an old log without that column keeps working, with the reference in `notes` and a printed note on how to add the column. A follow-up (reply in thread or step after 1) dated before that person's first logged send in the same sequence is refused; one with no earlier send logged is recorded with a note.
- The example `gtm.json` (all ten copies, the motion-map broken copy and the demo config) gains the two phrase lists, `teaser_offer` and `outreach.require_sent_ref`; icp-define's config reference documents the `outreach` section. crm-sync's expected `state.json` changed only in its input fingerprint. The demo drafts carry made-up `sent_ref` values.

Tests: `HistoryClaims`, `SenderCheck`, `ReferralClaims`, `TeaserOffer` and five new `RecordSent` tests in `tests/test_gtm_outreach_draft.py`, each red before the change; the existing `RecordSent` fixture now carries a `sent_ref`, because a tick alone is no longer a valid record. `tests/test_gtm_demo.py` failed until the demo drafts carried `sent_ref`, then passed. Example verdicts unchanged.
