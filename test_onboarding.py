import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import guide
import ledger
import onboarding


class OnboardingTest(unittest.TestCase):
    def test_cli_discovers_resumes_and_preserves_existing_workspace(self):
        with tempfile.TemporaryDirectory() as temp:
            desktop = Path(temp) / "Desktop"
            jobs = desktop / "Old applications"
            jobs.mkdir(parents=True)
            resume = jobs / "Updated Re\u0301sume\u0301.pdf"
            resume.touch()
            (desktop / "Unrelated.pdf").touch()
            outside = Path(temp) / "Private CV.pdf"
            outside.touch()
            (desktop / "Linked CV.pdf").symlink_to(outside)
            command = [
                sys.executable, str(Path(__file__).with_name("app.py")),
                "--db", str(Path(temp) / "unused.sqlite3"),
                "onboard", "--desktop", str(desktop),
            ]

            workspace = json.loads(subprocess.check_output(command, text=True))
            self.assertEqual(workspace["resume_candidates"], [str(resume.resolve())])
            profile = Path(workspace["profile"])
            preferences = Path(workspace["job_preferences"])
            self.assertIn("Review: Pending", profile.read_text())
            self.assertIn("Must-haves", preferences.read_text())
            self.assertEqual(Path(workspace["folder"]).name, "lets get a job")
            self.assertIn("Next step", (Path(workspace["applications"]) / "Tracker.md").read_text())
            profile.write_text("# My edited profile\n")
            preferences.write_text("# My edited preferences\n")
            (Path(workspace["resumes"]) / "Saved Resume.pdf").touch()

            self.assertEqual(json.loads(subprocess.check_output(command, text=True)), workspace)
            self.assertEqual(profile.read_text(), "# My edited profile\n")
            self.assertEqual(preferences.read_text(), "# My edited preferences\n")
            self.assertFalse((Path(temp) / "unused.sqlite3").exists())

    def test_guide_reuses_previous_workspace_and_reports_only_progress(self):
        with tempfile.TemporaryDirectory() as temp:
            desktop = Path(temp)
            previous = desktop / onboarding.LEGACY_FOLDERS[-1]
            (previous / "Resumes").mkdir(parents=True)
            (previous / "Profile.md").write_text("# Profile\nReview: Confirmed\nPrivate example\n")
            (previous / "Job Preferences.md").write_text("# Job Preferences\n- Roles: Engineering\n")
            (previous / "Resumes" / "Private Resume.pdf").touch()
            (desktop / onboarding.FOLDER_NAME).mkdir()
            workspace = onboarding.create_workspace(desktop)
            self.assertEqual(Path(workspace["folder"]), (desktop / onboarding.FOLDER_NAME).resolve())
            self.assertTrue((previous / "Profile.md").is_file())
            database = desktop / "test.sqlite3"
            db = ledger.connect(database)
            self.addCleanup(db.close)
            ledger.add(db, "Private example", "Private role", "https://example.com/role",
                       eligible=True, trial=False)

            with patch.object(guide, "claude_status", return_value="ready"):
                status = guide.setup_status(desktop, database)

            self.assertEqual(status, {
                "claude": "ready",
                "workspace": True,
                "legacy_workspace": True,
                "resume": True,
                "preferences": True,
                "profile_confirmed": True,
                "applications": {"selected": 1},
            })

    def test_new_ledgers_use_work_folder_and_older_ledgers_keep_their_path(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(Path, "home", return_value=Path(temp)):
            user_dir = Path(temp)
            expected = user_dir / "Desktop" / "lets get a job" / ".state" / "ledger.sqlite3"
            self.assertEqual(ledger.default_db(), expected)
            previous = user_dir / ledger.LEGACY_LEDGER
            previous.parent.mkdir(parents=True)
            previous.touch()
            self.assertEqual(ledger.default_db(), previous)
            expected.parent.mkdir(parents=True)
            expected.touch()
            self.assertEqual(ledger.default_db(), expected)

    def test_guide_progress_requires_answer_and_unambiguous_review(self):
        self.assertFalse(guide.preferences_answered(onboarding.PREFERENCES))
        self.assertFalse(guide.preferences_answered("# Job Preferences\n- Roles:  "))
        self.assertTrue(guide.preferences_answered("- **Preferred locations:** Undecided"))
        self.assertTrue(guide.profile_reviewed("# Profile\n- **Review:** confirmed  "))
        self.assertFalse(guide.profile_reviewed("Review: Pending\nReview: Confirmed"))
        self.assertFalse(guide.profile_reviewed("Review: Confirmed\nReview: Confirmed"))

    def test_readme_starter_prompt_matches_local_guide(self):
        root = Path(__file__).resolve().parent
        prompt = (root / "guide/claude-chat.txt").read_text(encoding="utf-8").strip()
        readme = (root / "README.md").read_text(encoding="utf-8")
        self.assertIn(f"```text\n{prompt}\n```", readme)
