"""The connected demo: ten skills in one run on made-up data (demo/run_demo.py, page demo/README.md)."""
import csv
import hashlib
import importlib.util
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# The public repo has demo/ at its root; the private source keeps it under public/gtm-engine/.
SKILLS = ROOT / "plugins/aym-gtm/skills"
DEMO = next(p for p in (ROOT / "demo", ROOT / "public/gtm-engine/demo") if (p / "run_demo.py").is_file())
_base = os.environ.get("AYM_TEST_TMPDIR")
TMP = _base if _base and Path(_base).is_dir() else None

spec = importlib.util.spec_from_file_location("run_demo", DEMO / "run_demo.py")
demo = importlib.util.module_from_spec(spec)
_dont_write = sys.dont_write_bytecode
sys.dont_write_bytecode = True   # importing the runner must not leave demo/__pycache__ behind
spec.loader.exec_module(demo)
sys.dont_write_bytecode = _dont_write


def repo_state():
    """Git's view of every changed, new or ignored file (cache files included), when this is a Git checkout."""
    if not (ROOT / ".git").exists():
        return None
    return subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain", "--ignored", "--untracked-files=all"],
                          capture_output=True, text=True).stdout


def tree_hash(*folders):
    """Every file, cache files included, under the demo and the skills it runs."""
    h = hashlib.sha256()
    for folder in folders:
        for p in sorted(folder.rglob("*")):
            if p.is_file():
                h.update(str(p.relative_to(folder)).encode() + b"\0" + p.read_bytes())
    return h.hexdigest()


def rows(path):
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


class ConnectedRunTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(dir=TMP)
        cls.out = Path(cls.tmp.name) / "run"
        cls.before = (tree_hash(DEMO, SKILLS), repo_state())
        cls.done = subprocess.run([sys.executable, str(DEMO / "run_demo.py"), "--out", str(cls.out)],
                                  capture_output=True, text=True)
        cls.after = (tree_hash(DEMO, SKILLS), repo_state())

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_all_eleven_steps_run_and_every_trap_is_caught(self):
        self.assertEqual(self.done.returncode, 0, self.done.stdout + self.done.stderr)
        steps = re.findall(r"^\s*(\d+)\. ([a-z-]+):", self.done.stdout, re.M)
        self.assertEqual([int(n) for n, _ in steps], list(range(1, 12)))
        self.assertEqual([s for _, s in steps], ["icp-define", "data-quality", "signal-score", "account-book",
                                                 "crm-sync", "account-book", "play-build", "outreach-draft",
                                                 "daily-plan", "funnel-review", "motion-map"])
        self.assertEqual(self.done.stdout.count("\n  yes  "), 5)
        self.assertNotIn("\n  NO ", self.done.stdout)

    def test_each_skill_reads_what_the_step_before_wrote(self):
        for rel in ("icp/accounts-icp.csv", "clean/ready.csv", "verified/book.csv", "input/verified.csv",
                    "signals/scored.csv", "book/people.csv", "sync/to-book.csv", "input/crm-updates.csv",
                    "input/account-updates.csv", "plays/signal-oct/enroll.csv", "plays/signal-oct/funnel.md",
                    "outreach/lint-report.md", "plan/2026-10-23.md", "funnel/report-2026-10-23.md",
                    "motion/checks.md"):
            self.assertTrue((self.out / rel).is_file(), rel)
        # The three clean accounts with a citable signal are in the play, one seat each; nothing else is.
        enrolled = [r for r in rows(self.out / "plays/signal-oct/enroll.csv") if r["approved"] == "yes"]
        self.assertEqual(sorted(r["account_id"] for r in enrolled), ["A01", "A11", "A12"])
        # The sent drafts reached the log, and the day plan works those people.
        sent = {r["person_id"] for r in rows(self.out / "log/activity.csv") if r["activity_id"].startswith("draft-")}
        self.assertEqual(sent, {"p01", "p19", "p22"})

    def test_the_traps_hold_across_the_handoffs(self):
        people = {p["person_id"]: p for p in rows(self.out / "book/people.csv")}
        accounts = {a["account_id"]: a for a in rows(self.out / "book/accounts.csv")}
        scored = {r["account_id"]: r for r in rows(self.out / "signals/scored.csv")}
        # Open deal: playable by signal, made live by the CRM export, kept out of the play.
        self.assertEqual(scored["A08"]["playable"], "yes")
        self.assertEqual(accounts["A08"]["status"], "live_deal")
        # Opt-out: the CRM's unsubscribe reaches the book, and the draft to that person fails the send gate.
        self.assertEqual((people["p02"]["status"], people["p02"]["send_ok"]), ("do_not_contact", "no"))
        crm = {r["person_id"]: r for r in rows(self.out / "input/crm-updates.csv")}
        self.assertEqual(crm["p02"]["status"], "do_not_contact")   # it came through crm-sync's update
        report = (self.out / "outreach/lint-report.md").read_text(encoding="utf-8")
        self.assertRegex(report, r"FAIL\s+d-004 \| Marcus Lindqvist")
        self.assertIn("PASS 3  NEEDS_HUMAN 0  FAIL 1", report)   # the three real drafts pass; only d-004 fails
        marcus = re.search(r"FAIL\s+d-004[^\n]*\n((?:    [^\n]*\n)*)", report).group(1)
        self.assertIn("send_ok is no", marcus)
        self.assertNotIn("p02", {r["person_id"] for r in rows(self.out / "plan/2026-10-23.csv")})
        # Intent only: held with the reason.
        self.assertEqual((scored["A02"]["playable"], scored["A02"]["why_not"]),
                         ("no", "intent only: find a citable reason first"))
        # Verification: Felix's email failed verification, so the book blocks email to him; Priya's passed,
        # so her "risky" status from the list is replaced by the vendor's result.
        self.assertEqual(people["p21"]["send_ok"], "no")
        self.assertIn("invalid", people["p21"]["send_block_reason"])
        self.assertEqual(people["p03"]["email_status"], "verified")
        # Duplicate: two sources, one row.
        dana = [p for p in people.values() if p["email"] == "dana.okafor@northpine-logistics.example"]
        self.assertEqual(len(dana), 1)
        self.assertTrue({"researched", "people"} <= set(dana[0]["source"].split(";")), dana[0]["source"])
        # Open deal: the play drops Maplecrest for the live deal, not for some other reason.
        maple = [r for r in rows(self.out / "plays/signal-oct/enroll.csv") if r["account_id"] == "A08"]
        self.assertTrue(maple and all(r["drop_reason"] == "account status live_deal" for r in maple), maple)

    def test_nothing_is_written_outside_the_output_folder(self):
        self.assertEqual(self.before, self.after)

    def test_a_folder_that_is_not_empty_is_refused(self):
        with tempfile.TemporaryDirectory(dir=TMP) as tmp:
            (Path(tmp) / "keep.txt").write_text("mine")
            done = subprocess.run([sys.executable, str(DEMO / "run_demo.py"), "--out", tmp],
                                  capture_output=True, text=True)
            self.assertEqual(done.returncode, 2)
            self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()), ["keep.txt"])


class PageTests(unittest.TestCase):
    def test_the_page_lists_the_same_steps_as_the_script(self):
        self.assertTrue((DEMO / "README.md").is_file(), "demo/README.md is missing")
        page = (DEMO / "README.md").read_text(encoding="utf-8")
        blocks = re.findall(r"```(?:sh|bash)?\n(.*?)```", page, re.S)
        commands = [line.strip() for b in blocks for line in b.splitlines()
                    if re.match(r"(S=|W=|cp |python3 )", line.strip())]
        self.assertEqual(commands, ["python3 demo/run_demo.py"] + demo.shell_lines())


if __name__ == "__main__":
    unittest.main()
