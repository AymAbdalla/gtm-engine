# Play types

Pick one type per play. Each type decides which accounts are in scope and how they are ranked. Everything after that (gates, seats, caps, dates) works the same way.

| Type | Accounts in scope | Ranked by | Seat |
|---|---|---|---|
| `signal` | Accounts signal-score marked `playable` in `signals/scored.csv` | Signal score, highest first | Follows the signal type (below) |
| `event` | Before the event: every account, and people must live near it (phone area code in the event's `area_codes`). After it (`event.phase` after): accounts with someone in the attendance file | Tier points | `seat_order`; up to `event.invites_per_account` per account |
| `reactivation` | Accounts that went quiet past their own rhythm, or are tagged `lost_deal`, or have the `re-engage` strategy. With `reactivation.source` past_evaluations: accounts with a recorded evaluation whose revisit date has come | Past value (`past_value` column), then tier | `seat_order` |
| `multithread` | Accounts where someone engaged (an outcome in `multithread.engaged_outcomes`) | Number of engaged people | People in lanes nobody has engaged yet; up to `multithread.per_account_cap` |
| `blitz` | The accounts listed in `play.json` `accounts`. One account is a sprint and needs an `objective` | The order you listed them | `seat_order` |
| `job_change` | Accounts someone moved to, from `input/moves.csv`, when the move is sourced | Newest move first, then tier | The person who moved, when they engaged with you at the old account |
| `relationship` | Accounts with a sourced route in `input/relationships.csv` | The primary route's place in `play.route_priority`, then tier | `seat_order` |

## Signal seats

`play.signal_seat_roles` maps each signal type to the roles to try, in order:

| Signal type | Seat |
|---|---|
| `new_leader` | The person the signal names, when they are in the book and pass the gate. Their `trigger_fact` says "you" ("Brightmill Manufacturing named you Chief Financial Officer"), because the line is written to them. If not, the report says so and the next role gets a plain first touch: `trigger_fact` stays blank, because the fact is about someone else, and the step is held until you write a plain first line or add the named person. |
| `leader_gap` | The most senior remaining leader. Anyone the seat text rules out ("not <name>") is never picked. |
| `hiring` | The likely manager of the open role: champion first, then decision maker. |
| `funding`, `growth`, `acquisition`, `vendor_change` | Decision maker, then champion. |
| `topic_intent` | Decision maker. Research interest is timing only: the trigger fact is left blank and must never mention it. |

When signal-score left a `check` note on the account (the source names a different company on the same domain), the fact is not confirmed for this account. `trigger_fact` stays blank, the composed line goes into `trigger_fact_to_confirm`, and "Needs you" asks you to open the source. Copy it into `trigger_fact` only after you confirm it.

## Job change

Follow someone who engaged with you to their new company. Each row of `input/moves.csv` (`person_id, from_account_id, to_account_id, new_title, source_url, source_date`) is one move.

- A move with no `source_url` or `source_date` goes to "Needs you" and is never proposed: find the announcement first. So does a move with no `from_account_id`, because past engagement is checked at the account they left.
- The book must already have the person at the new account (rebuild it after the move); a move it cannot place goes to "Needs you".
- Only the mover is seated, and only when they engaged with you at the old account: an engaged outcome in the log on a row for that account, or a tag in `play.job_change.champion_tags` (default `champion`, which you add to people who championed you). Anyone else at the account, and a mover with no past engagement, is a counted drop.
- `trigger_fact` is written to them, in the second person, after "I saw": "you joined Harborline Freight as CFO". `source_url`, `source_date`, `new_title` and `old_company` travel with it. All the usual rules (gate, stops, recent touches) still apply at the new account.

## Relationship

Use a known route into an account: a past champion now there, a shared partner or investor, a mutual connection. Each row of `input/relationships.csv` (`account_id, route, detail, source`) is one route; a row with no `source` goes to "Needs you" and is not used.

- One primary route per account, picked by `play.route_priority` (default past_champion, partner, investor, mutual_connection, alumni; unknown routes come after these). The other routes go in the `context` column of `enroll.csv`, next to `route`, for the person reading the row. They are never mixed into the message.
- `trigger_fact` is the account name plus the primary route's `detail` ("Harborline Freight is backed by Northfield Capital"). A match never proves a referral: when that line would read as one (`copy.referral_phrases`, the list outreach-draft checks), `trigger_fact` and `route_detail` are both left blank and "Needs you" says to write a plain line yourself.

## Reactivation rhythm

For each account, the script collects outbound touch dates from `log/activity.csv` (a `held` or `closed_admin` row is not a touch) and `last_touch_date` in the book.

- Usual gap: the middle value of the gaps between touch dates. With fewer than two touches it uses `reactivation.default_interval_days`.
- Quiet: days since the last touch is at least the larger of `reactivation.min_quiet_days` and `reactivation.gap_factor` times the usual gap.
- An account nobody ever touched is prospecting, not reactivation, so it is out of scope.
- Tagged accounts skip the quiet check, but nobody touched in the last `reactivation.recent_touch_days` days is proposed.
- Rank by past value, not by how long it has been quiet. A long silence alone is not a reason to call first.
- The first touch names the gap ("it has been a while since we spoke about X") and does not pitch. Any reply, including an out-of-office, pauses the sequence. A complaint stops it.

## After an event

Set `event.phase` to `after` to follow up an event that has happened. `event.attendance_file` (default `input/attendance.csv`, columns `event_id, person_id, attendance`) says what each person did: `attended`, `registered_absent` (signed up, did not come) or `interested` (asked about it, did not sign up). Each state gets its own sequence through `event.sequences_by_attendance`; a play that names none, or gives two states the same sequence, is refused, so the three groups never share one message. On a rerun, someone approved here stays on their attendance sequence even after the book shows them in it.

- Only people with an attendance row for this event are followed up. Anyone else at the account is a counted drop, and so is a state with no sequence.
- The area-code rule, the event cutoff and the tentative hold apply to invitations only, not to the follow-up.
- Track a meeting the event led to apart from the event reply: log the meeting as `booked`, with `meeting_source`, so the event's reply count and the meetings it produced stay separate. This is guidance; it is not checked by the script.

## Past evaluations

Set `reactivation.source` to `past_evaluations` to reopen evaluations you have on record instead of judging quiet by rhythm. `reactivation.evaluations_file` (default `input/past-evaluations.csv`) has `account_id, person_id, date, outcome, reason, revisit_after, source`.

- The latest evaluation per account counts. Nobody at an account is proposed before its `revisit_after` date; the report lists each held account and its date.
- A row whose account is not in the book, or whose person is not in the book at that account, goes to `exceptions.csv` with the problem. Nothing is matched by name or guessed.
- The recorded `reason` fills `reopen_reason`, with `evaluation_outcome` and `evaluation_date`, for a reopening question that starts from what they said last time.
- The usual rules still apply, including recent touches and one live play per person, so a reopened account never gets a second set of calls.

## A one-account sprint

A blitz with one account is a sprint. play.json must name an `objective` (the meeting or next step you are working toward); without it the play is refused and nothing is written. Add `branches` with `reply` and `silence`: the report's "Sprint plan" lists the next step after a reply and after silence, so the second day is not improvised. Planning each day and logging what happened is guidance; it is not checked by the script.

## Event timing

The last possible start date is the event date, minus `event.finish_days_before` business days, minus the sequence length. A sequence that cannot finish before the event is not proposed. Tentative events (`status` tentative) propose nobody until they are confirmed.
