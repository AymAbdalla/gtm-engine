"""Shared rules across the aym-gtm skills: one ICP-fit rule, one example config.

The probe accounts come from the Oct 22 quality review: a retail account (industry not
on the ICP list), a government account (an excluded industry), a 9,000-person account
(above the 2,000 ceiling) and an account with blank size and industry. The expected
verdicts come from the example ICP in gtm.json, not from the code.
"""
import csv
import importlib.util
import io
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GTM = ROOT / "plugins/aym-gtm/skills"
FIT_SKILLS = ("icp-define", "data-quality", "account-book", "signal-score")
LOG_SKILLS = ("crm-sync", "daily-plan", "funnel-review", "outreach-draft", "play-build")
EXAMPLE_CFG = GTM / "icp-define/assets/example/gtm.json"
# The log layout as written in the plan (docs/gtm-source-methods-plan.md, slice S1): the 14 columns every
# log has, then three optional ones.
BASE_LOG_COLS = ["activity_id", "timestamp", "person_id", "account_id", "channel", "direction", "sequence",
                 "step", "play_id", "angle", "opener", "outcome", "notes", "source"]
FULL_LOG_COLS = BASE_LOG_COLS + ["evidence", "due_date", "meeting_source"]


def load(skill, script):
    spec = importlib.util.spec_from_file_location(f"{skill}_{script}".replace("-", "_"),
                                                  GTM / skill / "scripts" / f"{script}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def quiet(fn, argv):
    with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
        return fn(argv)


ACCOUNT_COLS = ["account_id", "name", "domain", "other_domains", "employees", "industry", "country",
                "tier", "relationship", "status", "owner", "crm_id", "notes"]
PEOPLE_COLS = ["person_id", "account_id", "first_name", "last_name", "title", "email", "email_status",
               "email_score", "phone", "linkedin_url", "country", "timezone", "status", "last_touch_date",
               "sequence", "tags", "notes", "crm_id", "source"]
PROBES = [
    # account_id, name, domain, employees, industry
    ("A1", "Goodco", "goodco.example", "600", "logistics"),
    ("A2", "Retailco", "retailco.example", "600", "retail"),
    ("A3", "Govco", "govco.example", "600", "government"),
    ("A4", "Hugeco", "hugeco.example", "9000", "logistics"),
    ("A5", "Blankco", "blankco.example", "", ""),
]


def write_csv(path, cols, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in rows:
            w.writerow({c: r.get(c, "") for c in cols})


def read_csv(path):
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def probe_workspace(root):
    shutil.copy(EXAMPLE_CFG, root / "gtm.json")
    accounts, people = [], []
    for i, (aid, name, dom, emp, ind) in enumerate(PROBES, 1):
        accounts.append({"account_id": aid, "name": name, "domain": dom, "employees": emp, "industry": ind,
                         "country": "US", "tier": "P1", "status": "active", "owner": "", "crm_id": f"C{aid}"})
        people.append({"person_id": f"P{i}", "account_id": aid, "first_name": f"First{i}",
                       "last_name": f"Last{i}", "title": "CFO", "email": f"f{i}@{dom}",
                       "email_status": "verified", "email_score": "95",
                       "phone": f"+1-312-555-01{10 + i}", "linkedin_url": f"https://linkedin.example/in/first{i}-last{i}",
                       "country": "US", "timezone": "America/Chicago", "status": "active", "crm_id": f"CP{i}",
                       "source": "crm"})
    write_csv(root / "input/accounts.csv", ACCOUNT_COLS, accounts)
    write_csv(root / "input/people.csv", PEOPLE_COLS, people)
    sig_cols = ["signal_id", "account_name", "domain", "type", "event_date", "summary", "source_url",
                "person_name", "person_title"]
    write_csv(root / "signals/raw/2026-10-20/news.csv", sig_cols,
              [{"signal_id": f"S{i}", "account_name": name, "domain": dom, "type": "funding",
                "event_date": "2026-10-10", "summary": f"{name} raised a round",
                "source_url": f"https://news.example/{i}"} for i, (_, name, dom, _, _) in enumerate(PROBES, 1)])


class SharedCopiesTests(unittest.TestCase):
    def test_fit_module_is_identical_in_every_skill(self):
        texts = {s: (GTM / s / "scripts/gtm_fit.py").read_bytes() for s in FIT_SKILLS}
        first = texts["icp-define"]
        for skill, text in texts.items():
            self.assertEqual(text, first, f"{skill}/scripts/gtm_fit.py differs from icp-define's copy")

    def test_log_module_is_identical_in_every_skill(self):
        paths = {s: GTM / s / "scripts/gtm_log.py" for s in LOG_SKILLS}
        for skill, path in paths.items():
            self.assertTrue(path.is_file(), f"{skill}/scripts/gtm_log.py is missing")
        first = paths["daily-plan"].read_bytes()
        for skill, path in paths.items():
            self.assertEqual(path.read_bytes(), first, f"{skill}/scripts/gtm_log.py differs from daily-plan's copy")

    def test_example_config_is_identical_in_every_skill(self):
        copies = sorted(GTM.glob("*/assets/example/gtm.json"))
        self.assertEqual(len(copies), 10)
        first = EXAMPLE_CFG.read_bytes()
        for path in copies:
            self.assertEqual(path.read_bytes(), first, f"{path.relative_to(ROOT)} differs")


class OneFitVerdictTests(unittest.TestCase):
    """The same account gets the same ICP verdict in all four skills."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.ws = Path(cls.tmp.name)
        probe_workspace(cls.ws)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_icp_define_marks_out_and_unknown(self):
        icp = load("icp-define", "icp_check")
        quiet(icp.main, ["--workspace", str(self.ws), "--out", str(self.ws / "icp")])
        got = {r["account_id"]: r["in_icp"] for r in read_csv(self.ws / "icp/accounts-icp.csv")}
        self.assertEqual(got, {"A1": "yes", "A2": "no", "A3": "no", "A4": "no", "A5": "unknown"})

    def test_data_quality_quarantines_out_and_enriches_unknown(self):
        dq = load("data-quality", "clean_list")
        quiet(dq.main, ["--workspace", str(self.ws), "--today", "2026-10-20", "--out", str(self.ws / "clean")])
        bucket = {}
        for name in ("ready", "later", "review", "enrich", "quarantine"):
            for r in read_csv(self.ws / f"clean/{name}.csv"):
                bucket[r["account_id"]] = name
        self.assertEqual(bucket, {"A1": "ready", "A2": "quarantine", "A3": "quarantine",
                                  "A4": "quarantine", "A5": "enrich"})

    def test_account_book_blocks_everyone_outside_or_unknown(self):
        ab = load("account-book", "build_book")
        quiet(ab.main, ["--workspace", str(self.ws), "--today", "2026-10-20", "--out", str(self.ws / "book")])
        send = {r["account_id"]: r["send_ok"] for r in read_csv(self.ws / "book/people.csv")}
        call = {r["account_id"]: r["call_ok"] for r in read_csv(self.ws / "book/people.csv")}
        self.assertEqual(send, {"A1": "yes", "A2": "no", "A3": "no", "A4": "no", "A5": "no"})
        self.assertEqual(call, {"A1": "yes", "A2": "no", "A3": "no", "A4": "no", "A5": "no"})

    def test_signal_score_holds_out_and_unknown(self):
        ss = load("signal-score", "score_signals")
        quiet(ss.main, ["--workspace", str(self.ws), "--today", "2026-10-20", "--out", str(self.ws / "signals/out")])
        rows = {r["account_id"]: r for r in read_csv(self.ws / "signals/out/scored.csv")}
        playable = {aid: r["playable"] for aid, r in rows.items()}
        self.assertEqual(playable, {"A1": "yes", "A2": "no", "A3": "no", "A4": "no", "A5": "no"})
        self.assertIn("excluded industry: government", rows["A3"]["why_not"])
        self.assertIn("enrich", rows["A5"]["why_not"])


class LiveDealChainTests(unittest.TestCase):
    """An open deal in the CRM stops outbound in every downstream skill (Oct 22 review)."""

    def test_open_crm_deal_reaches_book_play_and_plan(self):
        import json
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            shutil.copy(EXAMPLE_CFG, ws / "gtm.json")
            write_csv(ws / "input/accounts.csv", ACCOUNT_COLS, [
                {"account_id": "A1", "name": "Dealco", "domain": "dealco.example", "employees": "600",
                 "industry": "logistics", "country": "US", "tier": "P1", "status": "active", "crm_id": "CA1"}])
            write_csv(ws / "input/people.csv", PEOPLE_COLS, [
                {"person_id": "P1", "account_id": "A1", "first_name": "Ann", "last_name": "Lee", "title": "CFO",
                 "email": "ann@dealco.example", "email_status": "verified", "email_score": "95",
                 "phone": "+1-312-555-0111", "linkedin_url": "https://linkedin.example/in/ann-lee",
                 "country": "US", "timezone": "America/Chicago", "status": "active", "crm_id": "C1",
                 "tags": "past_reply", "notes": "met at a conference", "source": "crm"}])
            seqs = (GTM / "play-build/assets/example/outreach/sequences.json").read_text()
            (ws / "outreach").mkdir()
            (ws / "outreach/sequences.json").write_text(seqs)
            write_csv(ws / "log/activity.csv", ["activity_id", "timestamp", "person_id", "account_id", "channel",
                                                "direction", "sequence", "step", "play_id", "angle", "opener",
                                                "outcome", "notes", "source"], [])
            ab = load("account-book", "build_book")
            quiet(ab.main, ["--workspace", str(ws), "--today", "2026-10-20"])
            self.assertEqual(read_csv(ws / "book/people.csv")[0]["call_ok"], "yes")   # before the deal opens

            write_csv(ws / "input/crm-export/people.csv",
                      ["crm_id", "first_name", "last_name", "title", "email", "status", "account_name", "account_domain"],
                      [{"crm_id": "C1", "first_name": "Ann", "last_name": "Lee", "title": "CFO",
                        "email": "ann@dealco.example", "status": "active", "account_name": "Dealco",
                        "account_domain": "dealco.example"}])
            write_csv(ws / "input/crm-export/opportunities.csv",
                      ["opportunity_id", "account_crm_id", "stage", "is_closed", "owner", "updated_at"],
                      [{"opportunity_id": "O-9", "account_crm_id": "CA1", "stage": "Discovery", "is_closed": "false",
                        "owner": "ae-1"}])
            cs = load("crm-sync", "sync_crm")
            quiet(cs.main, ["--workspace", str(ws), "--today", "2026-10-20"])
            shutil.copy(ws / "sync/to-book-accounts.csv", ws / "input/account-updates.csv")
            quiet(ab.main, ["--workspace", str(ws), "--today", "2026-10-21"])
            acct = read_csv(ws / "book/accounts.csv")[0]
            self.assertEqual((acct["status"], acct["strategy"]), ("live_deal", "live"))

            # A one-account blitz is a sprint and needs an objective (S6b).
            play = {"id": "blitz", "type": "blitz", "accounts": ["A1"], "sequence": "seq-trigger-finance",
                    "start": "2026-10-22", "end": "2026-11-30", "channel": "any", "daily_cap": 3,
                    "objective": "a first meeting with the finance lead"}
            (ws / "plays/blitz").mkdir(parents=True)
            (ws / "plays/blitz/play.json").write_text(json.dumps(play))
            bp = load("play-build", "build_play")
            quiet(bp.main, ["--workspace", str(ws), "--play", str(ws / "plays/blitz/play.json"), "--today", "2026-10-21"])
            rows = read_csv(ws / "plays/blitz/enroll.csv")
            self.assertTrue(rows and all(r["drop_reason"] for r in rows), rows)

            dp = load("daily-plan", "plan_day")
            quiet(dp.main, ["--workspace", str(ws), "--today", "2026-10-21"])
            plan_rows = read_csv(ws / "plan/2026-10-21.csv")
            self.assertEqual([r for r in plan_rows if r.get("person_id") == "P1"], [])


class VerificationReachesTheBookTests(unittest.TestCase):
    """data-quality's verification verdict decides account-book's email gate (connected demo review, Oct 24)."""

    def test_an_invalid_verdict_blocks_email_and_a_valid_one_clears_it(self):
        import json
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            cfg = json.loads(EXAMPLE_CFG.read_text())
            # account-book's own default order puts the researched list first; the CRM's updates go first of all.
            cfg["book"]["sources"] = ["input/crm-updates.csv", "input/researched.csv", "input/verified.csv",
                                      "input/people.csv"]
            (ws / "gtm.json").write_text(json.dumps(cfg))
            write_csv(ws / "input/accounts.csv", ACCOUNT_COLS, [
                {"account_id": "A1", "name": "Goodco", "domain": "goodco.example", "employees": "600",
                 "industry": "logistics", "country": "US", "tier": "P1", "status": "active", "crm_id": "CA1"}])
            base = {"account_id": "A1", "title": "CFO", "email_score": "95", "country": "US",
                    "timezone": "America/Chicago", "status": "active", "source": "crm"}
            write_csv(ws / "input/people.csv", PEOPLE_COLS, [
                dict(base, person_id="P1", first_name="Ann", last_name="Lee", email="ann@goodco.example",
                     email_status="verified", crm_id="C1"),
                dict(base, person_id="P2", first_name="Bo", last_name="Diaz", email="bo@goodco.example",
                     email_status="risky", crm_id="C2")])
            write_csv(ws / "input/verification.csv", ["person_id", "email", "channel", "verdict", "score", "checked_date"], [
                {"person_id": "P1", "email": "ann@goodco.example", "channel": "email", "verdict": "invalid",
                 "score": "20", "checked_date": "2026-10-19"},
                {"person_id": "P2", "email": "bo@goodco.example", "channel": "email", "verdict": "valid",
                 "score": "96", "checked_date": "2026-10-19"}])
            # A researched list that says Ann's email is verified must not beat the vendor's "invalid" (review, Oct 24).
            write_csv(ws / "input/researched.csv", [c for c in PEOPLE_COLS if c not in ("person_id", "crm_id", "source")], [
                dict(base, first_name="Ann", last_name="Lee", email="ann@goodco.example", email_status="verified",
                     email_score="97")])
            vs = load("data-quality", "verify_split")
            quiet(vs.main, ["--list", str(ws / "input/people.csv"), "--verification", str(ws / "input/verification.csv"),
                            "--channel", "email", "--config", str(ws / "gtm.json"), "--out", str(ws / "verified")])
            self.assertTrue((ws / "verified/book.csv").is_file(), "verify_split wrote no book.csv for account-book")
            shutil.copy(ws / "verified/book.csv", ws / "input/verified.csv")
            ab = load("account-book", "build_book")
            quiet(ab.main, ["--workspace", str(ws), "--today", "2026-10-20"])
            book = {r["person_id"]: r for r in read_csv(ws / "book/people.csv")}
            self.assertEqual(book["P1"]["send_ok"], "no")
            self.assertIn("invalid", book["P1"]["send_block_reason"])
            self.assertEqual((book["P2"]["email_status"], book["P2"]["send_ok"]), ("verified", "yes"))
            self.assertEqual(book["P2"]["email_score"], "96")

            # The CRM changes Bo's email: the new address was never checked, so it is not cleared.
            write_csv(ws / "input/crm-updates.csv", ["person_id", "account_id", "crm_id", "email"], [
                {"person_id": "P2", "account_id": "A1", "crm_id": "C2", "email": "bo.diaz@goodco.example"}])
            quiet(ab.main, ["--workspace", str(ws), "--today", "2026-10-21"])
            bo = {r["person_id"]: r for r in read_csv(ws / "book/people.csv")}["P2"]
            self.assertEqual((bo["email"], bo["email_status"], bo["send_ok"]),
                             ("bo.diaz@goodco.example", "unverified", "no"))


class VerificationAuthorityTests(unittest.TestCase):
    """The vendor's result is applied last, after hand edits, and safety wins (third review, Oct 25)."""

    VERIFIED_COLS = PEOPLE_COLS + ["verify_channel", "verify_verdict", "verify_score", "verify_reason"]

    def workspace(self, tmp, verified_rows, sources=None):
        import json
        ws = Path(tmp)
        cfg = json.loads(EXAMPLE_CFG.read_text())
        cfg["book"]["sources"] = sources or ["input/researched.csv", "input/verified.csv", "input/people.csv"]
        (ws / "gtm.json").write_text(json.dumps(cfg))
        write_csv(ws / "input/accounts.csv", ACCOUNT_COLS, [
            {"account_id": "A1", "name": "Goodco", "domain": "goodco.example", "employees": "600",
             "industry": "logistics", "country": "US", "tier": "P1", "status": "active", "crm_id": "CA1"}])
        self.base = {"person_id": "P1", "account_id": "A1", "first_name": "Ann", "last_name": "Lee", "title": "CFO",
                     "email": "ann@goodco.example", "email_status": "verified", "email_score": "95", "country": "US",
                     "timezone": "America/Chicago", "status": "active", "crm_id": "C1", "source": "crm"}
        write_csv(ws / "input/people.csv", PEOPLE_COLS, [self.base])
        for rel, rows in verified_rows.items():
            write_csv(ws / rel, self.VERIFIED_COLS, [dict(self.base, **r) for r in rows])
        return ws

    def build(self, ws, day="2026-10-20"):
        quiet(load("account-book", "build_book").main, ["--workspace", str(ws), "--today", day])
        return {r["person_id"]: r for r in read_csv(ws / "book/people.csv")}["P1"]

    def edit_book(self, ws, **changes):
        rows = read_csv(ws / "book/people.csv")
        for r in rows:
            if r["person_id"] == "P1":
                r.update(changes)
        write_csv(ws / "book/people.csv", list(rows[0].keys()), rows)

    def conflicts(self, ws):
        return read_csv(ws / "book/conflicts.csv")

    def test_a_hand_edited_email_is_unverified(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = self.workspace(tmp, {"input/verified.csv": [{"email_status": "verified", "email_score": "95"}]})
            self.assertEqual(self.build(ws)["send_ok"], "yes")
            self.edit_book(ws, email="ann.new@goodco.example")
            ann = self.build(ws, "2026-10-21")
            self.assertEqual((ann["email"], ann["email_status"], ann["send_ok"]),
                             ("ann.new@goodco.example", "unverified", "no"))
            self.assertTrue(any(c["field"] == "email_status" for c in self.conflicts(ws)))

    def test_a_hand_edit_cannot_clear_a_bad_verdict(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = self.workspace(tmp, {"input/verified.csv": [{"email_status": "catch_all", "email_score": "85"}]})
            self.assertEqual(self.build(ws)["send_ok"], "no")
            self.edit_book(ws, email_status="verified")
            ann = self.build(ws, "2026-10-21")
            self.assertEqual((ann["email_status"], ann["email_score"], ann["send_ok"]), ("catch_all", "85", "no"))
            self.assertTrue(any(c["field"] == "email_status" for c in self.conflicts(ws)))

    def test_a_stricter_hand_edit_stays(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = self.workspace(tmp, {"input/verified.csv": [{"email_status": "verified", "email_score": "95"}]})
            self.build(ws)
            self.edit_book(ws, email_status="risky")
            self.assertEqual(self.build(ws, "2026-10-21")["email_status"], "risky")

    def test_two_results_keep_the_worse_and_a_blank_is_unverified(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = self.workspace(tmp, {"input/verified.csv": [{"email_status": "invalid", "email_score": "20"},
                                                             {"email_status": "verified", "email_score": "96"}]})
            ann = self.build(ws)
            self.assertEqual((ann["email_status"], ann["email_score"], ann["send_ok"]), ("invalid", "20", "no"))
        with tempfile.TemporaryDirectory() as tmp:
            ws = self.workspace(tmp, {"input/verified.csv": [{"email_status": "", "email_score": ""}]})
            self.assertEqual(self.build(ws)["email_status"], "unverified")

    def test_the_verified_source_is_named_by_path_not_file_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            # data-quality's own output listed directly is recognised...
            ws = self.workspace(tmp, {"verified/book.csv": [{"email_status": "invalid", "email_score": "20"}]},
                                sources=["input/people.csv", "verified/book.csv"])
            self.assertEqual(self.build(ws)["email_status"], "invalid")
        with tempfile.TemporaryDirectory() as tmp:
            # ...and some other file that happens to be called verified.csv is not.
            ws = self.workspace(tmp, {"other/verified.csv": [{"email_status": "invalid", "email_score": "20"}]},
                                sources=["input/people.csv", "other/verified.csv"])
            self.assertEqual(self.build(ws)["email_status"], "verified")


class TechStackRuleTests(unittest.TestCase):
    """icp.technographics: a required tool keeps an account in; blank tech is unknown."""

    def test_required_tech_decides_fit_and_blank_is_unknown(self):
        import json
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            cfg = json.loads(EXAMPLE_CFG.read_text())
            cfg["icp"]["technographics"] = {"required_any": ["netsuite", "sage intacct"], "excluded": ["sap"]}
            (ws / "gtm.json").write_text(json.dumps(cfg))
            base = {"employees": "600", "industry": "logistics", "country": "US", "status": "active"}
            rows = [dict(base, account_id="T1", name="Uses NetSuite", tech="NetSuite; Slack"),
                    dict(base, account_id="T2", name="Uses QuickBooks", tech="quickbooks"),
                    dict(base, account_id="T3", name="Uses SAP", tech="netsuite;sap"),
                    dict(base, account_id="T4", name="No tech data", tech="")]
            write_csv(ws / "input/accounts.csv", ACCOUNT_COLS + ["tech"], rows)
            icp = load("icp-define", "icp_check")
            quiet(icp.main, ["--workspace", str(ws), "--out", str(ws / "icp")])
            got = {r["account_id"]: (r["in_icp"], r["icp_reason"]) for r in read_csv(ws / "icp/accounts-icp.csv")}
        self.assertEqual(got["T1"][0], "yes")
        self.assertEqual(got["T2"], ("no", "uses none of the required tech"))
        self.assertEqual(got["T3"], ("no", "uses excluded tech: sap"))
        self.assertEqual(got["T4"][0], "unknown")
        self.assertIn("tech stack unknown", got["T4"][1])


def add_new_value_rows(ws, day):
    """Rewrite the workspace log with the three optional columns and one row for each new outcome.
    The rows belong to the person on the log's first row, so every script can place them."""
    path = ws / "log/activity.csv"
    rows = read_csv(path)
    pid, acct = rows[0]["person_id"], rows[0]["account_id"]
    new = [("v1", "09:00", "linkedin", "out", "invite_sent", {"evidence": "https://linkedin.example/invite/1"}),
           ("v2", "09:30", "linkedin", "in", "invite_accepted", {}),
           ("v3", "10:00", "email", "out", "held", {"notes": "held for a fresh intro"}),
           ("v4", "10:30", "call", "out", "closed_admin", {}),
           ("v5", "11:00", "call", "out", "callback", {"due_date": "2026-10-27"}),
           ("v6", "11:30", "email", "in", "out_of_office", {"meeting_source": ""})]
    for aid, hhmm, channel, direction, outcome, extra in new:
        rows.append(dict({"activity_id": aid, "timestamp": f"{day}T{hhmm}:00-04:00", "person_id": pid,
                          "account_id": acct, "channel": channel, "direction": direction, "outcome": outcome,
                          "source": "manual"}, **extra))
    write_csv(path, FULL_LOG_COLS, rows)
    return [r[0] for r in new]


class LogVocabularyTests(unittest.TestCase):
    """S1: one log vocabulary. Every new outcome and column is known to every script that reads the log."""

    def example(self, tmp, skill):
        ws = Path(tmp) / skill
        shutil.copytree(GTM / skill / "assets/example", ws)
        return ws, add_new_value_rows(ws, "2026-10-15")

    def test_daily_plan_knows_every_new_value(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws, ids = self.example(tmp, "daily-plan")
            quiet(load("daily-plan", "plan_day").main, ["--workspace", str(ws), "--today", "2026-10-20"])
            plan = (ws / "plan/2026-10-20.md").read_text()
        unknown = [line for line in plan.splitlines() if "unknown outcome" in line]
        self.assertEqual(unknown, [])

    def test_crm_sync_knows_every_new_value(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws, ids = self.example(tmp, "crm-sync")
            quiet(load("crm-sync", "sync_crm").main, ["--workspace", str(ws), "--today", "2026-10-20"])
            flagged = [r for r in read_csv(ws / "sync/review.csv")
                       if r["record_id"] in ids and r["issue"] == "value not on the list"]
        self.assertEqual(flagged, [])

    def test_funnel_review_knows_every_new_value(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws, ids = self.example(tmp, "funnel-review")
            quiet(load("funnel-review", "funnel_report").main, ["--workspace", str(ws), "--today", "2026-10-20"])
            report = (ws / "funnel/report-2026-10-20.md").read_text()
        # The example plants exactly one row with an outcome nobody knows ("left_voicemail"); none of the six new ones.
        self.assertIn("- Excluded: 1 row(s) with unknown outcome value.", report)

    def test_play_build_runs_on_every_new_value(self):
        # play-build has never noted unknown outcomes, so this cannot go red; it proves the new log still reads.
        with tempfile.TemporaryDirectory() as tmp:
            ws, ids = self.example(tmp, "play-build")
            code = quiet(load("play-build", "build_play").main,
                         ["--workspace", str(ws), "--play", str(ws / "plays/winback-q4/play.json"),
                          "--today", "2026-10-20"])
            report = (ws / "plays/winback-q4/report.md").read_text()
        self.assertEqual(code, 0)
        self.assertNotIn("unknown outcome", report)

    def test_funnel_counts_held_and_closed_rows_as_no_touch_and_lists_them(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            base = {"account_id": "A1", "direction": "out", "source": "manual"}
            write_csv(ws / "log/activity.csv", FULL_LOG_COLS, [
                dict(base, activity_id="t1", timestamp="2026-10-14T10:00:00-04:00", person_id="P1",
                     channel="email", outcome="sent", angle="trigger"),
                dict(base, activity_id="t2", timestamp="2026-10-15T10:00:00-04:00", person_id="P1",
                     channel="email", outcome="held"),
                dict(base, activity_id="t3", timestamp="2026-10-15T11:00:00-04:00", person_id="P2",
                     channel="call", outcome="closed_admin"),
                dict(base, activity_id="t4", timestamp="2026-10-16T11:00:00-04:00", person_id="P2",
                     channel="call", outcome="held")])
            quiet(load("funnel-review", "funnel_report").main, ["--workspace", str(ws), "--today", "2026-10-20"])
            report = (ws / "funnel/report-2026-10-20.md").read_text()
        self.assertIn("| Touches (out) | 0 | 1 | count |", report)
        self.assertIn("| People touched | 0 | 1 | count |", report)
        self.assertIn("| Dials | 0 | 0 | count |", report)
        own = [line for line in report.splitlines() if "2 held" in line and "1 closed_admin" in line]
        self.assertEqual(len(own), 1, "held and closed_admin rows need one line of their own")
        self.assertNotIn("unknown outcome", report)

    def crm_workspace(self, tmp, log_cols, log_rows):
        ws = Path(tmp)
        write_csv(ws / "book/accounts.csv", ["account_id", "name", "domain", "crm_id"],
                  [{"account_id": "A1", "name": "Acme", "domain": "acme.example", "crm_id": "CA1"}])
        person = {"person_id": "p1", "account_id": "A1", "first_name": "Ann", "last_name": "Lee", "title": "CFO",
                  "email": "ann@acme.example", "country": "US", "status": "active", "crm_id": "C1"}
        write_csv(ws / "book/people.csv", list(person), [person])
        crm = {"crm_id": "C1", "first_name": "Ann", "last_name": "Lee", "title": "CFO", "email": "ann@acme.example",
               "email_status": "verified", "country": "US", "status": "active", "account_name": "Acme",
               "account_domain": "acme.example"}
        write_csv(ws / "input/crm-export/people.csv", list(crm), [crm])
        write_csv(ws / "log/activity.csv", log_cols, log_rows)
        return ws

    def test_crm_sync_to_log_keeps_the_log_columns(self):
        sync = load("crm-sync", "sync_crm")
        with tempfile.TemporaryDirectory() as tmp:
            ws = self.crm_workspace(tmp, FULL_LOG_COLS, [])
            quiet(sync.main, ["--workspace", str(ws), "--today", "2026-10-20"])
            with (ws / "sync/to-log.csv").open(newline="") as fh:
                self.assertEqual(next(csv.reader(fh)), FULL_LOG_COLS)
        with tempfile.TemporaryDirectory() as tmp:
            ws = self.crm_workspace(tmp, BASE_LOG_COLS, [])
            quiet(sync.main, ["--workspace", str(ws), "--today", "2026-10-20"])
            with (ws / "sync/to-log.csv").open(newline="") as fh:
                self.assertEqual(next(csv.reader(fh)), BASE_LOG_COLS)   # an old log keeps working unchanged

    def test_crm_sync_cadence_ignores_a_held_step(self):
        base = {"person_id": "p1", "account_id": "A1", "channel": "email", "direction": "out",
                "sequence": "seq-a", "source": "manual"}
        with tempfile.TemporaryDirectory() as tmp:
            ws = self.crm_workspace(tmp, FULL_LOG_COLS, [
                dict(base, activity_id="s1", timestamp="2026-10-13T10:00:00-04:00", step="1", outcome="sent"),
                dict(base, activity_id="s2", timestamp="2026-10-15T10:00:00-04:00", step="2", outcome="held")])
            quiet(load("crm-sync", "sync_crm").main, ["--workspace", str(ws), "--today", "2026-10-20"])
            cad = read_csv(ws / "sync/cadence.csv")[0]
        # Step 2 was held, never sent: the last touch is step 1 on Tuesday Oct 13, so the next step is due
        # three business days later (sync.next_step_business_days), Friday Oct 16.
        self.assertEqual((cad["last_step"], cad["last_touch"], cad["next_due"]), ("1", "2026-10-13", "2026-10-16"))


class NotANumberTests(unittest.TestCase):
    """Oct 22 check finding: a "nan" headcount counted as in, and icp_check then crashed."""

    def test_nan_and_inf_headcounts_are_unknown(self):
        fit = load("icp-define", "gtm_fit")
        icp = {"size": {"min": 200, "max": 2000}}
        for bad in ("nan", "NaN", "inf", "-inf"):
            self.assertEqual(fit.fit({"employees": bad}, icp)[0], "unknown", bad)

    def test_icp_check_runs_on_a_nan_row(self):
        import json
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            (ws / "gtm.json").write_text(EXAMPLE_CFG.read_text())
            write_csv(ws / "input/accounts.csv", ACCOUNT_COLS, [
                {"account_id": "N1", "name": "Nan Co", "employees": "nan", "industry": "logistics",
                 "country": "US", "status": "active"}])
            icp = load("icp-define", "icp_check")
            quiet(icp.main, ["--workspace", str(ws), "--out", str(ws / "icp")])
            got = read_csv(ws / "icp/accounts-icp.csv")
        self.assertEqual(got[0]["in_icp"], "unknown")


if __name__ == "__main__":
    unittest.main()
