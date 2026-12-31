"""SQLite storage. The audit table is append-only (triggers) and hash-chained."""
import hashlib
import json
import sqlite3
import time
from contextlib import contextmanager

SCHEMA = """
CREATE TABLE IF NOT EXISTS profile (id INTEGER PRIMARY KEY CHECK (id = 1), data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS items (
  id INTEGER PRIMARY KEY AUTOINCREMENT, batch TEXT NOT NULL, broker TEXT NOT NULL, ref TEXT NOT NULL,
  sender TEXT NOT NULL, recipient TEXT NOT NULL, subject TEXT NOT NULL, body TEXT NOT NULL, hash TEXT NOT NULL,
  status TEXT NOT NULL, proposed_by TEXT NOT NULL, created_at INTEGER NOT NULL,
  approved_by TEXT, approved_at INTEGER, approved_hash TEXT, approval_mac TEXT,
  sent_at INTEGER, due_at INTEGER, deadline_days INTEGER NOT NULL, message_id TEXT, note TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS audit (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL,
  item INTEGER, detail TEXT NOT NULL, prev TEXT NOT NULL, hash TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit BEGIN SELECT RAISE(ABORT, 'audit is append-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit BEGIN SELECT RAISE(ABORT, 'audit is append-only'); END;
"""


class DB:
    def __init__(self, path: str):
        self.path = path
        with self.tx() as c:
            c.executescript(SCHEMA)

    @contextmanager
    def tx(self):
        conn = sqlite3.connect(self.path, timeout=15, isolation_level=None)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            if conn.in_transaction:
                conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()


def audit(c, actor: str, action: str, item=None, detail: str = "") -> None:
    last = c.execute("SELECT hash FROM audit ORDER BY id DESC LIMIT 1").fetchone()
    prev, ts = last["hash"] if last else "", int(time.time())
    digest = hashlib.sha256(json.dumps([prev, ts, actor, action, item, detail]).encode()).hexdigest()
    c.execute("INSERT INTO audit (ts, actor, action, item, detail, prev, hash) VALUES (?,?,?,?,?,?,?)",
              (ts, actor, action, item, detail, prev, digest))


def chain_intact(c) -> bool:
    prev = ""
    for r in c.execute("SELECT * FROM audit ORDER BY id"):
        digest = hashlib.sha256(json.dumps([prev, r["ts"], r["actor"], r["action"], r["item"], r["detail"]]).encode()).hexdigest()
        if r["prev"] != prev or r["hash"] != digest:
            return False
        prev = digest
    return True
