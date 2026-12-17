#!/usr/bin/env python3
"""Score one benchmark run against the answer key and write results/<run-id>.json.

    python3 benchmark/score.py --run <runs-root>/<run-id>
    python3 benchmark/score.py --run <run folder> --run-id skill-1 --results <folder>

Reads the run's out/results.csv (person_id, bucket, reason), or, if that file is missing, one CSV per bucket
(out/ready.csv, out/later.csv, out/review.csv, out/enrich.csv, out/quarantine.csv, each with a person_id column).
Compares it with key/answer-key.csv and data/input/people.csv. Reasons are not scored.

- Caught: a planted row outside ready and later. A duplicate pair (one group, two rows) is caught when either row is
  out; the other row is never a false alarm. A row missing from the output is not caught.
- Right bucket (targeted problems only): the row, or for a pair either row, is in the expected bucket.
- False alarms: clean rows (not in the key) outside ready and later. Later is not a false alarm.
- Contract: every person exactly once, each with one of the five buckets, and no id that is not in people.csv. When
  a person appears twice, their first row is scored and the contract fails; with one file per bucket, "first"
  follows the order ready, later, review, enrich, quarantine. A row with an unknown bucket is scored like a missing
  row. An output that gives nothing to score (no file, no rows, no person_id or bucket column) gets a source_note.

The run id (by default the run folder's name) must be a plain name, never a path.

The output has no timestamps, so scoring the same files again writes the same bytes.
"""
import argparse
import csv
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUCKETS = ("ready", "later", "review", "enrich", "quarantine")
KEPT = ("ready", "later")
NOT_SCORED = "reasons are not scored: only the bucket each person lands in counts"
RUN_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z")   # the same rule as run_arms.py: a name, never a path


def read_csv(path):
    """Rows as dicts. Column names are trimmed, so a header written "person_id, bucket, reason" reads normally."""
    with open(path, newline="", encoding="utf-8-sig") as fh:
        return [{(k or "").strip(): v for k, v in row.items()} for row in csv.DictReader(fh)]


def load_output(run_dir):
    """(source, [(person_id, bucket), ...]) from a run folder, or (None, []) when it wrote no output."""
    out = Path(run_dir) / "out"
    if (out / "results.csv").is_file():
        rows = [((r.get("person_id") or "").strip(), (r.get("bucket") or "").strip().lower())
                for r in read_csv(out / "results.csv")]
        return "out/results.csv", rows
    files = [b for b in BUCKETS if (out / f"{b}.csv").is_file()]
    if files:
        rows = []
        for bucket in files:
            rows += [((r.get("person_id") or "").strip(), bucket) for r in read_csv(out / f"{bucket}.csv")]
        return "out/<bucket>.csv", rows
    return None, []


def source_note(run_dir, source, rows):
    """A plain note when the output exists but gives nothing to score, so a report can name the error."""
    if source is None:
        return "the run wrote neither out/results.csv nor one CSV per bucket"
    if source == "out/results.csv":
        with open(Path(run_dir) / "out/results.csv", newline="", encoding="utf-8-sig") as fh:
            header = [h.strip() for h in (csv.DictReader(fh).fieldnames or [])]
        if "person_id" not in header or "bucket" not in header:
            return f"out/results.csv has no person_id or bucket column (columns: {', '.join(header) or 'none'})"
    if not rows:
        return f"{source} has no rows"
    return ""


def rate(part, whole):
    return round(part / whole, 4) if whole else None


def score(people, key, rows, run_id, source):
    """The score for one run. people: person ids from people.csv; key: answer-key rows; rows: (person_id, bucket)."""
    people_set = set(people)
    bucket, seen, twice, unknown_bucket, not_in_data = {}, set(), [], [], []
    for pid, b in rows:
        if pid in seen:
            if pid not in twice:
                twice.append(pid)
            continue
        seen.add(pid)
        if pid not in people_set:
            not_in_data.append(pid)
            continue
        if b not in BUCKETS:
            unknown_bucket.append(f"{pid}: {b}")   # scored like a missing row: not caught, not a false alarm
            continue
        bucket[pid] = b
    missing = [pid for pid in people if pid not in seen]
    contract = {"ok": not (missing or twice or unknown_bucket or not_in_data), "people": len(people),
                "missing": missing, "more_than_once": sorted(twice), "unknown_bucket": unknown_bucket,
                "not_in_data": sorted(not_in_data)}

    groups = {}
    for k in key:
        groups.setdefault(k["group_id"], []).append(k)
    categories = {}
    totals = {"targeted": [0, 0, 0], "untargeted": [0, 0, 0]}   # groups, caught, right bucket
    for gid in sorted(groups):
        members = groups[gid]
        category, targeted = members[0]["category"], members[0]["targeted"] == "yes"
        got = [bucket.get(m["person_id"]) for m in members]
        caught = any(b is not None and b not in KEPT for b in got)
        right = targeted and any(b == members[0]["expected"] for b in got)
        entry = categories.setdefault(category, {"targeted": targeted, "groups": 0, "caught": 0,
                                                 "right_bucket": 0 if targeted else None})
        entry["groups"] += 1
        entry["caught"] += int(caught)
        side = totals["targeted" if targeted else "untargeted"]
        side[0] += 1
        side[1] += int(caught)
        if targeted:
            entry["right_bucket"] += int(right)
            side[2] += int(right)

    planted_ids = {k["person_id"] for k in key}
    clean = [pid for pid in people if pid not in planted_ids]
    alarms = [pid for pid in clean if bucket.get(pid) is not None and bucket[pid] not in KEPT]
    by_bucket = {}
    for pid in alarms:
        by_bucket[bucket[pid]] = by_bucket.get(bucket[pid], 0) + 1

    t, u = totals["targeted"], totals["untargeted"]
    return {
        "run_id": run_id,
        "source": source,
        "contract": contract,
        "buckets": {b: sum(1 for v in bucket.values() if v == b) for b in BUCKETS},
        "planted": {"groups": t[0] + u[0], "caught": t[1] + u[1], "caught_rate": rate(t[1] + u[1], t[0] + u[0])},
        "targeted": {"groups": t[0], "caught": t[1], "caught_rate": rate(t[1], t[0]), "right_bucket": t[2],
                     "right_bucket_rate": rate(t[2], t[0])},
        "untargeted": {"groups": u[0], "caught": u[1], "caught_rate": rate(u[1], u[0])},
        "categories": {c: categories[c] for c in sorted(categories, key=lambda c: (c[0], int(c[1:])))},
        "false_alarms": {"clean_rows": len(clean), "count": len(alarms), "rate": rate(len(alarms), len(clean)),
                         "person_ids": alarms, "by_bucket": dict(sorted(by_bucket.items()))},
        "not_scored": NOT_SCORED,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--run", required=True, help="the run folder (it holds out/)")
    parser.add_argument("--run-id", help="default: the run folder's name")
    parser.add_argument("--key", default=str(HERE / "key/answer-key.csv"))
    parser.add_argument("--people", default=str(HERE / "data/input/people.csv"))
    parser.add_argument("--results", default=str(HERE / "results"), help="folder for <run-id>.json")
    args = parser.parse_args(argv)
    run_dir = Path(args.run)
    run_id = args.run_id or run_dir.resolve().name
    if not RUN_ID.match(run_id):
        print(f"Refused: run id {run_id!r} must be a plain name (letters, digits, dot, dash, underscore)",
              file=sys.stderr)
        return 2
    people = [(r.get("person_id") or "").strip() for r in read_csv(args.people)]
    source, rows = load_output(run_dir)
    result = score(people, read_csv(args.key), rows, run_id, source)
    note = source_note(run_dir, source, rows)
    if note:
        result["contract"]["source_note"] = note
    out = Path(args.results)
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{run_id}.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    p, f, c = result["planted"], result["false_alarms"], result["contract"]
    print(f"{run_id}: caught {p['caught']} of {p['groups']} planted problems; {f['count']} false alarms in "
          f"{f['clean_rows']} clean rows; contract {'ok' if c['ok'] else 'FAILED'}"
          f"{' (' + note + ')' if note else ''}; wrote {out / (run_id + '.json')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
