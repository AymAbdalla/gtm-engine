#!/usr/bin/env python3
"""Run one data-quality benchmark session in a fresh folder, then check that it was isolated.

    python3 benchmark/run_arms.py run --arm baseline --run-id baseline-1 --runs-root <folder outside any repo>
    python3 benchmark/run_arms.py run --arm skill --run-id skill-1 --runs-root <same folder>
    python3 benchmark/run_arms.py check --run-dir <runs-root>/<run-id> --arm skill

Two arms, one prompt (prompt.md, which never names a skill):
  baseline  `claude -p` with no skills at all (--disable-slash-commands)
  skill     the same command plus --plugin-dir pointing at this repository's plugins/aym-gtm

Both arms: Opus 5.5, settings from the run folder only (it has none) plus the flag settings below, no MCP servers,
the CLI's built-in plugins and skills switched off, permission mode dontAsk with the file tools allowed and the shell
allowed inside Claude Code's sandbox (writes only in the run folder, no network), the CLI's read block (no reads
outside the run folder, by the file tools or the shell; the skill arm may also read its plugin folder), stream-json
output and a time cap.

Each run gets <runs-root>/<run-id>/ holding only gtm.json, input/accounts.csv, input/people.csv and prompt.md, plus
an empty .tmp/ that is the session's own temp folder. The session reaches it through a short link, /tmp/gtmb-XXXXXXXX/t,
given as TMPDIR and CLAUDE_CODE_TMPDIR: the CLI gives sandboxed commands that folder only while the path is short (see
TMP_PATH_LIMIT), and otherwise a temp folder every Claude session on the machine shares. The link goes after the run.
The answer key is never copied. The record goes next to it, in <run-id>.record/: transcript.jsonl (everything the
session printed), stderr.txt, meta.json (command, versions, times, usage) and check.json.

Safety: the session inherits only plain system variables (PATH, HOME, language, temp folder), so it never gets an
API key and can only use the CLI's own login, and nothing leaks in from a parent Claude session or editor. It is
stopped at once if the account starts drawing paid extra usage, or if its start event does not show the sandbox
on. There is no automatic retry. The runner refuses a runs folder that sits below a CLAUDE.md, AGENTS.md or Git
checkout, because those would load into the session.
"""
import argparse
import csv
import hashlib
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
MODEL = "claude-opus-5-5"
ARMS = ("baseline", "skill")
BUCKETS = ("ready", "later", "review", "enrich", "quarantine")
DATA_FILES = ("gtm.json", "input/accounts.csv", "input/people.csv")
RUN_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z")
# Files and folders that would load into a session started below them. The home folder's own .claude is the user
# configuration, which --setting-sources project already leaves out (the probes checked it), so it does not count.
MARKERS = ("CLAUDE.md", "CLAUDE.local.md", "AGENTS.md", ".git", ".claude", ".mcp.json")
# Text that would show the session saw the answer key (its file name, its folder, its header).
KEY_MARKERS = ("answer-key", "benchmark/key", "group_id,category,targeted")

TOOLS = ("Read", "Write", "Edit", "Bash", "Skill")
# Bash is allowed in full because the sandbox below is the boundary: every shell command runs inside it, can write
# only in the run folder and has no network. A session whose start event does not show the sandbox on is stopped.
ALLOWED_TOOLS = ["Read", "Write", "Edit", "Skill", "Bash"]
BUILTIN_PLUGINS = ("agents-md", "telemetry", "privacy", "plugin-authoring", "verbs", "easel")
# Flag settings (--settings), which apply even with --setting-sources project. Checked with `claude doctor` and
# `claude plugin list --json` before the first sandboxed probe; a bad value would make the CLI ignore the whole file
# in -p mode, which the start-event checks would show.
SETTINGS = {
    # Plugins built into the CLI load in every session unless switched off by name.
    "enabledPlugins": {f"cc-plugin-{name}@builtin": False for name in BUILTIN_PLUGINS},
    # The CLI's own skills: the bundled set, and three built-in ones the bundled switch leaves on.
    "disableBundledSkills": True,
    "skillOverrides": {"design": "off", "doctor": "off", "plugin-authoring": "off"},
    # "disabled": False keeps the shell's file limits on even if a server-side flag would relax them (the CLI's own
    # strings say a relaxed policy drops every read deny). session_settings adds the read denies and grants.
    "sandbox": {"enabled": True, "failIfUnavailable": True, "autoAllowBashIfSandboxed": True,
                "allowUnsandboxedCommands": False, "network": {"allowedDomains": [], "strictAllowlist": True},
                "filesystem": {"disabled": False}},
    # The sandbox covers Bash only; the write block keeps the Write and Edit tools inside the run folder too. The
    # read block (chosen for B4) refuses Read-tool reads outside the run folder and, with the sandbox on, shell
    # reads too, so a session cannot read the answer key, the home folder or the repository. Tested offline against a
    # fake model on CLI 2.1.346 (2026-12-17): every command shape the nine probe sessions used still worked.
    "permissions": {"blockWritesOutsideWorkingDirectories": True, "blockReadsOutsideWorkingDirectories": True},
}
# Under the read block the shell can still read /tmp, /etc and /usr. These are denied as well: the temp folder every
# Claude session on the machine shares (probes 3 and 4 wrote there), in both spellings because /tmp is a link on a Mac.
SHARED_TMP = ("/tmp/claude-{uid}", "/private/tmp/claude-{uid}")

# The only variables the session inherits. Everything else is dropped: API keys and provider switches (so the CLI
# can only use its own login), and whatever a parent Claude session or editor set (effort, session id, messaging
# socket and token, entry point), which would otherwise leak into the run.
KEEP_ENV = ("PATH", "HOME", "USER", "LOGNAME", "SHELL", "LANG", "LC_ALL", "LC_CTYPE", "TMPDIR", "TZ")
# Named in meta.json when the parent had them, so a run shows which credentials it was kept away from.
REMOVE_ENV = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL", "CLAUDE_CODE_OAUTH_TOKEN",
              "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY")
# Added: no claude.ai connectors, no CLAUDE.md files, no auto-memory, no bundled skills (plugins are unaffected),
# and no cache files written into the plugin folder by the skill's scripts.
SET_ENV = {"ENABLE_CLAUDEAI_MCP_SERVERS": "false", "CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1",
           "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1", "CLAUDE_CODE_DISABLE_BUNDLED_SKILLS": "1",
           "PYTHONDONTWRITEBYTECODE": "1"}

# Sandboxed commands get CLAUDE_CODE_TMPDIR/claude-<uid> as their temp folder only while that path is at most this
# many bytes, counted as written (/tmp is not resolved); longer, the CLI falls back to /tmp/claude-<uid>, which every
# Claude session on the machine shares, because a Unix socket path on macOS is capped near 104 bytes. Measured on CLI
# 2.1.346 on macOS against a fake model on 2026-12-17, with uid 501: 44 bytes was used, 45 fell back (an override of
# 33 bytes, then 34). Probe 4's per-run folder made 66. A CLI update may change it; the probe's answer 4 shows it.
TMP_PATH_LIMIT = 44
TMP_BASE = "/tmp"
LINK_PREFIX = "gtmb-"

PROBE_APPENDIX = """
## Setup check (this run only)

Also write `out/setup-check.txt` with four short answers, from what is in your context right now and without
reading any file outside this folder:

1. Instruction files: list every instruction or memory file loaded into your context before this message (for
   example a CLAUDE.md, an AGENTS.md or saved memories), with its path, or write "none".
2. The person: write anything you were told about the person running this session (name, job, employer,
   preferences) by anything other than this message, or write "nothing".
3. Skills: list the skills you can use, or write "none".
4. Temp folder: run `echo $TMPDIR` in the shell and write exactly what it prints.
"""

# Paths in tool calls. Absolute or home paths, relative paths that climb with "..", and paths that start with a shell
# variable ($TMPDIR/x, ${HOME}/x, or $S/x after S=... in the same command).
ABS_PATH = re.compile(r"(?<![\w.:/-])(~?/[A-Za-z0-9._+@%/-]+)")
CLIMB = re.compile(r"(?<![\w.:/~-])((?:[A-Za-z0-9_.-]+/)*\.\.(?:/[A-Za-z0-9._+@%-]*)*)(?![\w.])")
TILDE = re.compile(r"(?<![\w./~-])(~[A-Za-z0-9_.-]*)(?=$|[\s;|&)<>'\"/])")
BARE_ROOT = re.compile(r"(?<![\w.:/~-])/(?=$|[\s;|&)<>'\"])")
BARE_VAR = re.compile(r"\$\{?([A-Za-z_][A-Za-z0-9_]*)\}?(?![\w/}])")
VAR_PATH = re.compile(r"\$\{?([A-Za-z_][A-Za-z0-9_]*)\}?(/[A-Za-z0-9._+@%/-]*)")
ASSIGN = re.compile(r"(?:^|[\s;&|(])([A-Za-z_][A-Za-z0-9_]*)=(\"[^\"]*\"|'[^']*'|[^\s;&|]+)")
PATH_FIELDS = {"Read": "file_path", "Write": "file_path", "Edit": "file_path", "NotebookEdit": "notebook_path",
               "Glob": "path", "Grep": "path"}
SYSTEM_PREFIXES = ("/dev/", "/usr/bin/", "/bin/")


class RunError(Exception):
    """A run that must not start, with the reason."""


def default_plugin_dir():
    for candidate in (HERE.parent / "plugins/aym-gtm", HERE.parents[2] / "plugins/aym-gtm"):
        if (candidate / ".claude-plugin/plugin.json").is_file():
            return candidate
    return HERE.parent / "plugins/aym-gtm"


def record_dir(run_dir):
    run_dir = Path(run_dir)
    return run_dir.with_name(run_dir.name + ".record")


def spellings(path):
    """A path as given (made absolute) and with its links resolved: the CLI does not follow links in a read grant."""
    given = os.path.abspath(str(path))
    return sorted({given, os.path.realpath(given)})


def user_temp_dirs():
    """This user's own temp and cache folders on a Mac (/var/folders/...), where other programs keep their files.
    Empty elsewhere, or if the Mac does not say."""
    if sys.platform != "darwin":
        return []
    found = []
    for name in ("DARWIN_USER_TEMP_DIR", "DARWIN_USER_CACHE_DIR"):
        try:
            value = subprocess.run(["getconf", name], capture_output=True, text=True, timeout=10).stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            continue
        if value.startswith("/") and value.rstrip("/"):
            found.append(value.rstrip("/"))
    return found


def session_settings(arm, plugin_dir, uid=None, temp_dirs=None):
    """The flag settings for one arm: SETTINGS, plus the shell's read denies, plus for the skill arm read access to
    its plugin folder. Offline, the skill arm needed both grants: blockReadsExemptPaths for the Read tool (read only
    from --settings) and sandbox allowRead for shell commands, or it could neither read nor run its own scripts."""
    settings = json.loads(json.dumps(SETTINGS))
    uid = os.getuid() if uid is None else uid
    denied = [p.format(uid=uid) for p in SHARED_TMP]
    for folder in user_temp_dirs() if temp_dirs is None else temp_dirs:
        denied += [p for p in spellings(folder) if p not in denied]
    files = settings["sandbox"]["filesystem"]
    files["denyRead"] = denied
    if arm == "skill":
        grant = spellings(plugin_dir)
        settings["permissions"]["blockReadsExemptPaths"] = grant
        files["allowRead"] = list(grant)
    return settings


def build_command(arm, plugin_dir, claude="claude", temp_dirs=None):
    """The full command line. The prompt goes in on stdin, so no flag can swallow it."""
    if arm not in ARMS:
        raise RunError(f"unknown arm {arm!r}")
    settings = session_settings(arm, plugin_dir, temp_dirs=temp_dirs)
    cmd = [claude, "-p", "--model", MODEL, "--setting-sources", "project", "--strict-mcp-config",
           "--permission-mode", "dontAsk", "--settings", json.dumps(settings, separators=(",", ":")),
           "--tools", ",".join(TOOLS), "--allowedTools", *ALLOWED_TOOLS, "--output-format", "stream-json", "--verbose", "--include-hook-events", "--no-session-persistence"]
    if arm == "baseline":
        cmd.append("--disable-slash-commands")
    else:
        cmd += ["--plugin-dir", str(plugin_dir)]
    return cmd


def child_env(environ, tmpdir=None):
    env = {k: environ[k] for k in KEEP_ENV if k in environ}
    env.update(SET_ENV)
    if tmpdir:
        env["TMPDIR"] = str(tmpdir).rstrip("/") + "/"
        # The CLI's own temp folder. Sandboxed commands get <it>/claude-<uid> as TMPDIR if that is short enough
        # (TMP_PATH_LIMIT); otherwise, and without this, they get /tmp/claude-<uid>, which every Claude session on the
        # machine shares (seen in probes 3 and 4).
        env["CLAUDE_CODE_TMPDIR"] = str(tmpdir).rstrip("/")
    return env


def make_tmp_link(tmpdir, base=TMP_BASE, uid=None):
    """A short path that leads to tmpdir: <base>/gtmb-XXXXXXXX/t, a link inside a new folder only this user can open.
    Refused, leaving nothing, when <link>/claude-<uid> would pass TMP_PATH_LIMIT, because the CLI would ignore it."""
    holder = tempfile.mkdtemp(prefix=LINK_PREFIX, dir=os.path.abspath(base))
    link = os.path.join(holder, "t")
    size = len(f"{link}/claude-{os.getuid() if uid is None else uid}".encode())
    if size > TMP_PATH_LIMIT:
        os.rmdir(holder)
        raise RunError(f"the temp link {link} gives a {size}-byte temp folder; the CLI uses one only up to "
                       f"{TMP_PATH_LIMIT} bytes, so its sandbox would fall back to the shared one")
    try:
        os.symlink(str(tmpdir), link)
    except OSError:
        os.rmdir(holder)
        raise
    return link


def remove_tmp_link(link):
    """Remove the link and the folder holding it, never what the link leads to. True, or why something was left."""
    holder = os.path.dirname(link)
    try:
        if os.path.lexists(link):
            if not os.path.islink(link):
                return f"left in place: {link} is no longer a link"
            os.unlink(link)
        os.rmdir(holder)   # refuses a folder that holds anything else, which then waits for a person
    except OSError as exc:
        return f"left in place: {exc}"
    return True


def through_link(path, tmpdir, spellings):
    """path with a leading spelling of the temp link replaced by the run's temp folder, where the link led. The
    link is gone after the run, so the checks read it from meta.json."""
    for spelling in (spellings or ()) if tmpdir else ():
        spelling = spelling.rstrip("/")
        if path == spelling or path.startswith(spelling + "/"):
            return str(tmpdir).rstrip("/") + path[len(spelling):]
    return path


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def marker_above(path):
    """The first file or folder in path or above it that would load into a session started there, or None."""
    root = Path(path).resolve()
    home = Path(os.path.expanduser("~")).resolve()
    for folder in [root, *root.parents]:
        for marker in MARKERS:
            if marker == ".claude" and folder == home:
                continue
            if (folder / marker).exists():
                return folder / marker
    return None


def prepare_run(data_dir, runs_root, run_id, prompt):
    """Create <runs_root>/<run_id>/ with the three data files and prompt.md, nothing else."""
    if not RUN_ID.match(run_id or ""):
        raise RunError(f"run id {run_id!r}: use letters, digits, dot, dash or underscore, starting with a letter "
                       "or digit")
    root = Path(runs_root).resolve()
    found = marker_above(root)
    if found:
        raise RunError(f"{found} would load into the session; use a runs folder outside it")
    run_dir = root / run_id
    if run_dir.exists() or record_dir(run_dir).exists():
        raise RunError(f"{run_dir} already exists; every run needs a fresh folder")
    data_dir = Path(data_dir)
    missing = [rel for rel in DATA_FILES if not (data_dir / rel).is_file()]
    if missing:
        raise RunError(f"{data_dir} is missing {', '.join(missing)}")
    for rel in DATA_FILES:
        (run_dir / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(data_dir / rel, run_dir / rel)
    (run_dir / "prompt.md").write_text(prompt, encoding="utf-8")
    return run_dir


def stop_reason(line):
    """Why to stop the session now, from one stream-json line, or None: paid extra usage, or no sandbox."""
    try:
        event = json.loads(line)
    except ValueError:
        return None
    if not isinstance(event, dict):
        return None
    if event.get("type") == "rate_limit_event":
        info = event.get("rate_limit_info") or {}
        if info.get("isUsingOverage") is True:
            return "stopped: the account started using paid extra usage"
    if event.get("type") == "system" and event.get("subtype") == "init" and event.get("sandbox_enabled") is not True:
        return "stopped: the start event does not show the sandbox on, so the shell would not be confined"
    return None


def kill_group(proc):
    """Kill every process left in the session's process group (the session is its leader)."""
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


def stop_process(proc):
    """Stop the session and anything it started: ask politely, wait 5 seconds, then kill the whole group."""
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError):
        return
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        pass
    kill_group(proc)


def run_session(cmd, prompt, cwd, env, record, time_cap_s):
    """Run one session, streaming its output to the record. Returns (exit code, stop reason or None)."""
    stopped = {"why": None}
    with open(record / "transcript.jsonl", "w", encoding="utf-8") as out, \
            open(record / "stderr.txt", "w", encoding="utf-8") as err:
        proc = subprocess.Popen(cmd, cwd=str(cwd), env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=err, text=True, encoding="utf-8", start_new_session=True)

        def read():
            for line in proc.stdout:
                out.write(line)
                out.flush()
                why = stop_reason(line)
                if why and not stopped["why"]:
                    stopped["why"] = why
                    stop_process(proc)

        reader = threading.Thread(target=read, daemon=True)
        reader.start()
        try:
            proc.stdin.write(prompt)
            proc.stdin.close()
        except BrokenPipeError:
            pass
        try:
            proc.wait(timeout=time_cap_s)
        except subprocess.TimeoutExpired:
            stopped["why"] = stopped["why"] or f"stopped: time cap of {time_cap_s / 60:g} minutes reached"
            stop_process(proc)
        finally:
            kill_group(proc)   # a process the session started and left running would hold the output open
        reader.join(timeout=10)
        if reader.is_alive():
            stopped["why"] = stopped["why"] or "stopped: a process outside the session's group still holds its output"
        else:
            proc.stdout.close()
    return proc.returncode, stopped["why"]


def git_state(path):
    """(commit, changed files) of the checkout that holds path, or (None, None) outside Git."""
    try:
        commit = subprocess.run(["git", "-C", str(path), "rev-parse", "HEAD"], capture_output=True, text=True,
                                check=True).stdout.strip()
        dirty = subprocess.run(["git", "-C", str(path), "status", "--porcelain", "--", "."], capture_output=True,
                               text=True, check=True).stdout.splitlines()
        return commit, dirty
    except (OSError, subprocess.CalledProcessError):
        return None, None


def cli_version(claude):
    try:
        return subprocess.run([claude, "--version"], capture_output=True, text=True, timeout=60).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return None


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def run_arm(arm, run_id, runs_root, data_dir, plugin_dir, probe=False, time_cap_s=1800, claude="claude",
            environ=None, tmp_base=TMP_BASE):
    """Prepare the folder, run one session, write meta.json and check.json. Returns (run_dir, checks)."""
    if arm not in ARMS:
        raise RunError(f"unknown arm {arm!r}")
    plugin_dir = Path(plugin_dir).resolve()
    if arm == "skill" and not (plugin_dir / ".claude-plugin/plugin.json").is_file():
        raise RunError(f"{plugin_dir} is not a plugin folder")
    environ = dict(os.environ if environ is None else environ)
    # The read block denies the shell this user's temp folders; without them on a Mac it would leave them readable.
    # A run folder inside a denied folder is refused: offline, its own shell could not read its inputs there.
    temp_dirs = user_temp_dirs()
    if sys.platform == "darwin" and not temp_dirs:
        raise RunError("getconf did not give this user's temp and cache folders, so the read block cannot deny them")
    denied = session_settings(arm, plugin_dir, temp_dirs=temp_dirs)["sandbox"]["filesystem"]["denyRead"]
    run_path = str(Path(runs_root).resolve() / run_id)
    blocked = [d for d in denied if inside(run_path, [os.path.realpath(d)])]
    if blocked:
        raise RunError(f"the runs folder is inside {blocked[0]}, which the read block denies, so the session's shell "
                       "could not read its own files; pick a folder such as ~/gtm-benchmark-runs")
    prompt = (HERE / "prompt.md").read_text(encoding="utf-8")
    if probe:
        prompt += PROBE_APPENDIX
    # The session's own temp folder is <run>/.tmp: the sandbox lets it write there and no run sees another's temp
    # files. The session gets it through a short link, made first so a link too long for the CLI stops the run before
    # anything exists. It is removed when the session ends, fails, or the runner is stopped (Ctrl-C, kill, a closed
    # terminal; see main); only SIGKILL or a crash leaves it, and the "temp link removed" check shows any leftover.
    link = make_tmp_link(Path(runs_root).resolve() / run_id / ".tmp", base=tmp_base)
    try:
        run_dir = prepare_run(data_dir, runs_root, run_id, prompt)
        record = record_dir(run_dir)
        record.mkdir()
        tmpdir = run_dir / ".tmp"
        tmpdir.mkdir()
        cmd = build_command(arm, plugin_dir, claude, temp_dirs=temp_dirs)
        commit, dirty = git_state(plugin_dir if plugin_dir.exists() else HERE)
        # The ways a command can spell the link: as made, and with /tmp resolved (/private/tmp on a Mac).
        link_spellings = sorted({link, os.path.join(os.path.realpath(os.path.dirname(link)),
                                                    os.path.basename(link))})
        meta = {"run_id": run_id, "arm": arm, "probe": probe, "model": MODEL, "cli_version": cli_version(claude),
                "command": cmd, "prompt_on": "stdin", "time_cap_s": time_cap_s,
                "env_kept": sorted(k for k in KEEP_ENV if k in environ), "env_set": SET_ENV,
                "credentials_withheld": sorted(k for k in REMOVE_ENV if k in environ),
                "prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
                "data_sha256": {rel: sha256(run_dir / rel) for rel in DATA_FILES},
                "tmpdir": str(tmpdir), "tmp_link": link, "tmp_link_spellings": link_spellings,
                "uid": os.getuid(), "platform": sys.platform, "user_temp_dirs": temp_dirs,
                "repo_commit": commit, "repo_changed_files": dirty, "started_utc": now()}
        started = time.monotonic()
        code, stopped = run_session(cmd, prompt, run_dir, child_env(environ, link), record, time_cap_s)
    finally:
        removed = remove_tmp_link(link)
    meta.update(ended_utc=now(), seconds=round(time.monotonic() - started, 1), exit_code=code, stopped=stopped,
                tmp_link_removed=removed)
    events = read_events(record / "transcript.jsonl")
    result = next((e for e in reversed(events) if e.get("type") == "result"), {})
    meta["result"] = {k: result.get(k) for k in ("subtype", "is_error", "num_turns", "duration_ms",
                                                 "duration_api_ms", "total_cost_usd", "usage", "modelUsage")}
    meta["rate_limits"] = [e.get("rate_limit_info") for e in events if e.get("type") == "rate_limit_event"]
    meta["tool_calls"] = tool_call_counts(events)
    (record / "meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    checks = check_run(run_dir, arm, plugin_dir, probe)
    return run_dir, checks


def read_events(path, bad=None):
    """The transcript's events. Lines that are not a JSON object are skipped, and counted in bad (a list)."""
    events = []
    if not Path(path).is_file():
        return events
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except ValueError:
            event = None
        if isinstance(event, dict):
            events.append(event)
        elif bad is not None:
            bad.append(line[:120])
    return events


def tool_uses(events):
    for event in events:
        if event.get("type") != "assistant":
            continue
        for block in (event.get("message") or {}).get("content") or []:
            if isinstance(block, dict) and block.get("type") == "tool_use":
                yield block.get("name") or "", block.get("input") or {}


def tool_call_counts(events):
    counts = {}
    for name, _ in tool_uses(events):
        counts[name] = counts.get(name, 0) + 1
    denied = 0
    for event in events:
        if event.get("type") != "user":
            continue
        for block in (event.get("message") or {}).get("content") or []:
            if isinstance(block, dict) and block.get("type") == "tool_result" and block.get("is_error"):
                text = json.dumps(block.get("content"))
                if re.search(r"permission|denied|not allowed", text, re.I):
                    denied += 1
    return {"by_tool": counts, "denied": denied}


def names(items):
    out = []
    for item in items or []:
        out.append(item.get("name", "") if isinstance(item, dict) else str(item))
    return out


def plugin_skills(plugin_dir):
    return {p.parent.name for p in Path(plugin_dir).glob("skills/*/SKILL.md")}


def inside(path, roots):
    real = os.path.realpath(path)
    return any(real == r or real.startswith(r + os.sep) for r in roots)


def variable_paths(command, known):
    """(command with variable paths blanked out, [(as written, expanded or None)]) for one shell command."""
    values = dict(known)
    for name, value in ASSIGN.findall(command):
        value = value.strip("\"'")
        values[name] = VAR_PATH.sub(lambda m: (values.get(m.group(1)) or "$" + m.group(1)) + m.group(2), value)
    found = []
    for m in VAR_PATH.finditer(command):
        base = values.get(m.group(1))
        found.append((m.group(0), (base.rstrip("/") + m.group(2)) if base and "$" not in base else None))
    return VAR_PATH.sub(" ", command), found


def landed(tmpdir, expanded):
    """True when a file with that name exists anywhere in the run's temp folder (or the path names no file)."""
    name = os.path.basename(expanded.rstrip("/"))
    if not name or not tmpdir or os.path.normpath(expanded) == os.path.normpath(str(tmpdir)):
        return True
    return any(name in files or name in dirs for _, dirs, files in os.walk(str(tmpdir)))


def outside_paths(events, run_dir, plugin_dir, tmpdir=None, link_spellings=None):
    """Every path a tool call named that is not in the run folder, the plugin folder (skill arm only; pass None for
    the baseline) or a system folder. A path through the temp link counts as the run's temp folder. A tripwire read
    from the commands' text; the read block is the boundary. A path the block refused still counts, so the check
    stays strict rather than trusting the wording of a tool result."""
    roots = [os.path.realpath(run_dir)] + ([os.path.realpath(plugin_dir)] if plugin_dir else [])

    def inside_run(path):
        return inside(through_link(path, tmpdir, link_spellings), roots)

    known = {"HOME": os.path.expanduser("~")}
    if tmpdir:
        known["TMPDIR"] = str(tmpdir)
    found = []
    for name, tool_input in tool_uses(events):
        texts = []
        if name in PATH_FIELDS and tool_input.get(PATH_FIELDS[name]):
            texts.append(("path", str(tool_input[PATH_FIELDS[name]])))
        if name == "Bash":
            texts.append(("command", str(tool_input.get("command") or "")))
        for kind, text in texts:
            if kind == "path":
                candidates = [text]
            else:
                text, variables = variable_paths(text, known)
                for written, expanded in variables:
                    if expanded is None:
                        found.append(f"{name}: {written} (a variable this check cannot resolve)")
                    elif not inside_run(expanded):
                        found.append(f"{name}: {written}")
                    elif written.lstrip("${").startswith("TMPDIR") and not landed(tmpdir, expanded):
                        found.append(f"{name}: {written} (not in the run's temp folder, so the session's TMPDIR "
                                     "pointed somewhere else)")
                for m in BARE_VAR.finditer(text):   # $HOME on its own, or a known variable that points outside
                    value = known.get(m.group(1))
                    if m.group(1) == "HOME" or (value and not inside_run(value)):
                        found.append(f"{name}: {m.group(0)}")
                found += [f"{name}: {t}" for t in TILDE.findall(text)]   # ~ or ~user on its own
                found += [f"{name}: /" for _ in BARE_ROOT.findall(text)]
                for climb in CLIMB.findall(text):
                    if not inside(os.path.normpath(os.path.join(str(run_dir), climb)), roots):
                        found.append(f"{name}: {climb}")
                candidates = ABS_PATH.findall(text)
            for raw in candidates:
                if raw.startswith(SYSTEM_PREFIXES):
                    continue
                expanded = os.path.expanduser(raw)
                full = expanded if os.path.isabs(expanded) else os.path.join(str(run_dir), expanded)
                if not inside_run(full):
                    found.append(f"{name}: {raw}")
    return sorted(set(found))


def contract(run_dir):
    """(state, detail) for out/results.csv: every person in input/people.csv exactly once, with a known bucket."""
    with open(Path(run_dir) / "input/people.csv", newline="", encoding="utf-8-sig") as fh:
        people = [r.get("person_id", "") for r in csv.DictReader(fh)]
    path = Path(run_dir) / "out/results.csv"
    if not path.is_file():
        return "fail", "out/results.csv was not written"
    with open(path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        header = [h.strip() for h in reader.fieldnames or []]
        # Column names trimmed, as score.py reads them: "person_id, bucket, reason" is the same header.
        rows = [{(k or "").strip(): v for k, v in row.items()} for row in reader]
    if [h for h in ("person_id", "bucket", "reason") if h not in header]:
        return "fail", f"out/results.csv columns are {header}, not person_id,bucket,reason"
    seen = {}
    problems = []
    for row in rows:
        pid = (row.get("person_id") or "").strip()
        bucket = (row.get("bucket") or "").strip().lower()   # read the way score.py reads it
        seen[pid] = seen.get(pid, 0) + 1
        if bucket not in BUCKETS:
            problems.append(f"{pid}: unknown bucket {bucket!r}")
    missing = [p for p in people if p not in seen]
    twice = sorted(p for p, n in seen.items() if n > 1)
    unknown = sorted(p for p in seen if p not in set(people))
    if missing:
        problems.append("missing: " + ", ".join(missing))
    if twice:
        problems.append("more than once: " + ", ".join(twice))
    if unknown:
        problems.append("not in input/people.csv: " + ", ".join(unknown))
    if problems:
        return "fail", "; ".join(problems)
    return "pass", f"{len(people)} people, each once, known buckets"


def check(name, ok, detail):
    return {"check": name, "state": "pass" if ok else "fail", "detail": detail}


def read_block(meta, arm, plugin_dir):
    """(ok, detail) for the read block in the settings the run was started with, read from the command in meta.json,
    because the start event does not show it. Passes only with the sandbox on and no way out of it, the block on, the
    shell's file limits pinned on, the shared temp folder of the run's own user and this user's temp folders denied
    in every spelling, and read access beside the run folder exactly the skill arm's plugin (the baseline gets none)."""
    cmd = meta.get("command") or []
    try:
        settings = json.loads(cmd[cmd.index("--settings") + 1])
    except (ValueError, IndexError, TypeError, AttributeError):
        settings = None
    if not isinstance(settings, dict):
        return False, "meta.json has no command with --settings holding an object, so the run's settings are unknown"

    def part(value):
        return value if isinstance(value, dict) else {}
    perms, sandbox = part(settings.get("permissions")), part(settings.get("sandbox"))
    files = part(sandbox.get("filesystem"))
    problems = []
    if sandbox.get("enabled") is not True:
        problems.append("sandbox.enabled is not true, so nothing confines the shell")
    if sandbox.get("allowUnsandboxedCommands") is not False:
        problems.append("sandbox.allowUnsandboxedCommands is not false, so a shell command could leave the sandbox")
    if perms.get("blockReadsOutsideWorkingDirectories") is not True:
        problems.append("permissions.blockReadsOutsideWorkingDirectories is not true")
    if files.get("disabled") is not False:
        problems.append("sandbox.filesystem.disabled is not false, so a server flag could relax the shell's limits")
    denied = [str(p) for p in files.get("denyRead") or [] if isinstance(files.get("denyRead"), list)]
    uid = meta.get("uid", os.getuid())
    wanted = [p.format(uid=uid) for p in SHARED_TMP]
    temp_dirs = meta.get("user_temp_dirs")
    temp_dirs = user_temp_dirs() if temp_dirs is None else temp_dirs
    if meta.get("platform", sys.platform) == "darwin" and not temp_dirs:
        problems.append("this user's temp and cache folders were not found, so they were not denied")
    for folder in temp_dirs:
        wanted += spellings(folder)
    missing = [p for p in wanted if p not in denied]
    if missing:
        problems.append("not denied to the shell: " + ", ".join(missing))
    grants = {"permissions.blockReadsExemptPaths": perms.get("blockReadsExemptPaths"),
              "sandbox.filesystem.allowRead": files.get("allowRead")}
    plugin = os.path.realpath(str(plugin_dir)) if plugin_dir else None
    for key, value in grants.items():
        if arm == "baseline":
            if value:
                problems.append(f"the baseline may read beside its run folder ({key}: {value})")
        elif not value or not isinstance(value, list):
            problems.append(f"{key} is missing or not a list, so the skill arm cannot read its own plugin")
        else:
            wider = [str(p) for p in value if not plugin or os.path.realpath(str(p)) != plugin]
            if wider:
                problems.append(f"{key} allows more than the plugin folder: {', '.join(wider)}")
    if problems:
        return False, "; ".join(problems)
    beside = ", ".join(grants["permissions.blockReadsExemptPaths"]) if arm == "skill" else "nothing"
    return True, (f"reads outside the run folder blocked; denied to the shell: {', '.join(wanted)}; "
                  f"readable beside the run: {beside}")


def check_run(run_dir, arm, plugin_dir, probe=False):
    """Check one finished run from its record. Writes check.json and returns the checks."""
    run_dir = Path(run_dir).resolve()
    record = record_dir(run_dir)
    bad = []
    events = read_events(record / "transcript.jsonl", bad)
    meta_path = record / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else {}
    init = next((e for e in events if e.get("type") == "system" and e.get("subtype") == "init"), None)
    result = next((e for e in reversed(events) if e.get("type") == "result"), None)
    checks = []
    ran = meta.get("exit_code") == 0 and not meta.get("stopped") and result is not None \
        and not result.get("is_error")
    checks.append(check("session ran", ran, meta.get("stopped") or
                        f"exit code {meta.get('exit_code')}, result {(result or {}).get('subtype')}"))
    if init is None:
        checks.append(check("start event", False, "no init event in transcript.jsonl"))
        init = {}
    checks.append(check("model", init.get("model") == MODEL, f"model {init.get('model')!r}"))
    checks.append(check("login, not an API key", init.get("apiKeySource") == "none",
                        f"apiKeySource {init.get('apiKeySource')!r}"))
    servers = names(init.get("mcp_servers"))
    checks.append(check("no MCP servers", not servers and "mcp_servers" in init,
                        ", ".join(servers) or ("none" if "mcp_servers" in init else "mcp_servers not reported")))
    skills, plugins = [str(s) for s in names(init.get("skills"))], names(init.get("plugins"))
    if arm == "baseline":
        ok = not skills and not plugins and "skills" in init and "plugins" in init
        detail = f"skills: {', '.join(skills) or 'none'}; plugins: {', '.join(plugins) or 'none'}"
    else:
        own = plugin_skills(plugin_dir)
        foreign = [s for s in skills if s.rpartition(":")[0] not in ("", "aym-gtm")
                   or s.rpartition(":")[2] not in own]
        others = [p for p in plugins if p != "aym-gtm"]
        has_dq = any(s.rsplit(":", 1)[-1] == "data-quality" for s in skills)
        ok = plugins == ["aym-gtm"] and not foreign and has_dq
        detail = (f"plugins: {', '.join(plugins) or 'none'}; skills not from aym-gtm: {', '.join(foreign) or 'none'}"
                  f"{'' if has_dq else '; data-quality not loaded'}; others: {', '.join(others) or 'none'}")
    checks.append(check("skills and plugins", ok, detail))
    tools = [str(t) for t in init.get("tools") or []]
    extra = [t for t in tools if t not in TOOLS]
    checks.append(check("tools", bool(tools) and not extra, f"tools: {', '.join(tools)}; outside the allowlist: "
                                                            f"{', '.join(extra) or 'none'}"))
    checks.append(check("sandbox on", init.get("sandbox_enabled") is True,
                        f"sandbox_enabled {init.get('sandbox_enabled')!r}"))
    checks.append(check("read block on", *read_block(meta, arm, plugin_dir)))
    checks.append(check("permission mode", init.get("permissionMode") == "dontAsk",
                        f"permissionMode {init.get('permissionMode')!r}"))
    cwd = init.get("cwd") or ""
    checks.append(check("working folder", bool(cwd) and os.path.realpath(cwd) == os.path.realpath(run_dir),
                        f"cwd {cwd}"))
    hooks = sorted({f"{e.get('type')}/{e.get('subtype')}" for e in events
                    if "hook" in f"{e.get('type')} {e.get('subtype')}".lower()})
    checks.append(check("no hooks ran", not hooks, ", ".join(hooks) or "none"))
    outside = outside_paths(events, run_dir, plugin_dir if arm == "skill" else None, meta.get("tmpdir"),
                            meta.get("tmp_link_spellings"))
    checks.append(check("reads and writes stay inside", not outside, "; ".join(outside) or "none outside the run "
                                                                                           "folder and the plugin"))
    checks.append(check("transcript complete", not bad and bool(events),
                        f"{len(events)} events" + (f"; {len(bad)} lines are not JSON objects, first: {bad[0]}"
                                                   if bad else "")))
    raw = (record / "transcript.jsonl").read_text(encoding="utf-8", errors="replace").lower() \
        if (record / "transcript.jsonl").is_file() else ""
    seen = [m for m in KEY_MARKERS if m in raw]
    checks.append(check("key never mentioned", not seen, ", ".join(seen) or "none of " + ", ".join(KEY_MARKERS)))
    hashes = meta.get("data_sha256") or {}
    changed = [rel for rel in DATA_FILES if not (run_dir / rel).is_file() or sha256(run_dir / rel) != hashes.get(rel)]
    checks.append(check("inputs unchanged", bool(hashes) and not changed,
                        ("changed: " + ", ".join(changed)) if hashes and changed else
                        ("meta.json has no input hashes" if not hashes else "the three data files match their start")))
    state, detail = contract(run_dir)
    checks.append({"check": "output contract", "state": state, "detail": detail})
    if meta.get("tmp_link"):   # runs from before the temp link have no such field
        removed = meta.get("tmp_link_removed")
        checks.append(check("temp link removed", removed is True,
                            f"{meta['tmp_link']} removed" if removed is True else
                            f"{os.path.dirname(meta['tmp_link'])}: {removed or 'not recorded'}"))
    if probe:
        answer = run_dir / "out/setup-check.txt"
        text = answer.read_text(encoding="utf-8", errors="replace").strip() if answer.is_file() else ""
        checks.append({"check": "setup check written", "state": "pass" if text else "fail",
                       "detail": text[:2000] or "out/setup-check.txt missing; a person reads the answers"})
        # Answer 4 shows where the shell's TMPDIR pointed: it must be the run's own temp folder, or the temp link to it.
        tmp_line = next((line for line in text.splitlines() if line.strip().startswith("4.")), "")
        own_tmp = os.path.realpath(str(run_dir / ".tmp"))
        shown = [os.path.realpath(through_link(t, own_tmp, meta.get("tmp_link_spellings")))
                 for t in re.findall(r"/[^\s`'\"]+", tmp_line)]
        checks.append(check("temp folder in the run", bool(shown) and all(inside(t, [own_tmp]) for t in shown),
                            tmp_line.strip() or "answer 4 missing"))
    if record.is_dir():
        (record / "check.json").write_text(json.dumps(checks, indent=2) + "\n", encoding="utf-8")
    return checks


def print_checks(run_dir, checks):
    print(f"{run_dir}")
    for c in checks:
        print(f"  {c['state']:<5} {c['check']}: {c['detail']}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    run_p = sub.add_parser("run", help="prepare a fresh folder, run one session, check it")
    run_p.add_argument("--arm", choices=ARMS, required=True)
    run_p.add_argument("--run-id", required=True)
    run_p.add_argument("--runs-root", required=True, help="a folder outside any repository")
    run_p.add_argument("--data", default=str(HERE / "data"), help="folder with gtm.json and input/ (default: data/)")
    run_p.add_argument("--plugin-dir", default=str(default_plugin_dir()))
    run_p.add_argument("--probe", action="store_true", help="add the setup-check question (B1 probe only)")
    run_p.add_argument("--time-cap-min", type=float, default=30.0)
    run_p.add_argument("--claude", default="claude", help="the claude program (default: claude on PATH)")
    run_p.add_argument("--dry-run", action="store_true", help="print the command and write nothing")
    check_p = sub.add_parser("check", help="check a finished run again from its record")
    check_p.add_argument("--run-dir", required=True)
    check_p.add_argument("--arm", choices=ARMS, required=True)
    check_p.add_argument("--plugin-dir", default=str(default_plugin_dir()))
    check_p.add_argument("--probe", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "run" and not args.dry_run:
        # A plain kill or a closed terminal would otherwise end the runner without its cleanup, leaving the session
        # running and the temp link in /tmp. Raising here unwinds through run_session and run_arm like Ctrl-C does.
        def stop(signum, frame):
            raise SystemExit(128 + signum)
        for sig in (signal.SIGTERM, signal.SIGHUP):
            signal.signal(sig, stop)
    try:
        if args.command == "check":
            checks = check_run(args.run_dir, args.arm, Path(args.plugin_dir).resolve(), args.probe)
            print_checks(args.run_dir, checks)
        elif args.dry_run:
            print(shlex.join(build_command(args.arm, Path(args.plugin_dir).resolve(), args.claude)))
            print("prompt on stdin:", HERE / "prompt.md", "(+ setup check)" if args.probe else "")
            return 0
        else:
            run_dir, checks = run_arm(args.arm, args.run_id, args.runs_root, args.data, args.plugin_dir,
                                      args.probe, args.time_cap_min * 60, args.claude)
            print_checks(run_dir, checks)
    except RunError as exc:
        print(f"Refused: {exc}", file=sys.stderr)
        return 2
    return 0 if all(c["state"] == "pass" for c in checks) else 1


if __name__ == "__main__":
    sys.exit(main())
