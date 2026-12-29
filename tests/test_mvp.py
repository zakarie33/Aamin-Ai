import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import httpx

from backend.scenarios import SCENARIOS, create_context
from backend.agent import TOOL_DESCRIPTIONS, analyze

class AgentTests(unittest.TestCase):
    def test_four_fixtures_offline(self):
        for name, fixture in SCENARIOS.items():
            with self.subTest(name=name), patch.dict(os.environ, {"OPENROUTER_API_KEY": ""}):
                result = analyze(create_context(name))
                self.assertEqual(fixture["expected"], result["risk"])
                self.assertEqual(result["mode"], "offline_rules")
                self.assertEqual({t["tool"] for t in result["trace"]}, set(TOOL_DESCRIPTIONS))
                self.assertEqual(result["warning"] is not None, result["risk"] != "low")

    def test_model_tool_call_loop_and_policy_floor(self):
        calls = []
        def handler(req):
            payload = json.loads(req.content)
            self.assertIn("tools", payload)
            calls.append(payload)
            if len(calls) == 1:
                message = {"role": "assistant", "content": None, "tool_calls": [
                    {"id": f"call_{i}", "type": "function", "function": {"name": n, "arguments":"{}"}}
                    for i,n in enumerate(TOOL_DESCRIPTIONS)]}
            else:
                tool_messages = [m for m in payload["messages"] if m["role"] == "tool"]
                self.assertEqual(len(tool_messages), len(TOOL_DESCRIPTIONS))
                self.assertFalse(json.loads(tool_messages[0]["content"])["match"])
                message = {"role":"assistant","content":json.dumps({"risk":"low","summary":"No issue","explanation":"Testing policy floor"})}
            return httpx.Response(200,json={"choices":[{"message":message}]})
        with patch.dict(os.environ, {"OPENROUTER_API_KEY":"mock-test-key"}), httpx.Client(transport=httpx.MockTransport(handler)) as client:
            result = analyze(create_context("fake_refund"), client=client)
        self.assertEqual(result["mode"], "openrouter")
        self.assertEqual(result["risk"], "high")
        self.assertEqual(len(calls), 2)
        self.assertTrue(all(x["origin"]=="OpenRouter agent" for x in result["trace"]))

    def test_model_provider_error_fallback(self):
        with patch.dict(os.environ, {"OPENROUTER_API_KEY":"mock-test-key"}), patch("backend.openrouter.time.sleep"), httpx.Client(transport=httpx.MockTransport(lambda _:httpx.Response(429,json={}))) as client:
            result=analyze(create_context("fake_refund"),client=client)
        self.assertEqual(result["mode"],"offline_rules")
        self.assertEqual(result["fallback_reason"],"HTTPStatusError")

    def test_api_review_and_persistence(self):
        from fastapi.testclient import TestClient
        from backend import store
        from backend.main import app
        with tempfile.TemporaryDirectory() as tmp, patch.object(store,"DB",Path(tmp)/"test.db"),patch.dict(os.environ,{"OPENROUTER_API_KEY":""}):
            with TestClient(app, base_url="http://127.0.0.1") as client:
                self.assertEqual(len(client.get("/api/scenarios").json()),4)
                self.assertEqual(client.get("/api/cases").json(),[])
                case=client.post("/api/run",json={"scenario_id":"fake_refund"}).json()
                self.assertEqual(case["status"],"review")
                self.assertEqual(client.get("/api/cases").json()[0]["id"],case["id"])
                self.assertTrue(any(e.get("status")=="pending" for e in case["context"]["events"]))
                decision=client.post(f"/api/cases/{case['id']}/decision",json={"action":"simulate_hold","note":"Reviewed."})
                self.assertEqual(decision.status_code,200)
                self.assertEqual(decision.json()["status"],"held")
                self.assertTrue(any(e.get("status")=="held (simulated)" for e in decision.json()["context"]["events"]))
                self.assertEqual(client.post(f"/api/cases/{case['id']}/decision",json={"action":"dismiss"}).status_code,409)
                safe=client.post("/api/run",json={"scenario_id":"genuine_credit"}).json()
                self.assertEqual(safe["status"],"cleared")
                self.assertEqual(client.post(f"/api/cases/{safe['id']}/decision",json={"action":"simulate_hold"}).status_code,409)
                self.assertEqual(client.delete("/api/cases").status_code,200)
                self.assertEqual(client.get("/api/cases").json(),[])

if __name__ == "__main__":
    unittest.main()
