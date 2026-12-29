"""Automatic stream, live activity and decision history through the real API. Offline rules only."""
import json
import os
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient

from tests.support import fast_database
from backend import main, pipeline, store
from backend.scenarios import STREAM
from backend.stream import Stream


class OperationsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.stream = Stream(interval=0)
        for p in (fast_database(), patch.object(store, "DB", Path(tmp.name) / "test.db"), patch.object(main, "stream", self.stream),
                  patch.dict(os.environ, {"OPENROUTER_API_KEY": "", "AAMIN_STREAM_AUTOSTART": ""})):
            p.start()
            self.addCleanup(p.stop)
        main._runs.clear()
        self.client = TestClient(main.app, base_url="http://127.0.0.1:8000")
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)

    def finish_stream(self):
        self.stream._thread.join(30)
        self.assertFalse(self.stream.status()["running"])

    def decide(self, case_id, action, note="Checked"):
        return self.client.post(f"/api/cases/{case_id}/decision", json={"action": action, "note": note})

    def test_stream_investigates_without_input(self):
        self.assertEqual([], self.client.get("/api/cases").json())  # nothing runs until the feed is started
        self.assertEqual(200, self.client.post("/api/stream/start").status_code)
        self.finish_stream()
        cases = self.client.get("/api/cases").json()
        self.assertEqual(len(STREAM), len(cases))
        self.assertTrue(all(c["context"]["source"] == "stream" and c["decision"] is None for c in cases))
        self.assertNotIn("held", {c["status"] for c in cases})
        repeated = next(c for c in cases if c["context"]["customer"] == "DEMO-105")
        self.assertIn("repeat_sender", {s["code"] for s in repeated["analysis"]["verdicts"]["rules"]["signals"]})
        steps = self.client.get("/api/activity", params={"case_id": repeated["id"]}).json()["items"]
        kinds = [s["kind"] for s in steps]
        self.assertEqual(["event", "event", "event", "started"], kinds[:4])
        self.assertEqual("completed", kinds[-1])
        self.assertTrue({"tool_call", "evidence", "risk", "alert", "recommendation"} <= set(kinds))

    def test_replaying_the_stream_does_not_inflate_risk(self):
        risks = []
        for _ in range(2):
            self.client.post("/api/stream/start")
            self.finish_stream()
            risks.append([c["analysis"]["risk"] for c in self.client.get("/api/cases").json()[:len(STREAM)]])
        uncertain = len(STREAM) - 1 - 2
        self.assertEqual(["medium", "medium"], [r[uncertain] for r in risks])

    def test_stream_controls(self):
        self.stream.interval = 30
        self.assertEqual(200, self.client.post("/api/stream/start").status_code)
        self.assertEqual(409, self.client.post("/api/stream/start").status_code)
        self.assertEqual(409, self.client.delete("/api/cases").status_code)
        self.client.post("/api/stream/stop")
        self.finish_stream()
        self.assertEqual(200, self.client.delete("/api/cases").status_code)
        self.assertEqual(403, self.client.post("/api/stream/start", headers={"Origin": "http://evil.example"}).status_code)

    def test_autostart_is_opt_in(self):
        for value, expected in (("", False), ("0", False), ("1", True)):
            stream = Stream(interval=30)
            with self.subTest(value=value), patch.object(main, "stream", stream), \
                    patch.dict(os.environ, {"AAMIN_STREAM_AUTOSTART": value}), TestClient(main.app, base_url="http://127.0.0.1"):
                self.assertEqual(expected, stream.status()["running"])
            self.assertFalse(stream.status()["running"])  # shut down with the server

    def test_one_failed_incident_does_not_stop_the_feed(self):
        real, count = pipeline.analyze, []

        def flaky(ctx, **kwargs):
            count.append(1)
            if len(count) == 2:
                raise RuntimeError("synthetic failure")
            return real(ctx, **kwargs)
        with patch.object(pipeline, "analyze", flaky), self.assertLogs("uvicorn.error"):
            self.client.post("/api/stream/start")
            self.finish_stream()
        self.assertEqual(len(STREAM) - 1, len(self.client.get("/api/cases").json()))
        self.assertEqual([], pipeline.active_cases())
        self.assertIn("failed", {i["kind"] for i in self.client.get("/api/activity").json()["items"]})

    def test_steps_are_visible_while_the_investigation_runs(self):
        real, observed = pipeline.analyze, {}

        def watched(ctx, *, emit, **kwargs):
            def spy(kind, **data):
                emit(kind, **data)
                if kind == "tool_call" and not observed:
                    observed.update(self.client.get("/api/activity").json())
                    observed["saved"] = self.client.get("/api/cases").json()
                    observed["reset"] = pipeline.reset()
            return real(ctx, emit=spy, **kwargs)
        with patch.object(pipeline, "analyze", watched):
            self.client.post("/api/stream/start")
            deadline = time.monotonic() + 20
            while "reset" not in observed and time.monotonic() < deadline:
                time.sleep(0.02)
            self.stream.stop()
            self.finish_stream()
        self.assertEqual(1, len(observed["active"]))
        self.assertEqual("tool_call", observed["items"][-1]["kind"])
        self.assertEqual([], observed["saved"])
        self.assertIs(False, observed["reset"])

    def test_activity_cursor(self):
        self.client.post("/api/run", json={"scenario_id": "fake_refund"})
        first = self.client.get("/api/activity").json()["items"]
        self.assertEqual([], self.client.get("/api/activity", params={"after": first[-1]["id"]}).json()["items"])
        self.client.post("/api/run", json={"scenario_id": "pin_request"})
        later = self.client.get("/api/activity", params={"after": first[-1]["id"]}).json()["items"]
        self.assertTrue(later and all(i["id"] > first[-1]["id"] for i in later))
        self.assertEqual(422, self.client.get("/api/activity", params={"after": -1}).status_code)

    def test_escalated_case_accepts_later_decision_with_history(self):
        case = self.client.post("/api/run", json={"scenario_id": "fake_refund"}).json()
        self.assertEqual([], case["history"])
        self.assertEqual("escalated", self.decide(case["id"], "escalate", "Needs a senior view").json()["status"])
        self.assertEqual(409, self.decide(case["id"], "escalate").status_code)
        held = self.decide(case["id"], "simulate_hold", "Confirmed").json()
        self.assertEqual("held", held["status"])
        self.assertEqual("held (simulated)", held["context"]["events"][-1]["status"])
        self.assertEqual([("escalate", "Needs a senior view", "review", "escalated"), ("simulate_hold", "Confirmed", "escalated", "held")],
                         [(h["action"], h["note"], h["from_status"], h["to_status"]) for h in held["history"]])
        for action in ("dismiss", "escalate", "simulate_hold"):
            self.assertEqual(409, self.decide(case["id"], action).status_code)
        self.assertEqual(2, len(self.client.get("/api/cases").json()[0]["history"]))
        steps = self.client.get("/api/activity", params={"case_id": case["id"]}).json()["items"]
        self.assertEqual(2, sum(s["kind"] == "decision" for s in steps))

    def test_escalated_without_transfer_cannot_be_held(self):
        case = self.client.post("/api/run", json={"scenario_id": "pin_request"}).json()
        self.decide(case["id"], "escalate")
        self.assertEqual(409, self.decide(case["id"], "simulate_hold").status_code)
        dismissed = self.decide(case["id"], "dismiss").json()
        self.assertEqual(["escalate", "dismiss"], [h["action"] for h in dismissed["history"]])

    def test_history_cannot_be_rewritten(self):
        case = self.client.post("/api/run", json={"scenario_id": "fake_refund"}).json()
        self.decide(case["id"], "escalate")
        with self.assertRaises(sqlite3.IntegrityError), store.connect() as c:
            c.execute("UPDATE decisions SET note='changed'")
        self.assertEqual("Checked", store.get(case["id"])["history"][0]["note"])

    def test_old_decisions_are_carried_over_once(self):
        case = self.client.post("/api/run", json={"scenario_id": "fake_refund"}).json()
        old = {"action": "escalate", "note": "Before upgrade", "at": store.now(), "simulation_only": True, "actor": "Demo analyst"}
        with store.connect() as c:
            c.execute("UPDATE cases SET status='escalated', decision=? WHERE id=?", (json.dumps(old), case["id"]))
        store.init()
        store.init()
        self.assertEqual(["Before upgrade"], [h["note"] for h in store.get(case["id"])["history"]])
        self.assertEqual("dismissed", self.decide(case["id"], "dismiss").json()["status"])


if __name__ == "__main__":
    unittest.main()
