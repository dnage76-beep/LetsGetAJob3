import json
import unittest
import ledger
import tailoring
import workflow
import test_ledger as fixtures


class Improvements(unittest.TestCase):
    setUp = fixtures.WorkflowTests.setUp
    tearDown = fixtures.WorkflowTests.tearDown
    create = fixtures.WorkflowTests.create
    configure = fixtures.WorkflowTests.configure
    ready = fixtures.WorkflowTests.ready

    def test_pending_account_does_not_invent_or_erase_a_username(self):
        ledger.account(self.db, "https://employer.example", "", "user_action_required", "Sign-in or account setup required")
        self.assertEqual(self.db.execute("SELECT username FROM accounts").fetchone()[0], "")
        with self.assertRaises(ValueError):
            ledger.account(self.db, "https://employer.example", "", "signed_in", "No observed account")
        ledger.account(self.db, "https://employer.example", "known@example.com", "signed_in", "Visible signed-in account")
        ledger.account(self.db, "https://employer.example", "", "user_action_required", "Sign-in expired")
        self.assertEqual(self.db.execute("SELECT username FROM accounts").fetchone()[0], "known@example.com")

    def test_job_location_and_function_choose_different_resume_and_address(self):
        dc = self.create(req="dc")
        chicago = self.create(req="il")
        p1 = tailoring.build_plan(self.db, dc)
        p2 = self.configure(chicago, "Lincolnshire", "Illinois", "hardware")
        self.assertEqual((p1["address"]["city"], p1["resume_fact_key"]), ("Fairfax", "asset.resume.defense.dc"))
        self.assertEqual((p2["address"]["city"], p2["resume_fact_key"]), ("Palatine", "asset.resume.hardware.chicago"))
        self.assertNotEqual(p1["resume_path"], p2["resume_path"])
        self.assertEqual(ledger.answer(self.db, "work.example.location"), "Waukegan, IL")

    def test_state_alone_does_not_mean_chicago_and_foreign_city_not_us(self):
        self.assertIsNone(tailoring.region_for({"city":"Springfield","state":"IL","country":"US"}))
        self.assertIsNone(tailoring.region_for({"city":"Chicago","state":"IL","country":"CA"}))
        self.assertEqual(tailoring.region_for({"city":"Arlington","state":"Virginia","country":"US"}), "dc")

    def test_resume_header_checked_independently_from_school_location(self):
        asset = ledger.answer(self.db, "asset.resume.hardware.chicago")
        text = "Test Applicant\nPalatine, IL | email\n\nEDUCATION\nExample University\nFairfax, VA"
        result = tailoring.register_resume(self.db, path=asset["path"], family="hardware", region="chicago",
                                           source="Verified PDF", reader=lambda _: text)
        self.assertEqual(result["header_region"], "chicago")
        with self.assertRaises(ValueError):
            tailoring.register_resume(self.db, path=asset["path"], family="hardware", region="dc",
                                       source="Wrong requested region", reader=lambda _: text)

    def test_multi_region_requires_real_location_choice(self):
        n = self.create()
        locations=[{"city":"McLean","state":"VA","country":"US"}, {"city":"Chicago","state":"IL","country":"US"}]
        tailoring.set_context(self.db, n, self.owner, locations=locations, source="Official multi-office role")
        with self.assertRaises(ValueError): tailoring.prepare(self.db, n, self.owner)
        tailoring.set_context(self.db, n, self.owner, locations=locations, selected_location=1,
                              resume_family="tech", family_source="Software role", source="Chosen Chicago office")
        self.assertEqual(tailoring.prepare(self.db, n, self.owner)["resume_fact_key"], "asset.resume.tech.chicago")

    def test_applicant_can_prepare_using_their_own_contact_location(self):
        n = self.create()
        address = {"street": "Fixture address", "city": "Austin", "state": "TX", "zip": "78701"}
        ledger.save_answer(self.db, "address.home", address, "Applicant confirmed")
        existing = ledger.answer(self.db, "asset.resume.hardware.chicago")
        tailoring.register_resume(self.db, path=existing["path"], family="general", region="home",
                                  source="Applicant selected this résumé", reader=lambda _: "Applicant\nAustin, TX")
        tailoring.set_context(self.db, n, self.owner, locations=[{"city": "Austin", "state": "TX", "country": "US"}],
                              source="Official posting")
        plan = tailoring.prepare(self.db, n, self.owner)
        self.assertEqual(plan["address"], address)
        self.assertEqual(plan["resume_fact_key"], "asset.resume.general.home")

    def test_remote_uses_actual_residence_instead_of_employer_headquarters(self):
        n = self.create()
        ledger.save_answer(self.db, "residence.current_region", "dc", "Current school-year residence")
        tailoring.set_context(self.db, n, self.owner, locations=[{"city":"Chicago","state":"IL","country":"US"}],
                              work_mode="remote", source="Remote role; Chicago headquarters",
                              resume_family="tech", family_source="Software internship")
        self.assertEqual(tailoring.prepare(self.db, n, self.owner)["address_region"], "dc")

    def test_remote_state_restriction_does_not_cause_false_residence(self):
        n = self.create()
        ledger.save_answer(self.db, "residence.current_region", "dc", "Current school-year residence")
        tailoring.set_context(self.db, n, self.owner, locations=[{"city":"Chicago","state":"IL","country":"US"}],
                              work_mode="remote", source="Role allows Illinois residents only", allowed_work_states=["IL"],
                              resume_family="tech", family_source="Software internship")
        with self.assertRaises(ValueError): tailoring.prepare(self.db, n, self.owner)

    def test_wrong_resume_metadata_or_conflicting_address_cannot_pass(self):
        n = self.create()
        tailoring.set_context(self.db, n, self.owner, locations=[{"city":"Chicago","state":"IL","country":"US"}],
                              address_region="dc", address_source="Stale prior application", source="Chicago role")
        with self.assertRaises(ValueError): tailoring.prepare(self.db, n, self.owner)
        self.configure(n, "Chicago", "IL", "defense")
        asset = ledger.answer(self.db, "asset.resume.defense.chicago")
        asset["region"] = "dc"
        ledger.save_answer(self.db, "asset.resume.defense.chicago", asset, "Incorrect registry entry")
        with self.assertRaises(ValueError): tailoring.prepare(self.db, n, self.owner)

    def test_changing_profile_after_review_blocks_submission(self):
        n = self.create()
        self.ready(n)
        ledger.permit_submit(self.db, n, "Approved production role")
        ledger.save_answer(self.db, "education.graduation", "May 2029", "Updated user answer")
        with self.assertRaises(ValueError): ledger.submit_check(self.db, n, self.owner)

    def test_existing_preparation_keeps_original_address_source_label(self):
        n = self.create()
        plan = tailoring.build_plan(self.db, n)
        plan["address_source"] = "Previous metro address label"
        self.db.execute("UPDATE preparations SET plan=?, fingerprint=? WHERE application_id=?",
                        (json.dumps(plan), tailoring.fingerprint(plan), n))
        self.ready(n)

    def test_location_change_invalidates_review_and_requires_matching_upload(self):
        n = self.create()
        self.ready(n)
        tailoring.set_context(self.db, n, self.owner, locations=[{"city":"Naperville","state":"IL","country":"US"}],
                              source="Updated selected office", resume_family="hardware", family_source="Mechanical design role")
        self.assertEqual(ledger.job(self.db, n)["state"], "in_progress")
        tailoring.prepare(self.db, n, self.owner)
        with self.assertRaises(ValueError): self.ready(n)

    def test_user_submitted_trial_is_reconciled_once_without_agent_permission(self):
        n = self.create(trial=True)
        self.ready(n)
        ledger.followup(self.db, n, stage=1, channel="research_contact", recipient="Known professor",
                        recipient_source="Existing relationship", angle="Aviation research introduction", body="A specific internship follow-up.")
        data = dict(reference="Example Employer portal says successfully applied to REQ-123", evidence_kind="portal",
                    submitted_at="2026-10-17T10:00:00-04:00")
        ledger.record_user_submission(self.db, n, self.owner, **data)
        ledger.record_user_submission(self.db, n, self.owner, **data)
        self.assertEqual(ledger.job(self.db, n)["state"], "submitted")
        self.assertTrue(ledger.job(self.db, n)["trial"])
        self.assertEqual(ledger.rate(self.db), (0,0,None))
        self.assertEqual(ledger.status(self.db)["trials_submitted_by_user"], 1)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM submissions").fetchone()[0], 1)
        self.assertEqual(self.db.execute("SELECT due FROM followups").fetchone()[0], "2026-10-24")
        self.assertIn("DO NOT REAPPLY", workflow.packet(self.db, n))
        with self.assertRaises(ValueError): ledger.submit_check(self.db, n, self.owner)
        with self.assertRaises(ValueError): tailoring.prepare(self.db, n, self.owner)

    def test_submission_timestamp_and_evidence_are_required(self):
        n = self.create(trial=True)
        for kwargs in (dict(reference="", evidence_kind="portal"),
                       dict(reference="Saved draft", evidence_kind="draft"),
                       dict(reference="Receipt", evidence_kind="portal", submitted_at="2026-10-17T12:00:00"),
                       dict(reference="Receipt", evidence_kind="portal", submitted_at="2999-01-01T12:00:00+00:00")):
            with self.assertRaises(ValueError): ledger.record_user_submission(self.db, n, self.owner, **kwargs)
        self.assertNotEqual(ledger.job(self.db, n)["state"], "submitted")


if __name__ == "__main__":
    unittest.main()
