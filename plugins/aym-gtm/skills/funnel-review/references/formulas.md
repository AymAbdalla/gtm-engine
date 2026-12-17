# Formulas, floors and labels

Every number in the report comes from one of the formulas below. They are written as formulas only. The defaults live in `gtm.json` under `funnel` and are starting points to tune, not standards.

## Periods

- Current period: the `--period-days` days (default 30) ending on `--today`, both ends counted.
- Prior period: the same number of days just before it.
- A row belongs to the day in its own timestamp offset. `2026-10-20T23:30:00-04:00` is October 20.

## The activity log

`log/activity.csv`, shared by daily-plan, outreach-draft, crm-sync and this skill:

`activity_id, timestamp, person_id, account_id, channel, direction, sequence, step, play_id, angle, opener, outcome, notes, source`, then three optional columns: `evidence` (the message id or link that shows a send happened), `due_date` (the agreed date of a callback, `YYYY-MM-DD`) and `meeting_source` (where a booked meeting came from, such as `inbound`, `introduction` or `partner`). A log with only the first 14 columns keeps working; the optional ones read as blank. A script that adds rows keeps the columns your log already has, and a new log gets all 17.

- `timestamp`: ISO 8601 with a UTC offset, such as `2026-10-20T14:05:00-04:00`.
- `channel`: `email`, `call`, `linkedin` or `meeting`. `direction`: `out` or `in`.
- `outcome`: `sent`, `connected`, `no_answer`, `voicemail`, `bad_number`, `gatekeeper`, `replied`, `interested`, `not_now`, `not_interested`, `booked`, `bounced`, `opt_out`, `wrong_person`, `left`, `invite_sent`, `invite_accepted`, `held`, `closed_admin`, `callback` or `out_of_office`. A row with any other value is excluded and counted under Data checks.
  - `invite_sent`: a LinkedIn invitation went out. It is a touch, but an invitation, not a message.
  - `invite_accepted`: the person accepted it (direction `in`).
  - `held`: a planned touch you chose not to make yet. `closed_admin`: a task closed for admin reasons (a cleanup, a reassignment) without being worked. Neither is a touch: nothing reached the person.
  - `callback`: on a call, the person asked you to call back. Put the agreed date in `due_date`.
  - `out_of_office`: an automatic away reply (direction `in`). It is not a reply from the person.
- `angle` (emails) and `opener` (calls) name the arm used, for tests. `play_id` credits a play.

## What counts as what

The activity log columns and allowed values are in the shared layout (`log/activity.csv`).

| Term | Rows |
|---|---|
| touch | `direction` out, `channel` email, call or linkedin, and an outcome other than `held` or `closed_admin` |
| email sent | channel email, direction out, outcome `sent` |
| dial | a touch on channel call |
| connect | a dial with outcome `connected`, `interested`, `not_now`, `not_interested`, `booked`, `wrong_person` or `callback`. `bad_number`, `gatekeeper`, `no_answer` and `voicemail` are not connects. |
| conversation | a dial with outcome `interested`, `not_now`, `not_interested` or `booked` |
| email engagement | channel email with outcome `replied`, `interested`, `not_now`, `not_interested` or `booked` |
| booked | any row with outcome `booked` |
| bounce | a person emailed in the period whose email `bounced` row comes after their first send in the period, counted once per person |
| not a touch | a row with outcome `held` or `closed_admin`. Kept out of every count above and listed on its own line under the headline table, with the number of each |
| exposed, not sourced | a `booked` row whose `meeting_source` is in `funnel.exposed_meeting_sources` (default `inbound`, `introduction`, `partner`; case does not matter). Kept out of every count above and every rate, test, cohort, holdout and play credit. See [exposed, not sourced](#exposed-not-sourced) |

## Exposed, not sourced

Outbound can touch someone who later books a meeting through another door: they fill in a form on the website, a colleague introduces them, or a partner brings them in. Outbound exposed them first; it did not source the meeting. Crediting it would make outbound look better than it is and would teach the wrong lesson about which messages work.

- Log the door in `meeting_source` on the `booked` row. A blank `meeting_source`, or any value not in the list, counts as an ordinary booking.
- An exposed booking is kept out of people booked, the meeting rate, email replies, the segment table, the bridge, cohorts, holdouts, the quota and the Patterns list.
- It gets one line under the headline table: "Exposed before, not sourced", with the number of people by source, how many of them outbound touched before the meeting, and the prior period's number.

## Lag and cohorts

A meeting often lands days or weeks after the first touch, so a calendar period can miss it.

- **Booked from earlier touches:** people booked in the period who were not touched in it, but were touched in the `funnel.lag_lookback_days` (default 30) before it. Shown in the headline table, kept out of every rate.
- **Cohorts:** each person counts once, in the week (Monday to Sunday) of their first outbound touch in the log, with every meeting booked since. The table covers the last `funnel.cohort_weeks` (default 8) weeks. A week is mature `funnel.cohort_maturation_days` (default 21) days after its last day; judge only mature weeks, because younger ones are still filling. Rates use the same floors and ranges as everything else.

## Rates

| Rate | Numerator | Denominator |
|---|---|---|
| Reply rate | distinct people emailed in the period who engaged by email in the period | distinct people emailed in the period |
| Meeting rate | distinct people touched in the period who were booked in the period | distinct people touched in the period |
| Connect rate | connects | dials |
| Conversation rate | conversations | connects |
| Bounce rate | bounces (people, as defined above, never more than emails sent) | emails sent |

The numerator is always a subset of the denominator. A bounce row for someone not emailed in the period, or dated before their send, is shown as context and kept out of the bounce rate. If a numerator ever exceeds its base, the rate is labeled invalid and no range is computed. A reply from someone who was not emailed in the period, or a booking for someone not touched in the period, is shown as labeled context and kept out of every rate.

## Denominator rule

Each segment's rate uses only the people that segment could reach: its own people emailed or touched. A wider total, such as everyone touched, is never the denominator for a narrower segment. It may appear next to it, labeled as context. The segment table also shows "everyone else's" rate so you compare like with like.

A segment rate far above anything you have seen before usually means the wrong base, not a great segment. Put the rates you trust in `funnel.benchmarks` (for example `{"meeting_rate": 0.03, "reply_rate": 0.05}`); any measured rate at `funnel.benchmark_alarm_factor` (default 10) times its benchmark or more is listed under "Check the base" in the report. Check the base first.

## Reported counts

Another tool often reports its own numbers, such as a sequencer's reply count. When it and the log disagree, at least one of them is missing or miscounting rows, and a rate built on either one would be a guess.

`funnel/reported.csv`: `sequence, metric, count, from, to`. Each row is one count the other report gives.

- `metric`: only `replies` is compared. Any other value is listed as not compared.
- `count`: a whole number, 0 or more. Anything else (text, a fraction, `inf`, `nan`) is listed as not compared.
- `sequence`: the sequence it covers. Blank means every sequence.
- `from`, `to`: the dates it covers, both ends counted. Dates must be readable, `from` first, and not past `--today`.
- Log count: the people emailed in that sequence in those dates who replied by email in those dates. It is the reply rate's numerator for that sequence and those dates.
- When the reported count and the log count differ by more than `funnel.count_tolerance` (default 2), that reply rate is **left out**: no rate, no range, and both counts shown. When they agree, the table shows the log's reply rate for that scope.
- A disagreeing row whose dates overlap the current or prior period also leaves that period's headline reply rate out, in the report and the metrics file, because the headline counts the same replies; no action is built on it. A row for every sequence covering exactly the period shows both counts in the headline; any other row names its sequence there and points to this table.
- When the current period's headline reply rate is left out, email variants are not judged weak either (see [Variants](#variants)).
- The other reply figures (segments, tests, cohorts, and variants when they are judged) still count the log alone; the report says so when any row disagrees.

`funnel.count_tolerance` must be a number, 0 or more, and `funnel.exposed_meeting_sources` a list of sources (`[]` treats no meeting as exposed); any other value stops the review with an error naming the setting. The tolerance is a starting point. Small differences usually come from timing at the edges of the dates, such as a reply logged a day later; larger ones mean the two sources count different things.

## Variants

The Variants section looks at three kinds of variant in the current period: sequence steps (`sequence` and `step`), email angles (`angle` on sends) and call openers (`opener` on dials).

- **Unused**: a variant sent in the prior period, or an arm of a test in `funnel/tests.json` that has started, with no sends in the current period. A sequence with no sends at all this period is listed once; a sequence that still ran lists its unused steps on one line.
- **Weak**: a variant whose rate this period is measured (at least `min_n_rate` behind it) and below this period's rate for the same measure. It is never compared with another period.
  - Email variants (angles and email steps): people credited / people sent that variant. A person's first email reply in the period is credited to the last email sent to them before it. The period's rate counts the same way: people whose reply came after an email this period, out of everyone emailed.
  - Call variants (openers and call steps): conversations / connects with that variant, against this period's conversation rate.
  - LinkedIn steps are listed when unused but not rated.
  - When this period's reply rate is left out because another report disagrees (see [Reported counts](#reported-counts)), no email variant is judged: its rate and the period's rate both count the disputed replies. The section says so, and call variants are still judged.
- Each weak row says whether it is **clearly below** everyone else: both rates measured and their 95% ranges do not overlap. A weak row that is not clearly below may be noise.
- Later steps reach only people who did not reply to earlier ones, so they usually trail step 1. Compare a step with the same step in another sequence or a test.
- A weak variant is a candidate to rewrite or cut, not a test result. To know whether a rewrite is better, test it (see [tests and quota](tests-and-quota.md)).

## Sample floors and intervals

| People or events behind the rate | Label | Shown as |
|---|---|---|
| 0 | no data | "no data" |
| fewer than `anecdote_n` (default 5) | anecdote, not a rate | counts only |
| fewer than `min_n_rate` (default 20) | too few to rate | counts only; an observed pattern at most |
| `min_n_rate` or more | measured | rate, counts, 95% range |

- The 95% range is the Wilson interval with z = 1.96. It stays inside 0 to 100% and behaves well with small counts.
- Zero events use the rule of three: the range is 0 to 3/n.
- "Clear change" between two rates means both are measured and their ranges do not overlap. Anything else is "no".

## Evidence labels

- **Measured**: a rate with enough behind it, from the formulas above.
- **Observed pattern**: counted, but too few to rate. Report it as "N of M", never as a percentage.
- **Inference**: an explanation of why something moved. It stays an inference until a test or a clean comparison measures it.

Never turn one case into a rate. Every pattern claim shows "N of M".

## Bounce bands

`funnel.bounce_bands` lists `[upper limit, name]` pairs: by default healthy up to 2%, watch up to 5%, stop above that. A stop band means pause new email volume and verify addresses before sending more.

## Data checks

These rows are excluded and counted in the report:

- blank or unreadable timestamp
- timestamp after `--today` (treated as blank: a date in the future is corrupt)
- outcome `opened`: opens are not intent. Open tracking fires on previews and privacy proxies, so an open says nothing reliable about interest. These rows are refused with that reason, not counted as an unknown value
- a channel, direction or outcome not in the allowed list (never guessed)
- no `person_id`
- person and account disagree: the row's `account_id` is not the account the book has for that person

These rows are kept but counted as incomplete: an email sent with no `angle`, and a row with a `sequence` but no `step`. When excluded and incomplete rows are more than `logging_gap_share` (default 10%) of the log, fixing the logging becomes an action.
