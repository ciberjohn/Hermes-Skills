"""SQLite storage. The audit table is append-only (triggers) and hash-chained."""
import hashlib
import json
import sqlite3
import time
from contextlib import contextmanager

SCHEMA = """
CREATE TABLE IF NOT EXISTS profile (id INTEGER PRIMARY KEY CHECK (id = 1), data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS people (
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, data TEXT NOT NULL, is_owner INTEGER NOT NULL DEFAULT 0,
  created_by TEXT NOT NULL, created_at INTEGER NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS one_owner ON people (is_owner) WHERE is_owner = 1;
CREATE TABLE IF NOT EXISTS identities (
  id INTEGER PRIMARY KEY AUTOINCREMENT, address TEXT NOT NULL UNIQUE, status TEXT NOT NULL,
  added_by TEXT NOT NULL, created_at INTEGER NOT NULL, confirmed_by TEXT, confirmed_at INTEGER,
  person_id INTEGER
);
CREATE TABLE IF NOT EXISTS items (
  id INTEGER PRIMARY KEY AUTOINCREMENT, batch TEXT NOT NULL, broker TEXT NOT NULL, ref TEXT NOT NULL,
  sender TEXT NOT NULL, recipient TEXT NOT NULL, subject TEXT NOT NULL, body TEXT NOT NULL, hash TEXT NOT NULL,
  status TEXT NOT NULL, proposed_by TEXT NOT NULL, created_at INTEGER NOT NULL,
  approved_by TEXT, approved_at INTEGER, approved_hash TEXT, approval_mac TEXT,
  sent_at INTEGER, due_at INTEGER, deadline_days INTEGER NOT NULL, message_id TEXT, note TEXT NOT NULL DEFAULT '',
  identity INTEGER,
  person_id INTEGER, person_name TEXT NOT NULL DEFAULT '', attested INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS audit (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL,
  item INTEGER, detail TEXT NOT NULL, prev TEXT NOT NULL, hash TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit BEGIN SELECT RAISE(ABORT, 'audit is append-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit BEGIN SELECT RAISE(ABORT, 'audit is append-only'); END;
"""


# Columns added after the first release, for databases made before them.
ADDED = {"identities": ["person_id INTEGER"],
         "items": ["identity INTEGER", "person_id INTEGER", "person_name TEXT NOT NULL DEFAULT ''",
                   "attested INTEGER NOT NULL DEFAULT 0"]}


def migrate(c) -> None:
    """Safe to run every start. No identity is ever given to a person here: the owner does that."""
    for table, columns in ADDED.items():
        have = {r["name"] for r in c.execute(f"PRAGMA table_info({table})")}
        for column in columns:
            if column.split()[0] not in have:
                c.execute(f"ALTER TABLE {table} ADD COLUMN {column}")
    # The single profile of earlier versions becomes the first person, who is the signed-in owner.
    old = c.execute("SELECT data FROM profile WHERE id = 1").fetchone()
    if old and not c.execute("SELECT 1 FROM people").fetchone():
        data = json.loads(old["data"])
        for key in ("email", "email2"):
            data.pop(key, None)
        c.execute("INSERT INTO people (name, data, is_owner, created_by, created_at) VALUES (?,?,1,'migration',?)",
                  (data.get("name", ""), json.dumps(data), int(time.time())))
        audit(c, "migration", "person_saved", None, "person 1 (owner) from the earlier profile")
    # Letters written before people existed cannot say whose they are.
    for r in c.execute("SELECT id FROM items WHERE person_id IS NULL AND status IN ('proposed','approved')").fetchall():
        c.execute("UPDATE items SET status='void', approval_mac=NULL, note='made before people were added' WHERE id=?", (r["id"],))
        audit(c, "migration", "void", r["id"], "made before people were added")


class DB:
    def __init__(self, path: str):
        self.path = path
        with self.tx() as c:
            c.executescript(SCHEMA)
        with self.tx() as c:
            migrate(c)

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
