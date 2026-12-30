"""Simulated telecom feed. Events arrive one by one and trigger investigations by themselves.

Nothing here connects to a network. The feed plays a fixed synthetic list once and stops, which
also bounds how many live-model investigations one start can cause.
"""
import logging
from contextvars import copy_context
from threading import Event, Lock, Thread

from . import pipeline, store
from .scenarios import STREAM, create_context

log = logging.getLogger("uvicorn.error")


class Stream:
    def __init__(self, interval=2.0):
        self.interval = interval
        self.may_use_model = lambda: True  # asked before each incident
        self._stop, self._lock, self._thread = Event(), Lock(), None
        self._position = 0

    def start(self):
        with self._lock:
            if self._thread and self._thread.is_alive():
                return False
            self._stop.clear()
            self._position = 0
            self._thread = Thread(target=copy_context().run, args=(self._play,), name="aamin-stream", daemon=True)
            self._thread.start()
            return True

    def stop(self, wait=0):
        """Takes effect between events; an investigation already running is allowed to finish."""
        self._stop.set()
        thread = self._thread
        if wait and thread:
            thread.join(wait)

    def status(self):
        running = bool(self._thread and self._thread.is_alive())
        return {"running": running, "stopping": running and self._stop.is_set(),
                "incident": self._position, "total": len(STREAM)}

    def _play(self):
        for position, (scenario_id, overrides) in enumerate(STREAM, 1):
            if self._stop.is_set():
                return
            self._position = position
            try:
                self._incident(scenario_id, overrides)
            except Exception:
                log.exception("Simulated incident %s failed", position)

    def _incident(self, scenario_id, overrides):
        ctx = create_context(scenario_id, overrides=overrides)
        case_id, received = pipeline.new_case_id(), 0
        for event in ctx["events"]:
            if self._stop.wait(self.interval):
                if received:
                    store.add_activity(case_id, "cancelled", {"message": "Stream stopped before this incident was investigated."})
                return
            event["timestamp"] = store.now()
            store.add_activity(case_id, "event", event)
            received += 1
        pipeline.investigate(ctx, source="stream", case_id=case_id, live=self.may_use_model())
