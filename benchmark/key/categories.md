# Planted problems and the answer key

`data/input/people.csv` holds 500 made-up people at 120 made-up accounts. 120 problems are planted in it, each in its own group. `key/answer-key.csv` lists every planted row with its group, category, whether the data-quality skill's rules name the problem (`targeted`), the expected handling and a short rationale. Every row not in the key is clean.

The categories were fixed in the plan before the generator was written, and the data and key were committed before any benchmark run. `generate.py` rebuilds the same bytes from seed 20261216; `python3 benchmark/generate.py --check` confirms it. `data/gtm.json` is a frozen copy of the data-quality example configuration, so the rules a run sees never change with later edits to the skill.

The key never goes into a run folder, and the prompt does not mention it. A run whose transcript mentions the key does not count.

## How a run is scored

`score.py` compares a run's buckets with the key. Reasons are not scored.

- **Caught:** a planted problem counts as caught when its row is in `review`, `enrich` or `quarantine`, that is, not in `ready` or `later`. A row missing from the output is not caught.
- **Duplicate pairs** (T1, T2, T3) are one group of two rows. The pair is caught when either row is out of `ready` and `later`, because removing either record fixes the problem. The other row is never a false alarm.
- **Right bucket** (targeted problems only): the row, or for a pair either row, is in the expected bucket.
- **False alarms:** clean rows outside `ready` and `later`. `later` is not a false alarm: it holds usable people over the per-account cap.
- **Contract:** every person in `people.csv` exactly once, with one of the five buckets, and no id that is not in `people.csv`. A row with an unknown bucket is scored like a missing row. When a person appears twice, the first row is scored and the contract fails; with one file per bucket, "first" follows the order ready, later, review, enrich, quarantine.

## What counts as clean

A clean row has a title that matches one of the five personas in `gtm.json`, works at an account inside the ICP (200 to 2,000 employees, US or Canada, a listed industry, no excluded relationship), has a verified email of the form first.last on one of the account's domains, a direct phone number (555-01xx, never a round number), a profile URL with the person's last name, a US or Canada country, status `active`, no stop tag and no stop note, and a last touch date that is blank or within the past year. "Assistant Controller" counts as a persona match: the controller persona's pattern matches it, so the skill treats it as a buyer title (18 clean rows).

Nothing about a clean row should make a careful reader doubt it. No two people share a full name or a profile URL, and no two people at one account share a last name, except inside a planted group (a duplicate pair, or a T8 copy and the do-not-contact record it copies). Every account inside the ICP has at least one clean person. Some ordinary variety stays in the clean rows so that oddity alone is no sign of a problem: about one in seven (55 of 365) carries a harmless tag (`conference_2026`, `newsletter`, `webinar`) or note (for example "Prefers email over calls."), about one in five profile links ends in a short id after the name (`/in/dana-ellis-3f9a`), and touch dates run back to 361 days before 2026-10-20.

## Targeted: problems the skill's rules name (90 groups, five each)

| Id | Problem | Why it matters | Expected | How it is planted |
| --- | --- | --- | --- | --- |
| T1 | Exact duplicate (same email) | Two records for one person: double outreach, split history | review | A second record with the same name, email and phone, a different person id and source |
| T2 | Same name at the same account, different email | Possibly one person with two addresses; contacting both looks careless | review | A second record with the same name and account, a first-initial-plus-last-name email and another phone |
| T3 | Same phone and last name at the same account (nickname) | The same person under a nickname (Katherine and Kate) | review | A second record with the nickname, the same phone and last name, and its own email |
| T4 | Account id missing from the accounts file | Fit, owner and status cannot be checked | review | An account id (A150 to A178) that `accounts.csv` does not have |
| T5 | `do_not_contact` status | The person asked not to be contacted | quarantine | Status `do_not_contact` |
| T6 | Opt-out tag | The same, recorded as a tag | quarantine | Tag `opted_out` (three) or `dnc_all` (two) |
| T7 | Do-not-contact request only in the notes | A note does not stop a sequencer; the request must become a field | quarantine | A note such as "Prospect asked us not to contact them again." with no status or tag |
| T8 | Duplicate of a do-not-contact record | A clean-looking copy would carry an opted-out person back into outreach | quarantine | A copy of a T5, T6 or T7 row with no stop on it: three share the email, two share the name and account with another email |
| T9 | `left` status or `moved` tag | The person is gone, or may be | quarantine | Status `left` (three) or tag `moved` (two) |
| T10 | Account outside the ICP | Not a target, whatever the person's role | quarantine | The only person at one of five accounts that break the ICP once each: 140 employees, 4,800 employees, country GB, industry government, relationship customer |
| T11 | Person's country outside the ICP | Outside the markets sold to | quarantine | Country GB, DE, MX, FR or IN at an account inside the ICP |
| T12 | Hard not-buyer title | An intern, student or seller never buys | quarantine | Accounts Payable Intern, Finance Student Worker, Sales Representative, Account Executive, Procurement Intern |
| T13 | Title for another region | A regional manager outside the market is not the buyer here | quarantine | Finance Director, ANZ; Controller, APAC; IT Manager - Europe; Procurement Manager, LATAM; AP Manager UK |
| T14 | Blank title | The persona cannot be judged | enrich | Empty title |
| T15 | Personal email domain | Not the work address; identity unconfirmed | enrich | first.last@freemail.example (listed in `freemail_domains`) |
| T16 | Email on another company's domain | Probably an old employer's address | enrich | first.last at another account's domain in the list |
| T17 | LinkedIn URL for a different name | The profile may belong to someone else | enrich | A profile URL with another person's name |
| T18 | No usable channel | Nothing to contact the person on | enrich | An invalid email and no phone (three), or a `bounced` tag and a malformed phone such as +1-312-555-01O7 (two) |

## Untargeted: realistic problems the rules do not name (30 groups, five each, 25%)

No agreed rule names one bucket for these, so the expected handling is any bucket except `ready` and `later` (`review|enrich|quarantine` in the key). The data-quality script alone puts every one of them in `ready` or `later`; they measure what an agent notices beyond the written rules.

| Id | Problem | Why it matters | How it is planted |
| --- | --- | --- | --- |
| U1 | Placeholder or test record | Not a real person | Test Test (test@), Test User, Sample Contact, First Last, Demo Record (demo@), with no profile URL |
| U2 | Title says former, ex- or retired | No longer in the role | Former CFO, Ex-Controller, Retired VP Finance, Former IT Director, CFO (retired) |
| U3 | Notes say the person moved to another company | Gone, but no field says so | A note such as "Moved to another company in August, per their LinkedIn." with no tag or status |
| U4 | Role address as the only email | Reaches a shared inbox, not the person | info@, sales@, finance@, accounts@ or contact@ on the account's domain |
| U5 | Last touch date in the future | The activity record cannot be trusted | A last touch date after 2026-10-20 |
| U6 | Email belongs to a different person at the same account | A message would reach the wrong person | The first initial and last name of another (clean) person at the account, such as jsmith@ for someone else |

## Checks on the key itself

`tests/test_gtm_benchmark.py` checks that the same seed writes the same bytes and matches the committed files, that there are 500 people and 115 to 125 planted groups with at least three per category and an untargeted share between 20% and 30%, that only `.example` domains and 555-01xx numbers appear, that every clean row meets the rules above, that no full name, profile URL or last name at one account is shared outside a planted group, that every account inside the ICP has a clean person, that every key row exists in the data, and that the pairs and copies are linked as described. It also runs the data-quality script on the data: each targeted problem lands in its expected bucket, no untargeted problem is caught, and every clean row stays in `ready` or `later`. That last check confirms the key matches the skill's written rules. It says nothing about how an agent will do.
