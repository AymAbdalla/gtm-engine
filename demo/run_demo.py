#!/usr/bin/env python3
"""Run the ten aym-gtm skills as one connected pipeline on made-up data.

    python3 demo/run_demo.py                 # into a new temporary folder
    python3 demo/run_demo.py --out <folder>  # into a new folder you name

Each skill's script reads what the step before it wrote. Steps a person or an agent does in real use (writing
drafts, approving enrollments, ticking "sent", copying a file from one skill's folder to the next) are either
prefilled in demo/data or shown as their own step, so nothing is hidden. Nothing is sent, enrolled or written
to any system; everything lands in the output folder.
"""
import argparse
import csv
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
SKILLS_REL = "plugins/aym-gtm/skills"
BUILD_DAY, SEND_DAY, PLAN_DAY = "2026-10-20", "2026-10-21", "2026-10-23"
PLAY = "plays/signal-oct"
DRAFTS = "outreach/drafts/2026-10-21.md"
# The skill scripts must not leave cache files in the repository, and need no time-zone data.
CHILD_ENV = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}


def run(script, *args, ok=(0,)):
    return {"kind": "run", "script": script, "args": list(args), "ok": ok}


def copy(src, dst):
    return {"kind": "copy", "src": src, "dst": dst}


def approve(path):
    return {"kind": "approve", "path": path}


# Each step: (number, skill, what it does, commands). "{W}" is the workspace folder.
STEPS = [
    (1, "icp-define", "check the ICP and sort every account in or out",
     [run("icp-define/scripts/icp_check.py", "--workspace", "{W}", "--out", "{W}/icp", "--today", BUILD_DAY)]),
    (2, "data-quality", "clean the people list, then hold anyone the verification file doesn't clear",
     [run("data-quality/scripts/clean_list.py", "--workspace", "{W}", "--today", BUILD_DAY),
      run("data-quality/scripts/verify_split.py", "--list", "{W}/clean/ready.csv", "--verification",
          "{W}/input/verification.csv", "--channel", "email", "--config", "{W}/gtm.json", "--out", "{W}/verified"),
      copy("verified/book.csv", "input/verified.csv")]),
    (3, "signal-score", "score dated buying signals and write a why-now line per account",
     [run("signal-score/scripts/score_signals.py", "--workspace", "{W}", "--today", BUILD_DAY)]),
    (4, "account-book", "build one record per person and per account, with a send gate per channel",
     [run("account-book/scripts/build_book.py", "--workspace", "{W}", "--today", BUILD_DAY)]),
    (5, "crm-sync", "compare the book with a fresh CRM export and plan the changes",
     [run("crm-sync/scripts/sync_crm.py", "--workspace", "{W}", "--today", BUILD_DAY)]),
    (6, "account-book", "rebuild the book with the CRM's account and people updates",
     [copy("sync/to-book-accounts.csv", "input/account-updates.csv"),
      copy("sync/to-book.csv", "input/crm-updates.csv"),
      run("account-book/scripts/build_book.py", "--workspace", "{W}", "--today", BUILD_DAY)]),
    (7, "play-build", "fill a signal play from the book, with every dropped person counted",
     [run("play-build/scripts/build_play.py", "--workspace", "{W}", "--play", "{W}/" + PLAY + "/play.json",
          "--today", BUILD_DAY),
      approve(PLAY + "/enroll.csv")]),
    (8, "outreach-draft", "check the prefilled drafts, then record the ones marked sent",
     [run("outreach-draft/scripts/lint_copy.py", "--workspace", "{W}", "--drafts", "{W}/" + DRAFTS,
          "--report", "{W}/outreach/lint-report.md", "--today", SEND_DAY, ok=(0, 1)),
      run("outreach-draft/scripts/record_sent.py", "--workspace", "{W}", "--drafts", "{W}/" + DRAFTS,
          "--today", SEND_DAY, "--utc-offset=-04:00")]),
    (9, "daily-plan", "plan the day two days later, in each prospect's calling hours",
     [run("daily-plan/scripts/plan_day.py", "--workspace", "{W}", "--today", PLAN_DAY)]),
    (10, "funnel-review", "review the last 30 days of results with sample sizes and ranges",
     [run("funnel-review/scripts/funnel_report.py", "--workspace", "{W}", "--today", PLAN_DAY,
          "--period-days", "30")]),
    (11, "motion-map", "check the map of this outbound motion and pick one step to automate first",
     [run("motion-map/scripts/check_map.py", "--workspace", "{W}", "--today", PLAN_DAY)]),
]


def shell_lines():
    """The same steps as copy-ready shell lines, in order (demo/README.md lists exactly these)."""
    lines = ["S=" + SKILLS_REL, 'W="$HOME/gtm-demo"', 'cp -r demo/data "$W"']
    for _, _, _, commands in STEPS:
        for c in commands:
            if c["kind"] == "run":
                args = " ".join('"' + a.replace("{W}", "$W") + '"' if "{W}" in a else a for a in c["args"])
                lines.append(f'python3 "$S/{c["script"]}" {args}')
            elif c["kind"] == "copy":
                lines.append(f'cp "$W/{c["src"]}" "$W/{c["dst"]}"')
            else:
                lines.append(f'python3 demo/run_demo.py --approve "$W/{c["path"]}"')
    return lines


def find_skills():
    for base in [HERE, *HERE.parents]:
        if (base / SKILLS_REL).is_dir():
            return base / SKILLS_REL
    raise SystemExit("error: cannot find plugins/aym-gtm/skills above demo/; run this from a copy of the repository")


def approve_rows(path):
    """Stand in for the person who reviews the proposed enrollment list: approve every proposed row."""
    path = Path(path)
    with path.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        fields, rows = reader.fieldnames, list(reader)
    count = 0
    for r in rows:
        if r.get("sequence_start") and not r.get("drop_reason"):
            r["approved"] = "yes"
            count += 1
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fields)
        writer.writeheader()
        writer.writerows(rows)
    return count


def read(path):
    with Path(path).open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def plural(n, word):
    irregular = {"person": "people", "activity": "activities"}
    return f"{n} {word if n == 1 else irregular.get(word, word + 's')}"


def summary(number, w, said=""):
    """What went into a step and what came out of it, read from the files (or, last, from what it printed)."""
    if number == 1:
        rows = read(w / "icp/accounts-icp.csv")
        return (f"{plural(len(rows), 'account')} and the ICP in gtm.json",
                f"{sum(r['in_icp'] == 'yes' for r in rows)} in the ICP, {sum(r['in_icp'] == 'no' for r in rows)} out "
                f"(icp/accounts-icp.csv)")
    if number == 2:
        counts = {b: len(read(w / f"clean/{b}.csv")) for b in ("ready", "later", "review", "enrich", "quarantine")}
        held = read(w / "verified/held.csv")
        names = "; ".join(f"{r['first_name']} {r['last_name']}: {r['verify_reason']}" for r in held)
        return (f"{plural(len(read(w / 'input/people.csv')), 'person')} in input/people.csv and a verification file",
                ", ".join(f"{k} {v}" for k, v in counts.items()) + f"; held by verification: {names or 'nobody'}")
    if number == 3:
        rows = read(w / "signals/scored.csv")
        raw = sum(len(read(p)) for p in (w / "signals/raw").rglob("*.csv"))
        held = [f"{r['name']} ({r['why_not']})" for r in rows if r["playable"] != "yes"]
        return (f"{plural(raw, 'raw signal')} and the accounts",
                f"{sum(r['playable'] == 'yes' for r in rows)} accounts playable; held: " + "; ".join(held))
    if number in (4, 6):
        people, accts = read(w / "book/people.csv"), read(w / "book/accounts.csv")
        live = [a["name"] for a in accts if a["status"] == "live_deal"]
        dnc = [f"{p['first_name']} {p['last_name']}" for p in people if p["status"] == "do_not_contact"]
        src = ("the researched, verified (from step 2) and people lists, and the scores from step 3" if number == 4
               else "step 5's people and account updates, on top of step 4's sources")
        return (src, f"{plural(len(people), 'person')} and {plural(len(accts), 'account')} in book/; "
                     f"{sum(p['send_ok'] == 'yes' for p in people)} cleared for email; live deals: "
                     f"{', '.join(live) or 'none'}; do-not-contact: {', '.join(dnc) or 'none'}")
    if number == 5:
        to_crm = read(w / "sync/to-crm.csv")
        logs = sum(r["action"] == "log" for r in to_crm)
        crm = read(w / "input/crm-export/people.csv")
        opps = read(w / "input/crm-export/opportunities.csv")
        return (f"step 4's book, the activity log, and a CRM export of {plural(len(crm), 'person')} and "
                f"{plural(len(opps), 'open deal')}",
                f"for the CRM: {plural(len(to_crm) - logs, 'field update')} and {plural(logs, 'activity')} to log; "
                f"for the book: {plural(len(read(w / 'sync/to-book.csv')), 'person update')} and "
                f"{plural(len(read(w / 'sync/to-book-accounts.csv')), 'account update')}; "
                f"{plural(len(read(w / 'sync/conflicts.csv')), 'conflict')} for a person to decide")
    if number == 7:
        rows = read(w / PLAY / "enroll.csv")
        picked = [r for r in rows if r.get("approved") == "yes"]
        return ("step 6's book, step 3's scores and the play settings",
                f"{plural(len(picked), 'person')} proposed, then approved by the demo standing in for you; everyone "
                f"left out is counted with a reason in {PLAY}/funnel.md")
    if number == 8:
        first = (w / "outreach/lint-report.md").read_text(encoding="utf-8").splitlines()[3]
        sent = [r for r in read(w / "log/activity.csv") if r["activity_id"].startswith("draft-")]
        return (f"{plural(len(draft_results(w)), 'prefilled draft')} and step 6's book (for the send gate)",
                f"check: {first.strip()}; {plural(len(sent), 'sent draft')} added to log/activity.csv")
    if number == 9:
        return ("step 7's approved enrollments, step 8's log and the book",
                f"{plural(len(read(w / f'plan/{PLAN_DAY}.csv')), 'card')} in plan/{PLAN_DAY}.md")
    if number == 10:
        rate = next((line.strip() for line in said.splitlines() if "meeting rate" in line), "")
        return (f"{plural(len(read(w / 'log/activity.csv')), 'row')} in the activity log (earlier history plus step 8)",
                f"{rate}; report in funnel/report-{PLAN_DAY}.md")
    stages = next((line.strip() for line in said.splitlines() if line.startswith("Checked")), "")
    pick = next((line.strip() for line in said.splitlines() if line.startswith("Automate first")), "")
    return ("the prefilled map of this outbound motion", f"{stages} {pick}")


def draft_results(w):
    """Each draft's verdict and its fail lines, from the copy check report."""
    text = (w / "outreach/lint-report.md").read_text(encoding="utf-8")
    return {m.group(2): (m.group(1), m.group(3))
            for m in re.finditer(r"^(PASS|FAIL|NEEDS_HUMAN)\s+(d-\d+)[^\n]*\n((?:    [^\n]*\n)*)", text, re.M)}


def traps(w):
    """What the safety rules caught across the handoffs. Each value is True when the rule held, for the
    reason the line gives (not just the outcome)."""
    people = {p["person_id"]: p for p in read(w / "book/people.csv")}
    scored = {r["account_id"]: r for r in read(w / "signals/scored.csv")}
    maple = [r for r in read(w / PLAY / "enroll.csv") if r["account_id"] == "A08"]
    drafts = draft_results(w)
    dana = [p for p in people.values() if p["email"] == "dana.okafor@northpine-logistics.example"]
    felix = people["p21"]
    from_crm = {r["person_id"]: r for r in read(w / "input/crm-updates.csv")}
    return {
        "open deal: Maplecrest Clinics had a playable signal, but the CRM's open deal kept it out of the play":
            scored["A08"]["playable"] == "yes" and bool(maple)
            and all(r["drop_reason"] == "account status live_deal" for r in maple),
        "opt-out: Marcus Lindqvist opted out in the CRM, became do-not-contact, and his draft failed the send gate":
            from_crm.get("p02", {}).get("status") == "do_not_contact"
            and people["p02"]["status"] == "do_not_contact" and drafts.get("d-004", ("", ""))[0] == "FAIL"
            and "send_ok is no" in drafts["d-004"][1],
        "intent only: Brightmill Manufacturing's only signal was research interest, so it was held":
            scored["A02"]["why_not"].startswith("intent only"),
        "verification: Felix Grant's email failed verification, so the book blocks email to him":
            felix["send_ok"] == "no" and "invalid" in felix["send_block_reason"],
        "duplicate: Dana Okafor is in both the researched list and the people list, and has one row in the book":
            len(dana) == 1 and {"researched", "people"} <= set(dana[0]["source"].split(";")),
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", help="a new folder for the run (default: a new temporary folder)")
    ap.add_argument("--approve", metavar="ENROLL_CSV", help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    if a.approve:
        print(f"Approved {approve_rows(a.approve)} proposed row(s). In real use a person reviews each row first.")
        return 0
    skills = find_skills()
    if a.out:
        w = Path(a.out).expanduser().resolve()
        if w.exists() and any(w.iterdir()):
            print(f"error: {w} is not empty; name a new folder", file=sys.stderr)
            return 2
    else:
        w = Path(tempfile.mkdtemp(prefix="gtm-demo-")) / "workspace"
    shutil.copytree(DATA, w, dirs_exist_ok=True)
    print(f"Ten GTM skills, one connected run, on made-up data in {w}\n")
    for number, skill, what, commands in STEPS:
        for c in commands:
            if c["kind"] == "copy":
                shutil.copyfile(w / c["src"], w / c["dst"])
                continue
            if c["kind"] == "approve":
                approve_rows(w / c["path"])
                continue
            cmd = [sys.executable, str(skills / c["script"])] + [x.replace("{W}", str(w)) for x in c["args"]]
            done = subprocess.run(cmd, capture_output=True, text=True, env=CHILD_ENV)
            if done.returncode not in c["ok"]:
                print(f"{number:>2}. {skill}: failed\n{done.stdout}{done.stderr}", file=sys.stderr)
                return 1
            said = done.stdout
        if number == 8:
            wrong = {d: v for d, (v, _) in draft_results(w).items() if (v == "FAIL") != (d == "d-004")}
            if wrong:
                print(f" 8. outreach-draft: unexpected check result {wrong}; only d-004 should fail", file=sys.stderr)
                return 1
        came_in, came_out = summary(number, w, said)
        print(f"{number:>2}. {skill}: {what}\n    in:  {came_in}\n    out: {came_out}")
    print("\nWhat the safety rules caught across the handoffs:")
    held = traps(w)
    for line, ok in held.items():
        print(f"  {'yes' if ok else 'NO '}  {line}")
    print(f"\nEvery file is in {w}\nNothing was sent, enrolled or written to any system.")
    return 0 if all(held.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
