"""Public demo mode: what changes when strangers can reach the app over the internet.

Every browser gets a private workspace (its own small database), so visitors never see each other's
messages, cases or decisions. Administrative operations need ADMIN_TOKEN. Model use is limited per
address, per minute and per day. Locally, with DEMO_MODE unset, none of this is active.
"""
import hashlib
import hmac
import logging
import os
import re
import secrets
import time
from collections import deque
from datetime import datetime, timezone
from threading import Lock
from urllib.parse import urlsplit

from . import store
from .stream import Stream

log = logging.getLogger("uvicorn.error")
LOCAL_HOSTS = {"127.0.0.1", "localhost"}
HEALTH_HOST = "healthcheck.railway.app"
# Built in because RAILWAY_PUBLIC_DOMAIN is missing from a container started before its domain was generated.
SITE_HOSTS = {"aamin-ai-production.up.railway.app"}
COOKIE = "aamin_visitor"
COOKIE_SECONDS = 30 * 86400
IDLE_SECONDS = 7 * 86400     # unused workspaces are deleted after this
BUSY_SECONDS = 3600          # never evict a workspace used this recently
MAX_WORKSPACES = 200
MAX_CASES = 120              # per workspace; bounds the disk one visitor can use
NEW_PER_HOUR = 40            # new workspaces per address; a venue may share one address
PER_MINUTE, PER_HOUR = 15, 150
DEFAULT_DAILY = 500
MAX_BODY = 256_000
CSP = ("default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; font-src 'self' data:; style-src 'self' 'unsafe-inline'; "
       "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")


class Refused(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status, self.message = status, message


def enabled():
    """On when asked for, and always on Railway: the app has no login, so it must never be public without these limits."""
    return os.getenv("DEMO_MODE", "").strip().lower() in {"1", "true", "yes", "on"} or bool(os.getenv("RAILWAY_PROJECT_ID"))


def hosts():
    """Exact host names this app answers to. ALLOWED_HOSTS adds more, separated by commas; wildcards are ignored.
    Outside public mode only local names count, because the app has no login."""
    names = set(LOCAL_HOSTS)
    if enabled():
        names |= SITE_HOSTS
        for value in [os.getenv("RAILWAY_PUBLIC_DOMAIN", ""), *os.getenv("ALLOWED_HOSTS", "").split(",")]:
            value = value.strip(" \t\r\n\"'").lower()
            if value and "*" not in value:
                names.add(hostname(value.split("://")[-1].split("/")[0]) or value)
    return names


def hostname(value):
    try:
        return urlsplit("//" + (value or "")).hostname
    except ValueError:
        return None


def is_admin(token):
    expected = os.getenv("ADMIN_TOKEN", "").strip()
    return len(expected) >= 16 and hmac.compare_digest(expected.encode(), (token or "").encode())


def client_address(request):
    """Railway's edge sets X-Real-IP. The global and daily limits do not depend on it being honest."""
    return (request.headers.get("x-real-ip") or (request.client.host if request.client else "unknown"))[:64]


class Windows:
    """Sliding-window counters per key."""
    def __init__(self):
        self._hits, self._lock = {}, Lock()

    def take(self, key, limits, units=1):
        """`limits` is [(seconds, maximum)]. Takes nothing when any limit would be exceeded."""
        now, longest = time.monotonic(), max(s for s, _ in limits)
        with self._lock:
            if len(self._hits) > 5000:
                self._hits = {k: q for k, q in self._hits.items() if q and now - q[-1][0] < longest}
            hits = self._hits.setdefault(key, deque())
            while hits and now - hits[0][0] >= longest:
                hits.popleft()
            for seconds, maximum in limits:
                if sum(n for at, n in hits if now - at < seconds) + units > maximum:
                    return False
            hits.append((now, units))
            return True

    def clear(self):
        with self._lock:
            self._hits.clear()


windows = Windows()


def limit_visitor(request, units=1):
    """`units` is the number of model runs an operation can cause. A stream counts as one click per minute but ten per hour."""
    if not enabled():
        return
    who = client_address(request)
    if not windows.take(("minute", who), [(60, PER_MINUTE)]) or not windows.take(("hour", who), [(3600, PER_HOUR)], units):
        raise Refused(429, "You have reached the public demo's limit for now. Wait a few minutes and try again.")


class Budget:
    """Model runs per UTC day for the whole site. Restored from the usage log, so a restart does not refill it."""
    def __init__(self):
        self._lock, self._day, self._used = Lock(), None, 0

    def limit(self):
        try:
            return max(0, int(os.getenv("DAILY_LLM_LIMIT", "").strip() or DEFAULT_DAILY))
        except ValueError:
            log.warning("DAILY_LLM_LIMIT must be a whole number; using %s", DEFAULT_DAILY)
            return DEFAULT_DAILY

    def take(self):
        if not enabled():
            return True
        today = datetime.now(timezone.utc).date().isoformat()
        with self._lock:
            if self._day != today:
                self._day, self._used = today, store.usage_since(today)
            if self._used >= self.limit():
                return False
            self._used += 1
            return True

    def reset(self):
        with self._lock:
            self._day = None


budget = Budget()


class Workspace:
    def __init__(self, path):
        self.path, self.stream, self.used = path, Stream(), time.time()


class Workspaces:
    def __init__(self):
        self._open, self._lock = {}, Lock()

    @staticmethod
    def folder():
        return store.DB.parent / "workspaces"

    @staticmethod
    def new_token():
        return secrets.token_hex(24)

    @staticmethod
    def valid(token):
        return bool(re.fullmatch(r"[0-9a-f]{48}", token or ""))

    def open(self, token, address):
        """The caller's workspace, created on first use. The file name is a hash, so it never reveals the cookie."""
        name = hashlib.sha256(token.encode()).hexdigest()[:40]
        with self._lock:
            space = self._open.get(name)
            if space is None or not space.path.exists():
                path = self.folder() / (name + ".sqlite3")
                if not path.exists():
                    if not windows.take(("new", address), [(3600, NEW_PER_HOUR)]):
                        raise Refused(429, "Too many new demo sessions from your network. Try again later.")
                    self._make_room()
                space = Workspace(path)
                with store.workspace(path):
                    store.init()
                self._open[name] = space
            if time.time() - space.used > 600:
                os.utime(space.path)  # remembers recent use across restarts
            space.used = time.time()
            return space

    def _make_room(self):
        now, files = time.time(), []
        for path in self.folder().glob("*.sqlite3"):
            space = self._open.get(path.stem)
            if space and space.stream.status()["running"]:
                continue
            files.append((max(space.used if space else 0, path.stat().st_mtime), path))
        files.sort()
        total = len(files)
        for used, path in files:
            if now - used > IDLE_SECONDS or (total >= MAX_WORKSPACES and now - used > BUSY_SECONDS):
                self._remove(path)
                total -= 1
        if total >= MAX_WORKSPACES:
            raise Refused(503, "The public demo is full right now. Try again in an hour.")

    def _remove(self, path):
        self._open.pop(path.stem, None)
        for leftover in (path, path.with_name(path.name + "-journal")):
            leftover.unlink(missing_ok=True)

    def clear(self):
        """Administrator only: delete every workspace that is not in use at this moment."""
        from . import pipeline
        with self._lock:
            removed = kept = 0
            for path in list(self.folder().glob("*.sqlite3")):
                space = self._open.get(path.stem)
                if (space and space.stream.status()["running"]) or pipeline.busy(path):
                    kept += 1
                else:
                    self._remove(path)
                    removed += 1
            return {"removed": removed, "in_use": kept}

    def stop(self):
        for space in list(self._open.values()):
            space.stream.stop()


workspaces = Workspaces()
