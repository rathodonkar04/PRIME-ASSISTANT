"""Durable jobs, step checkpoints and personal items; never replay interrupted actions."""
from __future__ import annotations

import json
from pathlib import Path
import re
import sqlite3
import time
from contextlib import contextmanager

MAX_ACTIVE = 12
ACTIVE = ('queued', 'running', 'paused')


class Store:
    def __init__(self, root: Path, *, recover: bool = False):
        self.root = Path(root).resolve()
        self.directory = self.root / 'data' / 'prime_desktop'
        self.directory.mkdir(parents=True, exist_ok=True)
        self.path = self.directory / 'prime.sqlite3'
        with self.connect() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS jobs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL,
                    title TEXT NOT NULL, status TEXT NOT NULL, payload TEXT NOT NULL,
                    result TEXT NOT NULL DEFAULT '', error TEXT NOT NULL DEFAULT '',
                    cancel INTEGER NOT NULL DEFAULT 0, created REAL NOT NULL, updated REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL,
                    text TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0,
                    due REAL, created REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, time REAL NOT NULL,
                    job_id INTEGER, message TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS job_steps (
                    job_id INTEGER NOT NULL, step_id TEXT NOT NULL,
                    status TEXT NOT NULL, result TEXT NOT NULL DEFAULT '', error TEXT NOT NULL DEFAULT '',
                    updated REAL NOT NULL, PRIMARY KEY(job_id, step_id)
                );
                CREATE TABLE IF NOT EXISTS routines (
                    name TEXT PRIMARY KEY COLLATE NOCASE, plan TEXT NOT NULL, created REAL NOT NULL
                );
            ''')
            # The panel and Core can start together during an upgrade.
            db.execute('BEGIN IMMEDIATE')
            columns = {r['name'] for r in db.execute('PRAGMA table_info(jobs)')}
            for name, definition in (('priority', 'INTEGER NOT NULL DEFAULT 1'),
                                     ('pause', 'INTEGER NOT NULL DEFAULT 0'),
                                     ('plan', "TEXT NOT NULL DEFAULT ''")):
                if name not in columns:
                    db.execute(f'ALTER TABLE jobs ADD COLUMN {name} {definition}')
            if recover:
                db.execute("UPDATE jobs SET status='interrupted', error=?, updated=? "
                           "WHERE status IN ('running','queued')",
                           ('PRIME restarted. Check completed steps before starting a new task.', time.time()))

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def _capacity(db):
        if db.execute("SELECT count(*) FROM jobs WHERE status IN ('running','queued','paused')").fetchone()[0] >= MAX_ACTIVE:
            raise ValueError(f'{MAX_ACTIVE} tasks are already active. Finish or cancel a task first.')

    def add_job(self, kind, title, payload, *, status='queued', plan=''):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            self._capacity(db)
            now = time.time()
            return db.execute('INSERT INTO jobs(kind,title,status,payload,plan,created,updated) VALUES(?,?,?,?,?,?,?)',
                              (kind, title[:200], status, json.dumps(payload), plan, now, now)).lastrowid

    def get_job(self, job_id=None):
        with self.connect() as db:
            row = db.execute('SELECT * FROM jobs WHERE id=?', (job_id,)).fetchone() if job_id else db.execute(
                'SELECT * FROM jobs ORDER BY id DESC LIMIT 1').fetchone()
            return dict(row) if row else None

    def jobs(self, limit=30):
        with self.connect() as db:
            return [dict(r) for r in db.execute('SELECT * FROM jobs ORDER BY id DESC LIMIT ?', (limit,))]

    def claim_next(self):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            # Contextual conversations execute in submission order. Other jobs remain parallel.
            rows = db.execute("SELECT * FROM jobs WHERE status='queued' AND cancel=0 AND pause=0 ORDER BY priority DESC,id").fetchall()
            for row in rows:
                if row['kind'] in ('answer', 'interpret'):
                    earlier = db.execute("SELECT 1 FROM jobs WHERE kind IN ('answer','interpret') AND "
                        "(status='running' OR (id<? AND status='queued')) LIMIT 1", (row['id'],)).fetchone()
                    if earlier:
                        continue
                db.execute("UPDATE jobs SET status='running',updated=? WHERE id=?", (time.time(), row['id']))
                return dict(row)

    def finish(self, job_id, status, result='', error=''):
        with self.connect() as db:
            # Cancellation wins even if it races with the final response.
            db.execute("UPDATE jobs SET status=CASE WHEN cancel=1 THEN 'cancelled' ELSE ? END,"
                       'result=?,error=?,updated=? WHERE id=?', (status, result, error, time.time(), job_id))

    def set_plan(self, job_id, plan):
        with self.connect() as db:
            db.execute('UPDATE jobs SET plan=? WHERE id=?', (json.dumps(plan, ensure_ascii=False), job_id))

    def approve_plan(self, job_id):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            self._capacity(db)
            changed = db.execute("UPDATE jobs SET kind='execute_plan',status='queued',pause=0,"
                "plan=CASE WHEN plan='' THEN result ELSE plan END,updated=? "
                "WHERE id=? AND status='awaiting_confirmation' AND cancel=0", (time.time(), job_id)).rowcount
            if changed != 1:
                raise ValueError('That plan is not awaiting review, or has already been submitted.')

    def cancel_job(self, job_id):
        with self.connect() as db:
            changed = db.execute("UPDATE jobs SET cancel=1, status=CASE WHEN status='running' THEN status "
                "ELSE 'cancelled' END,updated=? WHERE id=? AND status IN "
                "('queued','running','paused','awaiting_confirmation','needs_input')", (time.time(), job_id)).rowcount
            return bool(changed)

    def pause_job(self, job_id):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM jobs WHERE id=?', (job_id,)).fetchone()
            if not row or row['status'] not in ('queued','running'):
                raise ValueError('Only queued tasks and running plans can be paused.')
            if row['status'] == 'running' and row['kind'] != 'execute_plan':
                raise ValueError('This request is already in progress. It cannot be paused mid-call; use Cancel task if needed.')
            db.execute("UPDATE jobs SET pause=1,status=CASE WHEN status='queued' THEN 'paused' ELSE status END,"
                       'updated=? WHERE id=?', (time.time(), job_id))

    def resume_job(self, job_id):
        with self.connect() as db:
            changed = db.execute("UPDATE jobs SET pause=0,status='queued',updated=? WHERE id=? "
                                 "AND status='paused' AND cancel=0", (time.time(), job_id)).rowcount
            if changed != 1:
                raise ValueError('That task is not paused. Wait for any running steps to finish first.')

    def priority(self, job_id, value):
        with self.connect() as db:
            changed = db.execute("UPDATE jobs SET priority=?,updated=? WHERE id=? AND status IN "
                                 "('queued','running','paused')", (value, time.time(), job_id)).rowcount
            if not changed:
                raise ValueError('Priority applies to queued, running or paused tasks.')

    def clarify(self, job_id, reply):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            self._capacity(db)
            row = db.execute("SELECT * FROM jobs WHERE id=? AND status='needs_input' AND cancel=0", (job_id,)).fetchone()
            if not row:
                raise ValueError('That task is not waiting for a clarification.')
            payload = json.loads(row['payload'])
            payload.setdefault('clarifications', []).append({'question': row['result'], 'reply': reply})
            if len(payload['clarifications']) > 5:
                raise ValueError('Please start a new request with the complete goal after five clarifications.')
            db.execute("UPDATE jobs SET status='queued',payload=?,updated=? WHERE id=?",
                       (json.dumps(payload), time.time(), job_id))

    def step(self, job_id, step_id, status, result='', error=''):
        with self.connect() as db:
            db.execute('INSERT INTO job_steps(job_id,step_id,status,result,error,updated) VALUES(?,?,?,?,?,?) '
                       'ON CONFLICT(job_id,step_id) DO UPDATE SET status=excluded.status,result=excluded.result,'
                       'error=excluded.error,updated=excluded.updated',
                       (job_id, step_id, status, result, error, time.time()))

    def steps(self, job_id):
        with self.connect() as db:
            return {r['step_id']:dict(r) for r in db.execute('SELECT * FROM job_steps WHERE job_id=?', (job_id,))}

    def save_routine(self, name, plan):
        if not re.fullmatch(r'[\w -]{1,60}', name):
            raise ValueError('Use 1 to 60 letters, numbers, spaces or hyphens for the routine name.')
        with self.connect() as db:
            try:
                db.execute('INSERT INTO routines(name,plan,created) VALUES(?,?,?)', (name, json.dumps(plan), time.time()))
            except sqlite3.IntegrityError:
                raise ValueError('That routine already exists. Choose a new name.') from None

    def routines(self):
        with self.connect() as db:
            return [dict(r) for r in db.execute('SELECT * FROM routines ORDER BY name')]

    def event(self, message, job_id=None):
        with self.connect() as db:
            db.execute('INSERT INTO events(time,job_id,message) VALUES(?,?,?)', (time.time(), job_id, message))

    def events(self, job_id):
        with self.connect() as db:
            return [dict(r) for r in db.execute('SELECT * FROM events WHERE job_id=? ORDER BY id', (job_id,))]

    def add_item(self, kind, text, due=None):
        with self.connect() as db:
            return db.execute('INSERT INTO items(kind,text,due,created) VALUES(?,?,?,?)',
                              (kind, text, due, time.time())).lastrowid

    def items(self, kind, *, include_done=False):
        with self.connect() as db:
            return [dict(r) for r in db.execute('SELECT * FROM items WHERE kind=? AND (done=0 OR ?) ORDER BY id',
                                               (kind, int(include_done)))]

    def complete_item(self, kind, item_id):
        with self.connect() as db:
            return bool(db.execute('UPDATE items SET done=1 WHERE id=? AND kind=? AND done=0', (item_id, kind)).rowcount)

    def due_reminders(self):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            rows = db.execute("SELECT * FROM items WHERE kind='reminder' AND done=0 AND due<=?", (time.time(),)).fetchall()
            db.executemany('UPDATE items SET done=1 WHERE id=?', [(r['id'],) for r in rows])
            return [dict(r) for r in rows]
