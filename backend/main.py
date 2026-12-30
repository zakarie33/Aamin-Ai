from collections import deque
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Lock
from typing import Literal
from urllib.parse import urlsplit
from uuid import uuid4
import json
import logging
import os
import time
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, field_validator
from starlette.concurrency import run_in_threadpool
from starlette.routing import Match
from . import copilot, media, pipeline, public, reputation, store
from .scenarios import list_scenarios, create_context, own_message_sender, SCENARIOS
from .agent import api_key, model_name
from .signals import redact
from .stream import Stream

RUNS_PER_MINUTE = 30
_runs, _runs_lock = deque(), Lock()
log = logging.getLogger("uvicorn.error")
stream = Stream()

@asynccontextmanager
async def lifespan(app):
    store.init()
    reputation.sync_all()
    if public.enabled():
        log.info("Public demo mode: private workspaces, administrator token %s.", "set" if os.getenv("ADMIN_TOKEN") else "NOT set, so administration is off")
        log.info("Accepted host names: %s", ", ".join(sorted(public.hosts())))
        if "*" in os.getenv("ALLOWED_HOSTS", ""):
            log.warning("ALLOWED_HOSTS entries with * are ignored. List each host name in full.")
        if os.getenv("RAILWAY_PROJECT_ID") and not os.getenv("RAILWAY_VOLUME_MOUNT_PATH"):
            log.warning("No Railway volume is attached. All data will be lost at the next deployment.")
    elif os.getenv("AAMIN_STREAM_AUTOSTART", "").strip() == "1":
        stream.start()
    yield
    public.workspaces.stop()
    stream.stop(wait=5)

app = FastAPI(title="Aamin AI – synthetic fraud prevention MVP", lifespan=lifespan)

NO_WORKSPACE = {("GET", "/api/config"), ("GET", "/api/scenarios"), ("GET", "/api/usage"), ("DELETE", "/api/cases")}
DOCS = {"/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"}

def refuse(status, message):
    return JSONResponse({"detail": message}, status)

@app.middleware("http")
async def guard(request: Request, call_next):
    """Known hosts only (DNS rebinding), no writes from other websites, and a private workspace per visitor in public mode."""
    path, is_public, hosts = request.url.path, public.enabled(), public.hosts()
    host = public.hostname(request.headers.get("host"))
    if host not in hosts and not (path == "/health" and host == public.HEALTH_HOST):
        return refuse(400, "Invalid host header")
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        origin = request.headers.get("origin")
        try:
            foreign = origin is not None and urlsplit(origin).hostname not in hosts
        except ValueError:
            foreign = True
        if foreign or request.headers.get("sec-fetch-site") == "cross-site":
            return refuse(403, "Cross-site requests are not allowed.")
        if is_public and not path.startswith("/api/extract/"):  # uploads count their own bytes
            length = request.headers.get("content-length", "")
            if "transfer-encoding" in request.headers or (length and (not length.isdigit() or int(length) > public.MAX_BODY)):
                return refuse(413, "The request is too large.")
    token, space = request.cookies.get(public.COOKIE), None
    if is_public:
        if path in DOCS:
            return refuse(404, "Not available in the public demo.")
        if path.startswith("/api/") and (request.method, path) not in NO_WORKSPACE:
            if not public.workspaces.valid(token):
                return refuse(401, "Your demo session has not started. Allow cookies for this site, then reload the page.")
            try:
                space = await run_in_threadpool(public.workspaces.open, token, public.client_address(request))
            except public.Refused as e:
                return refuse(e.status, e.message)
    request.state.workspace = space
    with store.workspace(space.path if space else None):
        response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    if path in {"/", "/index.html"}:
        response.headers["Cache-Control"] = "no-cache"
    if is_public:
        response.headers["Content-Security-Policy"] = public.CSP
        if host not in public.LOCAL_HOSTS:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        if path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        elif path in {"/", "/index.html"} and request.method == "GET":
            # Set with the page itself, before its parallel API calls, so they all share one workspace.
            response.set_cookie(public.COOKIE, token if public.workspaces.valid(token) else public.workspaces.new_token(),
                                max_age=public.COOKIE_SECONDS, httponly=True, samesite="strict", secure=host not in public.LOCAL_HOSTS)
    return response

@app.exception_handler(public.Refused)
async def refused(request, exc):
    return refuse(exc.status, exc.message)

def require_admin(request: Request):
    """Only the site owner may do this in public mode. Locally the app belongs to whoever runs it."""
    if public.enabled() and not public.is_admin(request.headers.get("x-admin-token")):
        raise HTTPException(403, "This action is only available to the site administrator.")

def current_stream(request: Request):
    return request.state.workspace.stream if request.state.workspace else stream

def room_for(request: Request, cases):
    if request.state.workspace and store.case_count() + cases > public.MAX_CASES:
        raise HTTPException(409, f"Your demo workspace is full ({public.MAX_CASES} cases). It is cleared after 7 days without use.")

def need_model():
    if not public.budget.take():
        raise HTTPException(429, "The public demo has used today's live AI allowance. It starts again at 00:00 UTC.")

@app.get("/health")
def health():
    """For the hosting platform: is the process up and can it reach its database? No details, no model call."""
    try:
        store.usage_since("9999")
    except Exception:
        return refuse(503, "Database unavailable")
    return {"status": "ok"}

@app.exception_handler(RequestValidationError)
async def invalid_request(request, exc):
    # Do not echo the input: it may be sensitive, and values such as NaN cannot be serialised.
    problems = [f"{'.'.join(str(p) for p in e['loc'][1:]) or 'body'}: {e['msg']}" for e in exc.errors()[:5]]
    return JSONResponse({"detail": "Invalid request. " + "; ".join(problems)}, 422)

def clean_text(value):
    if value is None:
        return None
    if any(ord(ch) < 32 and ch not in "\n\r\t" for ch in value):
        raise ValueError("Control characters are not allowed")
    return value.strip()

class RunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scenario_id: str = Field(max_length=64)
    sms: str | None = Field(default=None, max_length=1000)
    amount: float | None = Field(default=None, ge=0, le=100000, allow_inf_nan=False)
    device: Literal["Basic phone", "Smartphone"] | None = None
    input_type: Literal["text", "screenshot", "voice_note"] = "text"

    @field_validator("sms")
    @classmethod
    def check_sms(cls, value):
        value = clean_text(value)
        if value == "":
            raise ValueError("Message cannot be empty")
        return value

class DecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["simulate_hold", "escalate", "dismiss"]
    note: str = Field(default="Reviewed in the demonstration.", max_length=500)

    @field_validator("note")
    @classmethod
    def check_note(cls, value):
        return clean_text(value) or "Reviewed in the demonstration."

class ThreatDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["block_sender", "monitor", "close", "lift_block"]
    note: str = Field(default="Reviewed in the demonstration.", max_length=500)
    spoofing_considered: bool = False

    @field_validator("note")
    @classmethod
    def check_note(cls, value):
        return clean_text(value) or "Reviewed in the demonstration."

class CopilotTurn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(max_length=copilot.MAX_QUESTION)
    answer: str = Field(max_length=4000)

class CopilotRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(max_length=copilot.MAX_QUESTION)
    history: list[CopilotTurn] = Field(default=[], max_length=6)

    @field_validator("question")
    @classmethod
    def check_question(cls, value):
        value = clean_text(value)
        if not value:
            raise ValueError("Question cannot be empty")
        return value

def limit_runs():
    """Bound accidental loops, which could otherwise spend OpenRouter credit."""
    with _runs_lock:
        current = time.monotonic()
        while _runs and current - _runs[0] >= 60:
            _runs.popleft()
        if len(_runs) >= RUNS_PER_MINUTE:
            raise HTTPException(429, "Too many AI requests. Wait a minute and try again.")
        _runs.append(current)

@app.get("/api/config")
def config():
    return {"openrouter_configured": bool(api_key()), "model": model_name(), "simulation": True,
            "public_demo": public.enabled(),
            "copilot": True}  # lets a newer page notice that an older server is still running

@app.get("/api/scenarios")
def scenarios():
    return list_scenarios()

@app.get("/api/cases")
def cases():
    return store.all_cases()

@app.get("/api/usage", dependencies=[Depends(require_admin)])
def usage():
    return store.usage_report()

@app.post("/api/run")
def run(req: RunRequest, request: Request):
    own = req.scenario_id == "own_message"
    if not own and req.scenario_id not in SCENARIOS:
        raise HTTPException(404, "Unknown scenario")
    if own and not req.sms:
        raise HTTPException(422, "Write or upload a message first.")
    if not own and req.input_type != "text":
        raise HTTPException(422, "Uploaded messages must be checked as your own message.")
    room_for(request, 1)
    public.limit_visitor(request)
    limit_runs()
    # Strangers may paste real details in spite of the notice, so numbers and codes are masked before anything is saved.
    sms = redact(req.sms) if req.sms and public.enabled() else req.sms
    ctx = create_context(req.scenario_id, sms, req.amount, "amount" in req.model_fields_set,
                         {"sender": own_message_sender()} if own else None)
    ctx["input_type"] = req.input_type
    if req.device is not None:
        ctx["device"] = req.device
    return pipeline.investigate(ctx, source="manual", live=not api_key() or public.budget.take())

@app.post("/api/extract/{kind}")
async def extract(kind: Literal["screenshot", "voice_note"], request: Request, synthetic: bool = False):
    """Read the text of an uploaded file. The raw file goes to OpenRouter and is never stored here."""
    if not synthetic:
        raise HTTPException(422, "Confirm that the file contains made-up data only.")
    if not api_key():
        raise HTTPException(503, "Reading files needs the live AI model, which is not configured. Type the message instead.")
    limit, data = media.LIMITS[kind], bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > limit:
            raise HTTPException(413, f"The file is too large. The limit is {limit // 1_000_000} MB.")
    try:
        media.sniff(kind, bytes(data))
    except media.MediaError as e:
        raise HTTPException(415, str(e))
    public.limit_visitor(request)
    limit_runs()
    await run_in_threadpool(need_model)
    result, usage = await run_in_threadpool(media.extract, kind, bytes(data))
    await run_in_threadpool(store.log_usage, "extract:" + kind, usage)
    if "error" in result:
        raise HTTPException(502, result["error"] + " You can type the message instead.")
    return result

@app.get("/api/activity")
def activity(request: Request, after: int = Query(default=0, ge=0, le=2**53), case_id: str | None = Query(default=None, max_length=32)):
    """Investigation steps since a cursor, plus what is running now. The dashboard polls this."""
    # Read running cases first, so a case never looks finished before its last steps are visible.
    active, status = pipeline.active_cases(), current_stream(request).status()
    return {"items": store.activity(after, case_id), "active": active, "stream": status}

@app.post("/api/stream/start")
def start_stream(request: Request):
    feed = current_stream(request)
    room_for(request, feed.status()["total"])
    public.limit_visitor(request, units=feed.status()["total"])
    limit_runs()
    feed.may_use_model = lambda: not api_key() or public.budget.take()
    if not feed.start():
        raise HTTPException(409, "The simulated stream is already running or still stopping.")
    return feed.status()

@app.post("/api/stream/stop")
def stop_stream(request: Request):
    feed = current_stream(request)
    feed.stop()
    return feed.status()

@app.post("/api/cases/{case_id}/decision")
def decision(case_id: str, req: DecisionRequest):
    try:
        case = store.decide(case_id, req.action, redact(req.note) if public.enabled() else req.note)
    except KeyError:
        raise HTTPException(404, "Case not found")
    except ValueError as e:
        raise HTTPException(409, str(e))
    latest = case["history"][-1]
    store.add_activity(case_id, "decision", {k: latest[k] for k in ("action", "note", "actor", "from_status", "to_status")})
    reputation.sync(case["context"]["sender"])  # dismissing a case can lower the sender's count
    return case

@app.get("/api/threats")
def threats():
    return reputation.report()

@app.post("/api/threats/{file_id}/decision")
def threat_decision(file_id: str, req: ThreatDecisionRequest):
    try:
        return reputation.decide(file_id, req.action, redact(req.note) if public.enabled() else req.note, req.spoofing_considered)
    except KeyError:
        raise HTTPException(404, "Red File not found")
    except ValueError as e:
        raise HTTPException(409, str(e))

@app.post("/api/copilot")
def ask_copilot(req: CopilotRequest, request: Request):
    """Streams one JSON object per line: each record lookup as it happens, then the checked answer."""
    if not api_key():
        raise HTTPException(503, "The Copilot needs the live AI model, which is not configured. Your records are still on the Cases and Threats pages.")
    public.limit_visitor(request)
    limit_runs()
    need_model()
    events = copilot.ask(req.question, [t.model_dump() for t in req.history])
    return StreamingResponse((json.dumps(e, ensure_ascii=False) + "\n" for e in events), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-store"})

@app.delete("/api/cases", dependencies=[Depends(require_admin)])
def reset():
    if public.enabled():
        return {"ok": True, **public.workspaces.clear()}
    if stream.status()["running"] or not pipeline.reset():
        raise HTTPException(409, "The stream or an investigation is still running. Stop it and try again.")
    return {"ok": True}

@app.api_route("/api/{path:path}", methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"], include_in_schema=False)
def unknown_api(path: str, request: Request):
    """Must stay the last API route. Without it, unknown addresses reach the static files below, which answer
    every POST with a bare "Method Not Allowed"."""
    def methods(address):
        scope = {**request.scope, "path": address}
        return sorted({m for r in app.routes if getattr(r, "endpoint", None) not in (None, unknown_api)
                       and r.matches(scope)[0] != Match.NONE for m in r.methods or ()})
    if allowed := methods(request.url.path):
        return JSONResponse({"detail": f"This address accepts {', '.join(allowed)}, not {request.method}."}, 405, headers={"Allow": ", ".join(allowed)})
    trimmed = request.url.path.rstrip("/")
    if trimmed != request.url.path and request.method in methods(trimmed):
        return RedirectResponse(trimmed + ("?" + request.url.query if request.url.query else ""), 307)  # keeps the method and body
    return JSONResponse({"detail": "This server does not have this feature. It may be an older version: restart it, then reload the page."}, 404)

dist = ROOT / "frontend" / "dist"
if dist.exists():
    app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")
