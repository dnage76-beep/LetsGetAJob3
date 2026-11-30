import json
import os
import sqlite3
import subprocess
import tempfile
import hashlib
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import ledger
import terra
import workflow
import app
import tailoring


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "private" / "state.sqlite3"
        self.db = ledger.connect(self.path)
        self.owner = "test-operator"
        for key, value in {"contact.first_name":"Test", "contact.last_name":"Applicant",
                           "contact.email":"test@example.com", "contact.phone":"5550100",
                           "address.dc":{"street":"DC fixture", "city":"Fairfax", "state":"VA", "zip":"22030"},
                           "address.chicago":{"street":"IL fixture", "city":"Palatine", "state":"IL", "zip":"60074"},
                           "work.example.location":"Waukegan, IL"}.items():
            ledger.save_answer(self.db, key, value, "Test fixture")
        for family in tailoring.FAMILIES:
            for region in tailoring.LEGACY_REGIONS:
                path = Path(self.temp.name) / f"{family}-{region}.pdf"
                path.write_bytes(f"Resume fixture {family} {region}".encode())
                ledger.save_answer(self.db, f"asset.resume.{family}.{region}",
                                   {"path":str(path), "family":family, "region":region,
                                    "header_region":region,"sha256":hashlib.sha256(path.read_bytes()).hexdigest()}, "Test fixture")

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def create(self, trial=False, employer="Example", req="1", eligible=True):
        n = ledger.add(self.db, employer, "Engineering Intern", f"https://{employer.lower()}.example/jobs/{req}",
                       eligible=eligible, trial=trial, requisition=req)
        ledger.claim(self.db, n, self.owner)
        ledger.transition(self.db, n, "in_progress", owner=self.owner)
        self.configure(n, "McLean", "VA", "defense")
        return n

    def configure(self, n, city, state, family):
        tailoring.set_context(self.db, n, self.owner, locations=[{"city":city,"state":state,"country":"US"}],
                              source="Official test role", resume_family=family, family_source="Test role requirements")
        plan = tailoring.prepare(self.db, n, self.owner)
        ledger.document(self.db, n, self.owner, plan["resume_path"], "User approved fixture for employer")
        return plan

    def ready(self, n):
        ledger.checkpoint(self.db, n, self.owner, page="Review", url="https://careers.example.com/apply",
                          checks={k: True for k in ledger.CHECKS}, summary="All displayed sections checked")
        ledger.review(self.db, n, self.owner, "Compared profile, questions and uploaded documents")
        ledger.transition(self.db, n, "ready_for_review", owner=self.owner)

    def test_complete_production_and_followup_lifecycle(self):
        n = self.create()
        ledger.followup(self.db, n, stage=1, channel="email", recipient="Known recruiter",
                        recipient_source="Prior correspondence", angle="Relevant verified test project",
                        body="I applied for the engineering internship. Could we discuss the test team's work?")
        self.assertIsNone(self.db.execute("SELECT due FROM followups").fetchone()[0])
        with self.assertRaises(ValueError):
            ledger.followup_result(self.db, 1, "sent", "Fake")
        self.ready(n)
        with self.assertRaises(ValueError):
            ledger.transition(self.db, n, "submitted", owner=self.owner, confirmation="receipt")
        ledger.permit_submit(self.db, n, "Applicant authorized this selected non-trial in chat")
        self.assertTrue(ledger.submit_check(self.db, n, self.owner)["ledger_gate_passed"])
        with self.assertRaises(ValueError):
            ledger.transition(self.db, n, "submitted", owner=self.owner)
        ledger.transition(self.db, n, "submitted", owner=self.owner, confirmation="Portal receipt ABC")
        self.assertEqual(ledger.rate(self.db), (1, 1, 1.0))
        follow = self.db.execute("SELECT * FROM followups").fetchone()
        self.assertEqual(follow["state"], "draft")
        self.assertIsNotNone(follow["due"])
        ledger.followup_result(self.db, follow["id"], "sent", "Verified Sent message")
        with self.assertRaises(ValueError):
            ledger.followup_result(self.db, follow["id"], "sent", "Duplicate")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM events WHERE kind='followup_sent'").fetchone()[0], 1)

    def test_trial_stops_at_review_even_with_fake_evidence(self):
        n = self.create(trial=True)
        self.ready(n)
        with self.assertRaises(ValueError):
            ledger.submit_check(self.db, n, self.owner)
        with self.assertRaises(ValueError):
            ledger.permit_submit(self.db, n, "User allows future production")
        with self.assertRaises(ValueError):
            ledger.transition(self.db, n, "submitted", owner=self.owner, confirmation="Fake receipt")
        self.assertEqual(ledger.rate(self.db), (0, 0, None))
        self.assertEqual(ledger.status(self.db)["trials_ready"], 1)
        self.assertIn("STOP BEFORE SUBMIT", workflow.packet(self.db, n))

    def test_review_blocks_on_issues_failed_checks_and_wrong_page(self):
        n = self.create()
        with self.assertRaises(ValueError):
            ledger.transition(self.db, n, "ready_for_review", owner=self.owner)
        ledger.checkpoint(self.db, n, self.owner, page="Experience", url="https://example.com/apply",
                          checks={k: True for k in ledger.CHECKS}, summary="Not the review page")
        with self.assertRaises(ValueError):
            ledger.review(self.db, n, self.owner, "Incomplete")
        issue = ledger.issue(self.db, n, self.owner, "Unknown required answer", "No supporting fact")
        with self.assertRaises(ValueError):
            self.ready(n)
        ledger.resolve(self.db, issue, self.owner, "Applicant confirmed in chat")
        self.ready(n)
        ledger.issue(self.db, n, self.owner, "New conditional question", "Unanswered")
        self.assertEqual(ledger.job(self.db, n)["state"], "in_progress")

    def test_document_change_invalidates_submission(self):
        n = self.create()
        doc = Path(self.temp.name) / "resume.pdf"
        doc.write_bytes(b"reviewed version")
        ledger.document(self.db, n, self.owner, doc, "Applicant approved this file for Example")
        self.ready(n)
        ledger.permit_submit(self.db, n, "Approved")
        doc.write_bytes(b"changed version")
        with self.assertRaises(ValueError):
            ledger.transition(self.db, n, "submitted", owner=self.owner, confirmation="Receipt")
        self.assertEqual(ledger.job(self.db, n)["state"], "ready_for_review")

    def test_claim_prevents_two_operators(self):
        n = self.create()
        second = ledger.connect(self.path)
        try:
            with self.assertRaises(ValueError):
                ledger.claim(second, n, "different-session")
            with self.assertRaises(ValueError):
                ledger.transition(second, n, "blocked", owner="different-session", reason="Collision")
            second.execute("UPDATE leases SET expires='2000-01-01T00:00:00+00:00'")
            ledger.claim(second, n, "different-session")
            with self.assertRaises(ValueError):
                ledger.transition(self.db, n, "blocked", owner=self.owner, reason="Old lease")
        finally:
            second.close()

    def test_scope_and_unconfirmed_answers_never_fall_back(self):
        ledger.save_answer(self.db, "prior_employment.formal", False, "Applicant confirmed", employer="Example Employer")
        self.assertIs(ledger.answer(self.db, "prior_employment.formal", "example employer"), False)
        self.assertIsNone(ledger.answer(self.db, "prior_employment.formal", "Leidos"))
        with self.assertRaises(ValueError):
            ledger.save_answer(self.db, "family.employed", False, "Guess")
        ledger.save_answer(self.db, "education.full_time", True, "Unverified", confirmed=False)
        self.assertIsNone(ledger.answer(self.db, "education.full_time"))
        with self.assertRaises(ValueError):
            ledger.save_answer(self.db, "login.password", "secret", "Never")

    def test_metrics_keep_blocked_and_separate_cohorts(self):
        for i in range(5):
            n = self.create(req=str(i))
            if i < 4:
                self.ready(n)
                ledger.permit_submit(self.db, n, "Approved")
                ledger.transition(self.db, n, "submitted", owner=self.owner, confirmation=f"Receipt {i}")
            else:
                ledger.transition(self.db, n, "blocked", owner=self.owner, reason="Expired after selection")
        self.create(trial=True, req="trial")
        self.create(employer="Other", eligible=False)
        self.assertEqual(ledger.rate(self.db), (4, 5, .8))
        self.assertFalse(ledger.status(self.db)["above_80_percent"])
        self.assertEqual(ledger.rate(self.db, "missing"), (0, 0, None))

    def test_dedup_urls_requisition_and_secret_urls(self):
        ledger.add(self.db, "A", "Intern", "https://a.example/job/?utm_source=one", eligible=True, trial=False, requisition="R1")
        with self.assertRaises(sqlite3.IntegrityError):
            ledger.add(self.db, "A", "Intern", "https://a.example/job?utm_source=two", eligible=True, trial=False)
        with self.assertRaises(sqlite3.IntegrityError):
            ledger.add(self.db, "a", "Intern", "https://other.example/jobs/1", eligible=True, trial=False, requisition="r1")
        for url in ("http://example.com", "https://user:password@example.com", "https://example.com/?token=x"):
            with self.assertRaises(ValueError):
                ledger.add(self.db, "B", "Intern", url, eligible=True, trial=False)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)

    def test_checkpoint_needs_all_boolean_checks(self):
        n = self.create()
        for checks in ({}, {k: "true" for k in ledger.CHECKS}, {k: False for k in ledger.CHECKS}):
            if not checks or any(type(v) is not bool for v in checks.values()):
                with self.assertRaises(ValueError):
                    ledger.checkpoint(self.db, n, self.owner, page="Review", url="https://example.com", checks=checks, summary="Checked")
            else:
                ledger.checkpoint(self.db, n, self.owner, page="Review", url="https://example.com", checks=checks, summary="Failed checks")
                with self.assertRaises(ValueError):
                    ledger.review(self.db, n, self.owner, "Not ready")

    def test_legacy_trial_identity_cannot_be_duplicated_as_production(self):
        n = ledger.add(self.db, "Example Employer", "Intern", "https://handshake.example/123", eligible=True, trial=True)
        ledger.claim(self.db, n, self.owner)
        ledger.identify(self.db, n, self.owner, "REQ-123", "Official employer heading")
        with self.assertRaises(sqlite3.IntegrityError):
            ledger.add(self.db, "Example Employer", "Intern", "https://careers.example/REQ-123", eligible=True,
                       trial=False, requisition="REQ-123")
        with self.assertRaises(ValueError):
            ledger.identify(self.db, n, self.owner, "Other", "Change would hide duplicate")
        self.assertTrue(ledger.job(self.db, n)["trial"])

    def test_cli_end_to_end_without_browser(self):
        private_db = Path(self.temp.name) / "cli.sqlite"
        for args in (["add","Example","Intern","https://example.com/2","--trial"],
                     ["claim","1","--owner","cli"],
                     ["transition","1","in_progress","--owner","cli"],
                     ["packet","1"], ["status"]):
            result = subprocess.run([os.sys.executable, str(Path(app.__file__)), "--db", str(private_db), *args],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('"submitted": 0', result.stdout)

    def test_legacy_schema_migrates_without_losing_data(self):
        oldpath = Path(self.temp.name) / "old.sqlite"
        db = sqlite3.connect(oldpath)
        db.execute("CREATE TABLE applications(id INTEGER PRIMARY KEY,employer TEXT,title TEXT,url TEXT UNIQUE,eligible INTEGER,trial INTEGER,state TEXT,confirmation TEXT,reason TEXT)")
        db.execute("INSERT INTO applications VALUES(1,'Example Employer','Intern','https://example.com',1,1,'in_progress',NULL,NULL)")
        db.commit(); db.close()
        migrated = ledger.connect(oldpath)
        try:
            self.assertEqual(ledger.job(migrated, 1)["employer"], "Example Employer")
            self.assertEqual(ledger.job(migrated, 1)["cohort"], "default")
        finally:
            migrated.close()


class ProposalTests(unittest.TestCase):
    def test_saved_signin_model_and_no_side_effects(self):
        captured = []
        def runner(command, **kwargs):
            captured.append((command, kwargs))
            output = Path(command[command.index("--output-last-message") + 1])
            output.write_text(json.dumps({"answer":"May 2032","fact_keys":["graduation"],"needs_confirmation":False}))
            return SimpleNamespace(returncode=0)
        facts = {"graduation":{"value":"May 2032","source":"Applicant confirmed","confirmed":True}}
        with patch("shutil.which", return_value="/opt/homebrew/bin/codex"), patch.dict(os.environ, {"CODEX_API_KEY":"not-forwarded"}):
            result = terra.propose("Graduation?", facts, runner=runner)
        self.assertEqual(result["answer"], "May 2032")
        command, kwargs = captured[0]
        self.assertIn("gpt-6.1-terra", command)
        self.assertIn("--ephemeral", command)
        self.assertNotIn("CODEX_API_KEY", kwargs["env"])
        self.assertIn("read-only", command)

    def test_invalid_model_outputs_fail_closed(self):
        facts = {"school":{}}
        for result in ({"answer":"No","fact_keys":["invented"],"needs_confirmation":False},
                       {"answer":"No","fact_keys":[],"needs_confirmation":False},
                       {"answer":12,"fact_keys":["school"],"needs_confirmation":False}):
            with self.assertRaises(RuntimeError):
                terra.validate(result, facts)
        result = terra.validate({"answer":"","fact_keys":[],"needs_confirmation":False}, facts)
        self.assertTrue(result["needs_confirmation"])

    def test_unknown_or_secret_fact_rejected_before_model(self):
        for facts in ({"password":{}}, {"family":{"value":False,"source":"guess","confirmed":False}}):
            with self.assertRaises(ValueError):
                terra.propose("Question", facts)


if __name__ == "__main__":
    unittest.main()
