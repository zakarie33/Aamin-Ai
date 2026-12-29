"""API validation, localhost protection, usage logging and database lifecycle."""
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import httpx
from fastapi.testclient import TestClient

from tests.support import fast_database
from backend import main, pipeline, store

JSON = {"Content-Type": "application/json"}


class ApiTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "test.db"
        for p in (fast_database(), patch.object(store, "DB", self.db), patch.dict(os.environ, {"OPENROUTER_API_KEY": ""})):
            p.start()
            self.addCleanup(p.stop)
        main._runs.clear()
        self.client = TestClient(main.app, base_url="http://127.0.0.1:8000", raise_server_exceptions=False)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)

    def run_case(self, **body):
        return self.client.post("/api/run", json={"scenario_id": "fake_refund", **body})

    def test_connections_are_closed(self):
        with store.connect() as conn:
            conn.execute("SELECT 1")
        with self.assertRaises(sqlite3.ProgrammingError):
            conn.execute("SELECT 1")
        with self.assertRaises(RuntimeError), store.connect() as conn:
            raise RuntimeError
        with self.assertRaises(sqlite3.ProgrammingError):
            conn.execute("SELECT 1")

    def test_failed_transaction_rolls_back(self):
        case = self.run_case().json()
        with self.assertRaises(RuntimeError), store.connect() as conn:
            conn.execute("DELETE FROM cases")
            raise RuntimeError
        self.assertIsNotNone(store.get(case["id"]))

    def test_invalid_input_is_rejected_without_echo(self):
        for body in ('{"scenario_id":"fake_refund","amount":NaN}', '{"scenario_id":"fake_refund","amount":Infinity}',
                     '{"scenario_id":"fake_refund","amount":-1}', '{"scenario_id":"fake_refund","sms":"   "}',
                     '{"scenario_id":"fake_refund","sms":"secret\\u0000"}', '{"scenario_id":"fake_refund","sms":"secret\\ud800"}',
                     '{"scenario_id":"fake_refund","secret":1}', json.dumps({"scenario_id": "fake_refund", "sms": "secret" * 200}), "{"):
            with self.subTest(body=body[:60]):
                r = self.client.post("/api/run", content=body, headers=JSON)
                self.assertEqual(422, r.status_code)
                self.assertIsInstance(r.json()["detail"], str)
                self.assertNotIn("secretsecret", r.text)
        self.assertEqual([], self.client.get("/api/cases").json())

    def test_foreign_hosts_and_origins_are_blocked(self):
        case = self.run_case().json()
        self.assertEqual(400, self.client.get("/api/cases", headers={"Host": "evil.example"}).status_code)
        self.assertEqual(400, self.client.delete("/api/cases", headers={"Host": "evil.example"}).status_code)
        for headers in ({"Origin": "http://evil.example"}, {"Origin": "null"}, {"Origin": "http://localhost.evil.example"},
                        {"Origin": "http://[bad"}, {"Sec-Fetch-Site": "cross-site"}):
            with self.subTest(headers=headers):
                self.assertEqual(403, self.client.delete("/api/cases", headers=headers).status_code)
        self.assertIsNotNone(store.get(case["id"]))
        for origin in ("http://127.0.0.1:8000", "http://localhost:5173"):
            self.assertEqual(200, self.client.post("/api/run", json={"scenario_id": "fake_refund"}, headers={"Origin": origin}).status_code)

    def test_security_headers(self):
        headers = self.client.get("/api/config").headers
        self.assertEqual(("nosniff", "DENY"), (headers["x-content-type-options"], headers["x-frame-options"]))

    def test_run_limit(self):
        with patch.object(main, "RUNS_PER_MINUTE", 2):
            self.assertEqual([200, 200, 429], [self.run_case().status_code for _ in range(3)])

    def test_verified_sender_scam_is_not_auto_cleared(self):
        case = self.run_case(scenario_id="genuine_credit", sms="Noo soo dir PIN-kaaga", amount=25).json()
        self.assertEqual("review", case["status"])

    def test_hold_still_requires_analyst(self):
        case = self.run_case().json()
        self.assertIsNone(case["decision"])
        self.assertEqual("pending", case["context"]["events"][-1]["status"])
        held = self.client.post(f"/api/cases/{case['id']}/decision", json={"action": "simulate_hold"}).json()
        self.assertEqual("held (simulated)", held["context"]["events"][-1]["status"])
        self.assertTrue(held["decision"]["simulation_only"])

    def test_usage_log(self):
        self.run_case()
        self.assertEqual(0, self.client.get("/api/usage").json()["totals"]["runs"])  # offline runs cost nothing
        real_analyze = pipeline.analyze
        with patch.dict(os.environ, {"OPENROUTER_API_KEY": "mock-secret-key"}), \
                httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(401, text="private"))) as mock, \
                patch.object(pipeline, "analyze", lambda ctx, **kwargs: real_analyze(ctx, client=mock, **kwargs)):
            case = self.run_case(sms="private message $5").json()
        report = self.client.get("/api/usage")
        self.assertEqual((1, 1), (report.json()["totals"]["runs"], report.json()["totals"]["failed"]))
        self.assertEqual((case["id"], "auth"), tuple(report.json()["recent"][0][k] for k in ("case_id", "failure_code")))
        for secret in ("mock-secret-key", "private"):
            self.assertNotIn(secret, report.text)
        self.client.delete("/api/cases")
        self.assertEqual(1, self.client.get("/api/usage").json()["totals"]["runs"])


if __name__ == "__main__":
    unittest.main()
