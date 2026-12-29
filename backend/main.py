from collections import deque
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Lock
from typing import Literal
from urllib.parse import urlsplit
from uuid import uuid4
import os
import time
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, field_validator
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware
from . import media, pipeline, reputation, store
from .scenarios import list_scenarios, create_context, own_message_sender, SCENARIOS
from .agent import api_key, model_name
from .stream import Stream

LOCAL_HOSTS = ["127.0.0.1", "localhost"]
RUNS_PER_MINUTE = 30
_runs, _runs_lock = deque(), Lock()
stream = Stream()

@asynccontextmanager
async def lifespan(app):
    store.init()
    reputation.sync_all()
    if os.getenv("AAMIN_STREAM_AUTOSTART", "").strip() == "1":
        stream.start()
    yield
    stream.stop(wait=5)

app = FastAPI(title="Aamin AI – synthetic fraud prevention MVP", lifespan=lifespan)

@app.middleware("http")
async def local_requests_only(request: Request, call_next):
    """Stop other websites from driving this unauthenticated local API through the user's browser."""
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        origin = request.headers.get("origin")
        try:
            foreign = origin is not None and urlsplit(origin).hostname not in LOCAL_HOSTS
        except ValueError:
            foreign = True
        if foreign or request.headers.get("sec-fetch-site") == "cross-site":
            return JSONResponse({"detail": "Cross-site requests are not allowed."}, 403)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response

# Added last so it runs first: rejects foreign Host headers (DNS rebinding).
app.add_middleware(TrustedHostMiddleware, allowed_hosts=LOCAL_HOSTS, www_redirect=False)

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

def limit_runs():
    """Bound accidental loops, which could otherwise spend OpenRouter credit."""
    with _runs_lock:
        current = time.monotonic()
        while _runs and current - _runs[0] >= 60:
            _runs.popleft()
        if len(_runs) >= RUNS_PER_MINUTE:
            raise HTTPException(429, "Too many investigations. Wait a minute and try again.")
        _runs.append(current)

@app.get("/api/config")
def config():
    return {"openrouter_configured": bool(api_key()), "model": model_name(), "simulation": True}

@app.get("/api/scenarios")
def scenarios():
    return list_scenarios()

@app.get("/api/cases")
def cases():
    return store.all_cases()

@app.get("/api/usage")
def usage():
    return store.usage_report()

@app.post("/api/run")
def run(req: RunRequest):
    own = req.scenario_id == "own_message"
    if not own and req.scenario_id not in SCENARIOS:
        raise HTTPException(404, "Unknown scenario")
    if own and not req.sms:
        raise HTTPException(422, "Write or upload a message first.")
    if not own and req.input_type != "text":
        raise HTTPException(422, "Uploaded messages must be checked as your own message.")
    limit_runs()
    ctx = create_context(req.scenario_id, req.sms, req.amount, "amount" in req.model_fields_set,
                         {"sender": own_message_sender()} if own else None)
    ctx["input_type"] = req.input_type
    if req.device is not None:
        ctx["device"] = req.device
    return pipeline.investigate(ctx, source="manual")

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
    limit_runs()
    result, usage = await run_in_threadpool(media.extract, kind, bytes(data))
    await run_in_threadpool(store.log_usage, "extract:" + kind, usage)
    if "error" in result:
        raise HTTPException(502, result["error"] + " You can type the message instead.")
    return result

@app.get("/api/activity")
def activity(after: int = Query(default=0, ge=0, le=2**53), case_id: str | None = Query(default=None, max_length=32)):
    """Investigation steps since a cursor, plus what is running now. The dashboard polls this."""
    # Read running cases first, so a case never looks finished before its last steps are visible.
    active, status = pipeline.active_cases(), stream.status()
    return {"items": store.activity(after, case_id), "active": active, "stream": status}

@app.post("/api/stream/start")
def start_stream():
    limit_runs()
    if not stream.start():
        raise HTTPException(409, "The simulated stream is already running or still stopping.")
    return stream.status()

@app.post("/api/stream/stop")
def stop_stream():
    stream.stop()
    return stream.status()

@app.post("/api/cases/{case_id}/decision")
def decision(case_id: str, req: DecisionRequest):
    try:
        case = store.decide(case_id, req.action, req.note)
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
        return reputation.decide(file_id, req.action, req.note, req.spoofing_considered)
    except KeyError:
        raise HTTPException(404, "Red File not found")
    except ValueError as e:
        raise HTTPException(409, str(e))

@app.delete("/api/cases")
def reset():
    if stream.status()["running"] or not pipeline.reset():
        raise HTTPException(409, "The stream or an investigation is still running. Stop it and try again.")
    return {"ok": True}

dist = ROOT / "frontend" / "dist"
if dist.exists():
    app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")
