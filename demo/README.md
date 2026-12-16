# Connected demo

The ten skills run as one pipeline on one made-up dataset. Most steps read files an earlier step wrote: the ICP decides who fits, the verified list feeds the book, the CRM export changes the book, the book decides the play, the book's send gate checks the drafts, the play and the log feed the day plan, and the log feeds the review. Two steps work from prefilled inputs instead: icp-define checks the ICP config that every other step reads, and motion-map checks a map of the whole motion.

Run it from the repository root with Python 3 on macOS or Linux. Nothing to install.

```
python3 demo/run_demo.py
```

For each step it prints what went in and what came out, then the five traps in the data and whether each was caught, then the folder where every file landed. Add `--out <new folder>` to choose the folder. Nothing is sent, enrolled or written to any system, and nothing outside that folder changes.

## What is made up, and what is prefilled

Everything in [data/](data/) is fictional: the seller (Ledgerline), its 12 target accounts and 28 people, `.example` domains and 555-01xx phone numbers.

The demo runs the skills' scripts, not an AI agent. Where real use needs an agent or a person, the input is prefilled and said so below:

- **The ICP** (`gtm.json`) is already written. In real use, icp-define interviews you first. It is the same config as the skills' own examples, with one change: `book.sources` also lists the verified list and the CRM's people updates, so the book reads them.
- **The signal pull, the email verification file and the CRM export** stand in for what you would download from your tools.
- **The play** (`plays/signal-oct/play.json`), **the sequence templates and the proof registry** are already set up.
- **The drafts** are pre-written for the people the play picks, plus one for Marcus, who was in an earlier list. In real use an agent writes them from the play and the why-now lines.
- **Approving the play and ticking "sent"** stand in for you. The demo approves every proposed row.
- **Three file copies** move one skill's output to where the next skill reads it. You or your agent would do the same.
- **The earlier activity history** in `log/activity.csv` gives funnel-review a few weeks to look at.
- **The motion map** (`motion/map.json`) is already drawn.

## The traps

- **An open deal.** Maplecrest Clinics has a fresh, citable signal, so signal-score marks it playable. The CRM export then shows an open deal there. account-book turns the account live, and play-build keeps it out of the play.
- **An opt-out.** Marcus Lindqvist unsubscribed in the CRM. crm-sync carries that to the book, the book blocks him on every channel, play-build leaves him out, and a draft written for him fails the send gate.
- **Research interest only.** Brightmill Manufacturing's only signal is research interest, which you can't quote to a prospect, so signal-score holds it.
- **A failed verification.** Felix Grant's email failed verification. data-quality records that in his `email_status`, and the book's email gate blocks him.
- **A duplicate.** Dana Okafor is in both the people list and a researched list. The book has one row for her, built from both.

## Step by step

To run the same steps yourself, one at a time, in a macOS or Linux terminal. Start from the repository root, with a folder name that doesn't exist yet:

```
S=plugins/aym-gtm/skills
W="$HOME/gtm-demo"
cp -r demo/data "$W"
```

**1. icp-define** checks the ICP and sorts every account in or out. Look at `$W/icp/icp-check.md`.

```
python3 "$S/icp-define/scripts/icp_check.py" --workspace "$W" --out "$W/icp" --today 2026-10-20
```

**2. data-quality** cleans the people list into five buckets, then holds anyone the verification file doesn't clear. The last line is a file copy: the verified list, with each person's result in `email_status`, becomes one of the book's sources, so the book's email gate acts on it.

```
python3 "$S/data-quality/scripts/clean_list.py" --workspace "$W" --today 2026-10-20
python3 "$S/data-quality/scripts/verify_split.py" --list "$W/clean/ready.csv" --verification "$W/input/verification.csv" --channel email --config "$W/gtm.json" --out "$W/verified"
cp "$W/verified/book.csv" "$W/input/verified.csv"
```

**3. signal-score** scores the dated signals and writes one sourced why-now line per account. Look for Brightmill's "intent only" in `$W/signals/scored.csv`.

```
python3 "$S/signal-score/scripts/score_signals.py" --workspace "$W" --today 2026-10-20
```

**4. account-book** builds one record per person and per account, with a send gate for each channel.

```
python3 "$S/account-book/scripts/build_book.py" --workspace "$W" --today 2026-10-20
```

**5. crm-sync** compares the book with the CRM export and writes a plan for each side. It never writes to the CRM. Look at `$W/sync/report.md`, including the one conflict it leaves for a person.

```
python3 "$S/crm-sync/scripts/sync_crm.py" --workspace "$W" --today 2026-10-20
```

**6. account-book** again, with the CRM's account and people updates copied in. Maplecrest is now a live deal and Marcus is do-not-contact.

```
cp "$W/sync/to-book-accounts.csv" "$W/input/account-updates.csv"
cp "$W/sync/to-book.csv" "$W/input/crm-updates.csv"
python3 "$S/account-book/scripts/build_book.py" --workspace "$W" --today 2026-10-20
```

**7. play-build** fills the signal play from the book. `$W/plays/signal-oct/funnel.md` counts every person left out, with the reason. The second line stands in for you approving the proposed rows.

```
python3 "$S/play-build/scripts/build_play.py" --workspace "$W" --play "$W/plays/signal-oct/play.json" --today 2026-10-20
python3 demo/run_demo.py --approve "$W/plays/signal-oct/enroll.csv"
```

**8. outreach-draft** checks the prefilled drafts against the copy rules, the proof registry, the sourced facts and the book's send gate, then records the ones marked sent in the activity log. The draft to Marcus fails on purpose, so the check exits with a non-zero status.

```
python3 "$S/outreach-draft/scripts/lint_copy.py" --workspace "$W" --drafts "$W/outreach/drafts/2026-10-21.md" --report "$W/outreach/lint-report.md" --today 2026-10-21
python3 "$S/outreach-draft/scripts/record_sent.py" --workspace "$W" --drafts "$W/outreach/drafts/2026-10-21.md" --today 2026-10-21 --utc-offset=-04:00
```

**9. daily-plan** plans the day two days later: the sequence steps due, calls in each prospect's calling hours, and nothing for anyone the book blocks. Look at `$W/plan/2026-10-23.md`.

```
python3 "$S/daily-plan/scripts/plan_day.py" --workspace "$W" --today 2026-10-23
```

**10. funnel-review** reviews the last 30 days with counts and 95% ranges, so a small sample is never called a trend.

```
python3 "$S/funnel-review/scripts/funnel_report.py" --workspace "$W" --today 2026-10-23 --period-days 30
```

**11. motion-map** checks the map of this outbound motion and picks one step to automate first.

```
python3 "$S/motion-map/scripts/check_map.py" --workspace "$W" --today 2026-10-23
```

The dates are fixed so the demo gives the same result every day. A test in [tests/test_gtm_demo.py](../tests/test_gtm_demo.py) runs the whole demo on every change, and checks that this page lists the same steps as the script.
