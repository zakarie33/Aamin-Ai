"""Live-path tests using a mocked provider. No network access and no real key."""
import json
import os
import unittest
from unittest.mock import patch
import httpx

from backend import openrouter
from backend.agent import TOOL_DESCRIPTIONS, analyze
from backend.scenarios import create_context

KEY = "mock-secret-key"
TOOLS = {"role": "assistant", "content": None, "tool_calls": [
    {"id": f"c{i}", "type": "function", "function": {"name": n, "arguments": "{}"}} for i, n in enumerate(TOOL_DESCRIPTIONS)]}


def say(content):
    return {"role": "assistant", "content": content}


def answer(risk, summary="MODEL"):
    return say(json.dumps({"risk": risk, "summary": summary, "explanation": "Model explanation"}))


def ok(message, **extra):
    return httpx.Response(200, json={"choices": [{"message": message}], **extra})


class OpenRouterTests(unittest.TestCase):
    def setUp(self):
        self.now, self.sleeps, self.payloads = 0.0, [], []

        def sleep(seconds):
            self.sleeps.append(seconds)
            self.now += seconds
        for p in (patch.dict(os.environ, {"OPENROUTER_API_KEY": KEY}),
                  patch.object(openrouter.time, "sleep", sleep),
                  patch.object(openrouter.time, "monotonic", lambda: self.now)):
            p.start()
            self.addCleanup(p.stop)

    def run_with(self, *steps, scenario="fake_refund", sms=None):
        """Each step is a response, an exception or a callable; the last one repeats."""
        def handler(request):
            step = steps[min(len(self.payloads), len(steps) - 1)]
            self.payloads.append(json.loads(request.content))
            step = step(request) if callable(step) else step
            if isinstance(step, Exception):
                raise step
            return step
        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            result = analyze(create_context(scenario, sms), client=client)
        self.assertNotIn(KEY, json.dumps(result))
        return result

    def assert_fallback(self, result, code):
        self.assertEqual(("offline_rules", code), (result["mode"], result["fallback_code"]))
        self.assertEqual("high", result["risk"])
        self.assertEqual("failed", result["verdicts"]["llm"]["status"])
        self.assertEqual("rules_only", result["verdicts"]["final"]["decided_by"])
        self.assertEqual("failed", result["usage"]["outcome"])

    def test_rules_override_is_disclosed(self):
        r = self.run_with(ok(TOOLS), ok(answer("low")))
        v = r["verdicts"]
        self.assertEqual(("low", "high", "high"), (v["llm"]["risk"], v["rules"]["risk"], v["final"]["risk"]))
        self.assertEqual("rules", v["final"]["decided_by"])
        self.assertEqual("MODEL", v["llm"]["summary"])
        self.assertEqual("Unverified refund request", r["summary"])

    def test_model_can_escalate(self):
        r = self.run_with(ok(TOOLS), ok(answer("high")), scenario="genuine_credit")
        self.assertEqual("low", r["verdicts"]["rules"]["risk"])
        self.assertEqual(("high", "llm", "MODEL"), (r["risk"], r["verdicts"]["final"]["decided_by"], r["summary"]))
        self.assertIsNotNone(r["warning"])

    def test_agreement(self):
        r = self.run_with(ok(TOOLS), ok(answer("high")))
        self.assertEqual("agreement", r["verdicts"]["final"]["decided_by"])

    def test_not_configured(self):
        with patch.dict(os.environ, {"OPENROUTER_API_KEY": ""}):
            r = analyze(create_context("fake_refund"))
        self.assertEqual("not_configured", r["verdicts"]["llm"]["status"])
        self.assertIsNone(r["usage"])

    def test_transient_errors_are_retried(self):
        for failure in (httpx.Response(503), httpx.Response(429, headers={"retry-after": "2"}),
                        httpx.ConnectError("x"), httpx.ReadTimeout("x"),
                        httpx.Response(200, json={"error": {"code": 502, "message": "x"}})):
            with self.subTest(failure=failure):
                self.payloads.clear()
                r = self.run_with(failure, ok(TOOLS), ok(answer("high")))
                self.assertEqual("openrouter", r["mode"])
                self.assertEqual((3, 1), (r["usage"]["requests"], r["usage"]["retries"]))
        self.assertIn(2.0, self.sleeps)

    def test_retry_budget(self):
        r = self.run_with(httpx.Response(503))
        self.assert_fallback(r, "provider_error")
        self.assertEqual(1 + openrouter.MAX_RETRIES, len(self.payloads))

    def test_permanent_errors_are_not_retried(self):
        for status, code in ((400, "bad_request"), (401, "auth"), (402, "credits"), (404, "bad_request")):
            with self.subTest(status=status):
                self.payloads.clear()
                self.assert_fallback(self.run_with(httpx.Response(status, text="private diagnostics")), code)
                self.assertEqual(1, len(self.payloads))

    def test_long_retry_after_falls_back_at_once(self):
        self.assert_fallback(self.run_with(httpx.Response(429, headers={"retry-after": "60"})), "rate_limited")
        self.assertEqual([], self.sleeps)

    def test_total_deadline(self):
        def slow(_):
            self.now += 19
            return ok(say("still thinking"))
        self.assert_fallback(self.run_with(slow), "timeout")
        self.assertLessEqual(self.now, openrouter.TOTAL_SECONDS + openrouter.REQUEST_SECONDS)

    def test_trickling_response_is_cut_off(self):
        def trickle(_):
            def body():
                while True:
                    self.now += 5
                    yield b" "
            return httpx.Response(200, content=body())
        self.assert_fallback(self.run_with(trickle), "timeout")
        self.assertLessEqual(self.now, openrouter.TOTAL_SECONDS + 10)

    def test_answer_in_prose_is_accepted(self):
        r = self.run_with(ok(TOOLS), ok(say('Here it is:\n```json\n{"risk":"High","summary":"s","explanation":"e"}\n``` Done {ok}')))
        self.assertEqual("openrouter", r["mode"])
        self.assertEqual("high", r["verdicts"]["llm"]["risk"])

    def test_invalid_answer_gets_one_repair(self):
        self.assertEqual("openrouter", self.run_with(ok(TOOLS), ok(say("High risk")), ok(answer("high")))["mode"])
        self.payloads.clear()
        self.assert_fallback(self.run_with(ok(TOOLS), ok(say("[1]"))), "invalid_response")
        self.assertEqual(3, len(self.payloads))

    def test_contradictory_answers_are_rejected(self):
        both = say(answer("low")["content"] + answer("high")["content"])
        self.assert_fallback(self.run_with(ok(TOOLS), ok(both)), "invalid_response")

    def test_malformed_bodies(self):
        for response in (httpx.Response(200, text="<html>"), httpx.Response(200, json=[]), httpx.Response(200, json={"choices": []}),
                         ok({"role": "assistant", "tool_calls": ["x"]}), ok({"role": "assistant", "tool_calls": 5})):
            with self.subTest(body=response.text):
                self.payloads.clear()
                self.assert_fallback(self.run_with(response), "invalid_response")

    def test_bad_tool_arguments_do_not_run_or_crash(self):
        bad = {"role": "assistant", "content": None, "tool_calls": [
            {"id": "a", "function": {"name": "verify_credit", "arguments": '{"account":"other"}'}},
            {"id": "b", "function": {"name": "verify_credit", "arguments": "{broken"}},
            {"id": "c", "function": {"name": "send_money", "arguments": "{}"}}]}
        r = self.run_with(ok(bad), ok(TOOLS), ok(answer("high")))
        replies = [m for m in self.payloads[1]["messages"] if m["role"] == "tool"]
        self.assertEqual(3, len(replies))
        self.assertTrue(all("error" in json.loads(m["content"]) for m in replies))
        self.assertEqual("openrouter", r["mode"])

    def test_usage_is_totalled(self):
        usage = {"prompt_tokens": 100, "completion_tokens": 10, "cost": 0.001}
        r = self.run_with(ok(TOOLS, usage=usage), ok(answer("high"), usage=usage))
        self.assertEqual((200, 20, 0.002), tuple(r["usage"][k] for k in ("prompt_tokens", "completion_tokens", "cost")))

    def test_provider_never_receives_phone_numbers_or_codes(self):
        self.run_with(ok(TOOLS), ok(answer("high")), sms="Wac 0635550100, PIN 4321, soo celi $150")
        sent = json.dumps(self.payloads)
        self.assertNotIn("0635550100", sent)
        self.assertNotIn("4321", sent)
        self.assertIn("$150", sent)


if __name__ == "__main__":
    unittest.main()
