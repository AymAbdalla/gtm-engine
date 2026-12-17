#!/usr/bin/env python3
"""Record drafts the user ticked as sent into log/activity.csv.

The user sends every message by hand and changes `- [ ] sent` to `- [x] sent`.
This script turns each ticked draft into one `sent` row in the activity log so
daily-plan, crm-sync and funnel-review know it happened. It never sends
anything. It only appends to log/activity.csv, and running it twice adds
nothing new: each row's activity_id comes from the drafts file and draft id.

The send time is not in the drafts file. The row uses --sent-at when given,
otherwise noon on --today in the user's time zone, and says the time is
approximate in its notes.

A tick is not proof of a send. With `outreach.require_sent_ref` on (the
default), a ticked draft is recorded only when it carries `sent_ref`: the
message id or link from the user's sent folder, written to the `evidence`
column. A follow-up dated before that person's first logged send in the same
sequence is refused.
"""

import argparse
import csv
import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lint_copy import parse_drafts  # noqa: E402  (same folder)
import gtm_log  # noqa: E402  (shared log layout and vocabulary, copied in five skills)

try:
    from zoneinfo import ZoneInfo
except ImportError:  # Python 3.8
    ZoneInfo = None

LOG_COLUMNS = list(gtm_log.COLUMNS)
CHANNELS = {"email", "linkedin", "call"}
DEFAULT_OUTREACH = {"require_sent_ref": True}


def outreach_settings(workspace):
    cfg_path = Path(workspace) / "gtm.json"
    cfg = json.loads(cfg_path.read_text(encoding="utf-8-sig")) if cfg_path.exists() else {}
    return dict(DEFAULT_OUTREACH, **(cfg.get("outreach") or {}))


def parse_moment(text):
    """An aware datetime from an ISO 8601 timestamp with an offset, else None."""
    try:
        stamp = dt.datetime.fromisoformat((text or "").strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return stamp if stamp.utcoffset() is not None else None


def is_follow_up(fields):
    step = (fields.get("step") or "").strip()
    return (fields.get("thread") or "").strip().lower() == "reply" or (step.isdigit() and int(step) > 1)


def first_send(rows, person, sequence):
    """The earliest logged send for this person in this sequence, as (datetime, text), or None."""
    found = []
    for r in rows:
        if (r.get("person_id") == person and r.get("sequence") == sequence
                and (r.get("outcome") or "").strip().lower() == "sent"
                and (r.get("direction") or "out").strip().lower() == "out"):
            when = parse_moment(r.get("timestamp"))
            if when is not None:
                found.append((when, r.get("timestamp")))
    return min(found) if found else None


def read_log(path):
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh))


def default_timestamp(today, workspace, utc_offset):
    """Noon on `today` with the user's UTC offset."""
    if utc_offset:
        sign = 1 if utc_offset[0] == "+" else -1
        hours, minutes = utc_offset[1:].split(":")
        offset = dt.timedelta(hours=int(hours), minutes=int(minutes)) * sign
        return dt.datetime.combine(today, dt.time(12), dt.timezone(offset)).isoformat()
    cfg_path = Path(workspace) / "gtm.json"
    tz = None
    if cfg_path.exists():
        tz = (json.loads(cfg_path.read_text(encoding="utf-8-sig")).get("daily") or {}).get("user_timezone")
    if tz and ZoneInfo is not None:
        try:
            return dt.datetime.combine(today, dt.time(12), ZoneInfo(tz)).isoformat()
        except Exception:
            raise ValueError(f"cannot use daily.user_timezone {tz!r} from gtm.json: check the name, or pass "
                             "--utc-offset=-04:00 or --sent-at (if this Python has no time-zone data, "
                             "`pip install tzdata` also fixes it)") from None
    raise ValueError("cannot work out your UTC offset: pass --utc-offset=-04:00 or --sent-at "
                     "(if this Python has no time-zone data, `pip install tzdata` also fixes it)")


def plan_rows(drafts, drafts_path, log_rows, timestamp, approximate, require_ref=True, evidence_column=True):
    """Return (new rows, notes). Nothing is written here."""
    seen = {r.get("activity_id") for r in log_rows}
    rows, notes = [], []
    when = parse_moment(timestamp)
    for d in drafts:
        if not d.get("sent"):
            continue
        f = d["fields"]
        activity_id = f"draft-{drafts_path.stem}-{d['id']}"
        if activity_id in seen:
            notes.append(f"{d['id']}: already in the log")
            continue
        person = f.get("person_id", "").strip()
        channel = f.get("channel", "").strip().lower()
        if not person or channel not in CHANNELS:
            notes.append(f"{d['id']}: ticked but missing person_id or a known channel, not recorded")
            continue
        ref = f.get("sent_ref", "").strip()
        if require_ref and not ref:
            notes.append(f"{d['id']}: ticked but has no sent_ref, not recorded. Add the message id or link from "
                         "your sent folder as '- sent_ref: ...' and rerun")
            continue
        seq = f.get("sequence", "").strip()
        if is_follow_up(f) and seq:
            first = first_send(list(log_rows) + rows, person, seq)
            if first is None:
                notes.append(f"{d['id']}: a follow-up in {seq}, but no earlier send for {person} is in the log; "
                             "recorded, check that the first message really went out")
            elif when is not None and when < first[0]:
                notes.append(f"{d['id']}: dated {timestamp}, before {person}'s first send in {seq} on {first[1]}; "
                             "not recorded. Check --sent-at, or record the first send first")
                continue
        note = f"recorded from {drafts_path.name} {d['id']}"
        if approximate:
            note += "; send time approximate"
        if (f.get("status") or "").strip() == "needs_human":
            note += "; draft was marked needs_human"
        if ref and not evidence_column:
            note += f"; sent_ref {ref}"
        rows.append({"activity_id": activity_id, "timestamp": timestamp, "person_id": person,
                     "account_id": f.get("account_id", ""), "channel": channel, "direction": "out",
                     "sequence": seq, "step": f.get("step", ""),
                     "play_id": f.get("play_id", ""), "angle": f.get("angle", ""), "opener": "",
                     "outcome": "sent", "notes": note, "source": "manual", "evidence": ref})
        seen.add(activity_id)
    return rows, notes


def log_header(log_path):
    """The header rows will be written under: the log's own, or every column for a new log."""
    if log_path.exists() and log_path.stat().st_size > 0:
        with log_path.open(newline="", encoding="utf-8-sig") as fh:
            return gtm_log.write_header(next(csv.reader(fh), []))
    return gtm_log.write_header(None)


def append_rows(log_path, rows):
    exists = log_path.exists() and log_path.stat().st_size > 0
    header = log_header(log_path)
    if not exists:
        log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=header, extrasaction="ignore", lineterminator="\n")
        if not exists:
            writer.writeheader()
        writer.writerows(rows)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Record ticked drafts as sent rows in log/activity.csv.")
    ap.add_argument("--workspace", default="gtm")
    ap.add_argument("--drafts", required=True, help="drafts file, e.g. <workspace>/outreach/drafts/2026-11-02.md")
    ap.add_argument("--today", required=True, help="YYYY-MM-DD")
    ap.add_argument("--sent-at", help="exact send time, ISO 8601 with offset; applies to every ticked draft")
    ap.add_argument("--utc-offset", help="your UTC offset, written as --utc-offset=-04:00, when gtm.json has no daily.user_timezone")
    ap.add_argument("--dry-run", action="store_true", help="show what would be recorded, write nothing")
    args = ap.parse_args(argv)
    try:
        today = dt.date.fromisoformat(args.today)
    except ValueError:
        ap.error("--today must be YYYY-MM-DD")
    drafts_path = Path(args.drafts)
    log_path = Path(args.workspace) / "log" / "activity.csv"
    try:
        if args.sent_at:
            stamp = dt.datetime.fromisoformat(args.sent_at)
            if stamp.utcoffset() is None:
                raise ValueError("--sent-at needs a UTC offset, like 2026-11-02T10:05:00-05:00")
            timestamp, approximate = stamp.isoformat(), False
        else:
            timestamp, approximate = default_timestamp(today, args.workspace, args.utc_offset), True
        drafts = parse_drafts(drafts_path.read_text(encoding="utf-8-sig"))
        header = log_header(log_path)
        settings = outreach_settings(args.workspace)
        rows, notes = plan_rows(drafts, drafts_path, read_log(log_path), timestamp, approximate,
                                require_ref=bool(settings["require_sent_ref"]), evidence_column="evidence" in header)
        if any(r["evidence"] for r in rows) and "evidence" not in header:
            notes.append(f"{log_path} has no evidence column, so each sent_ref went into notes. Add "
                         "evidence,due_date,meeting_source to the end of its first line to keep it in its own column")
        if rows and not args.dry_run:
            append_rows(log_path, rows)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    verb = "Would record" if args.dry_run else "Recorded"
    print(f"{verb} {len(rows)} sent draft(s) in {log_path}.")
    for r in rows:
        print(f"  {r['activity_id']}: {r['person_id']} {r['channel']} ({r['timestamp']})")
    for n in notes:
        print(f"  note: {n}")
    print("Nothing was sent. This only records what you already sent by hand.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
