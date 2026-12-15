"""An empty database for a test, built by the real app.init() once per process and then copied.

A test calls db_seed.init() where its setUp called app.init() on a database that does not exist yet (app.DB already
patched to the test's own temporary path). Building one takes over a second, nearly all of it indexing the word lists;
most of a slow test file's time was that (2026-12-15).

What a copy may not stand in for is built from scratch by the same call:
- a database that already exists (upgrades and migrations of it): app.init() runs on it as it is;
- a patched clock: the rows would carry another day's times;
- any difference in the environment (FLOW_CHANNEL and the rest) has a template of its own.
Not noticed here: a test that patches what the build itself calls or reads, and tests of the build itself. Those call
app.init() directly.
"""
import contextlib, datetime, os, sqlite3, tempfile, time
from pathlib import Path

import app
import tts_service

_CLOCK = (time.time, time.localtime, datetime.datetime, datetime.date)
_folder = tempfile.TemporaryDirectory(prefix='flow-db-seed-')  # removed when the process ends
_templates = {}  # the environment it was built in -> the file


def _copy(source, target):
    """SQLite's own backup: takes what is still in the source's WAL too."""
    with contextlib.closing(sqlite3.connect(source)) as a, contextlib.closing(sqlite3.connect(target)) as b:
        a.backup(b)
        b.execute('PRAGMA journal_mode=WAL')  # as app.init() leaves it


def init():
    target = Path(app.DB)
    if target.exists() or (time.time, time.localtime, datetime.datetime, datetime.date) != _CLOCK:
        return app.init()
    key = frozenset(os.environ.items())
    if key not in _templates:
        app.init()
        template = Path(_folder.name) / f'{len(_templates)}.db'
        _copy(target, template)
        _templates[key] = template
        return
    _copy(_templates[key], target)
    tts_service.CONNECT = app.db  # the one thing app.init() sets outside the database
