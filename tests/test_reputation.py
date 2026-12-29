"""Sender reputation, Red Files and simulated provider escalation. Synthetic data, offline rules only."""
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient

from tests.support import fast_database
from backend import main, pipeline, reputation, store
from backend.scenarios import create_context
from backend.stream import Stream

PIN = "Akoonkaaga waa la xirayaa. Noo soo dir PIN-kaaga hadda."


class ReputationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.stream = Stream(interval=0)
        for p in (fast_database(), patch.object(store, "DB", Path(tmp.name) / "test.db"), patch.object(main, "stream", self.stream),
                  patch.dict(os.environ, {"OPENROUTER_API_KEY": "", "AAMIN_STREAM_AUTOSTART": "", "AAMIN_RED_FILE_THRESHOLD": ""})):
            p.start()
            self.addCleanup(p.stop)
        main._runs.clear()
        self.client = TestClient(main.app, base_url="http://127.0.0.1:8000")
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)

    def case(self, customer, sms=PIN, sender="DEMO-950", scenario="pin_request", **extra):
        return pipeline.investigate(create_context(scenario, overrides={
            "customer": f"DEMO-{customer}", "sender": sender, "sms": sms, "reports": 0, **extra}), source="manual")

    def cases(self, count, start=1, **extra):
        return [self.case(start + i, **extra) for i in range(count)]

    def profile(self, sender="DEMO-950"):
        return next((s for s in self.client.get("/api/threats").json()["senders"] if s["sender"] == sender), None)

    def decide_case(self, case, action):
        r = self.client.post(f"/api/cases/{case['id']}/decision", json={"action": action})
        self.assertEqual(200, r.status_code)

    def decide(self, action, **extra):
        return self.client.post(f"/api/threats/{self.profile()['red_file']['id']}/decision", json={"action": action, **extra})

    def kinds(self, case):
        return [s["kind"] for s in self.client.get("/api/activity", params={"case_id": case["id"]}).json()["items"]]

    def test_red_file_after_first_and_three_more(self):
        first = self.cases(3)
        self.assertIsNone(self.profile()["red_file"])
        self.assertNotIn("red_file", self.kinds(first[-1]))
        fourth = self.case(4)
        p = self.profile()
        self.assertEqual((4, 4, "open"), (p["incident_count"], p["threshold"], p["red_file"]["status"]))
        self.assertEqual(["reputation", "red_file", "provider_escalation", "completed"], self.kinds(fourth)[-4:])
        self.assertEqual({c["id"] for c in first + [fourth]}, {i["case_id"] for i in p["incidents"]})
        self.assertEqual((first[0]["created_at"], fourth["created_at"]), (p["first_seen"], p["last_seen"]))
        self.assertIn("PIN or code theft", [x["name"] for x in p["patterns"]])
        self.assertTrue(all(i["evidence"] for i in p["incidents"]) and p["recommended_actions"])

    def test_threshold_is_configurable_and_validated(self):
        for raw, expected in (("2", 2), ("100", 100), ("", 4)):
            with patch.dict(os.environ, {"AAMIN_RED_FILE_THRESHOLD": raw}):
                self.assertEqual(expected, reputation.threshold())
        for raw in ("1", "0", "-3", "many", "2.5", "101"):
            with self.subTest(raw=raw), patch.dict(os.environ, {"AAMIN_RED_FILE_THRESHOLD": raw}), self.assertLogs("uvicorn.error"):
                self.assertEqual(4, reputation.threshold())
        with patch.dict(os.environ, {"AAMIN_RED_FILE_THRESHOLD": "2"}):
            self.cases(2)
            self.assertIsNotNone(self.profile()["red_file"])

    def test_duplicates_count_once(self):
        for _ in range(5):
            self.case(1)
        self.case(1, PIN.upper() + "!!")
        a = self.case(2, "Waxaan kuu diray $85 si khalad ah. Fadlan ii soo celi hadda.")
        b = self.case(2, "Waxaan kuu diray $90 si khalad ah. Fadlan ii soo celi hadda.")
        p = self.profile()
        self.assertEqual(2, p["incident_count"])
        self.assertIsNone(p["red_file"])
        self.assertEqual("Repeat of " + a["id"], next(x["reason"] for x in p["excluded"] if x["case_id"] == b["id"]))
        # The same text sent to another customer is a separate incident.
        self.case(3)
        self.assertEqual(3, self.profile()["incident_count"])

    def test_dismissed_cases_and_their_replays_do_not_count(self):
        cases = self.cases(3)
        self.decide_case(cases[0], "dismiss")
        self.assertEqual(2, self.profile()["incident_count"])
        replay = self.case(1)
        self.assertEqual(2, self.profile()["incident_count"])
        self.assertIn("Repeat of a dismissed event", [x["reason"] for x in self.profile()["excluded"] if x["case_id"] == replay["id"]])
        self.case(4)
        self.assertIsNone(self.profile()["red_file"])
        self.case(5)
        self.assertIsNotNone(self.profile()["red_file"])

    def test_dismissal_corrects_the_provider_and_prevents_blocking(self):
        cases = self.cases(4)
        self.decide_case(cases[1], "dismiss")
        p = self.profile()
        self.assertEqual(["created", "correction"], [e["kind"] for e in p["red_file"]["escalations"]])
        self.assertNotIn("block_sender", p["red_file"]["allowed_actions"])
        self.assertEqual(409, self.decide("block_sender", spoofing_considered=True).status_code)

    def test_only_evidence_supported_high_risk_counts(self):
        self.case(1, "Salaan, kulanku waa berri.")  # medium: unknown sender only
        ctx = create_context("pin_request", overrides={"customer": "DEMO-2", "sender": "DEMO-950", "sms": "Salaan walaal"})
        real = pipeline.analyze

        def opinion(*args, **kwargs):  # the model says high, but nothing in the case supports it
            result = real(*args, **kwargs)
            result["risk"] = result["verdicts"]["final"]["risk"] = "high"
            return result
        with patch.object(pipeline, "analyze", opinion):
            case = pipeline.investigate(ctx, source="manual")
        self.assertIsNone(self.profile())
        self.assertEqual("High risk without independent evidence in this case", reputation.assess(case)[1])

    def test_history_cannot_confirm_itself(self):
        case = {"analysis": {"risk": "high", "trace": [], "verdicts": {"rules": {"signals": [
            {"code": "repeat_sender", "severity": "high"}, {"code": "recurring_pattern", "severity": "medium"}]}}}}
        self.assertEqual([], reputation.assess(case)[0])

    def test_verified_name_gets_a_spoofing_alert_that_cannot_block(self):
        self.case(9, "Waxaad $25 ka heshay DEMO-311. Mahadsanid.", scenario="genuine_credit", verified_sender=True)
        self.assertIsNone(self.profile())  # an ordinary verified sender is not listed
        self.cases(4, verified_sender=False)  # the same name, now unverified: likely spoofed
        p = self.profile()
        self.assertTrue(p["spoofing"])
        self.assertNotIn("block_sender", p["red_file"]["allowed_actions"])
        self.assertEqual("possible_spoofing", p["red_file"]["escalations"][0]["report"]["type"])
        self.assertIn("Do not block", p["recommended_actions"][0])
        r = self.decide("block_sender", spoofing_considered=True)
        self.assertEqual(409, r.status_code)
        self.assertIn("spoofed", r.json()["detail"])

    def test_blocking_needs_a_person_and_a_spoofing_check(self):
        cases = self.cases(5)
        self.assertEqual("open", self.profile()["red_file"]["status"])  # nothing blocks by itself
        self.assertEqual(409, self.decide("block_sender").status_code)
        self.assertEqual("open", self.profile()["red_file"]["status"])
        blocked = self.decide("block_sender", note="Origin confirmed", spoofing_considered=True).json()
        self.assertEqual("blocked", blocked["red_file"]["status"])
        self.assertEqual(("Demo analyst", "Origin confirmed"), tuple(blocked["red_file"]["history"][0][k] for k in ("actor", "note")))
        self.assertTrue(all(store.get(c["id"])["status"] == "review" for c in cases))  # no case or transfer changed
        self.assertEqual(409, self.decide("close").status_code)
        self.assertEqual("open", self.decide("lift_block").json()["red_file"]["status"])

    def test_closed_file_reopens_for_a_person_on_new_activity(self):
        self.cases(4)
        self.assertEqual("closed", self.decide("close").json()["red_file"]["status"])
        self.case(1)  # replay
        self.assertEqual("closed", self.profile()["red_file"]["status"])
        self.case(5)
        p = self.profile()["red_file"]
        self.assertEqual("open", p["status"])
        self.assertEqual(["created", "update"], [e["kind"] for e in p["escalations"]])

    def test_escalation_is_minimal_simulated_and_not_repeated(self):
        self.cases(4)
        for _ in range(3):
            reputation.sync("DEMO-950")
        store.init()
        reputation.sync_all()
        sent = self.profile()["red_file"]["escalations"]
        self.assertEqual(1, len(sent))
        text = json.dumps(sent[0]["report"])
        self.assertNotIn("Akoonkaaga", text)
        self.assertNotIn("DEMO-1\"", text)
        self.assertNotIn("customer\"", text)

    def test_histories_cannot_be_rewritten(self):
        self.cases(4)
        self.decide("monitor")
        for table, column in (("provider_escalations", "summary"), ("red_file_decisions", "note")):
            with self.subTest(table=table), self.assertRaises(sqlite3.IntegrityError), store.connect() as c:
                c.execute(f"UPDATE {table} SET {column}='changed'")

    def test_saved_cases_are_counted_at_startup(self):
        self.cases(4)
        with store.connect() as c:
            c.execute("DELETE FROM red_files")
        reputation.sync_all()
        self.assertIsNotNone(self.profile()["red_file"])

    def test_sender_spelling_does_not_split_the_count(self):
        self.cases(2)
        self.cases(2, start=3, sender=" demo-950 ")
        self.assertEqual(4, self.profile()["incident_count"])

    def test_stream_creates_one_red_file_even_when_replayed(self):
        for _ in range(2):
            self.client.post("/api/stream/start")
            self.stream._thread.join(60)
        files = [s for s in self.client.get("/api/threats").json()["senders"] if s["red_file"]]
        self.assertEqual([("DEMO-901", 4)], [(s["sender"], s["incident_count"]) for s in files])
        self.assertEqual(1, len(files[0]["red_file"]["escalations"]))

    def test_reputation_problem_does_not_lose_the_case(self):
        with patch.object(reputation, "sync", side_effect=RuntimeError("synthetic")), self.assertLogs("uvicorn.error"):
            case = self.case(1)
        self.assertEqual("completed", self.kinds(case)[-1])

    def test_api_safeguards_and_reset(self):
        self.cases(4)
        url = f"/api/threats/{self.profile()['red_file']['id']}/decision"
        self.assertEqual(403, self.client.post(url, json={"action": "monitor"}, headers={"Origin": "http://evil.example"}).status_code)
        self.assertEqual(422, self.client.post(url, json={"action": "delete"}).status_code)
        self.assertEqual(404, self.client.post("/api/threats/RF-NONE/decision", json={"action": "monitor"}).status_code)
        self.assertEqual(200, self.client.delete("/api/cases").status_code)
        self.assertEqual([], self.client.get("/api/threats").json()["senders"])


if __name__ == "__main__":
    unittest.main()
