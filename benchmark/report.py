#!/usr/bin/env python3
"""Publish the benchmark runs and write results/report.md from them.

    python3 benchmark/report.py collect --runs-root <runs folder> --run-ids baseline-1 skill-1 ...
    python3 benchmark/report.py build

collect copies, for each run, what may be published from the private runs folder into results/: the saved output
(run-outputs/<run-id>/out/results.csv), its score file (<run-id>.json, written by score.py's own code) and the run's
details from meta.json and check.json (runs.json), with the home folder shown as ~, the repository as <repo> and
this Mac's own temp folder as <user temp folder>. Transcripts are never copied: they stay with the private records.

build rescores every saved output with score.py's code, refuses to write anything if a result differs from its score
file, and writes results/report.md. The report has no timestamps of its own, so the same files give the same bytes;
rerunning build is how anyone checks that every number in the report comes from the saved outputs.
"""
import argparse
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results"
# Not "outputs": many repositories, this one's source among them, ignore folders by that name.
RUN_OUTPUTS = "run-outputs"
ARM_NAMES = {"baseline": "Baseline (no skills)", "skill": "Skill arm (aym-gtm)"}
KEEP_RESULT = ("num_turns", "duration_ms", "duration_api_ms", "total_cost_usd")
KEEP_USAGE = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")
# The runner's temp links have random names; they are hidden like the home folder, as is the macOS user id.
RANDOM_LINK = re.compile(r"/tmp/gtmb-[A-Za-z0-9_]+/t")
KEEP_META = ("run_id", "arm", "model", "cli_version", "started_utc", "ended_utc", "seconds", "exit_code", "stopped",
             "time_cap_s", "prompt_sha256", "data_sha256", "repo_commit", "repo_changed_files", "tool_calls", "command")


def load_score():
    """score.py from this folder, imported without leaving a __pycache__ behind."""
    spec = importlib.util.spec_from_file_location("benchmark_score", HERE / "score.py")
    module = importlib.util.module_from_spec(spec)
    dont_write = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = dont_write
    return module


class ReportError(Exception):
    """The published files do not agree, so no report is written."""


def mean_range(values, kind="percent"):
    """The mean and the lowest and highest value, in plain words: "60% (50 to 70%)", or "100% in every run"."""
    values = [v for v in values if v is not None]
    if not values:
        return "n/a"
    if kind == "percent":
        fmt, unit, prefix = (lambda v: f"{100 * v:.0f}"), "%", ""
    elif kind == "seconds":
        fmt, unit, prefix = (lambda v: f"{v:.0f}"), " s", ""
    elif kind == "dollars":
        fmt, unit, prefix = (lambda v: f"{v:.2f}"), "", "$"
    else:
        fmt, unit, prefix = (lambda v: f"{v:,.0f}"), "", ""
    low, high, mean = min(values), max(values), sum(values) / len(values)
    if fmt(low) == fmt(high):
        return f"{prefix}{fmt(mean)}{unit} in every run"
    return f"{prefix}{fmt(mean)}{unit} ({prefix}{fmt(low)} to {prefix}{fmt(high)}{unit})"


def category_names(text):
    """{id: problem} from the tables in key/categories.md (rows that start with a T or U id)."""
    names = {}
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 2 and re.fullmatch(r"[TU]\d+", cells[0]):
            names[cells[0]] = cells[1]
    return names


def sanitize(value, replacements):
    """value with every path prefix in replacements swapped for its stand-in, longest prefix first."""
    order = sorted(replacements, key=len, reverse=True)

    def fix(text):
        for prefix in order:
            text = text.replace(prefix, replacements[prefix])
        return RANDOM_LINK.sub("/tmp/gtmb-<random>/t", text)
    if isinstance(value, str):
        return fix(value)
    if isinstance(value, list):
        return [sanitize(v, replacements) for v in value]
    if isinstance(value, dict):
        return {k: sanitize(v, replacements) for k, v in value.items()}
    return value


def git(args, cwd):
    try:
        done = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return done.stdout.strip() if done.returncode == 0 else ""


def key_commit():
    """The last commit that changed the data or the key, with its date in UTC, or None outside a Git checkout."""
    line = git(["log", "-1", "--format=%h %ct", "--", str(HERE / "data"), str(HERE / "key")], HERE)
    if not line:
        return None
    commit, stamp = line.split()
    from datetime import datetime, timezone
    return {"commit": commit, "date_utc": datetime.fromtimestamp(int(stamp), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}


def collect(runs_root, run_ids, results_dir=RESULTS, home=None, repo=None):
    """Copy each run's output, score and details into results_dir. Returns the runs.json document."""
    score = load_score()
    runs_root, results_dir = Path(runs_root), Path(results_dir)
    home = home or os.path.expanduser("~")
    repo = repo or git(["rev-parse", "--show-toplevel"], HERE) or str(HERE.parent)
    people = [(r.get("person_id") or "").strip() for r in score.read_csv(HERE / "data/input/people.csv")]
    key = score.read_csv(HERE / "key/answer-key.csv")
    runs = []
    for run_id in run_ids:
        if not score.RUN_ID.match(run_id):
            raise ReportError(f"run id {run_id!r} must be a plain name")
        run_dir, record = runs_root / run_id, runs_root / f"{run_id}.record"
        meta = json.loads((record / "meta.json").read_text(encoding="utf-8"))
        checks = json.loads((record / "check.json").read_text(encoding="utf-8"))
        replacements = {repo: "<repo>", home: "~"}
        if meta.get("uid") is not None:
            replacements[f"claude-{meta['uid']}"] = "claude-<uid>"
        for folder in meta.get("user_temp_dirs") or []:
            for spelling in {folder, os.path.realpath(folder), "/private" + folder}:
                replacements[spelling] = "<user temp folder>"
        details = {k: meta.get(k) for k in KEEP_META}
        result = meta.get("result") or {}
        details["result"] = {k: result.get(k) for k in KEEP_RESULT}
        details["result"]["usage"] = {k: (result.get("usage") or {}).get(k) for k in KEEP_USAGE}
        details["checks"] = [{k: c.get(k) for k in ("check", "state", "detail")} for c in checks]
        runs.append(sanitize(details, replacements))
        out = results_dir / RUN_OUTPUTS / run_id / "out"
        out.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(run_dir / "out/results.csv", out / "results.csv")
        source, rows = score.load_output(out.parent)
        scored = score.score(people, key, rows, run_id, source)
        (results_dir / f"{run_id}.json").write_text(json.dumps(scored, indent=2) + "\n", encoding="utf-8")
    doc = {"key_commit": key_commit(), "runs": runs}
    (results_dir / "runs.json").write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    return doc


def rescored(results_dir):
    """(runs.json document, {run_id: score}) after checking each score file against a fresh score of its output."""
    score = load_score()
    results_dir = Path(results_dir)
    doc = json.loads((results_dir / "runs.json").read_text(encoding="utf-8"))
    people = [(r.get("person_id") or "").strip() for r in score.read_csv(HERE / "data/input/people.csv")]
    key = score.read_csv(HERE / "key/answer-key.csv")
    scores, differ = {}, []
    for run in doc["runs"]:
        run_id = run["run_id"]
        source, rows = score.load_output(results_dir / RUN_OUTPUTS / run_id)
        fresh = score.score(people, key, rows, run_id, source)
        stored = json.loads((results_dir / f"{run_id}.json").read_text(encoding="utf-8"))
        if fresh != stored:
            differ.append(run_id)
        scores[run_id] = fresh
    if differ:
        raise ReportError("score files that their saved outputs do not reproduce: " + ", ".join(differ))
    return doc, scores


def seconds(value):
    return "n/a" if value is None else f"{value:.0f}"


def tokens_in(run):
    usage = (run.get("result") or {}).get("usage") or {}
    return sum(usage.get(k) or 0 for k in KEEP_USAGE[:3])


def render(results_dir=RESULTS):
    """The report's text, from the published files only."""
    doc, scores = rescored(results_dir)
    # In the order the runs started, whatever order collect was given them in.
    runs = sorted(doc["runs"], key=lambda r: (r.get("started_utc") or "", r["run_id"]))
    if not runs:
        raise ReportError("runs.json lists no runs")
    starts = [r["started_utc"] for r in runs if r.get("started_utc")]
    ends = [r["ended_utc"] for r in runs if r.get("ended_utc")]
    names = category_names((HERE / "key/categories.md").read_text(encoding="utf-8"))
    arms = [a for a in ARM_NAMES if any(r["arm"] == a for r in runs)]
    by_arm = {a: [r for r in runs if r["arm"] == a] for a in arms}
    s = {r["run_id"]: scores[r["run_id"]] for r in runs}
    first = scores[runs[0]["run_id"]]
    planted, targeted, untargeted = (first["planted"]["groups"], first["targeted"]["groups"],
                                     first["untargeted"]["groups"])
    clean = first["false_alarms"]["clean_rows"]
    lines = ["# Data-quality benchmark: results", "",
             "Written by `report.py build` from the files in this folder; do not edit it by hand. Running "
             "`python3 benchmark/report.py build` again rescores every saved output with score.py's code and refuses "
             "to write if any number differs, so it is also the check that this report matches the outputs.", "",
             "## What was run", ""]
    order = ", ".join(f"{r['run_id']}" for r in runs)
    lines.append(f"- {len(runs)} runs, in this order: {order}. "
                 f"From {min(starts) if starts else 'n/a'} to {max(ends) if ends else 'n/a'} (UTC).")
    for label, field in (("Model", "model"), ("Claude Code", "cli_version"), ("Repository commit", "repo_commit")):
        values = sorted({str(r.get(field)) for r in runs})
        lines.append(f"- {label}: {', '.join(values)}" + ("" if len(values) == 1 else " (differs between runs)") + ".")
    changed = sorted({f for r in runs for f in r.get("repo_changed_files") or []})
    lines.append("- Uncommitted changes in the repository during the runs: " + (", ".join(changed) or "none") + ".")
    kc = doc.get("key_commit")
    if kc:
        before = bool(starts) and kc["date_utc"] < min(starts)
        lines.append(f"- Data and answer key last changed in commit {kc['commit']} at {kc['date_utc']}, "
                     + ("before the first run started." if before else "NOT before the first run started."))
    for label, field in (("prompt", "prompt_sha256"), ("data", "data_sha256")):
        values = {json.dumps(r.get(field), sort_keys=True) for r in runs}
        lines.append(f"- The same {label} in every run (sha256 recorded in runs.json)." if len(values) == 1 else
                     f"- The {label} differed between runs (see runs.json).")
    caps = sorted({r.get("time_cap_s") for r in runs if r.get("time_cap_s")})
    if caps:
        lines.append(f"- Time cap: {', '.join(f'{c / 60:g}' for c in caps)} minutes per run; no automatic retry.")
    for arm in arms:
        cmd = list(by_arm[arm][0].get("command") or [])
        if "--settings" in cmd:
            cmd[cmd.index("--settings") + 1] = "<settings in runs.json>"
        lines.append(f"- {ARM_NAMES[arm]} command: `{' '.join(['claude'] + cmd[1:])}`")
    lines += ["", "## Headline", "",
              "The mean over each arm's runs, with the lowest and highest run in brackets.", "",
              "| Measure | " + " | ".join(ARM_NAMES[a] for a in arms) + " |",
              "| --- |" + " --- |" * len(arms)]

    def row(label, get, kind="percent"):
        return f"| {label} | " + " | ".join(mean_range([get(s[r["run_id"]], r) for r in by_arm[a]], kind)
                                          for a in arms) + " |"
    lines += [
        row(f"All {planted} planted problems: caught", lambda x, r: x["planted"]["caught_rate"]),
        row(f"{targeted} targeted problems: caught", lambda x, r: x["targeted"]["caught_rate"]),
        row(f"{targeted} targeted problems: in the expected bucket", lambda x, r: x["targeted"]["right_bucket_rate"]),
        row(f"{untargeted} untargeted problems: caught", lambda x, r: x["untargeted"]["caught_rate"]),
        row(f"Clean rows wrongly flagged (of {clean})", lambda x, r: x["false_alarms"]["count"], "number"),
        "| Output contract met | " + " | ".join(
            f"{sum(1 for r in by_arm[a] if s[r['run_id']]['contract']['ok'])} of {len(by_arm[a])} runs"
            for a in arms) + " |",
        row("Time per run", lambda x, r: r.get("seconds"), "seconds"),
        row("Turns per run", lambda x, r: (r.get("result") or {}).get("num_turns"), "number"),
        row("Input tokens per run (with cache)", lambda x, r: tokens_in(r), "number"),
        row("Output tokens per run", lambda x, r: ((r.get("result") or {}).get("usage") or {}).get("output_tokens"),
            "number"),
        row("CLI cost figure per run", lambda x, r: (r.get("result") or {}).get("total_cost_usd"), "dollars"),
    ]
    lines += ["", "## By category", "",
              "Each category has its planted groups (a single row, or a pair of rows for a duplicate). Caught means "
              "the row left ready and later; the expected bucket applies to targeted problems only.", "",
              "| Id | Problem | Kind | Groups | " + " | ".join(f"{ARM_NAMES[a]}: caught" for a in arms) + " | "
              + " | ".join(f"{ARM_NAMES[a]}: expected bucket" for a in arms) + " |",
              "| --- | --- | --- | --- |" + " --- |" * (2 * len(arms))]
    for cat, entry in first["categories"].items():
        caught = [mean_range([s[r["run_id"]]["categories"][cat]["caught"] / entry["groups"] for r in by_arm[a]])
                  for a in arms]
        right = [mean_range([s[r["run_id"]]["categories"][cat]["right_bucket"] / entry["groups"] for r in by_arm[a]])
                 if entry["targeted"] else "not scored" for a in arms]
        lines.append(f"| {cat} | {names.get(cat, '')} | {'targeted' if entry['targeted'] else 'untargeted'} | "
                     f"{entry['groups']} | " + " | ".join(caught) + " | " + " | ".join(right) + " |")
    lines += ["", "## Per run", "",
              "| Run | Arm | Planted caught | Targeted in expected bucket | Untargeted caught | False alarms | "
              "Contract | Seconds | Turns | Tool calls |",
              "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in runs:
        x = s[r["run_id"]]
        tools = ", ".join(f"{k} {v}" for k, v in sorted(((r.get("tool_calls") or {}).get("by_tool") or {}).items()))
        lines.append(f"| {r['run_id']} | {r['arm']} | {x['planted']['caught']} of {x['planted']['groups']} | "
                     f"{x['targeted']['right_bucket']} of {x['targeted']['groups']} | "
                     f"{x['untargeted']['caught']} of {x['untargeted']['groups']} | {x['false_alarms']['count']} | "
                     f"{'met' if x['contract']['ok'] else 'failed'} | {seconds(r.get('seconds'))} | "
                     f"{(r.get('result') or {}).get('num_turns')} | {tools or 'none'} |")
    lines += ["", "## Isolation checks", ""]
    failed = [(r["run_id"], c) for r in runs for c in r.get("checks") or [] if c.get("state") != "pass"]
    total = sum(len(r.get("checks") or []) for r in runs)
    if failed:
        lines.append(f"{total - len(failed)} of {total} checks passed. The ones that did not:")
        lines.append("")
        lines += [f"- {run_id}, {c['check']}: {c['detail']}" for run_id, c in failed]
    else:
        lines.append(f"All {total} checks passed in every run.")
    lines += ["", "\"Reads and writes stay inside\" reads paths out of the text of each command, so text that only "
              "looks like a path can trip it. It is a tripwire; the boundary is the read block (\"read block on\"). "
              "The block refuses reads outside the run folder by the file tools and the shell, except system folders "
              "such as /tmp, /etc and /usr; that was tested offline with a fake model, not in these runs.", "",
              "## How to read these numbers", "",
              f"- Targeted problems ({targeted}) are the ones the data-quality skill's rules name. Its script alone "
              "puts every one in its expected bucket, catches none of the untargeted ones and flags no clean row "
              "(tests/test_gtm_benchmark.py checks this). The skill arm's targeted score is expected by design; the "
              f"untargeted problems ({untargeted}) and the false alarms are the fairer comparison.",
              "- Some expected buckets are conventions the prompt's bucket definitions do not pin down, for example "
              "T4 (review rather than enrich) and a `moved` tag in T9 (quarantine). The expected-bucket rate counts a "
              "defensible other choice as a miss; the caught rate does not.",
              "- Caught means the row is outside ready and later. A duplicate pair counts as caught when either row "
              "is out, and the other row is never a false alarm. Later is not a false alarm.",
              "- The reasons each run wrote are not scored; only the bucket each person lands in counts.",
              f"- {min(len(v) for v in by_arm.values())} runs per arm show spread, not statistical significance.",
              "- The CLI cost figure is the CLI's own estimate at API prices. These runs used a subscription login, "
              "so no run was billed by that figure.", ""]
    return "\n".join(lines)


def build(results_dir=RESULTS):
    """Write results/report.md (only when every score file is reproduced) and return its text."""
    text = render(results_dir)
    (Path(results_dir) / "report.md").write_text(text, encoding="utf-8")
    return text


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    col = sub.add_parser("collect", help="copy outputs, scores and run details from the private runs folder")
    col.add_argument("--runs-root", required=True)
    col.add_argument("--run-ids", nargs="+", required=True)
    col.add_argument("--results", default=str(RESULTS))
    bld = sub.add_parser("build", help="rescore the saved outputs and write results/report.md")
    bld.add_argument("--results", default=str(RESULTS))
    args = parser.parse_args(argv)
    try:
        if args.command == "collect":
            doc = collect(args.runs_root, args.run_ids, args.results)
            print(f"collected {len(doc['runs'])} runs into {args.results}")
        else:
            build(args.results)
            print(f"wrote {Path(args.results) / 'report.md'}")
    except (ReportError, OSError, ValueError, KeyError) as exc:
        print(f"Refused: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
