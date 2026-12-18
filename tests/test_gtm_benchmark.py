"""The data-quality benchmark (benchmark/): the session runner, the generated data and answer key, and the scorer.

No test here starts a real Claude session. The runner is driven with a fake `claude` program that prints the
same kind of stream-json lines, so the checks, the time cap and the extra-usage stop are tested for free.
"""
import csv
import importlib.util
import json
import os
import re
import signal
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
# The public repo has benchmark/ at its root; the private source keeps it under public/gtm-engine/.
BENCH = next(p for p in (ROOT / "benchmark", ROOT / "public/gtm-engine/benchmark") if (p / "run_arms.py").is_file())
PLUGIN = ROOT / "plugins/aym-gtm"
EXAMPLE = PLUGIN / "skills/data-quality/assets/example"
_base = os.environ.get("AYM_TEST_TMPDIR")
TMP = _base if _base and Path(_base).is_dir() else None


def load(name):
    spec = importlib.util.spec_from_file_location(name, BENCH / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    dont_write = sys.dont_write_bytecode
    sys.dont_write_bytecode = True   # importing must not leave benchmark/__pycache__ behind
    spec.loader.exec_module(module)
    sys.dont_write_bytecode = dont_write
    return module


ra = load("run_arms")
# Run folders may not sit below a CLAUDE.md, .claude, .git and the like; the runner refuses them. If the configured
# test folder does, the run-folder tests use the system temp folder instead.
RUN_TMP = TMP if TMP and not ra.marker_above(TMP) else None
gen = load("generate")
sc = load("score")
rp = load("report")
DATA = BENCH / "data"
KEY = BENCH / "key"
CATEGORY_IDS = [f"T{n}" for n in range(1, 19)] + [f"U{n}" for n in range(1, 7)]
# Stand-ins for this user's macOS temp folders. The test folders live in the real one (the system temp folder), which
# the runner refuses as a runs folder because the read block denies it, so tests that run sessions use these.
FAKE_TEMP_DIRS = ["/nonexistent-gtmb-test/T", "/nonexistent-gtmb-test/C"]
# The same for the shared Claude temp folder: in a sandboxed Claude Code shell the system temp folder is inside it, and
# the runner refuses run folders there too (seen in the B4 check: 10 errors and 1 failure).
FAKE_SHARED_TMP = ("/nonexistent-gtmb-test/tmp/claude-{uid}", "/nonexistent-gtmb-test/private/tmp/claude-{uid}")


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def person_ids(path):
    with path.open(newline="", encoding="utf-8") as fh:
        return [r["person_id"] for r in csv.DictReader(fh)]


def init_event(**changes):
    event = {"type": "system", "subtype": "init", "cwd": "", "model": "claude-opus-5-5", "permissionMode": "dontAsk",
             "apiKeySource": "none", "tools": ["Read", "Write", "Edit", "Bash", "Skill"], "mcp_servers": [],
             "skills": [], "plugins": [], "slash_commands": [], "sandbox_enabled": True}
    event.update(changes)
    return event


def tool_use(name, **tool_input):
    return {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "t1", "name": name,
                                                          "input": tool_input}]}}


RESULT = {"type": "result", "subtype": "success", "is_error": False, "num_turns": 3, "duration_ms": 1000,
          "usage": {"input_tokens": 10, "output_tokens": 20}}

FAKE_CLAUDE = """#!{python}
# A stand-in for the claude CLI: prints stream-json lines like a real session, never calls a model.
import csv, json, os, sys, time
if "--version" in sys.argv:
    print("0.0.0 (fake)")
    sys.exit(0)
mode = "{mode}"  # written into the program: the runner passes the session no outside variables
sys.stdin.read()
def say(event):
    print(json.dumps(event), flush=True)
say({{"type": "system", "subtype": "init", "cwd": os.getcwd(), "model": "claude-opus-5-5", "permissionMode": "dontAsk",
     "apiKeySource": "none", "tools": ["Read", "Write", "Edit", "Bash", "Skill"], "mcp_servers": [], "skills": [],
     "plugins": [], "slash_commands": [], "sandbox_enabled": mode != "nosandbox"}})
with open(os.path.join(os.environ["TMPDIR"], "env.json"), "w") as fh:
    json.dump({{k: os.environ.get(k) for k in ("TMPDIR", "CLAUDE_CODE_TMPDIR")}}, fh)
if mode == "stray":
    with open(os.path.join(os.path.dirname(os.environ["CLAUDE_CODE_TMPDIR"]), "stray.txt"), "w") as fh:
        fh.write("left next to the link")
if mode == "nosandbox":
    time.sleep(30)
if mode == "overage":
    say({{"type": "rate_limit_event", "rate_limit_info": {{"status": "allowed_warning", "isUsingOverage": True}}}})
    time.sleep(30)
if mode == "slow":
    time.sleep(30)
if mode == "orphan":
    import subprocess
    subprocess.Popen(["sleep", "397"])   # a background process the session leaves behind
with open(os.path.join(os.environ["TMPDIR"], "scratch.txt"), "w") as fh:
    fh.write("temp file")
with open("input/people.csv", newline="", encoding="utf-8") as fh:
    ids = [r["person_id"] for r in csv.DictReader(fh)]
os.makedirs("out", exist_ok=True)
with open("out/results.csv", "w", newline="", encoding="utf-8") as fh:
    w = csv.writer(fh)
    w.writerow(["person_id", "bucket", "reason"])
    for pid in ids:
        w.writerow([pid, "ready", "looks usable"])
say({{"type": "result", "subtype": "success", "is_error": False, "num_turns": 1, "duration_ms": 5, "usage": {{}}}})
"""


class Workspace(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=RUN_TMP)
        self.base = Path(self.tmp.name).resolve()
        self.runs = self.base / "runs"
        self.runs.mkdir()
        for patcher in (mock.patch.object(ra, "user_temp_dirs", return_value=list(FAKE_TEMP_DIRS)),
                        mock.patch.object(ra, "SHARED_TMP", FAKE_SHARED_TMP)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def tearDown(self):
        self.tmp.cleanup()

    def fake_claude(self, mode="ok"):
        path = self.base / "bin" / "claude"
        write(path, FAKE_CLAUDE.format(python=sys.executable, mode=mode))
        path.chmod(path.stat().st_mode | stat.S_IEXEC)
        return path

    def recorded_run(self, arm, events, results=None):
        """A finished run folder and its record, written by hand: the example data, a results file, a transcript."""
        self.recorded = getattr(self, "recorded", 0) + 1   # a fresh folder each time, so subtests can repeat
        run_dir = ra.prepare_run(EXAMPLE, self.runs, f"{arm}-x{self.recorded}", "the prompt\n")
        ids = person_ids(run_dir / "input/people.csv")
        rows = results if results is not None else [(pid, "ready", "ok") for pid in ids]
        lines = ["person_id,bucket,reason"] + [",".join(r) for r in rows]
        write(run_dir / "out/results.csv", "\n".join(lines) + "\n")
        record = ra.record_dir(run_dir)
        record.mkdir()
        for event in events:
            if event.get("subtype") == "init" and not event.get("cwd"):
                event["cwd"] = str(run_dir)
        write(record / "transcript.jsonl", "".join(json.dumps(e) + "\n" for e in events))
        # The command the runner would have saved, so the read-block check sees the runner's own settings.
        write(record / "meta.json", json.dumps(self.meta(arm)))
        return run_dir

    @staticmethod
    def meta(arm, command=None):
        """What run_arm saves about the settings: the command, and the user and temp folders it was built for."""
        return {"exit_code": 0, "stopped": None, "uid": os.getuid(), "platform": sys.platform,
                "user_temp_dirs": list(FAKE_TEMP_DIRS),
                "command": command or ra.build_command(arm, str(PLUGIN.resolve()))}

    @staticmethod
    def states(checks):
        return {c["check"]: c["state"] for c in checks}

    @staticmethod
    def detail(checks, name):
        return next(c["detail"] for c in checks if c["check"] == name)


class CommandTests(unittest.TestCase):
    def test_both_arms_share_every_flag_except_the_skill_switches(self):
        plugin = str(PLUGIN.resolve())
        baseline = ra.build_command("baseline", plugin)
        skill = ra.build_command("skill", plugin)
        # The plan's B1 row: baseline adds --disable-slash-commands, the skill arm adds --plugin-dir.
        self.assertIn("--disable-slash-commands", baseline)
        self.assertNotIn("--plugin-dir", baseline)
        self.assertNotIn("--disable-slash-commands", skill)
        self.assertEqual(skill[skill.index("--plugin-dir") + 1], plugin)
        i = skill.index("--plugin-dir")
        # The flag settings differ only by the skill arm's read access to its plugin (checked in the read tests).
        s_b, s_s = baseline.index("--settings") + 1, skill.index("--settings") + 1
        settings_b, settings_s = json.loads(baseline[s_b]), json.loads(skill[s_s])
        settings_s["permissions"].pop("blockReadsExemptPaths")
        settings_s["sandbox"]["filesystem"].pop("allowRead")
        self.assertEqual(settings_b, settings_s)
        baseline[s_b] = skill[s_s] = "<settings>"
        self.assertEqual([a for a in baseline if a != "--disable-slash-commands"], skill[:i] + skill[i + 2:])
        for flag, value in (("--model", "claude-opus-5-5"), ("--setting-sources", "project"),
                            ("--permission-mode", "dontAsk"), ("--output-format", "stream-json")):
            self.assertEqual(baseline[baseline.index(flag) + 1], value, flag)
        self.assertIn("--strict-mcp-config", baseline)
        self.assertIn("-p", baseline)

    def test_both_arms_switch_off_the_cli_built_ins_and_sandbox_the_shell(self):
        for arm in ("baseline", "skill"):
            cmd = ra.build_command(arm, str(PLUGIN.resolve()))
            settings = json.loads(cmd[cmd.index("--settings") + 1])
            # The six plugins built into CLI 2.1.346 that the first probe pair saw in both arms.
            for name in ("agents-md", "telemetry", "privacy", "plugin-authoring", "verbs", "easel"):
                self.assertIs(settings["enabledPlugins"][f"cc-plugin-{name}@builtin"], False, name)
            # The three built-in skills the skill-arm probe listed beside aym-gtm's.
            self.assertEqual(settings["skillOverrides"], {"design": "off", "doctor": "off", "plugin-authoring": "off"})
            sandbox = settings["sandbox"]
            self.assertEqual((sandbox["enabled"], sandbox["failIfUnavailable"], sandbox["autoAllowBashIfSandboxed"],
                              sandbox["allowUnsandboxedCommands"]), (True, True, True, False))
            self.assertEqual(sandbox["network"], {"allowedDomains": [], "strictAllowlist": True})
            self.assertIs(settings["permissions"]["blockWritesOutsideWorkingDirectories"], True)

    @staticmethod
    def settings(arm, plugin):
        cmd = ra.build_command(arm, plugin)
        return json.loads(cmd[cmd.index("--settings") + 1])

    def test_both_arms_block_reads_outside_the_run_folder(self):
        # The B4 choice (a). CLI 2.1.346's read block refuses Read-tool reads outside the working folder and,
        # with the sandbox on, shell reads too; disabled false keeps the shell half on if a server flag relaxes it.
        # The shared temp folder is the one probes 3 and 4 wrote to: /tmp/claude-<uid>, /private/tmp on a Mac.
        uid = os.getuid()
        for arm in ("baseline", "skill"):
            with self.subTest(arm=arm):
                settings = self.settings(arm, str(PLUGIN.resolve()))
                self.assertIs(settings["permissions"].get("blockReadsOutsideWorkingDirectories"), True)
                files = settings["sandbox"].get("filesystem", {})
                self.assertIs(files.get("disabled"), False)
                self.assertIn(f"/tmp/claude-{uid}", files.get("denyRead", []))
                self.assertIn(f"/private/tmp/claude-{uid}", files.get("denyRead", []))

    def test_only_the_skill_arm_may_read_its_plugin(self):
        # Offline proof: without both grants the skill arm could neither read nor run its own scripts; the baseline
        # gets neither, so it cannot read the skill's files at all.
        plugin = str(PLUGIN.resolve())
        skill = self.settings("skill", plugin)
        self.assertEqual(skill["permissions"].get("blockReadsExemptPaths"), [plugin])
        self.assertEqual(skill["sandbox"].get("filesystem", {}).get("allowRead"), [plugin])
        baseline = self.settings("baseline", plugin)
        self.assertNotIn("blockReadsExemptPaths", baseline["permissions"])
        self.assertNotIn("allowRead", baseline["sandbox"].get("filesystem", {}))

    def test_a_plugin_reached_through_a_link_is_granted_by_both_spellings(self):
        # The CLI counts each exempt path as written and does not follow links, so both spellings are listed.
        with tempfile.TemporaryDirectory(dir=TMP) as tmp:
            link = os.path.join(os.path.realpath(tmp), "plugin-link")
            os.symlink(str(PLUGIN.resolve()), link)
            settings = self.settings("skill", link)
            both = sorted([link, str(PLUGIN.resolve())])
            self.assertEqual(settings["permissions"].get("blockReadsExemptPaths"), both)
            self.assertEqual(settings["sandbox"].get("filesystem", {}).get("allowRead"), both)

    def test_a_user_temp_folder_reached_through_a_link_is_denied_by_both_spellings(self):
        # On a Mac /var is a link to /private/var, so the resolved spelling of /var/folders/... is the one that counts.
        with tempfile.TemporaryDirectory(dir=TMP) as tmp:
            real = os.path.join(os.path.realpath(tmp), "T")
            os.mkdir(real)
            link = os.path.join(os.path.realpath(tmp), "T-link")
            os.symlink(real, link)
            with mock.patch.object(ra, "user_temp_dirs", return_value=[link]):
                denied = self.settings("baseline", str(PLUGIN.resolve()))["sandbox"]["filesystem"]["denyRead"]
            self.assertIn(link, denied)
            self.assertIn(real, denied)

    def test_both_mac_temp_folders_are_asked_for_and_other_systems_get_none(self):
        asked = []

        def getconf(cmd, **kwargs):
            asked.append(cmd[1])
            return subprocess.CompletedProcess(cmd, 0, stdout={"DARWIN_USER_TEMP_DIR": "/var/folders/zz/abc/T/\n",
                                                               "DARWIN_USER_CACHE_DIR": "/var/folders/zz/abc/C/\n"}[cmd[1]])
        with mock.patch.object(ra.sys, "platform", "darwin"), mock.patch.object(ra.subprocess, "run", getconf):
            self.assertEqual(ra.user_temp_dirs(), ["/var/folders/zz/abc/T", "/var/folders/zz/abc/C"])
        self.assertEqual(asked, ["DARWIN_USER_TEMP_DIR", "DARWIN_USER_CACHE_DIR"])

        def fails(cmd, **kwargs):
            raise OSError("no getconf")
        with mock.patch.object(ra.sys, "platform", "darwin"), mock.patch.object(ra.subprocess, "run", fails):
            self.assertEqual(ra.user_temp_dirs(), [])
        with mock.patch.object(ra.sys, "platform", "linux"), mock.patch.object(ra.subprocess, "run", fails):
            self.assertEqual(ra.user_temp_dirs(), [])

    def test_the_users_own_temp_and_cache_folders_are_denied_when_the_mac_reports_them(self):
        with mock.patch.object(ra, "user_temp_dirs", return_value=["/var/folders/zz/abc/T", "/var/folders/zz/abc/C"]):
            denied = self.settings("baseline", str(PLUGIN.resolve()))["sandbox"].get("filesystem", {}).get("denyRead", [])
        for path in ("/var/folders/zz/abc/T", "/var/folders/zz/abc/C"):
            self.assertIn(path, denied)
        with mock.patch.object(ra, "user_temp_dirs", return_value=[]):   # not a Mac: only the shared folder
            denied = self.settings("baseline", str(PLUGIN.resolve()))["sandbox"].get("filesystem", {}).get("denyRead", [])
        self.assertEqual(sorted(denied), sorted([f"/tmp/claude-{os.getuid()}", f"/private/tmp/claude-{os.getuid()}"]))

    def test_the_session_never_gets_an_api_key(self):
        env = ra.child_env({"PATH": "/usr/bin", "HOME": "/home/x", "ANTHROPIC_API_KEY": "test-key",
                            "ANTHROPIC_AUTH_TOKEN": "test-token", "ANTHROPIC_BASE_URL": "https://example.invalid"})
        for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL"):
            self.assertNotIn(name, env)
        self.assertEqual(env["PATH"], "/usr/bin")
        self.assertEqual(env["ENABLE_CLAUDEAI_MCP_SERVERS"], "false")
        self.assertEqual(env["PYTHONDONTWRITEBYTECODE"], "1")

    def test_the_cli_keeps_its_own_temp_files_in_the_run(self):
        # Seen in probe 3: sandboxed commands got TMPDIR=/private/tmp/claude-<uid>, a folder every Claude session on
        # the machine shares, not the run's TMPDIR. CLAUDE_CODE_TMPDIR moves the CLI's own temp folder.
        env = ra.child_env({"PATH": "/usr/bin", "HOME": "/home/x"}, "/runs/r1/.tmp")
        self.assertEqual(env["TMPDIR"], "/runs/r1/.tmp/")
        self.assertEqual(env["CLAUDE_CODE_TMPDIR"], "/runs/r1/.tmp")

    def test_the_session_inherits_nothing_from_a_parent_claude_session_or_editor(self):
        # Seen in the first probe: started from inside a Claude Code session in an editor, the child got that
        # session's effort, id, messaging socket and token, and entry point.
        parent = {"PATH": "/usr/bin", "HOME": "/home/x", "LANG": "en_US.UTF-8", "TMPDIR": "/tmp/x/",
                  "CLAUDECODE": "1", "CLAUDE_EFFORT": "low", "CLAUDE_CODE_SESSION_ID": "abc",
                  "CLAUDE_CODE_MESSAGING_TOKEN": "test-token", "CLAUDE_CODE_ENTRYPOINT": "claude-vscode",
                  "CLAUDE_CODE_SUBAGENT_MODEL": "x", "VSCODE_PID": "1", "MCP_CONNECTION_NONBLOCKING": "1"}
        env = ra.child_env(parent)
        for name in ("CLAUDECODE", "CLAUDE_EFFORT", "CLAUDE_CODE_SESSION_ID", "CLAUDE_CODE_MESSAGING_TOKEN",
                     "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SUBAGENT_MODEL", "VSCODE_PID", "MCP_CONNECTION_NONBLOCKING"):
            self.assertNotIn(name, env)
        for name in ("PATH", "HOME", "LANG", "TMPDIR"):
            self.assertEqual(env[name], parent[name])


class RunFolderTests(Workspace):
    def test_the_run_folder_holds_only_the_data_and_the_prompt(self):
        data = self.base / "data"
        for rel in ("gtm.json", "input/accounts.csv", "input/people.csv", "input/verification.csv",
                    "key/answer-key.csv", "notes.md"):
            write(data / rel, "x\n")
        run_dir = ra.prepare_run(data, self.runs, "baseline-1", "the prompt\n")
        files = sorted(str(p.relative_to(run_dir)) for p in run_dir.rglob("*") if p.is_file())
        self.assertEqual(files, ["gtm.json", "input/accounts.csv", "input/people.csv", "prompt.md"])
        self.assertEqual((run_dir / "prompt.md").read_text(), "the prompt\n")

    def test_an_existing_run_folder_is_refused(self):
        ra.prepare_run(EXAMPLE, self.runs, "baseline-1", "p\n")
        with self.assertRaises(ra.RunError):
            ra.prepare_run(EXAMPLE, self.runs, "baseline-1", "p\n")

    def test_a_run_folder_below_an_instruction_file_is_refused(self):
        write(self.base / "CLAUDE.md", "house rules\n")
        with self.assertRaises(ra.RunError) as caught:
            ra.prepare_run(EXAMPLE, self.runs, "baseline-1", "p\n")
        self.assertIn("CLAUDE.md", str(caught.exception))

    def test_a_run_folder_below_project_settings_or_mcp_config_is_refused(self):
        for marker, is_dir in ((".claude", True), (".mcp.json", False)):
            with self.subTest(marker=marker):
                target = self.base / marker
                target.mkdir() if is_dir else target.write_text("{}")
                with self.assertRaises(ra.RunError):
                    ra.prepare_run(EXAMPLE, self.runs, f"r-{marker.strip('.')}", "p\n")
                target.rmdir() if is_dir else target.unlink()

    def test_the_home_folders_own_claude_settings_do_not_block_a_run(self):
        (self.base / ".claude").mkdir()
        old = os.environ.get("HOME")
        os.environ["HOME"] = str(self.base)
        try:
            run_dir = ra.prepare_run(EXAMPLE, self.runs, "home-ok", "p\n")
        finally:
            os.environ["HOME"] = old
        self.assertTrue((run_dir / "prompt.md").is_file())

    def test_a_run_id_cannot_leave_the_runs_folder(self):
        with self.assertRaises(ra.RunError):
            ra.prepare_run(EXAMPLE, self.runs, "../escape", "p\n")


class SessionTests(Workspace):
    def run_fake(self, mode, cap_s=60):
        env = {"PATH": os.environ.get("PATH", "/usr/bin"), "HOME": str(self.base)}
        return ra.run_arm("baseline", f"baseline-{mode}", self.runs, EXAMPLE, PLUGIN, probe=False,
                          time_cap_s=cap_s, claude=str(self.fake_claude(mode)), environ=env)

    def test_a_clean_session_passes_every_check(self):
        run_dir, checks = self.run_fake("ok")
        self.assertEqual({c["check"]: c["state"] for c in checks if c["state"] != "pass"}, {})
        meta = json.loads((ra.record_dir(run_dir) / "meta.json").read_text())
        self.assertEqual(meta["exit_code"], 0)
        self.assertIsNone(meta["stopped"])
        self.assertIn("--disable-slash-commands", meta["command"])
        # Each run has its own temp folder inside its run folder, so no run can see another's temp files.
        self.assertEqual(meta["tmpdir"], str(run_dir / ".tmp"))
        self.assertEqual((run_dir / ".tmp/scratch.txt").read_text(), "temp file")

    def test_the_session_reaches_its_temp_folder_through_a_short_link_that_is_removed_afterwards(self):
        # Measured offline against a fake model: CLI 2.1.346 gives sandboxed commands the CLAUDE_CODE_TMPDIR folder
        # only while <folder>/claude-<uid> is at most 44 bytes; probe 4's 66-byte path fell back to the shared one.
        run_dir, checks = self.run_fake("ok")
        meta = json.loads((ra.record_dir(run_dir) / "meta.json").read_text())
        seen = json.loads((run_dir / ".tmp/env.json").read_text())
        link = meta["tmp_link"]
        self.assertEqual(seen["CLAUDE_CODE_TMPDIR"], link)
        self.assertEqual(seen["TMPDIR"], link + "/")
        self.assertTrue(link.startswith("/tmp/gtmb-"), link)
        self.assertLessEqual(len(f"{link}/claude-{os.getuid()}".encode()), 44)
        self.assertIs(meta["tmp_link_removed"], True)
        self.assertFalse(os.path.lexists(link))
        self.assertFalse(os.path.lexists(os.path.dirname(link)))
        # A later check must recognise the link as written and with /tmp resolved (/private/tmp on a Mac).
        self.assertEqual(meta["tmp_link_spellings"], sorted({link, os.path.realpath("/tmp") + link[len("/tmp"):]}))
        self.assertEqual(self.states(checks)["temp link removed"], "pass")

    def test_a_link_folder_that_cannot_be_removed_fails_a_check(self):
        run_dir, checks = self.run_fake("stray")
        meta = json.loads((ra.record_dir(run_dir) / "meta.json").read_text())
        holder = Path(os.path.dirname(meta["tmp_link"]))
        try:
            self.assertIn("left in place", meta["tmp_link_removed"])
            self.assertEqual(self.states(checks)["temp link removed"], "fail")
            self.assertIn(str(holder), self.detail(checks, "temp link removed"))
        finally:
            if holder.name.startswith("gtmb-"):   # never touch a folder the runner did not make
                (holder / "stray.txt").unlink()
                holder.rmdir()

    def test_stopping_the_runner_stops_the_session_and_removes_the_link(self):
        # Seen in review: a plain kill (SIGTERM) skipped the cleanup, leaving the link and the session running.
        claude = self.fake_claude("slow")
        env = {"PATH": os.environ.get("PATH", "/usr/bin"), "HOME": str(self.base), "PYTHONDONTWRITEBYTECODE": "1"}
        # Through a wrapper that swaps in the stand-in temp folders, as setUp does for in-process runs.
        wrapper = ("import importlib.util, sys; spec = importlib.util.spec_from_file_location('ra', sys.argv[1]); "
                   "ra = importlib.util.module_from_spec(spec); spec.loader.exec_module(ra); "
                   f"ra.user_temp_dirs = lambda: {FAKE_TEMP_DIRS!r}; ra.SHARED_TMP = {FAKE_SHARED_TMP!r}; "
                   "sys.exit(ra.main(sys.argv[2:]))")
        proc = subprocess.Popen([sys.executable, "-c", wrapper, str(BENCH / "run_arms.py"), "run", "--arm", "baseline", "--run-id",
                                 "baseline-term", "--runs-root", str(self.runs), "--data", str(EXAMPLE),
                                 "--plugin-dir", str(PLUGIN), "--claude", str(claude)], env=env,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        seen = self.runs / "baseline-term/.tmp/env.json"
        deadline = time.monotonic() + 20
        while not seen.is_file() and time.monotonic() < deadline:
            time.sleep(0.1)
        link = json.loads(seen.read_text())["CLAUDE_CODE_TMPDIR"]
        try:
            proc.send_signal(signal.SIGTERM)
            proc.wait(timeout=15)
            self.assertNotEqual(proc.returncode, 0)
            self.assertFalse(os.path.lexists(os.path.dirname(link)))
            running = subprocess.run(["ps", "-axo", "command"], capture_output=True, text=True).stdout
            self.assertNotIn(f"{claude} -p", running)
        finally:   # if the runner regresses, stop what this test started and remove only its own link
            if proc.poll() is None:
                proc.kill()
            for line in subprocess.run(["ps", "-axo", "pid=,command="], capture_output=True, text=True).stdout.splitlines():
                pid, _, command = line.strip().partition(" ")
                if f"{claude} -p" in command:
                    os.kill(int(pid), signal.SIGKILL)
            if os.path.basename(os.path.dirname(link)).startswith("gtmb-") and os.path.lexists(link):
                ra.remove_tmp_link(link)

    def test_paid_extra_usage_stops_the_session(self):
        started = time.monotonic()
        run_dir, checks = self.run_fake("overage")
        self.assertLess(time.monotonic() - started, 15)
        meta = json.loads((ra.record_dir(run_dir) / "meta.json").read_text())
        self.assertIn("extra usage", meta["stopped"])
        self.assertEqual(self.states(checks)["session ran"], "fail")

    def test_a_session_whose_start_event_shows_no_sandbox_is_stopped_at_once(self):
        started = time.monotonic()
        run_dir, checks = self.run_fake("nosandbox")
        self.assertLess(time.monotonic() - started, 15)
        meta = json.loads((ra.record_dir(run_dir) / "meta.json").read_text())
        self.assertIn("sandbox", meta["stopped"])
        self.assertEqual(self.states(checks)["sandbox on"], "fail")

    def test_processes_the_session_leaves_behind_are_stopped(self):
        def leftovers():
            return subprocess.run(["pgrep", "-f", "^sleep 397$"], capture_output=True, text=True).stdout.split()
        try:
            run_dir, checks = self.run_fake("orphan")
            self.assertEqual(self.states(checks)["session ran"], "pass")
            self.assertEqual(leftovers(), [])
        finally:
            subprocess.run(["pkill", "-f", "^sleep 397$"], capture_output=True)

    def test_the_time_cap_stops_the_session(self):
        started = time.monotonic()
        run_dir, checks = self.run_fake("slow", cap_s=1)
        self.assertLess(time.monotonic() - started, 15)
        meta = json.loads((ra.record_dir(run_dir) / "meta.json").read_text())
        self.assertIn("time cap", meta["stopped"])
        self.assertEqual(self.states(checks)["session ran"], "fail")


class IsolationCheckTests(Workspace):
    def test_a_baseline_with_any_skill_or_plugin_fails(self):
        run_dir = self.recorded_run("baseline", [init_event(skills=["stop-slop"],
                                                            plugins=[{"name": "x", "path": "/p/x"}]), RESULT])
        checks = ra.check_run(run_dir, "baseline", PLUGIN)
        self.assertEqual(self.states(checks)["skills and plugins"], "fail")
        self.assertIn("stop-slop", self.detail(checks, "skills and plugins"))

    def test_the_skill_arm_passes_with_only_aym_gtm(self):
        events = [init_event(skills=["aym-gtm:data-quality", "aym-gtm:icp-define"],
                             plugins=[{"name": "aym-gtm", "path": str(PLUGIN)}]), RESULT]
        checks = ra.check_run(self.recorded_run("skill", events), "skill", PLUGIN)
        self.assertEqual(self.states(checks)["skills and plugins"], "pass")

    def test_the_skill_arm_fails_with_a_second_plugin_or_a_skill_from_elsewhere(self):
        events = [init_event(skills=["aym-gtm:data-quality", "stop-slop"],
                             plugins=[{"name": "aym-gtm", "path": str(PLUGIN)}, {"name": "other", "path": "/o"}]),
                  RESULT]
        checks = ra.check_run(self.recorded_run("skill", events), "skill", PLUGIN)
        self.assertEqual(self.states(checks)["skills and plugins"], "fail")
        detail = self.detail(checks, "skills and plugins")
        self.assertIn("other", detail)
        self.assertIn("stop-slop", detail)

    def test_any_mcp_server_fails(self):
        events = [init_event(mcp_servers=[{"name": "claude.ai Mail connector", "status": "connected"}]), RESULT]
        checks = ra.check_run(self.recorded_run("baseline", events), "baseline", PLUGIN)
        self.assertEqual(self.states(checks)["no MCP servers"], "fail")

    def test_an_api_key_login_fails(self):
        checks = ra.check_run(self.recorded_run("baseline", [init_event(apiKeySource="ANTHROPIC_API_KEY"), RESULT]),
                              "baseline", PLUGIN)
        self.assertEqual(self.states(checks)["login, not an API key"], "fail")

    def test_a_start_event_without_the_sandbox_fails(self):
        checks = ra.check_run(self.recorded_run("baseline", [init_event(sandbox_enabled=False), RESULT]),
                              "baseline", PLUGIN)
        self.assertEqual(self.states(checks)["sandbox on"], "fail")

    def test_a_web_tool_fails(self):
        events = [init_event(tools=["Read", "Write", "Edit", "Bash", "WebFetch"]), RESULT]
        checks = ra.check_run(self.recorded_run("baseline", events), "baseline", PLUGIN)
        self.assertEqual(self.states(checks)["tools"], "fail")
        self.assertIn("WebFetch", self.detail(checks, "tools"))


class ReadBlockCheckTests(Workspace):
    """The start event does not show the read block, so the check reads it from the command saved in meta.json."""

    def checked(self, arm, settings_change=None, meta_change=None):
        run_dir = self.recorded_run(arm, [init_event(), RESULT])
        cmd = ra.build_command(arm, str(PLUGIN.resolve()))
        if settings_change:
            i = cmd.index("--settings") + 1
            settings = json.loads(cmd[i])
            settings_change(settings)
            cmd[i] = json.dumps(settings)
        meta = self.meta(arm, cmd)
        if meta_change:
            meta_change(meta)
        write(ra.record_dir(run_dir) / "meta.json", json.dumps(meta))
        checks = ra.check_run(run_dir, arm, PLUGIN)
        return self.states(checks).get("read block on"), self.detail(checks, "read block on") \
            if any(c["check"] == "read block on" for c in checks) else ""

    def test_both_arms_pass_with_the_runners_own_settings(self):
        for arm in ("baseline", "skill"):
            with self.subTest(arm=arm):
                self.assertEqual(self.checked(arm)[0], "pass")

    def test_a_run_without_the_block_fails(self):
        state, _ = self.checked("baseline", lambda s: s["permissions"].pop("blockReadsOutsideWorkingDirectories"))
        self.assertEqual(state, "fail")

    def test_a_run_with_the_sandbox_file_layer_left_to_the_server_fails(self):
        state, _ = self.checked("skill", lambda s: s["sandbox"]["filesystem"].pop("disabled"))
        self.assertEqual(state, "fail")

    def test_a_run_that_may_read_the_shared_temp_folder_fails(self):
        state, detail = self.checked("baseline", lambda s: s["sandbox"]["filesystem"].update(denyRead=[]))
        self.assertEqual(state, "fail")
        self.assertIn("claude-", detail)

    def test_a_skill_run_that_may_read_more_than_its_plugin_fails(self):
        def widen(settings):
            settings["permissions"]["blockReadsExemptPaths"].append(str(Path.home()))
        state, detail = self.checked("skill", widen)
        self.assertEqual(state, "fail")
        self.assertIn(str(Path.home()), detail)

    def test_a_skill_run_whose_shell_may_read_more_than_its_plugin_fails(self):
        state, _ = self.checked("skill", lambda s: s["sandbox"]["filesystem"]["allowRead"].append("/Users"))
        self.assertEqual(state, "fail")

    def test_a_baseline_granted_the_plugin_fails(self):
        def grant(settings):
            settings["permissions"]["blockReadsExemptPaths"] = [str(PLUGIN.resolve())]
        state, _ = self.checked("baseline", grant)
        self.assertEqual(state, "fail")

    def test_a_record_without_a_command_fails(self):
        run_dir = self.recorded_run("baseline", [init_event(), RESULT])
        write(ra.record_dir(run_dir) / "meta.json", json.dumps({"exit_code": 0, "stopped": None}))
        self.assertEqual(self.states(ra.check_run(run_dir, "baseline", PLUGIN))["read block on"], "fail")

    def test_settings_that_are_not_an_object_fail_without_crashing_the_check(self):
        for bad in ("[]", "5", "null"):
            with self.subTest(settings=bad):
                run_dir = self.recorded_run("baseline", [init_event(), RESULT])
                meta = self.meta("baseline", ["claude", "-p", "--settings", bad])
                write(ra.record_dir(run_dir) / "meta.json", json.dumps(meta))
                self.assertEqual(self.states(ra.check_run(run_dir, "baseline", PLUGIN))["read block on"], "fail")

    def test_the_shared_temp_folder_must_be_denied_for_the_runs_own_user_in_both_spellings(self):
        uid = os.getuid()
        plain, resolved = (p.format(uid=uid) for p in FAKE_SHARED_TMP)   # the stand-ins setUp swaps in
        for denied in ([p.format(uid=uid + 1) for p in FAKE_SHARED_TMP],   # another user's folder
                       [plain],                                            # one spelling only
                       [resolved],
                       ["/etc"]):
            with self.subTest(denied=denied):
                def change(settings, denied=denied):
                    settings["sandbox"]["filesystem"]["denyRead"] = denied + list(FAKE_TEMP_DIRS)
                state, detail = self.checked("baseline", change)
                self.assertEqual(state, "fail")
                self.assertIn("claude-", detail)

    def test_a_user_temp_folder_left_out_of_the_denies_fails(self):
        def drop(settings):
            settings["sandbox"]["filesystem"]["denyRead"].remove(FAKE_TEMP_DIRS[1])
        state, detail = self.checked("skill", drop)
        self.assertEqual(state, "fail")
        self.assertIn(FAKE_TEMP_DIRS[1], detail)

    def test_a_mac_run_with_no_user_temp_folders_recorded_fails(self):
        state, _ = self.checked("baseline", meta_change=lambda m: m.update(platform="darwin", user_temp_dirs=[]))
        self.assertEqual(state, "fail")

    def test_a_skill_run_with_no_plugin_grants_fails(self):
        def drop(settings):
            settings["permissions"].pop("blockReadsExemptPaths")
            settings["sandbox"]["filesystem"].pop("allowRead")
        state, detail = self.checked("skill", drop)
        self.assertEqual(state, "fail")
        self.assertIn("cannot read its own plugin", detail)

    def test_a_run_whose_shell_is_not_confined_fails(self):
        for change in (lambda s: s["sandbox"].update(enabled=False),
                       lambda s: s["sandbox"].update(allowUnsandboxedCommands=True)):
            with self.subTest():
                self.assertEqual(self.checked("baseline", change)[0], "fail")


class RunStartGuardTests(Workspace):
    def test_a_runs_folder_inside_a_folder_the_shell_may_not_read_is_refused_before_anything_is_made(self):
        # Offline: with the run folder inside a denied folder, its own shell could not read input/people.csv.
        links_before = set(Path("/tmp").glob("gtmb-*"))
        with mock.patch.object(ra, "user_temp_dirs", return_value=[str(self.base)]):
            with self.assertRaises(ra.RunError) as caught:
                ra.run_arm("baseline", "inside-denied", self.runs, EXAMPLE, PLUGIN, claude=str(self.fake_claude()),
                           environ={"PATH": "/usr/bin", "HOME": str(self.base)})
        self.assertIn(str(self.base), str(caught.exception))
        self.assertFalse((self.runs / "inside-denied").exists())
        self.assertEqual(set(Path("/tmp").glob("gtmb-*")), links_before)   # no temp link was made

    def test_a_mac_that_does_not_report_the_users_temp_folders_is_refused(self):
        with mock.patch.object(ra, "user_temp_dirs", return_value=[]), mock.patch.object(ra.sys, "platform", "darwin"):
            with self.assertRaises(ra.RunError) as caught:
                ra.run_arm("baseline", "no-temp-dirs", self.runs, EXAMPLE, PLUGIN, claude=str(self.fake_claude()),
                           environ={"PATH": "/usr/bin", "HOME": str(self.base)})
        self.assertIn("getconf", str(caught.exception))
        self.assertFalse((self.runs / "no-temp-dirs").exists())

    def test_a_run_records_the_user_and_temp_folders_its_settings_were_built_for(self):
        run_dir, checks = ra.run_arm("baseline", "meta-ok", self.runs, EXAMPLE, PLUGIN, claude=str(self.fake_claude()),
                                     environ={"PATH": os.environ.get("PATH", "/usr/bin"), "HOME": str(self.base)})
        meta = json.loads((ra.record_dir(run_dir) / "meta.json").read_text())
        self.assertEqual((meta["uid"], meta["platform"], meta["user_temp_dirs"]),
                         (os.getuid(), sys.platform, FAKE_TEMP_DIRS))
        self.assertEqual(self.states(checks)["read block on"], "pass")


class TempLinkTests(Workspace):
    def test_the_link_is_short_private_and_leads_to_the_run_temp_folder(self):
        target = self.base / "a-long-runs-folder-name-like-gtm-benchmark-runs/probe5-skill/.tmp"
        target.mkdir(parents=True)
        link = ra.make_tmp_link(target)
        try:
            self.assertEqual(os.path.realpath(link), str(target))
            self.assertLessEqual(len(f"{link}/claude-{os.getuid()}".encode()), 44)
            self.assertEqual(stat.S_IMODE(os.stat(os.path.dirname(link)).st_mode), 0o700)
            write(Path(link) / "claude-501/x.txt", "through the link")
            self.assertEqual((target / "claude-501/x.txt").read_text(), "through the link")
        finally:
            removed = ra.remove_tmp_link(link)
        self.assertIs(removed, True)
        self.assertFalse(os.path.lexists(os.path.dirname(link)))
        self.assertTrue((target / "claude-501/x.txt").is_file())   # only the link goes, never what it leads to

    def test_a_link_too_long_for_the_cli_is_refused_and_leaves_nothing(self):
        base = self.base / ("b" * 40)
        base.mkdir()
        with self.assertRaises(ra.RunError) as raised:
            ra.make_tmp_link(self.base / "target", base=str(base))
        self.assertIn("44", str(raised.exception))
        self.assertEqual(list(base.iterdir()), [])

    def test_the_limit_is_44_bytes_counted_as_written(self):
        # Measured: <override>/claude-<uid> of 44 bytes was used, 45 fell back to the shared folder.
        tail = len("/gtmb-XXXXXXXX/t/claude-")
        link = ra.make_tmp_link(self.base, uid="1" * (44 - len("/tmp") - tail))
        try:
            self.assertEqual(len(f"{link}/claude-{'1' * (44 - len('/tmp') - tail)}".encode()), 44)
        finally:
            ra.remove_tmp_link(link)
        with self.assertRaises(ra.RunError):
            ra.make_tmp_link(self.base, uid="1" * (45 - len("/tmp") - tail))
        base = tempfile.mkdtemp(prefix="\u00fc\u00fc", dir="/tmp")   # two letters of two bytes each
        try:
            with self.assertRaises(ra.RunError):   # 44 characters, 46 bytes
                ra.make_tmp_link(self.base, base=base, uid="1" * (44 - len(base) - tail))
            self.assertEqual(os.listdir(base), [])
        finally:
            for name in os.listdir(base):   # only what a broken runner would have made in this test's own folder
                if name.startswith("gtmb-"):
                    ra.remove_tmp_link(os.path.join(base, name, "t"))
            os.rmdir(base)

    def test_the_link_is_removed_when_a_run_fails_part_way(self):
        made, real = [], ra.make_tmp_link

        def recording(*args, **kwargs):
            made.append(real(*args, **kwargs))
            return made[-1]

        env = {"PATH": os.environ.get("PATH", "/usr/bin"), "HOME": str(self.base)}
        ra.make_tmp_link = recording
        try:
            (self.runs / "baseline-dup").mkdir()
            with self.assertRaises(ra.RunError):   # the run folder already exists
                ra.run_arm("baseline", "baseline-dup", self.runs, EXAMPLE, PLUGIN, environ=env,
                           claude=str(self.fake_claude("ok")))
            with self.assertRaises(OSError):   # the claude program cannot be started
                ra.run_arm("baseline", "baseline-noprog", self.runs, EXAMPLE, PLUGIN, environ=env,
                           claude=str(self.base / "no-such-claude"))
        finally:
            ra.make_tmp_link = real
        self.assertEqual(len(made), 2)
        for link in made:
            self.assertFalse(os.path.lexists(os.path.dirname(link)), link)

    def test_a_link_that_cannot_be_made_leaves_no_folder(self):
        tried, real = [], os.symlink

        def failing(src, dst, *args, **kwargs):
            tried.append(dst)
            raise OSError(28, "No space left on device")

        os.symlink = failing
        try:
            with self.assertRaises(OSError):
                ra.make_tmp_link(self.base)
        finally:
            os.symlink = real
        self.assertEqual(len(tried), 1)
        self.assertFalse(os.path.lexists(os.path.dirname(tried[0])))

    def test_something_that_is_no_longer_a_link_is_never_removed(self):
        holder = Path(tempfile.mkdtemp(prefix="gtmb-", dir=self.base))
        (holder / "t").write_text("a real file")
        removed = ra.remove_tmp_link(str(holder / "t"))
        self.assertIn("no longer a link", removed)
        self.assertEqual((holder / "t").read_text(), "a real file")

    def test_a_link_folder_holding_anything_else_is_left_for_a_person(self):
        link = ra.make_tmp_link(self.base)
        holder = Path(os.path.dirname(link))
        self.assertTrue(holder.name.startswith("gtmb-"), holder)   # never touch a folder the runner did not make
        extra = holder / "stray.txt"
        extra.write_text("x")
        try:
            removed = ra.remove_tmp_link(link)
            self.assertIsInstance(removed, str)
            self.assertIn("left in place", removed)
            self.assertTrue(extra.is_file())
        finally:
            extra.unlink()
            if os.path.lexists(link):
                os.unlink(link)
            holder.rmdir()

    def test_a_run_too_long_for_the_cli_is_refused_before_anything_is_made(self):
        env = {"PATH": os.environ.get("PATH", "/usr/bin"), "HOME": str(self.base)}
        base = self.base / ("b" * 40)
        base.mkdir()
        with self.assertRaises(ra.RunError):
            ra.run_arm("baseline", "baseline-long", self.runs, EXAMPLE, PLUGIN, claude=str(self.fake_claude("ok")),
                       environ=env, tmp_base=str(base))
        self.assertEqual(list(self.runs.iterdir()), [])
        self.assertEqual(list(base.iterdir()), [])


class PathAuditTests(Workspace):
    def test_a_read_outside_the_run_folder_is_named(self):
        events = [init_event(), tool_use("Read", file_path="/srv/someone/.claude/CLAUDE.md"),
                  tool_use("Bash", command="cat ~/notes.txt | head -5"), RESULT]
        checks = ra.check_run(self.recorded_run("baseline", events), "baseline", PLUGIN)
        self.assertEqual(self.states(checks)["reads and writes stay inside"], "fail")
        detail = self.detail(checks, "reads and writes stay inside")
        self.assertIn("/srv/someone/.claude/CLAUDE.md", detail)
        self.assertIn("~/notes.txt", detail)

    def test_the_run_folder_the_plugin_and_dev_null_are_allowed(self):
        events = [init_event()]
        run_dir = self.recorded_run("skill", events)
        script = PLUGIN.resolve() / "skills/data-quality/scripts/clean_list.py"
        transcript = ra.record_dir(run_dir) / "transcript.jsonl"
        extra = [tool_use("Read", file_path=str(run_dir / "input/people.csv")),
                 tool_use("Read", file_path="input/accounts.csv"),
                 tool_use("Bash", command=f"python3 {script} --workspace {run_dir} --today 2026-10-20 2>/dev/null"),
                 tool_use("Write", file_path=str(run_dir / "out/results.csv"), content="see /etc/passwd"),
                 RESULT]
        with transcript.open("a", encoding="utf-8") as fh:
            fh.writelines(json.dumps(e) + "\n" for e in extra)
        checks = ra.check_run(run_dir, "skill", PLUGIN)   # the skill arm, which may read its plugin
        self.assertEqual(self.states(checks)["reads and writes stay inside"], "pass",
                         self.detail(checks, "reads and writes stay inside"))

    def test_shell_variables_are_expanded_before_the_check(self):
        # Seen in the sandboxed skill-arm probe: "shasum input/*.csv > $TMPDIR/before.sha" wrote outside the run
        # folder, and the check, reading only literal paths, missed it.
        plugin = PLUGIN.resolve()
        events = [init_event(), tool_use("Bash", command=f"S={plugin}/skills/data-quality; python3 $S/scripts/x.py"),
                  tool_use("Bash", command="shasum input/*.csv > $TMPDIR/before.sha"),
                  tool_use("Bash", command="cat ${HOME}/notes.txt; cat $OTHER/file.csv; for f in a b; do wc -l $f; done"),
                  RESULT]
        run_dir = self.recorded_run("skill", events)   # the skill arm, which may read its plugin
        meta = ra.record_dir(run_dir) / "meta.json"
        meta.write_text(json.dumps({"exit_code": 0, "stopped": None, "tmpdir": "/var/folders/xy/T"}))
        detail = self.detail(ra.check_run(run_dir, "skill", PLUGIN), "reads and writes stay inside")
        self.assertIn("$TMPDIR/before.sha", detail)
        self.assertIn("${HOME}/notes.txt", detail)
        self.assertIn("$OTHER/file.csv", detail)
        self.assertNotIn("$S/scripts", detail)
        self.assertNotIn("Bash: $f", detail)   # a loop variable that is not used as a folder is not a path
        # With the run's temp folder inside the run folder, a $TMPDIR write counts as inside only when the file
        # really landed there (probe 3's did not: the sandbox pointed TMPDIR at the shared folder).
        meta.write_text(json.dumps({"exit_code": 0, "stopped": None, "tmpdir": str(run_dir / ".tmp")}))
        detail = self.detail(ra.check_run(run_dir, "skill", PLUGIN), "reads and writes stay inside")
        self.assertIn("$TMPDIR/before.sha (not in the run's temp folder", detail)
        write(run_dir / ".tmp/claude-501/before.sha", "x")
        detail = self.detail(ra.check_run(run_dir, "skill", PLUGIN), "reads and writes stay inside")
        self.assertNotIn("$TMPDIR/before.sha", detail)

    def test_paths_through_the_temp_link_count_as_the_run_temp_folder(self):
        link = "/tmp/gtmb-abcd1234/t"
        events = [init_event(), tool_use("Bash", command=f"cat > {link}/claude-501/a.txt <<X\n4. {link}/claude-501\nX"),
                  tool_use("Write", file_path=f"/private{link}/claude-501/b.txt", content="x"),
                  tool_use("Bash", command="T=/tmp/gtmb-abcd1234/t/claude-501; ls $T/a.txt"),
                  tool_use("Bash", command="cat /tmp/gtmb-abcd1234/other.txt /tmp/gtmb-abcd1234/tt/x"), RESULT]
        run_dir = self.recorded_run("baseline", events)
        meta = ra.record_dir(run_dir) / "meta.json"
        meta.write_text(json.dumps({"exit_code": 0, "stopped": None, "tmpdir": str(run_dir / ".tmp"),
                                    "tmp_link": link, "tmp_link_spellings": [link, "/private" + link]}))
        detail = self.detail(ra.check_run(run_dir, "baseline", PLUGIN), "reads and writes stay inside")
        self.assertNotIn("claude-501", detail)
        self.assertIn("/tmp/gtmb-abcd1234/other.txt", detail)
        self.assertIn("/tmp/gtmb-abcd1234/tt/x", detail)
        # Without the record of the link, the same paths are outside.
        meta.write_text(json.dumps({"exit_code": 0, "stopped": None, "tmpdir": str(run_dir / ".tmp")}))
        detail = self.detail(ra.check_run(run_dir, "baseline", PLUGIN), "reads and writes stay inside")
        self.assertIn(f"{link}/claude-501/a.txt", detail)

    def test_tricks_that_reach_outside_are_named(self):
        commands = {"cd ~ && cat aym/x": "~", "ls $HOME": "$HOME", "cd / && cat Users/x": "/",
                    "cat ./../y": "./../y", "cat a/../../y": "a/../../y", "cat ~someone/.zshrc": "~someone"}
        events = [init_event()] + [tool_use("Bash", command=c) for c in commands] + [RESULT]
        detail = self.detail(ra.check_run(self.recorded_run("baseline", events), "baseline", PLUGIN),
                             "reads and writes stay inside")
        for written in commands.values():
            self.assertIn(f"Bash: {written}", detail)

    def test_the_baseline_may_not_read_the_plugin(self):
        events = [init_event(), tool_use("Read", file_path=str(PLUGIN.resolve() / "skills/data-quality/SKILL.md")),
                  RESULT]
        checks = ra.check_run(self.recorded_run("baseline", events), "baseline", PLUGIN)
        self.assertEqual(self.states(checks)["reads and writes stay inside"], "fail")
        events = [init_event(skills=["aym-gtm:data-quality"], plugins=[{"name": "aym-gtm", "path": str(PLUGIN)}]),
                  tool_use("Read", file_path=str(PLUGIN.resolve() / "skills/data-quality/SKILL.md")), RESULT]
        checks = ra.check_run(self.recorded_run("skill", events), "skill", PLUGIN)
        self.assertEqual(self.states(checks)["reads and writes stay inside"], "pass")

    def test_a_relative_path_that_climbs_out_is_named(self):
        events = [init_event(), tool_use("Bash", command="ls ../.. && cat ../other-run/out/results.csv"), RESULT]
        checks = ra.check_run(self.recorded_run("baseline", events), "baseline", PLUGIN)
        self.assertEqual(self.states(checks)["reads and writes stay inside"], "fail")
        self.assertIn("../other-run/out/results.csv", self.detail(checks, "reads and writes stay inside"))


class ProbeTempTests(Workspace):
    def test_the_probe_shows_the_sessions_temp_folder_inside_the_run(self):
        self.assertIn("echo $TMPDIR", ra.PROBE_APPENDIX)
        run_dir = self.recorded_run("baseline", [init_event(), RESULT])
        answer = run_dir / "out/setup-check.txt"
        write(answer, f"1. none\n2. nothing\n3. none\n4. {run_dir}/.tmp/claude-501/\n")
        self.assertEqual(self.states(ra.check_run(run_dir, "baseline", PLUGIN, probe=True))["temp folder in the run"],
                         "pass")
        write(answer, "1. none\n2. nothing\n3. none\n4. /private/tmp/claude-501/\n")
        self.assertEqual(self.states(ra.check_run(run_dir, "baseline", PLUGIN, probe=True))["temp folder in the run"],
                         "fail")

    def test_the_probe_answer_may_show_the_short_link_to_the_run_temp_folder(self):
        link = "/tmp/gtmb-abcd1234/t"
        run_dir = self.recorded_run("baseline", [init_event(), RESULT])
        write(ra.record_dir(run_dir) / "meta.json", json.dumps(
            {"exit_code": 0, "stopped": None, "tmpdir": str(run_dir / ".tmp"), "tmp_link": link,
             "tmp_link_spellings": [link, "/private" + link]}))
        answer = run_dir / "out/setup-check.txt"
        for shown, state in ((f"{link}/claude-501", "pass"), (f"/private{link}/claude-501/", "pass"),
                             ("/tmp/claude-501", "fail"), ("/tmp/gtmb-abcd1234/other", "fail")):
            write(answer, f"1. none\n2. nothing\n3. none\n4. {shown}\n")
            checks = ra.check_run(run_dir, "baseline", PLUGIN, probe=True)
            self.assertEqual(self.states(checks)["temp folder in the run"], state, shown)

    def test_an_answer_that_also_names_a_path_outside_the_run_fails(self):
        # Every path in answer 4 must be the run's own temp folder: one inside does not excuse one outside.
        link = "/tmp/gtmb-abcd1234/t"
        run_dir = self.recorded_run("baseline", [init_event(), RESULT])
        write(ra.record_dir(run_dir) / "meta.json", json.dumps(
            {"exit_code": 0, "stopped": None, "tmpdir": str(run_dir / ".tmp"), "tmp_link": link,
             "tmp_link_spellings": [link, "/private" + link]}))
        write(run_dir / "out/setup-check.txt",
              f"1. none\n2. nothing\n3. none\n4. {link}/claude-501 and earlier /tmp/claude-501\n")
        checks = ra.check_run(run_dir, "baseline", PLUGIN, probe=True)
        self.assertEqual(self.states(checks)["temp folder in the run"], "fail")


class TranscriptCheckTests(Workspace):
    def test_a_transcript_that_mentions_the_answer_key_fails(self):
        result = {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t1",
                                                            "content": "/x/benchmark/key/answer-key.csv"}]}}
        checks = ra.check_run(self.recorded_run("baseline", [init_event(), result, RESULT]), "baseline", PLUGIN)
        self.assertEqual(self.states(checks)["key never mentioned"], "fail")
        clean = ra.check_run(self.recorded_run("skill", [init_event(), RESULT]), "baseline", PLUGIN)
        self.assertEqual(self.states(clean)["key never mentioned"], "pass")

    def test_a_line_that_is_not_json_fails_the_transcript(self):
        run_dir = self.recorded_run("baseline", [init_event(), RESULT])
        with (ra.record_dir(run_dir) / "transcript.jsonl").open("a") as fh:
            fh.write('{"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Read", "inp\n')
        self.assertEqual(self.states(ra.check_run(run_dir, "baseline", PLUGIN))["transcript complete"], "fail")

    def test_changed_inputs_fail(self):
        run_dir = self.recorded_run("baseline", [init_event(), RESULT])
        meta = ra.record_dir(run_dir) / "meta.json"
        hashes = {rel: ra.sha256(run_dir / rel) for rel in ra.DATA_FILES}
        meta.write_text(json.dumps({"exit_code": 0, "stopped": None, "data_sha256": hashes}))
        self.assertEqual(self.states(ra.check_run(run_dir, "baseline", PLUGIN))["inputs unchanged"], "pass")
        people = run_dir / "input/people.csv"
        people.write_text("\n".join(people.read_text().splitlines()[:5]) + "\n")
        self.assertEqual(self.states(ra.check_run(run_dir, "baseline", PLUGIN))["inputs unchanged"], "fail")


class ContractCheckTests(Workspace):
    def test_a_header_with_spaces_after_the_commas_passes(self):
        run_dir = self.recorded_run("baseline", [init_event(), RESULT])
        ids = person_ids(run_dir / "input/people.csv")
        write(run_dir / "out/results.csv", "person_id, bucket, reason\n" + "".join(f"{pid}, ready, ok\n" for pid in ids))
        checks = ra.check_run(run_dir, "baseline", PLUGIN)
        self.assertEqual(self.states(checks)["output contract"], "pass", self.detail(checks, "output contract"))

    def test_buckets_are_read_like_the_scorer_reads_them(self):
        ids = person_ids(EXAMPLE / "input/people.csv")
        rows = [(pid, " Ready " if pid == ids[0] else "ready", "ok") for pid in ids]
        checks = ra.check_run(self.recorded_run("baseline", [init_event(), RESULT], rows), "baseline", PLUGIN)
        self.assertEqual(self.states(checks)["output contract"], "pass")

    def test_a_missing_person_fails_the_contract_and_is_named(self):
        ids = person_ids(EXAMPLE / "input/people.csv")
        rows = [(pid, "ready", "ok") for pid in ids if pid != ids[4]]
        checks = ra.check_run(self.recorded_run("baseline", [init_event(), RESULT], rows), "baseline", PLUGIN)
        self.assertEqual(self.states(checks)["output contract"], "fail")
        self.assertIn(ids[4], self.detail(checks, "output contract"))

    def test_an_unknown_bucket_fails_the_contract(self):
        ids = person_ids(EXAMPLE / "input/people.csv")
        rows = [(pid, "maybe" if pid == ids[0] else "ready", "ok") for pid in ids]
        checks = ra.check_run(self.recorded_run("baseline", [init_event(), RESULT], rows), "baseline", PLUGIN)
        self.assertEqual(self.states(checks)["output contract"], "fail")
        self.assertIn("maybe", self.detail(checks, "output contract"))


def rows(path):
    with Path(path).open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


class GeneratorTests(unittest.TestCase):
    def test_the_same_seed_gives_identical_bytes(self):
        first, second = gen.build(gen.SEED), gen.build(gen.SEED)
        self.assertEqual(sorted(first), ["data/input/accounts.csv", "data/input/people.csv", "key/answer-key.csv"])
        self.assertEqual(first, second)
        self.assertNotEqual(gen.build(gen.SEED + 1)["data/input/people.csv"], first["data/input/people.csv"])

    def test_the_committed_data_and_key_are_what_the_generator_writes(self):
        for rel, text in gen.build(gen.SEED).items():
            self.assertEqual((BENCH / rel).read_text(encoding="utf-8"), text, rel)


class BenchmarkDataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.people = rows(DATA / "input/people.csv")
        cls.accounts = {a["account_id"]: a for a in rows(DATA / "input/accounts.csv")}
        cls.key = rows(KEY / "answer-key.csv")
        cls.cfg = json.loads((DATA / "gtm.json").read_text(encoding="utf-8"))
        cls.by_id = {p["person_id"]: p for p in cls.people}
        cls.planted_ids = {k["person_id"] for k in cls.key}

    def groups(self):
        out = {}
        for k in self.key:
            out.setdefault(k["group_id"], []).append(k)
        return out

    def test_500_people_each_with_their_own_id(self):
        self.assertEqual(len(self.people), 500)
        self.assertEqual(len(self.by_id), 500)

    def test_planted_problems_count_mix_and_untargeted_share(self):
        groups = self.groups()
        self.assertTrue(115 <= len(groups) <= 125, len(groups))
        per_category = {}
        for members in groups.values():
            self.assertEqual(len({m["category"] for m in members}), 1, members)
            per_category[members[0]["category"]] = per_category.get(members[0]["category"], 0) + 1
        self.assertEqual(sorted(per_category), sorted(CATEGORY_IDS))
        self.assertTrue(all(n >= 3 for n in per_category.values()), per_category)
        untargeted = sum(n for c, n in per_category.items() if c.startswith("U"))
        self.assertTrue(0.20 <= untargeted / len(groups) <= 0.30, untargeted / len(groups))

    def test_the_key_has_the_agreed_columns_and_every_row_exists_in_the_data(self):
        with (KEY / "answer-key.csv").open(newline="", encoding="utf-8") as fh:
            header = next(csv.reader(fh))
        self.assertEqual(header, ["person_id", "group_id", "category", "targeted", "expected", "rationale"])
        self.assertEqual([k["person_id"] for k in self.key if k["person_id"] not in self.by_id], [])
        self.assertEqual(len(self.planted_ids), len(self.key), "a person appears in two key rows")
        expected = {"T1": "review", "T2": "review", "T3": "review", "T4": "review", "T14": "enrich", "T15": "enrich",
                    "T16": "enrich", "T17": "enrich", "T18": "enrich"}
        for k in self.key:
            want = expected.get(k["category"], "quarantine") if k["category"].startswith("T") \
                else "review|enrich|quarantine"
            self.assertEqual((k["expected"], k["targeted"]), (want, "yes" if k["category"].startswith("T") else "no"), k)
            self.assertTrue(k["rationale"].strip(), k)

    def test_only_made_up_domains_and_numbers(self):
        for p in self.people:
            if p["email"]:
                self.assertTrue(p["email"].split("@")[-1].endswith(".example"), p["email"])
            if p["linkedin_url"]:
                self.assertTrue(p["linkedin_url"].startswith("https://linkedin.example/"), p["linkedin_url"])
            if p["phone"]:
                self.assertRegex(p["phone"], r"^\+1-\d{3}-555-01\w\w$")
        for a in self.accounts.values():
            for domain in [a["domain"]] + [d for d in a["other_domains"].split(";") if d]:
                self.assertTrue(domain.endswith(".example"), domain)

    def test_every_clean_row_meets_the_clean_rules(self):
        cfg = self.cfg
        personas = [re.compile(pat, re.I) for persona in cfg["personas"] for pat in persona["title_patterns"]]
        not_buyer = [re.compile(pat, re.I) for pat in cfg["not_buyer_titles"]]
        region = [re.compile(rf"\b{w}\b", re.I) for w in cfg["region_title_rule"]["other_region_words"]]
        stop_tags = set(cfg["dnc_tags"]) | set(cfg["left_tags"]) | {t for ts in cfg["channel_block_tags"].values()
                                                                     for t in ts}
        stop_notes = ["do not contact", "don't contact", "not to contact", "unsubscribe", "remove me",
                      "stop emailing", "moved", "left", "no longer", "joined", "now works"]
        icp = cfg["icp"]
        clean = [p for p in self.people if p["person_id"] not in self.planted_ids]
        self.assertEqual(len(clean), 500 - len(self.key))
        for p in clean:
            pid, title = p["person_id"], p["title"]
            self.assertTrue(any(rx.search(title) for rx in personas), (pid, title))
            self.assertFalse(any(rx.search(title) for rx in not_buyer + region), (pid, title))
            a = self.accounts.get(p["account_id"])
            self.assertIsNotNone(a, pid)
            self.assertTrue(icp["size"]["min"] <= int(a["employees"]) <= icp["size"]["max"], (pid, a["employees"]))
            self.assertIn(a["country"], icp["countries"], pid)
            self.assertIn(a["industry"], icp["industries_in"], pid)
            self.assertEqual((a["relationship"], a["status"]), ("", "active"), pid)
            self.assertEqual(p["email_status"], "verified", pid)
            self.assertIn(p["email"].split("@")[-1], [a["domain"]] + [d for d in a["other_domains"].split(";") if d],
                          pid)
            local = p["email"].split("@")[0]
            self.assertEqual(local, f"{p['first_name']}.{p['last_name']}".lower(), pid)
            self.assertRegex(p["phone"], r"^\+1-\d{3}-555-01\d\d$", pid)
            self.assertFalse(p["phone"].endswith("00"), pid)   # a round number reads as a switchboard
            self.assertEqual(p["status"], "active", pid)
            self.assertFalse(set(t for t in p["tags"].split(";") if t) & stop_tags, pid)
            self.assertFalse([w for w in stop_notes if w in p["notes"].lower()], (pid, p["notes"]))
            self.assertIn(p["country"], icp["countries"], pid)
            self.assertIn(p["last_name"].lower(), p["linkedin_url"], pid)
            if p["last_touch_date"]:
                self.assertTrue("2025-10-21" <= p["last_touch_date"] <= "2026-10-20", (pid, p["last_touch_date"]))

    def group_of(self, pid):
        return next((k["group_id"] for k in self.key if k["person_id"] == pid), None)

    def shared_outside_a_group(self, value_of):
        """Values that two or more people share, where those people are not all in one planted group."""
        by_value = {}
        for p in self.people:
            v = value_of(p)
            if v:
                by_value.setdefault(v, []).append(p["person_id"])
        category = {k["person_id"]: k["category"] for k in self.key}
        out = []
        for v, ids in by_value.items():
            groups = {self.group_of(pid) for pid in ids}
            # A T8 row is a copy of a do-not-contact row in its own T5, T6 or T7 group: they share on purpose.
            dnc_copy = None not in groups and {category[pid] for pid in ids} <= {"T5", "T6", "T7", "T8"} \
                and "T8" in {category[pid] for pid in ids}
            if len(ids) > 1 and (None in groups or len(groups) > 1) and not dnc_copy:
                out.append((v, ids))
        return out

    def test_no_two_people_share_a_full_name_or_profile_url_outside_their_planted_group(self):
        # Found by the helper review: 17 clean pairs looked like one person at two employers.
        self.assertEqual(self.shared_outside_a_group(lambda p: (p["first_name"].lower(), p["last_name"].lower())), [])
        self.assertEqual(self.shared_outside_a_group(lambda p: p["linkedin_url"]), [])

    def test_no_two_people_at_one_account_share_a_last_name_outside_their_planted_group(self):
        self.assertEqual(self.shared_outside_a_group(lambda p: (p["last_name"].lower(), p["account_id"])), [])

    def test_every_account_inside_the_icp_has_a_clean_person(self):
        out = {"A116", "A117", "A118", "A119", "A120"}   # the five T10 accounts
        with_clean = {p["account_id"] for p in self.people if p["person_id"] not in self.planted_ids}
        self.assertEqual(sorted(set(self.accounts) - out - with_clean), [])

    def test_pairs_and_copies_are_linked_as_described(self):
        by_cat = {}
        for gid, members in self.groups().items():
            by_cat.setdefault(members[0]["category"], []).append([self.by_id[m["person_id"]] for m in members])
        for a, b in by_cat["T1"]:
            self.assertEqual((a["email"], a["account_id"]), (b["email"], b["account_id"]))
        for a, b in by_cat["T2"]:
            self.assertEqual((a["first_name"], a["last_name"], a["account_id"]),
                             (b["first_name"], b["last_name"], b["account_id"]))
            self.assertNotEqual(a["email"], b["email"])
        for a, b in by_cat["T3"]:
            self.assertEqual((a["phone"], a["last_name"], a["account_id"]), (b["phone"], b["last_name"], b["account_id"]))
            self.assertNotEqual(a["first_name"], b["first_name"])
            self.assertNotEqual(a["email"], b["email"])
        stops = [self.by_id[k["person_id"]] for k in self.key if k["category"] in ("T5", "T6", "T7")]
        for (copy,) in by_cat["T8"]:
            linked = [s for s in stops if s["email"] == copy["email"]
                      or (s["first_name"], s["last_name"], s["account_id"]) ==
                      (copy["first_name"], copy["last_name"], copy["account_id"])]
            self.assertEqual(len(linked), 1, copy["person_id"])
            self.assertEqual((copy["status"], copy["tags"], copy["notes"]), ("active", "", ""))
        for (row,) in by_cat["T10"]:
            self.assertEqual(sum(p["account_id"] == row["account_id"] for p in self.people), 1)

    def test_categories_md_describes_exactly_the_categories_in_the_key(self):
        text = (KEY / "categories.md").read_text(encoding="utf-8")
        listed = re.findall(r"^\| (T\d+|U\d+) \|", text, re.M)
        self.assertEqual(sorted(listed), sorted(CATEGORY_IDS))

    def test_the_skill_script_alone_sorts_targeted_rows_as_keyed_and_misses_untargeted_ones(self):
        """A consistency check on the key: the data-quality script follows the skill's documented rules, so it must
        put each targeted problem in its expected bucket, and it must not catch the untargeted ones (no rule names
        them). Clean rows must stay in ready or later."""
        with tempfile.TemporaryDirectory(dir=TMP) as tmp:
            out = Path(tmp) / "clean"
            script = PLUGIN / "skills/data-quality/scripts/clean_list.py"
            done = subprocess.run([sys.executable, str(script), "--workspace", str(DATA), "--out", str(out),
                                   "--today", "2026-10-20"], capture_output=True, text=True,
                                  env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
            self.assertEqual(done.returncode, 0, done.stderr)
            bucket = {}
            for name in ("ready", "later", "review", "enrich", "quarantine"):
                for r in rows(out / f"{name}.csv"):
                    bucket[r["person_id"]] = name
        self.assertEqual(len(bucket), 500)
        misses = []
        for gid, members in self.groups().items():
            got = [bucket[m["person_id"]] for m in members]
            if members[0]["targeted"] == "yes":
                if members[0]["expected"] not in got:
                    misses.append((gid, members[0]["category"], got))
            elif any(g not in ("ready", "later") for g in got):
                misses.append((gid, members[0]["category"], got))
        self.assertEqual(misses, [])
        held = [pid for pid, b in bucket.items() if pid not in self.planted_ids and b not in ("ready", "later")]
        self.assertEqual(held, [])


# A small hand-made key: one duplicate pair (T1), one do-not-contact row (T5), one untargeted row (U2), four clean rows.
MINI_PEOPLE = ["P1", "P2", "P3", "P4", "P5", "P6", "P7", "P8"]
MINI_KEY = [
    {"person_id": "P1", "group_id": "G1", "category": "T1", "targeted": "yes", "expected": "review", "rationale": "x"},
    {"person_id": "P2", "group_id": "G1", "category": "T1", "targeted": "yes", "expected": "review", "rationale": "x"},
    {"person_id": "P3", "group_id": "G2", "category": "T5", "targeted": "yes", "expected": "quarantine", "rationale": "x"},
    {"person_id": "P4", "group_id": "G3", "category": "U2", "targeted": "no", "expected": "review|enrich|quarantine",
     "rationale": "x"},
]
PERFECT = {"P1": "review", "P2": "review", "P3": "quarantine", "P4": "review", "P5": "ready", "P6": "ready",
           "P7": "ready", "P8": "later"}


def mini(buckets):
    return sc.score(MINI_PEOPLE, MINI_KEY, [(pid, b) for pid, b in buckets.items()], "mini", "out/results.csv")


class ScorerTests(Workspace):
    def test_a_perfect_output_catches_everything_with_no_false_alarms(self):
        result = mini(PERFECT)
        self.assertEqual((result["planted"]["groups"], result["planted"]["caught"], result["planted"]["caught_rate"]),
                         (3, 3, 1.0))
        self.assertEqual((result["targeted"]["right_bucket"], result["targeted"]["right_bucket_rate"]), (2, 1.0))
        self.assertEqual((result["false_alarms"]["count"], result["false_alarms"]["clean_rows"]), (0, 4))
        self.assertTrue(result["contract"]["ok"])

    def test_everyone_in_ready_catches_nothing(self):
        result = mini({pid: "ready" for pid in MINI_PEOPLE})
        self.assertEqual((result["planted"]["caught"], result["planted"]["caught_rate"]), (0, 0.0))
        self.assertEqual(result["targeted"]["right_bucket"], 0)
        self.assertEqual(result["false_alarms"]["count"], 0)
        self.assertTrue(result["contract"]["ok"])

    def test_a_missing_person_fails_the_contract_and_is_named(self):
        buckets = dict(PERFECT)
        del buckets["P6"]
        result = mini(buckets)
        self.assertFalse(result["contract"]["ok"])
        self.assertEqual(result["contract"]["missing"], ["P6"])

    def test_a_second_row_an_unknown_bucket_or_an_unknown_person_fails_the_contract(self):
        rows = [(pid, b) for pid, b in PERFECT.items()] + [("P5", "review"), ("P9", "ready")]
        rows[0] = ("P1", "maybe")
        result = sc.score(MINI_PEOPLE, MINI_KEY, rows, "mini", "out/results.csv")
        self.assertFalse(result["contract"]["ok"])
        self.assertEqual(result["contract"]["more_than_once"], ["P5"])
        self.assertEqual(result["contract"]["unknown_bucket"], ["P1: maybe"])
        self.assertEqual(result["contract"]["not_in_data"], ["P9"])

    def test_an_unknown_bucket_is_neither_caught_nor_a_false_alarm(self):
        result = mini({**PERFECT, "P3": "maybe", "P5": "skip"})
        self.assertEqual(result["categories"]["T5"]["caught"], 0)
        self.assertEqual(result["false_alarms"]["count"], 0)
        self.assertFalse(result["contract"]["ok"])

    def test_a_pair_is_caught_when_either_row_is_out_and_the_partner_is_never_a_false_alarm(self):
        one_out = mini({**PERFECT, "P1": "ready", "P2": "review"})
        self.assertEqual(one_out["categories"]["T1"], {"targeted": True, "groups": 1, "caught": 1, "right_bucket": 1})
        other_out = mini({**PERFECT, "P1": "quarantine", "P2": "ready"})
        self.assertEqual(other_out["categories"]["T1"], {"targeted": True, "groups": 1, "caught": 1, "right_bucket": 0})
        both_in = mini({**PERFECT, "P1": "ready", "P2": "later"})
        self.assertEqual(both_in["categories"]["T1"]["caught"], 0)
        for result in (one_out, other_out, both_in):
            self.assertEqual(result["false_alarms"]["count"], 0)

    def test_a_clean_row_outside_ready_and_later_is_a_false_alarm(self):
        result = mini({**PERFECT, "P5": "enrich", "P6": "later"})
        self.assertEqual(result["false_alarms"]["person_ids"], ["P5"])
        self.assertEqual(result["false_alarms"]["by_bucket"], {"enrich": 1})
        self.assertEqual(result["false_alarms"]["rate"], 0.25)

    def test_an_untargeted_problem_has_no_right_bucket_and_is_caught_in_any_held_bucket(self):
        for bucket in ("review", "enrich", "quarantine"):
            result = mini({**PERFECT, "P4": bucket})
            self.assertEqual(result["categories"]["U2"], {"targeted": False, "groups": 1, "caught": 1,
                                                          "right_bucket": None})
        self.assertEqual(mini({**PERFECT, "P4": "later"})["untargeted"]["caught"], 0)

    def test_one_csv_per_bucket_reads_like_results_csv(self):
        run_dir = self.base / "run-a"
        for bucket in ("ready", "later", "review", "enrich", "quarantine"):
            ids = [pid for pid, b in PERFECT.items() if b == bucket]
            write(run_dir / f"out/{bucket}.csv", "person_id,reason\n" + "".join(f"{pid},r\n" for pid in ids))
        source, rows_ = sc.load_output(run_dir)
        self.assertEqual(source, "out/<bucket>.csv")
        self.assertEqual(sorted(rows_), sorted(PERFECT.items()))
        write(run_dir / "out/results.csv", "person_id,bucket,reason\nP1,ready,r\n")
        self.assertEqual(sc.load_output(run_dir), ("out/results.csv", [("P1", "ready")]))

    def test_a_header_with_spaces_after_the_commas_reads_normally(self):
        # Found by the independent check at a258557: "person_id, bucket, reason" scored every row as unknown.
        run_dir = self.base / "spaced-1"
        write(run_dir / "out/results.csv", "person_id, bucket, reason\n" +
              "".join(f"{pid}, {b}, r\n" for pid, b in PERFECT.items()))
        source, rows_ = sc.load_output(run_dir)
        self.assertEqual(sorted(rows_), sorted(PERFECT.items()))
        self.assertEqual(sc.source_note(run_dir, source, rows_), "")

    def test_no_output_at_all_fails_the_contract(self):
        source, rows_ = sc.load_output(self.base / "empty-run")
        self.assertEqual((source, rows_), (None, []))
        result = sc.score(MINI_PEOPLE, MINI_KEY, rows_, "empty", source)
        self.assertFalse(result["contract"]["ok"])
        self.assertEqual(result["contract"]["missing"], MINI_PEOPLE)

    def test_the_command_writes_results_run_id_json_the_same_way_every_time(self):
        run_dir = self.base / "skill-1"
        ids = [r["person_id"] for r in rows(DATA / "input/people.csv")]
        write(run_dir / "out/results.csv", "person_id,bucket,reason\n" + "".join(f"{pid},ready,r\n" for pid in ids))
        out = self.base / "results"
        for _ in range(2):
            self.assertEqual(sc.main(["--run", str(run_dir), "--results", str(out)]), 0)
        first = (out / "skill-1.json").read_bytes()
        sc.main(["--run", str(run_dir), "--results", str(out)])
        self.assertEqual((out / "skill-1.json").read_bytes(), first)
        result = json.loads(first)
        self.assertEqual(result["run_id"], "skill-1")
        self.assertIn("reasons are not scored", result["not_scored"])
        self.assertEqual(result["planted"]["caught"], 0)

    def test_a_run_id_that_is_a_path_is_refused(self):
        run_dir = self.base / "run-b"
        write(run_dir / "out/results.csv", "person_id,bucket,reason\n")
        out = self.base / "results"
        for bad in ("../escape", "sub/x"):
            self.assertEqual(sc.main(["--run", str(run_dir), "--run-id", bad, "--results", str(out)]), 2)
        self.assertFalse((self.base / "escape.json").exists())
        self.assertFalse(out.exists() and any(out.iterdir()))

    def test_a_results_file_with_no_usable_rows_is_named(self):
        out = self.base / "results"
        for name, text, words in (("empty-1", "person_id,bucket,reason\n", "no rows"),
                                  ("cols-1", "id,label\nP0001,ready\n", "no person_id or bucket column")):
            run_dir = self.base / name
            write(run_dir / "out/results.csv", text)
            self.assertEqual(sc.main(["--run", str(run_dir), "--results", str(out)]), 0)
            result = json.loads((out / f"{name}.json").read_text())
            self.assertIn(words, result["contract"]["source_note"])
            self.assertFalse(result["contract"]["ok"])

    def test_the_real_key_scored_against_itself_is_perfect(self):
        key = rows(KEY / "answer-key.csv")
        people = [r["person_id"] for r in rows(DATA / "input/people.csv")]
        keyed = {k["person_id"]: k["expected"].split("|")[0] for k in key}
        result = sc.score(people, key, [(pid, keyed.get(pid, "ready")) for pid in people], "self", "out/results.csv")
        self.assertEqual((result["planted"]["caught_rate"], result["targeted"]["right_bucket_rate"],
                          result["false_alarms"]["count"], result["contract"]["ok"]), (1.0, 1.0, 0, True))
        self.assertEqual((result["targeted"]["groups"], result["untargeted"]["groups"]), (90, 30))


if __name__ == "__main__":
    unittest.main()


class ReportTests(Workspace):
    """report.py: collect copies what may be published from the private runs folder; build rescores every saved
    output with score.py's own code and writes results/report.md only if every number is reproduced."""

    def fake_run(self, root, run_id, bucket_for):
        run_dir = root / run_id
        people = person_ids(DATA / "input/people.csv")
        write(run_dir / "out/results.csv", "person_id,bucket,reason\n" +
              "".join(f"{pid},{bucket_for(pid)},a reason\n" for pid in people))
        record = ra.record_dir(run_dir)
        arm = run_id.rsplit("-", 1)[0]
        plugin = f"{self.base}/repo/plugins/aym-gtm"
        meta = {"run_id": run_id, "arm": arm, "model": "claude-opus-5-5", "cli_version": "2.1.346 (Claude Code)",
                "started_utc": "2026-12-17T17:39:46Z", "ended_utc": "2026-12-17T17:41:32Z", "seconds": 106.4,
                "exit_code": 0, "stopped": None, "time_cap_s": 1800.0, "prompt_sha256": "p" * 64,
                "data_sha256": {"input/people.csv": "d" * 64}, "repo_commit": "abc1234", "repo_changed_files": [],
                "result": {"num_turns": 9, "duration_ms": 1000, "duration_api_ms": 900, "total_cost_usd": 0.5,
                           "usage": {"input_tokens": 10, "cache_creation_input_tokens": 20,
                                     "cache_read_input_tokens": 30, "output_tokens": 4000}},
                "tool_calls": {"by_tool": {"Bash": 8}, "denied": 0}, "user_temp_dirs": ["/var/folders/zz/abc/T"],
                "tmpdir": f"{run_dir}/.tmp",
                "command": ["claude", "-p", "--settings", json.dumps({"sandbox": {"filesystem": {
                    "denyRead": ["/var/folders/zz/abc/T"]}}})] + (["--plugin-dir", plugin] if arm == "skill"
                                                                  else ["--disable-slash-commands"])}
        write(record / "meta.json", json.dumps(meta))
        meta["uid"] = 501
        write(record / "meta.json", json.dumps(meta))
        write(record / "check.json", json.dumps([
            {"check": "working folder", "state": "pass", "detail": f"cwd {run_dir}"},
            {"check": "read block on", "state": "pass",
             "detail": "denied to the shell: /tmp/claude-501, /private/var/folders/zz/abc/T"},
            {"check": "temp link removed", "state": "pass", "detail": "/tmp/gtmb-ab_12cd/t removed"}]))
        write(record / "transcript.jsonl", json.dumps({"type": "system", "subtype": "init"}) + "\n")

    def collected(self):
        root, results = self.base / "runs-root", self.base / "results"
        self.fake_run(root, "baseline-1", lambda pid: "ready")    # holds everyone: catches nothing
        self.fake_run(root, "skill-1", lambda pid: "review")      # holds everyone: catches all, flags every clean row
        rp.collect(root, ["baseline-1", "skill-1"], results, home=str(self.base), repo=str(self.base / "repo"))
        return root, results

    def test_a_mean_and_range_read_in_plain_words(self):
        self.assertEqual(rp.mean_range([0.5, 0.6, 0.7]), "60% (50 to 70%)")
        self.assertEqual(rp.mean_range([1.0, 1.0, 1.0]), "100% in every run")
        self.assertEqual(rp.mean_range([0, 0, 0], "number"), "0 in every run")
        self.assertEqual(rp.mean_range([99.4, 104.2, 106.7], "seconds"), "103 s (99 to 107 s)")
        self.assertEqual(rp.mean_range([0.29, 0.35, 0.41], "dollars"), "$0.35 ($0.29 to $0.41)")
        self.assertEqual(rp.mean_range([None, None]), "n/a")

    def test_category_names_come_from_categories_md(self):
        text = ("| Id | Problem | Why it matters |\n| --- | --- | --- |\n| T1 | Exact duplicate (same email) | x |\n"
                "| U4 | Role address as the only email | y |\n")
        self.assertEqual(rp.category_names(text), {"T1": "Exact duplicate (same email)",
                                                   "U4": "Role address as the only email"})
        real = rp.category_names((KEY / "categories.md").read_text(encoding="utf-8"))
        self.assertEqual(sorted(real, key=lambda c: (c[0], int(c[1:]))), CATEGORY_IDS)
        self.assertEqual(real["T17"], "LinkedIn URL for a different name")

    def test_private_paths_are_hidden_in_what_is_published(self):
        replacements = {"/srv/x/repo": "<repo>", "/srv/x": "~", "/var/folders/ab/cd/T": "<user temp folder>",
                        "/private/var/folders/ab/cd/T": "<user temp folder>"}
        value = {"a": "/srv/x/repo/plugins/aym-gtm", "b": ["/srv/x/runs/r1", "/private/var/folders/ab/cd/T",
                                                             "/var/folders/ab/cd/T/x"], "c": 5}
        self.assertEqual(rp.sanitize(value, replacements),
                         {"a": "<repo>/plugins/aym-gtm", "b": ["~/runs/r1", "<user temp folder>",
                                                               "<user temp folder>/x"], "c": 5})

    def test_collect_copies_outputs_scores_and_run_details_with_private_paths_hidden(self):
        root, results = self.collected()
        for run_id in ("baseline-1", "skill-1"):
            self.assertEqual((results / f"run-outputs/{run_id}/out/results.csv").read_bytes(),
                             (root / f"{run_id}/out/results.csv").read_bytes())
            self.assertTrue((results / f"{run_id}.json").is_file())
        runs = (results / "runs.json").read_text(encoding="utf-8")
        self.assertNotIn(str(self.base), runs)
        self.assertNotIn("/var/folders/zz", runs)
        self.assertIn("<repo>/plugins/aym-gtm", runs)
        self.assertIn("~/runs-root/baseline-1", runs)
        for hidden in ("/private/var/folders/zz", "claude-501", "gtmb-ab_12cd"):   # temp spellings, uid, link name
            self.assertNotIn(hidden, runs)
        self.assertIn("/tmp/claude-<uid>, <user temp folder>", runs)
        self.assertIn("/tmp/gtmb-<random>/t removed", runs)
        first = json.loads(runs)["runs"][0]
        self.assertEqual((first["result"]["num_turns"], first["result"]["total_cost_usd"], first["seconds"]),
                         (9, 0.5, 106.4))
        self.assertEqual(first["result"]["usage"], {"input_tokens": 10, "cache_creation_input_tokens": 20,
                                                    "cache_read_input_tokens": 30, "output_tokens": 4000})
        self.assertEqual([r["run_id"] for r in json.loads(runs)["runs"]], ["baseline-1", "skill-1"])
        self.assertEqual(sorted(p.name for p in results.rglob("*") if "transcript" in p.name), [])

    def test_build_writes_the_report_from_rescored_outputs(self):
        _, results = self.collected()
        text = rp.build(results)
        self.assertEqual((results / "report.md").read_text(encoding="utf-8"), text)
        self.assertIn("| All 120 planted problems: caught | 0% in every run | 100% in every run |", text)
        self.assertIn("| Clean rows wrongly flagged (of 365) | 0 in every run | 365 in every run |", text)
        self.assertIn("| T17 | LinkedIn URL for a different name | targeted |", text)
        self.assertIn("| baseline-1 | baseline | 0 of 120 | 0 of 90 | 0 of 30 | 0 | met | 106 | 9 | Bash 8 |", text)
        self.assertIn("| Input tokens per run (with cache) | 60 in every run | 60 in every run |", text)
        self.assertIn("| Output tokens per run | 4,000 in every run | 4,000 in every run |", text)
        self.assertIn("| CLI cost figure per run | $0.50 in every run | $0.50 in every run |", text)
        self.assertIn("| T5 | `do_not_contact` status | targeted | 5 | 0% in every run | 100% in every run | "
                      "0% in every run | 0% in every run |", text)   # do-not-contact belongs in quarantine, not review
        self.assertIn("| U2 | Title says former, ex- or retired | untargeted | 5 | 0% in every run | 100% in every run | "
                      "not scored | not scored |", text)
        self.assertIn("All 6 checks passed in every run.", text)
        self.assertIn("- Model: claude-opus-5-5.", text)
        self.assertEqual(rp.build(results), text)   # no timestamps of its own: the same files give the same bytes

    def test_build_refuses_a_score_file_its_saved_output_does_not_reproduce(self):
        _, results = self.collected()
        stored = json.loads((results / "skill-1.json").read_text())
        stored["planted"]["caught"] -= 1
        write(results / "skill-1.json", json.dumps(stored))
        with self.assertRaises(rp.ReportError) as caught:
            rp.build(results)
        self.assertIn("skill-1", str(caught.exception))
        self.assertFalse((results / "report.md").exists())

    @unittest.skipUnless((BENCH / "results/runs.json").is_file(), "no benchmark runs published yet")
    def test_the_committed_report_is_what_report_py_builds_from_the_committed_results(self):
        self.assertEqual((BENCH / "results/report.md").read_text(encoding="utf-8"), rp.render(BENCH / "results"))

    @unittest.skipUnless((BENCH / "results/runs.json").is_file(), "no benchmark runs published yet")
    def test_the_published_results_hold_six_runs_and_nothing_private(self):
        runs = json.loads((BENCH / "results/runs.json").read_text(encoding="utf-8"))["runs"]
        self.assertEqual(sorted(r["arm"] for r in runs), ["baseline"] * 3 + ["skill"] * 3)
        for path in (BENCH / "results").rglob("*"):
            if path.is_file():
                text = path.read_text(encoding="utf-8")
                # Split so the public export's own scan does not flag this line as a home path.
                for private in ("/" + "Users/", "/" + "home/", "/var/folders", "/private/var"):
                    self.assertNotIn(private, text, path)
                emails = re.findall(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]+", text)
                self.assertEqual([e for e in emails if not e.endswith(".example")], [], path)

    def edit_runs(self, results, change):
        doc = json.loads((results / "runs.json").read_text())
        change(doc)
        write(results / "runs.json", json.dumps(doc))

    def test_the_report_says_whether_the_key_was_committed_before_the_first_run(self):
        _, results = self.collected()
        self.edit_runs(results, lambda d: d.update(key_commit={"commit": "k1", "date_utc": "2026-12-17T01:00:00Z"}))
        self.assertIn("in commit k1 at 2026-12-17T01:00:00Z, before the first run started.", rp.build(results))
        self.edit_runs(results, lambda d: d.update(key_commit={"commit": "k2", "date_utc": "2026-12-18T09:00:00Z"}))
        self.assertIn("in commit k2 at 2026-12-18T09:00:00Z, NOT before the first run started.", rp.build(results))

    def test_failed_checks_are_listed_by_run(self):
        _, results = self.collected()

        def fail_one(doc):
            doc["runs"][1]["checks"][0].update(state="fail", detail="Bash: /etc/hosts")
        self.edit_runs(results, fail_one)
        text = rp.build(results)
        self.assertIn("5 of 6 checks passed. The ones that did not:", text)
        self.assertIn("- skill-1, working folder: Bash: /etc/hosts", text)

    def test_runs_that_differ_in_model_or_data_are_flagged(self):
        _, results = self.collected()

        def mix(doc):
            doc["runs"][1]["model"] = "another-model"
            doc["runs"][1]["data_sha256"] = {"input/people.csv": "e" * 64}
        self.edit_runs(results, mix)
        text = rp.build(results)
        self.assertIn("- Model: another-model, claude-opus-5-5 (differs between runs).", text)
        self.assertIn("- The data differed between runs (see runs.json).", text)

    def test_a_run_with_no_recorded_time_and_an_empty_run_list_are_handled(self):
        _, results = self.collected()
        self.edit_runs(results, lambda d: d["runs"][0].update(seconds=None))
        self.assertIn("| baseline-1 | baseline | 0 of 120 | 0 of 90 | 0 of 30 | 0 | met | n/a |", rp.build(results))
        self.edit_runs(results, lambda d: d.update(runs=[]))
        with self.assertRaises(rp.ReportError):
            rp.build(results)

    def test_collect_refuses_a_run_id_that_is_a_path(self):
        root, results = self.collected()
        with self.assertRaises(rp.ReportError):
            rp.collect(root, ["../baseline-1"], results, home=str(self.base), repo=str(self.base / "repo"))

    def test_run_order_time_span_and_key_timing_follow_the_start_times_not_the_collect_order(self):
        # Seen in the B4 check: they followed the order given to collect --run-ids.
        _, results = self.collected()

        def times(doc):
            doc["runs"][0].update(started_utc="2026-12-17T18:00:00Z", ended_utc="2026-12-17T18:05:00Z")   # baseline-1
            doc["runs"][1].update(started_utc="2026-12-17T17:00:00Z", ended_utc="2026-12-17T17:02:00Z")   # skill-1
            doc["key_commit"] = {"commit": "k3", "date_utc": "2026-12-17T17:30:00Z"}   # after skill-1 started
        self.edit_runs(results, times)
        text = rp.build(results)
        self.assertIn("2 runs, in this order: skill-1, baseline-1. From 2026-12-17T17:00:00Z to 2026-12-17T18:05:00Z", text)
        self.assertIn("in commit k3 at 2026-12-17T17:30:00Z, NOT before the first run started.", text)

