"""Counts clicks in memory and saves them to PostgreSQL in batches.

One database write per redirect would make popular links slow: every click
updates the same row, so the writes queue up behind each other. Instead, 500
clicks on a link within a second become a single "clicks + 500" update.

The trade-off: if the process is killed without a normal shutdown, up to
about one second of clicks is lost. Acceptable for statistics, and the links
themselves are never at risk.
"""

import logging
import threading
from collections import Counter

from sqlalchemy import update
from sqlalchemy.exc import SQLAlchemyError

from app.database import SessionLocal
from app.models.url import URL

logger = logging.getLogger(__name__)

FLUSH_INTERVAL_SECONDS = 1.0


class ClickBuffer:
    def __init__(self) -> None:
        self._pending: Counter[str] = Counter()
        self._pending_lock = threading.Lock()  # held only for quick dict updates
        self._flush_lock = threading.Lock()  # one flush at a time
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def add(self, short_code: str) -> None:
        with self._pending_lock:
            self._pending[short_code] += 1

    def flush(self) -> None:
        """Save all pending clicks. If the database fails, keep them."""
        with self._flush_lock:
            with self._pending_lock:
                batch, self._pending = self._pending, Counter()
            if not batch:
                return
            try:
                with SessionLocal.begin() as db:
                    # Sorted, so two servers lock rows in the same order and
                    # cannot deadlock.
                    for code, count in sorted(batch.items()):
                        db.execute(
                            update(URL)
                            .where(URL.short_code == code)
                            .values(clicks=URL.clicks + count)
                        )
            except SQLAlchemyError:
                logger.exception("Could not save clicks, will retry")
                with self._pending_lock:
                    self._pending.update(batch)

    def start(self) -> None:
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Stop the background thread and save whatever is left."""
        self._stop.set()
        if self._thread is not None:
            self._thread.join()
        self.flush()

    def _run(self) -> None:
        while not self._stop.wait(FLUSH_INTERVAL_SECONDS):
            self.flush()


click_buffer = ClickBuffer()
