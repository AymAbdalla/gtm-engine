# Changelog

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
