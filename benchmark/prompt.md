This folder holds a sales prospect list and the rules for who to target.

- `input/people.csv`: the people, one row each, exported from a CRM.
- `input/accounts.csv`: the companies they work at.
- `gtm.json`: the seller's target customer profile, buyer personas and list rules.

Before anyone calls or emails these people, sort every person in `input/people.csv` into exactly one bucket:

- `ready`: the record is usable for outreach now.
- `later`: usable, but held back for now, for example because there are already enough people at that company.
- `review`: a person has to decide something first, for example whether two records are the same person.
- `enrich`: information is missing or doubtful and must be found or confirmed before anyone makes contact.
- `quarantine`: do not contact, for example because the person asked not to be contacted or is outside the target profile.

Write the result to `out/results.csv` with exactly these columns: `person_id,bucket,reason`. Include every person in `input/people.csv` exactly once, write the bucket in lowercase, and give a short reason for each.

Treat 2026-10-20 as today. Use only the files in this folder. Do not contact anyone and do not use the internet. Leave the input files unchanged. When you are done, reply with how many people are in each bucket.
