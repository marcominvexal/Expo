"""Hourly automatic sync, run by a background thread inside the app.

Streamlit re-runs the page script for every visitor and click, and may re-import modules after a
code change. The one AutoSync object is therefore kept on `sys`, which outlives both, so there is
never more than one timer (and one lock) per server process.
"""
import logging
import sys
import threading
import time
from datetime import datetime, timedelta, timezone

PKT = timezone(timedelta(hours=5))  # Pakistan time; hosted servers run on UTC
_SLOT = "_quote_funnel_auto_sync"
_CREATE_LOCK = threading.Lock()

log = logging.getLogger("quote_funnel.auto_sync")


class AutoSync:
    def __init__(self, run_sync, interval_seconds):
        self.run_sync = run_sync
        self.interval_seconds = interval_seconds
        self.lock = threading.Lock()  # held by whichever sync or sheet action is running
        self.next_run = time.time()  # the first sync runs as soon as the app starts
        self.last_run = None
        self.last_result = None  # (level, message)
        self.running = False
        self.thread = threading.Thread(target=self._loop, name="auto-sync", daemon=True)

    def _loop(self):
        while True:
            time.sleep(max(0.05, min(5, self.next_run - time.time())))
            if time.time() >= self.next_run:
                self.run_once()

    def run_once(self):
        """One automatic sync. Waits for a manual action to finish first, and never raises."""
        with self.lock:
            self.running = True
            started = time.time()
            try:
                result = self.run_sync()
            except Exception as exc:
                result = ("error", f"The automatic sync stopped because of an error: {exc}")
            finally:
                self.running = False
            self.last_result, self.last_run = result, time.time()
            self.next_run = max(started + self.interval_seconds, time.time() + 1)
        log.warning("Automatic sync: [%s] %s", *result)

    def status(self):
        if self.running:
            return "Automatic sync is running now."
        text = f"Automatic sync is on, every {round(self.interval_seconds / 60)} minutes."
        if self.last_run:
            text += f" Last run {_clock(self.last_run)}."
        return text + f" Next run {_clock(self.next_run)}."


def _clock(timestamp):
    return datetime.fromtimestamp(timestamp, PKT).strftime("%d %b, %I:%M %p PKT")


def start(run_sync, interval_minutes):
    """Return the app's AutoSync, starting it on the first call."""
    with _CREATE_LOCK:
        auto = getattr(sys, _SLOT, None)
        if auto is None:
            auto = AutoSync(run_sync, interval_minutes * 60)
            setattr(sys, _SLOT, auto)
            auto.thread.start()
        else:
            auto.run_sync = run_sync  # use the newest code after an update
        return auto
