# Sequence math

How `plan_day.py` decides which sequence step is due today for each approved enrollment.

## Where the dates come from

- `plays/<play_id>/enroll.csv` gives `sequence` and `sequence_start` for each approved person (`approved` = `yes`, `drop_reason` blank). A person approved in two plays is planned only from the first play file in name order; the second is reported.
- `outreach/sequences.json` gives the steps. Steps are sorted by `day`, then `order`. Step numbers count from 1 in that order, and the log uses the same numbers.
- A person the book says is in a sequence, but with no approved enrollment, is reported, not planned. Without a start date there is no schedule.

## Business days

- Day `d` lands on `sequence_start + (d - 1)` business days.
- Business days skip Saturday, Sunday and every date in `daily.holidays`.
- A start date on a weekend or holiday rolls forward to the next business day.

Example with `daily.holidays` = `["2026-10-16"]` and a start of Tuesday 2026-10-13: day 1 is 10-13, day 2 is 10-14, day 4 is 10-19 (10-16 is a holiday and 10-17 and 10-18 are a weekend), day 7 is 10-22.

## Worked steps and shifts

- A step is worked when the log has an outgoing row for that person, that sequence and that step number, with any outcome except `held` or `closed_admin`. A held or admin-closed task never reached the person, so its step stays due (and is planned today, with the usual overdue note, once its date has passed).
- The next step is the one after the highest worked step.
- **Late work shifts the rest.** If step `j` was first worked `n` business days after its due date, every later step moves back by `n` business days. Gaps between steps stay the same size.
- **Overdue today.** If the next step's due date is before today, it is planned today and the card says how many business days it moved. Later steps move with it.

## Steps that cannot be done

A step is skipped, not missed, when its channel cannot be used for this person, or when it is a LinkedIn invite the person cannot take (below):

| Channel | Usable when |
| --- | --- |
| email | the book says `send_ok` = yes or `followup_ok` = yes, and no email block tag (default `bounced`) |
| call | `call_ok` = yes, a phone, no call block tag (default `dnc_phone`, `phone_failed`), and a free slot inside 8am to 9pm in the prospect's time zone |
| linkedin | a LinkedIn profile, and no LinkedIn block tag |

A skipped step is listed under "Skipped steps" once it comes due, and the sequence moves straight on to the next step. It does not shift later steps.

## LinkedIn invites and messages

A LinkedIn step may say what it is with `linkedin_action`: `invite` (a connection request) or `message` (to someone already connected). The person's LinkedIn state comes from the log first: an `invite_sent` row with no later `invite_accepted` means an invite is pending; an `invite_accepted` row means connected. The book's optional `linkedin_state` column (`connected` or `pending`) is read too, and a connection wins over a pending invite.

- An `invite` step for someone with an invite pending is skipped with "invite pending since <date>": no second invite while one is open.
- An `invite` step for someone already connected is skipped with "already connected on LinkedIn: send a message, not an invite".
- A step with no `linkedin_action` is planned as before, without these checks.

## Callbacks

A `callback` row in the log (a call where the person asked you to call back) with a `due_date` (`YYYY-MM-DD`) holds that person's calls until the date:

- A sequence call step that comes due before the callback date waits; the plan lists it under "Calls held for a callback" with the date. On the callback date the step is planned, and its card says "callback agreed for <date>".
- Someone with no sequence call card that day gets a callback card on the date (or the first plan after it), with the callback row's notes as the prep line. Callback cards come first in the plan.
- Extra-touch calls for that person are left out until the date.
- A later `opt_out`, `not_interested`, `wrong_person`, `left` or `booked` row cancels the callback (a stop with no usable time cancels it too), and a later call to the person answers it. A stop status, an opt-out or left tag, another owner, a held or live-deal account or a blocked call gate also keeps the callback card off the plan; it is listed under "Calls held for a callback" with the reason.
- A callback row with no usable `due_date` is a data problem and holds nothing.

## The opening topic on a call card

A call card for someone already emailed in the same sequence shows "opening topic": the date of the first email sent to them in that sequence, its subject as the template step the log names would fill it, and its angle (from the log row, else the template). The log does not keep the subject that was actually sent, so a hand-edited draft may have used another subject line: open the call on the topic, not on the exact words.

## Stops

Checked before any step, using log rows from before today:

- the person's status is in `stop_statuses`, or a tag is in `dnc_tags` or `left_tags`
- the person has an outcome of `opt_out`, `not_interested`, `wrong_person` or `left` at any time, even before the start date. These end every touch, not just one sequence
- the account's `owner` is someone other than you (`daily.owner`, else `play.owner`, else `you`; a blank owner counts as yours). The same rule play-build uses
- the account's own `status` is `live_deal`, `hold` or `archived`, even when the book's strategy says otherwise: a live deal belongs to its owner
- the person has an outcome of `replied`, `interested`, `not_now`, `booked` or `bounced` on or after the start date
- anyone else at the same account has `replied`, `interested`, `not_now`, `not_interested` or `booked` on or after the earlier of the start date and `daily.reply_lookback_days` (default 30) before today: a reply stops the whole account. The account comes from the book, not the log row, so a row with a blank or wrong `account_id` still stops the right account. A row whose account disagrees with the book is listed as a data problem
- every step is worked or skipped: the sequence is finished

A `bounced` outcome from before the start date does not stop the sequence, but every email step is skipped with "email bounced on <date>" and the call and LinkedIn steps go on.
- every step is worked or skipped: the sequence is finished

## Variables

Each step's subject and body are filled from the enrollment's `variables` JSON, plus `first_name`, `last_name`, `title` and `company` (the account name) from the book. Any `{{name}}` left empty makes the card `needs_human`, and the card shows what to fill. Invalid JSON in `variables` also needs a human.

## The activity log

`log/activity.csv` columns: `activity_id, timestamp, person_id, account_id, channel, direction, sequence, step, play_id, angle, opener, outcome, notes, source`, then three optional columns: `evidence` (the message id or link that shows a send happened), `due_date` (the agreed date of a callback, `YYYY-MM-DD`) and `meeting_source` (where a booked meeting came from, such as `inbound`, `introduction` or `partner`). A log with only the first 14 columns keeps working; the optional ones read as blank. A script that adds rows keeps the columns your log already has, and a new log gets all 17.

- `timestamp` needs a UTC offset, such as `2026-10-20T14:05:00-04:00`. A time with no offset, or one after today, is a data problem. The row still counts (a step it logs is worked, a stop outcome still stops), but its date is unknown and it is reported.
- `outcome` must be one of: `sent`, `connected`, `no_answer`, `voicemail`, `bad_number`, `gatekeeper`, `replied`, `interested`, `not_now`, `not_interested`, `booked`, `bounced`, `opt_out`, `wrong_person`, `left`, `invite_sent`, `invite_accepted`, `held`, `closed_admin`, `callback` or `out_of_office`. Anything else is reported and ignored.
  - `invite_sent`: a LinkedIn invitation went out. It is a touch, but an invitation, not a message.
  - `invite_accepted`: the person accepted it (direction `in`).
  - `held`: a planned touch you chose not to make yet. `closed_admin`: a task closed for admin reasons (a cleanup, a reassignment) without being worked. Neither is a touch: nothing reached the person.
  - `callback`: on a call, the person asked you to call back. Put the agreed date in `due_date`.
  - `out_of_office`: an automatic away reply (direction `in`). It is not a reply from the person.
- The plan for a date uses only rows from before that date in your time zone. The close uses that date's rows.

A card whose text quotes the enrollment's dated fact (`trigger_fact`) also shows its `source_url`. Open it before the touch; if the page is gone or says something else, do not use the fact.
