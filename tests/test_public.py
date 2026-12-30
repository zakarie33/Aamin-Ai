"""Public demo mode: private workspaces, locked administration, limits and deployment files."""
import json
import os
import re
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from backend import agent, main, pipeline, public, store
from tests.support import fast_database

SITE = "aamin-demo.up.railway.app"
ADMIN = {"X-Admin-Token": "synthetic-admin-token-123"}
PIN = "Akoonkaaga waa la xirayaa. Noo soo dir PIN-kaaga hadda."


class PublicTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "aamin.sqlite3"
        for p in (fast_database(), patch.object(store, "DB", self.db), patch.object(public, "workspaces", public.Workspaces()),
                  patch.dict(os.environ, {"OPENROUTER_API_KEY": "", "DEMO_MODE": "1", "RAILWAY_PUBLIC_DOMAIN": SITE, "ALLOWED_HOSTS": "demo.example",
                                          "ADMIN_TOKEN": ADMIN["X-Admin-Token"], "DAILY_LLM_LIMIT": "", "RAILWAY_PROJECT_ID": "", "AAMIN_RED_FILE_THRESHOLD": ""})):
            p.start()
            self.addCleanup(p.stop)
        self.fresh_limits()
        self.addCleanup(self.fresh_limits)

    def fresh_limits(self):
        main._runs.clear()
        public.windows.clear()
        public.budget.reset()

    def visitor(self, open_page=True, ip="203.0.113.5"):
        client = TestClient(main.app, base_url="https://" + SITE, headers={"X-Real-IP": ip})
        client.__enter__()
        self.addCleanup(client.__exit__, None, None, None)
        if open_page:
            self.assertEqual(200, client.get("/").status_code)
        return client

    def run_case(self, client, sms=PIN, **body):
        r = client.post("/api/run", json={"scenario_id": "own_message", "sms": sms, **body})
        self.assertEqual(200, r.status_code, r.text)
        return r.json()

    def finish(self, client):
        for _ in range(600):
            if not client.get("/api/activity").json()["stream"]["running"]:
                return
            time.sleep(.05)
        self.fail("The stream did not finish")

    def test_visitors_never_see_each_other(self):
        a, b = self.visitor(), self.visitor()
        case = self.run_case(a)
        self.assertEqual([case["id"]], [c["id"] for c in a.get("/api/cases").json()])
        self.assertEqual([], b.get("/api/cases").json())
        self.assertEqual([], b.get("/api/activity").json()["items"])
        self.assertEqual([], b.get("/api/activity", params={"case_id": case["id"]}).json()["items"])
        self.assertEqual(404, b.post(f"/api/cases/{case['id']}/decision", json={"action": "dismiss"}).status_code)
        self.assertEqual("review", a.get("/api/cases").json()[0]["status"])

    def test_running_work_is_private(self):
        a, b = self.visitor(), self.visitor()
        with patch.dict(pipeline._active, {"AG-RUNNING1": ("manual", Path("someone-else.sqlite3"))}):
            self.assertEqual([], a.get("/api/activity").json()["active"])
        with patch("backend.stream.Stream._play", lambda self: self._stop.wait(5)):
            self.assertEqual(200, a.post("/api/stream/start").status_code)
            self.assertEqual((True, False), tuple(x.get("/api/activity").json()["stream"]["running"] for x in (a, b)))
            a.post("/api/stream/stop")

    def test_visitor_can_use_the_whole_demo(self):
        a = self.visitor()
        self.assertEqual([], a.get("/api/cases").json())
        next(iter(public.workspaces._open.values())).stream.interval = 0
        self.assertEqual(200, a.post("/api/stream/start").status_code)
        self.finish(a)
        self.assertEqual(10, len(a.get("/api/cases").json()))
        file = next(s["red_file"] for s in a.get("/api/threats").json()["senders"] if s["red_file"])
        self.assertEqual("blocked", a.post(f"/api/threats/{file['id']}/decision", json={"action": "block_sender", "spoofing_considered": True}).json()["red_file"]["status"])
        case = next(c for c in a.get("/api/cases").json() if c["context"]["has_pending"] and c["status"] == "review")
        self.assertEqual("held", a.post(f"/api/cases/{case['id']}/decision", json={"action": "simulate_hold"}).json()["status"])

    def test_page_starts_the_session_with_a_safe_cookie(self):
        a = self.visitor(open_page=False)
        self.assertEqual(401, a.get("/api/cases").status_code)
        self.assertEqual(200, a.get("/api/config").status_code)
        cookie = a.get("/").headers["set-cookie"]
        for part in ("HttpOnly", "Secure", "SameSite=strict"):
            self.assertIn(part, cookie)
        token = a.cookies[public.COOKIE]
        self.assertEqual([], a.get("/api/cases").json())
        a.get("/")
        self.assertEqual(token, a.cookies[public.COOKIE])
        self.assertFalse([p for p in self.db.parent.rglob("*") if token in p.name])
        for bad in ("../../aamin", "x" * 48, ""):
            self.assertFalse(public.workspaces.valid(bad))

    def test_administration_needs_the_token(self):
        a = self.visitor()
        self.run_case(a)
        for headers in ({}, {"X-Admin-Token": "wrong"}, {"X-Admin-Token": ""}):
            for method, path in (("DELETE", "/api/cases"), ("GET", "/api/usage")):
                with self.subTest(method=method, headers=headers):
                    self.assertEqual(403, a.request(method, path, headers=headers).status_code)
        self.assertEqual(1, len(a.get("/api/cases").json()))
        for weak in ("", "short"):
            with patch.dict(os.environ, {"ADMIN_TOKEN": weak}):
                self.assertEqual(403, a.delete("/api/cases", headers={"X-Admin-Token": weak}).status_code)
        self.assertEqual(200, a.get("/api/usage", headers=ADMIN).status_code)
        self.assertEqual(1, a.delete("/api/cases", headers=ADMIN).json()["removed"])
        self.assertEqual([], a.get("/api/cases").json())
        for path in ("/docs", "/redoc", "/openapi.json"):
            self.assertEqual(404, a.get(path).status_code)

    def test_only_known_hosts(self):
        a = self.visitor()
        for host, status in ((SITE, 200), ("demo.example", 200), ("evil.example", 400), (public.HEALTH_HOST, 400), ("", 400), ("[bad", 400)):
            with self.subTest(host=host):
                self.assertEqual(status, a.get("/api/config", headers={"Host": host}).status_code)
        self.assertEqual({"status": "ok"}, a.get("/health", headers={"Host": public.HEALTH_HOST}).json())
        self.assertEqual(403, a.post("/api/run", json={}, headers={"Origin": "https://evil.example"}).status_code)
        self.assertEqual(200, a.post("/api/run", json={"scenario_id": "fake_refund"}, headers={"Origin": "https://" + SITE}).status_code)

    def test_production_domain_works_without_any_host_setting(self):
        """Regression: the live site answered every request with "Invalid host header"."""
        production = "aamin-ai-production.up.railway.app"
        with patch.dict(os.environ, {"RAILWAY_PUBLIC_DOMAIN": "", "ALLOWED_HOSTS": "", "DEMO_MODE": "", "RAILWAY_PROJECT_ID": "p"}):
            self.assertEqual({production, "localhost", "127.0.0.1"}, public.hosts())
            a = self.visitor(open_page=False)
            for host in (production, production.upper(), production + ":443", "localhost", "127.0.0.1:8000"):
                with self.subTest(host=host):
                    self.assertEqual(200, a.get("/", headers={"Host": host}).status_code)
                    self.assertEqual(200, a.get("/health", headers={"Host": host}).status_code)
            for host in ("evil.example", "other.up.railway.app", "x." + production, production + ".evil.example", "evil" + production, SITE):
                with self.subTest(host=host):
                    r = a.get("/", headers={"Host": host, "X-Forwarded-Host": production})
                    self.assertEqual((400, "Invalid host header"), (r.status_code, r.json()["detail"]))
            a.get("/", headers={"Host": production})
            for origin, status in (("https://" + production, 200), ("https://evil.example", 403)):
                r = a.post("/api/run", json={"scenario_id": "fake_refund"}, headers={"Host": production, "Origin": origin, "Cookie": f"{public.COOKIE}={'a' * 48}"})
                self.assertEqual(status, r.status_code, r.text)

    def test_allowed_hosts_setting(self):
        base = public.LOCAL_HOSTS | public.SITE_HOSTS
        for value, extra in (("a.example, B.example:443", {"a.example", "b.example"}), ("https://a.example/", {"a.example"}), ('"a.example"', {"a.example"}),
                             ("*", set()), ("*.up.railway.app,a.example", {"a.example"}), (" , ", set())):
            with self.subTest(value=value), patch.dict(os.environ, {"RAILWAY_PUBLIC_DOMAIN": "", "ALLOWED_HOSTS": value}):
                self.assertEqual(base | extra, public.hosts())
        with patch.dict(os.environ, {"DEMO_MODE": "", "RAILWAY_PROJECT_ID": "", "ALLOWED_HOSTS": "a.example"}):
            self.assertEqual(public.LOCAL_HOSTS, public.hosts())  # a local copy never answers to a public name

    def test_health_reports_a_broken_database(self):
        a = self.visitor()
        with patch.object(store, "usage_since", side_effect=OSError("private path")):
            r = a.get("/health")
        self.assertEqual(503, r.status_code)
        self.assertNotIn("private", r.text)

    def test_limits_per_visitor_and_address(self):
        a, b = self.visitor(), self.visitor(ip="203.0.113.9")
        with patch.object(public, "PER_MINUTE", 2):
            codes = [a.post("/api/run", json={"scenario_id": "fake_refund"}).status_code for _ in range(3)]
            self.assertEqual([200, 200, 429], codes)
            self.assertEqual(200, b.post("/api/run", json={"scenario_id": "fake_refund"}).status_code)
        with patch.object(public, "PER_HOUR", 9):  # a stream counts as ten
            self.assertEqual(429, b.post("/api/stream/start").status_code)
        with patch.object(public, "NEW_PER_HOUR", 0):
            self.assertEqual(429, self.visitor().get("/api/cases").status_code)
        with patch.object(public, "MAX_CASES", 1):
            self.assertEqual(409, b.post("/api/run", json={"scenario_id": "fake_refund"}).status_code)
        self.assertEqual(413, a.post("/api/run", content=b"x" * (public.MAX_BODY + 1)).status_code)

    def test_daily_model_limit(self):
        a, calls = self.visitor(), []
        real = agent.analyze
        def provider(request):
            calls.append(1)
            return httpx.Response(401)
        http = httpx.Client(transport=httpx.MockTransport(provider))
        self.addCleanup(http.close)
        with patch.dict(os.environ, {"OPENROUTER_API_KEY": "synthetic-test-key", "DAILY_LLM_LIMIT": "1"}), \
                patch.object(pipeline, "analyze", lambda ctx, **kw: real(ctx, client=http, **kw)):
            first, second = self.run_case(a), self.run_case(a)
            self.assertEqual(("failed", "not_configured"), tuple(c["analysis"]["verdicts"]["llm"]["status"] for c in (first, second)))
            self.assertEqual(("high", 1), (second["analysis"]["risk"], len(calls)))
            public.budget.reset()  # as after a restart: the saved log still counts
            r = a.post("/api/copilot", json={"question": "Which senders need attention first?"})
            self.assertEqual(429, r.status_code)
            self.assertIn("00:00 UTC", r.json()["detail"])
            self.assertEqual(429, a.post("/api/extract/screenshot?synthetic=true", content=b"\x89PNG\r\n\x1a\nx").status_code)
        self.assertEqual(1, a.get("/api/usage", headers=ADMIN).json()["totals"]["runs"])

    def test_typed_personal_details_are_masked_before_saving(self):
        a = self.visitor()
        case = self.run_case(a, sms="PIN 4821 noo soo dir ama wac 0612345678")
        a.post(f"/api/cases/{case['id']}/decision", json={"action": "escalate", "note": "Call 0612345678"})
        self.assertEqual("high", case["analysis"]["risk"])
        stored = b"".join(p.read_bytes() for p in self.db.parent.rglob("*.sqlite3"))
        for secret in (b"4821", b"0612345678"):
            self.assertNotIn(secret, stored)

    def test_data_survives_a_restart(self):
        a = self.visitor()
        case = self.run_case(a)
        a.post(f"/api/cases/{case['id']}/decision", json={"action": "escalate"})
        with patch.object(public, "workspaces", public.Workspaces()):  # a new process with the same volume
            again = a.get("/api/cases").json()
        self.assertEqual([(case["id"], "escalated")], [(c["id"], c["status"]) for c in again])

    def test_old_workspaces_make_room(self):
        old, recent = self.visitor(), self.visitor()
        for client in (old, recent):
            client.get("/api/cases")
        files = {c: public.workspaces.open(c.cookies[public.COOKIE], "test") for c in (old, recent)}
        stale = time.time() - public.IDLE_SECONDS - 60
        files[old].used = stale
        os.utime(files[old].path, (stale, stale))
        self.visitor().get("/api/cases")
        self.assertEqual((False, True), (files[old].path.exists(), files[recent].path.exists()))
        with patch.object(public, "MAX_WORKSPACES", 1):
            self.assertEqual(503, self.visitor().get("/api/cases").status_code)
        self.assertTrue(files[recent].path.exists())

    def test_railway_always_gets_the_protection(self):
        for env, expected in (({"DEMO_MODE": "", "RAILWAY_PROJECT_ID": "p"}, True), ({"DEMO_MODE": "0", "RAILWAY_PROJECT_ID": "p"}, True), ({"DEMO_MODE": "", "RAILWAY_PROJECT_ID": ""}, False)):
            with self.subTest(env=env), patch.dict(os.environ, env):
                self.assertEqual(expected, public.enabled())

    def test_security_headers(self):
        h = self.visitor().get("/").headers
        self.assertIn("default-src 'self'", h["content-security-policy"])
        self.assertIn("max-age", h["strict-transport-security"])
        self.assertEqual("no-cache", h["cache-control"])


class DeploymentFileTests(unittest.TestCase):
    def read(self, name):
        return (main.ROOT / name).read_text(encoding="utf-8")

    def test_secrets_and_local_data_are_excluded(self):
        for name in (".railwayignore", ".dockerignore", ".gitignore"):
            rules = {line.replace("**/", "").rstrip("/") for line in self.read(name).splitlines()}
            for needed in (".env", ".venv", "node_modules", "data", "*.db", "*.key", "uploads", "recordings"):
                with self.subTest(file=name, rule=needed):
                    self.assertIn(needed, rules)
            self.assertTrue({"*.sqlite3", "*.sqlite3*"} & rules)

    def test_start_command(self):
        command = json.loads(re.search(r"^CMD (.+)$", self.read("Dockerfile"), re.M).group(1))[-1]
        for part in ("--host 0.0.0.0", "--port ${PORT:-8000}", "--workers 1"):
            self.assertIn(part, command)
        self.assertNotRegex(self.read("Dockerfile"), r"(?i)(ARG|ENV)[^\n]*(KEY|TOKEN)")

    def test_openrouter_is_the_only_outside_service(self):
        code = "\n".join(p.read_text(encoding="utf-8") for p in (main.ROOT / "backend").glob("*.py"))
        self.assertEqual({"openrouter.ai"}, {h for h in re.findall(r"https?://([\w.-]+\.\w+)", code) if not h.endswith(".example")})
        self.assertNotRegex(code, r"(?m)^\s*(?:import|from)\s+(?:smtplib|twilio|socket|requests|serial|subprocess)\b")

    def test_page_contains_no_credentials(self):
        for folder in ("frontend/src", "frontend/dist"):
            for p in (main.ROOT / folder).rglob("*"):
                if p.suffix in {".js", ".jsx", ".html", ".css"}:
                    self.assertNotRegex(p.read_text(encoding="utf-8"), r"sk-or-|OPENROUTER_API_KEY|ADMIN_TOKEN|Bearer ")


if __name__ == "__main__":
    unittest.main()
