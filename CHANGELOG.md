# Changelog

## 0.8.0 (2026-12-17)

New outbound methods in seven skills, a shared activity-log vocabulary, and a benchmark of the data-quality skill.

### New

- One activity-log vocabulary, copied byte for byte into the five skills that read or write the log (`crm-sync`, `daily-plan`, `funnel-review`, `outreach-draft`, `play-build`). It adds six outcomes (`invite_sent`, `invite_accepted`, `held`, `closed_admin`, `callback`, `out_of_office`) and three optional columns (`evidence`, `due_date`, `meeting_source`). A touch is an outbound email, call or LinkedIn row (or one with a blank channel) whose outcome is not `held` or `closed_admin`. Old 14-column logs keep working; a new log gets all 17 columns.
- `outreach-draft` checks that a line about an earlier conversation (a phrase from `copy.history_phrases`, such as "we spoke" or "your evaluation") carries `history_source` and a past `history_date`, and that a referral line (`copy.referral_phrases`) points to a verified proof entry. When the book is there, a draft's `account_id` must be the person's account, and for email the person's address must sit on that account's domain (needs `book/accounts.csv`). Recording a ticked draft needs a `sent_ref` (message id or link), saved in the log's `evidence` column (or in `notes`, with a message saying how to add the column, when an older log has none), and a follow-up sent before that person's first logged send in the sequence is refused. New `teaser_offer` angle. Giving each reader level a different question, and holding deep research until a yes, are guidance, not checked by the script.
- `daily-plan` reads LinkedIn state from the log and the book's optional `linkedin_state`: a step marked `linkedin_action: invite` is skipped while an invite is pending or the person is connected. A `callback` row with a `due_date` holds that person's calls until the date, then plans the call. Held and admin-closed tasks are skipped with a reason, never done. A call card for someone already emailed in the sequence shows the first email's date and the template's subject and angle as an opening topic (the log does not keep the subject actually sent).
- `crm-sync` sorts an optional `input/crm-export/replies.csv` into human replies (to read and answer), out-of-office, bounces and opt-outs, by the `kind` column or by word patterns (`sync.reply_patterns`); anything unclear goes to review. A bounce followed within `sync.bounce_ooo_days` (default 7) by an out-of-office from the same address goes to review instead of being marked invalid. Only replies newer than the last good run count, and outside text written to a CSV is neutralized against spreadsheet formulas.
- `signal-score` adds `acquisition` (weight 4, 365 days) and `vendor_change` (weight 3, 180 days) signals, and optional `found_date` and `evidence` columns. Age always counts from `event_date`; a blank one is held as "event date unknown". A row marked `evidence: inferred` is timing only: it adds to the score but never makes an account playable on its own, its source link is left out of `scored.csv`, and its why-now line says not to quote it.
- `play-build` adds job-change plays (follow someone who engaged with you, or a champion, to a new company once the move is sourced) and relationship plays (one primary route per account by `play.route_priority`, the others as context, never written as a referral). Event plays can follow up after the event with a sequence per attendance state. Reactivation can start from past evaluations, holding each account until its revisit date and sending rows it cannot place to `exceptions.csv`. A blitz on one account is a sprint with an `objective` and a next step after a reply and after silence; the day plan is guidance.
- `funnel-review` shows meetings whose `meeting_source` is inbound, introduction or partner (`funnel.exposed_meeting_sources`) as exposed, never credited to outbound. With an optional `funnel/reported.csv`, a reply count that differs from the log by more than `funnel.count_tolerance` (default 2) leaves that reply rate out and shows both counts. A Variants section lists unused and weak steps, angles and openers, judged within the same period. An `opened` row is refused: opens are not intent.
- `account-book` adds `lanes_touched` and `lanes_untouched` to the account book when the activity log is there, and lists accounts touched in one buying-group lane but not covered in the others.
- `benchmark/`: a made-up 500-person list with 120 planted problems, an answer key committed before any run, the runner, scorer and report, and six scored runs (three with the plugin, three with no skills). With the skill, every problem its rules name landed in the expected bucket (100% against 80%) in half the time; without it, more of the problems no rule names were caught (56% against 22%). Neither arm flagged a clean row. See `benchmark/README.md`.

### Changes for existing users

- `outreach-draft`: a ticked draft is logged as sent only with a `sent_ref`; set `outreach.require_sent_ref` to `false` for the old behavior. A draft that uses an earlier-conversation phrase now fails until it has `history_source` and `history_date`. A referral line with no `referral_proof` goes to a person, and one whose proof entry is missing, not verified, or lacks a source or date fails; an empty phrase list switches either check off. When the book is there, a draft whose `account_id` is not the person's account, an email whose address is off the account's domains, or an account missing from `book/accounts.csv` now fails.
- Every skill that counts touches: a `held` or `closed_admin` row is never a touch, and an outbound row on a channel other than email, call or LinkedIn no longer counts either.
- `play-build`: a blitz on exactly one account without an `objective` is refused. People already approved keep their sequence and start date if the play's sequence changes, and the report lists them.
- `daily-plan`: the plan CSV gains a `topic` column after `body`.
- `crm-sync`: the first run after upgrading rewrites `state.json` once, with a new fingerprint and an empty `reply_watermark`.
- `signal-score`: `acquisition` and `vendor_change` rows now score instead of being skipped as an unknown type. A `found_date` that is not a date, or is before the event, skips the row.
- `funnel-review`: booked rows with an exposed `meeting_source` leave the meeting counts (set `funnel.exposed_meeting_sources` to `[]` to credit everything again). A funnel setting of the wrong type stops the review with an error that names it.
- `account-book`: `book/accounts.csv` gains two columns, blank when there is no usable log.

## 0.7.0 (2026-12-16)

- **A connected demo.** `python3 demo/run_demo.py` runs all ten skills as one system on one made-up dataset, each step's output feeding the next, and leaves every file in one folder outside the repository. Steps that are normally a person's or an agent's judgment (the ICP interview, the drafts, approvals, ticking "sent", the motion map) come pre-written, and [the demo page](demo/README.md) says so at each step. Five traps are caught across the handoffs: an open deal, an opt-out, an intent-only account, a failed email verification and a duplicate person. The test workflow runs the whole demo on every push and pull request.
- `data-quality`'s email verification now writes its verdict where `account-book`'s email gate reads it: `email_status` and `email_score`, plus `verified/book.csv` with everyone, cleared and held. `icp-define` accepts the two new statuses, `unverified` and `disposable`.
- `account-book` treats the verified list as the authority on `email_status`, applied after your hand edits: an edit can make it stricter but can't clear a bad result, a changed email stays `unverified` until it is checked again, and two results for one person keep the worse one.
- `crm-sync` documents how its `to-book.csv` gets into the book: copy it to `input/crm-updates.csv` and list it first in `book.sources`.
- `outreach-draft`'s checker accepts a sourced date written in words: `2026-10-05` backs "October 5" or "Oct 5, 2026", but never a loose "5" or "2026".
- `daily-plan` and `record_sent.py` say what to do with a time zone they can't use (check the name, pass an offset, or install `tzdata` on a Python without time-zone data); without that data, `daily-plan` still works for the built-in North American zones and UTC.

## 0.6.1 (2026-10-26)

- Each skill ends a substantial run (files you'll rely on, send from or share) by giving you one line to paste into a fresh chat, or the other tool, that checks the output against its brief and sources, report only. A helper the working chat starts gives only a "helper review", and the chat's own look is "self-review"; neither counts as an independent check.
- `SECURITY.md` says how to report a security problem privately.

## 0.6.0 (2026-10-23)

- First release as its own repository. Until now, `aym-gtm` shipped inside the agent-skills collection (0.4.0-rc.1 to 0.5.0); it now has its own version.
- One shared ICP-fit rule across `icp-define`, `data-quality`, `account-book` and `signal-score`: a blank field means "enrich first", and any known reason to be out wins.
- Open deals are protected from the CRM export through `account-book` to `play-build` and `daily-plan`. A manual strategy override can no longer reopen a live deal, and a partial opportunities export can no longer turn one back to active.
- `outreach-draft` checks numbers, research hints, seller claims, the facts in the body and the greeting against the sources, and checks the book's gate.
- `funnel-review` counts meetings booked from earlier touches, groups people by first-touch week, and compares a play with its holdout.
- `play-build` stops when a setting that decides who gets contacted is missing, and its optional holdout counts the same unit as the worked side.
- `motion-map` marks the automation pick provisional while the map has a flow problem, and treats a stage that writes to a sending tool as one that can't be undone.
- Design records for all ten skills are now part of the repository.
