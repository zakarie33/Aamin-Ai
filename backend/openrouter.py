"""OpenRouter transport: bounded time, bounded retries, no provider diagnostics exposed."""
import json
import time
import httpx

ENDPOINT = "https://openrouter.ai/api/v1/chat/completions"
TOTAL_SECONDS = 45.0      # whole investigation, all rounds and retries
REQUEST_SECONDS = 20.0    # one attempt
MAX_RETRIES = 2           # per investigation, not per request
MAX_RETRY_AFTER = 5.0
MAX_BYTES = 1_000_000
RETRYABLE = {408, 429, 500, 502, 503, 504}


class DeadlineExceeded(Exception):
    pass


class ProviderError(Exception):
    """An error reported inside an HTTP 200 body."""
    def __init__(self, status):
        super().__init__("Provider reported an error")
        self.status = status


class InvalidResponse(ValueError):
    pass


def _count(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value < 1e12 else None


def _status(exc):
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code
    return exc.status if isinstance(exc, ProviderError) else None


def classify(exc):
    """Stable (code, safe message) for logs and the UI. Never includes provider text."""
    status = _status(exc)
    if isinstance(exc, (httpx.TimeoutException, DeadlineExceeded)) or status == 408:
        return "timeout", "The live model took too long to respond."
    if status in (401, 403):
        return "auth", "OpenRouter rejected the API key or access to this model."
    if status == 402:
        return "credits", "The OpenRouter account has insufficient credit."
    if status == 429:
        return "rate_limited", "OpenRouter is rate limiting requests."
    if status in (400, 404):
        return "bad_request", "OpenRouter rejected the request; check the configured model."
    if status is not None:
        return "provider_error", "The model provider had an error."
    if isinstance(exc, httpx.TransportError):
        return "network", "OpenRouter could not be reached."
    return "invalid_response", "The live model did not return a usable decision."


class Session:
    """One investigation's calls, sharing a deadline, a retry budget and usage totals."""
    def __init__(self, client, key):
        self.client, self.key = client, key
        self.started = time.monotonic()
        self.deadline = self.started + TOTAL_SECONDS
        self.requests = self.retries = 0
        self.tokens = {"prompt_tokens": None, "completion_tokens": None, "cost": None}

    def usage(self):
        return {"requests": self.requests, "retries": self.retries, **self.tokens,
                "latency_ms": round((time.monotonic() - self.started) * 1000)}

    def chat(self, payload):
        while True:
            try:
                return self._attempt(payload)
            except (httpx.HTTPStatusError, httpx.TransportError, ProviderError) as exc:
                status = _status(exc)
                delay = self._delay(exc)
                if (self.retries >= MAX_RETRIES or (status is not None and status not in RETRYABLE)
                        or delay is None or time.monotonic() + delay >= self.deadline):
                    raise
                self.retries += 1
                time.sleep(delay)

    def _delay(self, exc):
        delay = 0.5 * 2 ** self.retries
        if isinstance(exc, httpx.HTTPStatusError):
            try:
                wanted = float(exc.response.headers.get("retry-after", ""))
            except ValueError:
                return delay
            if not wanted <= MAX_RETRY_AFTER:  # also rejects NaN
                return None
            delay = max(delay, wanted)
        return delay

    def _attempt(self, payload):
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise DeadlineExceeded()
        self.requests += 1
        stop = time.monotonic() + min(REQUEST_SECONDS, remaining)
        # Streaming lets the time limit hold even if a provider trickles keep-alive bytes.
        with self.client.stream("POST", ENDPOINT, json=payload, timeout=min(REQUEST_SECONDS, remaining), headers={
                "Authorization": "Bearer " + self.key, "X-Title": "Aamin AI MVP"}) as response:
            response.raise_for_status()
            body = bytearray()
            for chunk in response.iter_bytes():
                body += chunk
                if len(body) > MAX_BYTES:
                    raise InvalidResponse("Response too large")
                if time.monotonic() > stop:
                    raise httpx.ReadTimeout("Attempt exceeded its time limit")
        try:
            data = json.loads(body)
        except ValueError:
            raise InvalidResponse("Response was not JSON") from None
        if not isinstance(data, dict):
            raise InvalidResponse("Unexpected response shape")
        self._record(data.get("usage"))
        choices = data.get("choices")
        choice = choices[0] if isinstance(choices, list) and choices and isinstance(choices[0], dict) else {}
        problem = data.get("error") or choice.get("error")
        if problem:
            code = problem.get("code") if isinstance(problem, dict) else None
            raise ProviderError(code if isinstance(code, int) else 502)
        if not isinstance(choice.get("message"), dict):
            raise InvalidResponse("Response contained no message")
        return choice["message"]

    def _record(self, usage):
        if not isinstance(usage, dict):
            return
        for name in self.tokens:
            value = _count(usage.get(name))
            if value is not None:
                self.tokens[name] = (self.tokens[name] or 0) + value
