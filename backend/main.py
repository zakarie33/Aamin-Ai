from collections import deque
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Lock
from typing import Literal
from urllib.parse import urlsplit
from uuid import uuid4
import logging
import time
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, field_validator
from starlette.middleware.trustedhost import TrustedHostMiddleware
from . import store
from .scenarios import list_scenarios, create_context, SCENARIOS
from .agent import analyze, api_key, model_name

log = logging.getLogger("uvicorn.error")
LOCAL_HOSTS = ["127.0.0.1", "localhost"]
RUNS_PER_MINUTE = 30
_runs, _runs_lock = deque(), Lock()

@asynccontextmanager
async def lifespan(app):
    store.init()
    yield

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
    if req.scenario_id not in SCENARIOS:
        raise HTTPException(404, "Unknown scenario")
    limit_runs()
    ctx = create_context(req.scenario_id, req.sms, req.amount, "amount" in req.model_fields_set)
    if req.device is not None:
        ctx["device"] = req.device
    analysis = analyze(ctx)
    case_id = "AG-" + uuid4().hex[:8].upper()
    used = analysis["usage"]
    if used:
        log.info("OpenRouter case=%s model=%s outcome=%s failure=%s requests=%s retries=%s latency_ms=%s", case_id,
                 used["model"], used["outcome"], used["failure_code"], used["requests"], used["retries"], used["latency_ms"])
    return store.save(case_id, ctx, analysis)

@app.post("/api/cases/{case_id}/decision")
def decision(case_id: str, req: DecisionRequest):
    try:
        return store.decide(case_id, req.action, req.note)
    except KeyError:
        raise HTTPException(404, "Case not found")
    except ValueError as e:
        raise HTTPException(409, str(e))

@app.delete("/api/cases")
def reset():
    store.reset()
    return {"ok": True}

dist = ROOT / "frontend" / "dist"
if dist.exists():
    app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")
