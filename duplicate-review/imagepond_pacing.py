"""One ImagePond request clock for all collections, workers and source previews."""
from contextlib import closing
from email.utils import parsedate_to_datetime
import math
from pathlib import Path
import sqlite3
import time
from urllib.parse import urlsplit


def imagepond(url):
    host = (urlsplit(url).hostname or '').rstrip('.').lower()
    return host == 'imagepond.net' or host.endswith('.imagepond.net')


class WaitStopped(Exception):
    queue_status = 'queued'


class PreviewCooldown(Exception):
    """The caller can request this preview once another slot is available."""


class ImagePondPacing:
    def __init__(self, collection_directory, *, clock=time.time, sleep=time.sleep):
        self.path = Path(collection_directory).parent / 'imagepond-pacing.sqlite3'
        self.clock = clock
        self.sleep = sleep
        self.while_waiting = None

    def remaining(self):
        if not self.path.is_file():
            return None
        with closing(sqlite3.connect(self.path)) as db:
            if not db.execute("SELECT 1 FROM sqlite_schema WHERE name='cooldown'").fetchone():
                return None
            row = db.execute('SELECT next_request FROM cooldown WHERE id=1').fetchone()
        return max(0, math.ceil(row[0] - self.clock())) if row else None

    def limited(self, retry_after):
        now = self.clock()
        until = now + 60
        value = (retry_after or '').strip()
        try:
            if value.isascii() and value.isdigit():
                until = max(until, now + int(value))
            elif value:
                until = max(until, parsedate_to_datetime(value).timestamp())
        except (TypeError, ValueError, OverflowError, OSError):
            pass
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS cooldown(id INTEGER PRIMARY KEY,next_request REAL NOT NULL)')
            db.execute('INSERT INTO cooldown VALUES(1,?) ON CONFLICT(id) DO UPDATE SET '
                       'next_request=max(next_request,excluded.next_request)', (until,))

    def claim(self):
        remaining = self.remaining()
        if remaining != 0:
            return remaining or 0
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            now = self.clock()
            if db.execute('UPDATE cooldown SET next_request=? WHERE id=1 AND next_request<=?',
                          (now + 60, now)).rowcount:
                return 0
            next_request, = db.execute('SELECT next_request FROM cooldown WHERE id=1').fetchone()
            return max(1, math.ceil(next_request - now))

    def wait(self, stopped=None):
        while True:
            if stopped and stopped():
                raise WaitStopped()
            remaining = self.claim()
            if not remaining:
                return
            if self.while_waiting and self.while_waiting():
                continue  # Other work consumed time. Recheck the shared clock before sending.
            while remaining > 0:
                step = min(remaining, 1 if stopped else 60)
                self.sleep(step)
                if stopped and stopped():
                    raise WaitStopped()
                remaining -= step

    def bind(self, session, stopped=None):
        # Wrap this session's sends, including redirect hops and downloader retries.
        send = session.send
        def paced(request, **kwargs):
            if not imagepond(request.url):
                return send(request, **kwargs)
            self.wait(stopped)
            response = send(request, **kwargs)
            if response.status_code == 429 and imagepond(response.url):
                self.limited(response.headers.get('Retry-After'))
            return response
        session.send = paced
