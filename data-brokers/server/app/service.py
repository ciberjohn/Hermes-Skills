"""The gate. Propose (agent or owner), approve (owner only), send (approved and unchanged only)."""
import hashlib
import hmac
import json
import logging
import secrets
import time
from datetime import datetime, timezone
from email.utils import make_msgid

from . import brokers, db, mailer

log = logging.getLogger("databrokers")
DAY = 86400
ASK_AGAIN_DAYS = 180


class Refused(ValueError):
    pass


def content_hash(sender: str, recipient: str, subject: str, body: str) -> str:
    return hashlib.sha256(json.dumps([sender, recipient, subject, body]).encode()).hexdigest()


def approval_mac(cfg, item_id: int, digest: str, who: str, when: int) -> str:
    if len(cfg.approval_key) < 32:
        raise Refused("APPROVAL_KEY is not set; nothing can be approved or sent.")
    return hmac.new(cfg.approval_key.encode(), json.dumps([item_id, digest, who, when]).encode(), hashlib.sha256).hexdigest()


def profile(c):
    row = c.execute("SELECT data FROM profile WHERE id = 1").fetchone()
    return json.loads(row["data"]) if row else None


def save_profile(store, actor: str, fields: dict) -> None:
    value = brokers.make_profile(fields)
    with store.tx() as c:
        c.execute("INSERT INTO profile (id, data) VALUES (1, ?) ON CONFLICT(id) DO UPDATE SET data = excluded.data",
                  (json.dumps(value),))
        # Letters written from the old details must not go out.
        for r in c.execute("SELECT id FROM items WHERE status IN ('proposed','approved')").fetchall():
            c.execute("UPDATE items SET status='void', approval_mac=NULL, note='profile changed' WHERE id=?", (r["id"],))
            db.audit(c, actor, "void", r["id"], "profile changed")
        db.audit(c, actor, "profile_saved")


def blocked_brokers(c) -> set:
    since = int(time.time()) - ASK_AGAIN_DAYS * DAY
    rows = c.execute("SELECT broker FROM items WHERE status IN ('proposed','approved','sending') "
                     "OR (status='sent' AND sent_at > ?)", (since,))
    return {r["broker"] for r in rows}


def propose(store, cfg, actor: str, keys=None, limit: int = 10, match: str = "") -> dict:
    """The caller chooses brokers only. Recipient and text always come from the pinned list and templates.
    Without `keys` (companies named one by one) only those documented to cover the owner are picked; never the whole list."""
    with store.tx() as c:
        me = profile(c)
        if not me:
            raise Refused("The owner has not entered a profile on the dashboard yet.")
        pending = c.execute("SELECT COUNT(*) n FROM items WHERE status='proposed'").fetchone()["n"]
        room = min(cfg.batch_max, cfg.pending_max - pending)
        if room <= 0:
            raise Refused("Too many letters already wait for approval.")
        blocked = blocked_brokers(c)
        skipped = []
        if keys:
            wanted = list(dict.fromkeys(keys))[:cfg.batch_max]
        else:
            room = min(room, max(1, limit))
            # A dry run sent nothing, so once live those companies are proposed again.
            skip = ("rejected", "dry_run" if cfg.dry_run else "rejected")
            seen = {r["broker"] for r in c.execute("SELECT broker FROM items WHERE status IN (?,?)", skip)}
            want = match.strip().lower()
            known = brokers.documented(me)
            wanted = sorted((k for k, b in brokers.catalog().items() if k in known and k not in seen and want in b["name"].lower()),
                            key=lambda k: brokers.catalog()[k]["name"].lower())
        batch, made = "b-" + secrets.token_hex(4), []
        for key in wanted:
            if len(made) >= room:
                break
            if key in blocked or not brokers.eligible(me, key):
                if keys:
                    skipped.append(brokers.clean(key))
                continue
            ref = "req-" + secrets.token_hex(4)
            subject, body, days = brokers.letter(me, key, ref)
            to, sender = brokers.recipient(key), cfg.sender
            cur = c.execute(
                "INSERT INTO items (batch, broker, ref, sender, recipient, subject, body, hash, status, proposed_by, created_at, deadline_days) "
                "VALUES (?,?,?,?,?,?,?,?,'proposed',?,?,?)",
                (batch, key, ref, sender, to, subject, body, content_hash(sender, to, subject, body), actor, int(time.time()), days))
            db.audit(c, actor, "propose", cur.lastrowid, batch + " " + key)
            made.append(cur.lastrowid)
    return {"batch": batch if made else None, "proposed": len(made), "ids": made, "skipped": skipped}


def approve(store, cfg, who: str, seen: dict) -> dict:
    """`seen` maps item id to the hash shown on the page the owner approved."""
    done, refused = [], []
    with store.tx() as c:
        for item_id, shown in seen.items():
            r = c.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
            now = int(time.time())
            if (not r or r["status"] != "proposed" or shown != r["hash"]
                    or content_hash(r["sender"], r["recipient"], r["subject"], r["body"]) != r["hash"]
                    or r["sender"] != cfg.sender or r["recipient"] != brokers.recipient(r["broker"])):
                refused.append(item_id)
                db.audit(c, who, "approve_refused", item_id, "changed or not pending")
                continue
            c.execute("UPDATE items SET status='approved', approved_by=?, approved_at=?, approved_hash=?, approval_mac=? WHERE id=?",
                      (who, now, r["hash"], approval_mac(cfg, r["id"], r["hash"], who, now), r["id"]))
            db.audit(c, who, "approve", r["id"], r["hash"])
            done.append(item_id)
    return {"approved": done, "refused": refused}


def reject(store, who: str, ids) -> None:
    """Also revokes an approval that has not been sent yet."""
    with store.tx() as c:
        for item_id in ids:
            if c.execute("UPDATE items SET status='rejected', approval_mac=NULL WHERE id=? AND status IN ('proposed','approved')",
                         (item_id,)).rowcount:
                db.audit(c, who, "reject", item_id)


def outcome(store, who: str, item_id: int, value: str) -> None:
    if value not in ("replied", "done", "refused", "bounced", "id_demanded"):
        raise Refused("Unknown outcome.")
    with store.tx() as c:
        if c.execute("UPDATE items SET note=? WHERE id=? AND status='sent'", (value, item_id)).rowcount:
            db.audit(c, who, "outcome", item_id, value)


def check(cfg, r) -> str:
    """Why an approved item may NOT be sent; '' when it may."""
    digest = content_hash(r["sender"], r["recipient"], r["subject"], r["body"])
    if digest != r["approved_hash"] or digest != r["hash"]:
        return "content changed after approval"
    if not r["approval_mac"] or not hmac.compare_digest(
            r["approval_mac"], approval_mac(cfg, r["id"], digest, r["approved_by"], r["approved_at"])):
        return "approval signature invalid"
    if r["approved_by"] != cfg.allowed_email:
        return "approver is not the allowed owner"
    if time.time() - r["approved_at"] > cfg.approval_ttl:
        return "approval expired"
    if r["recipient"] != brokers.recipient(r["broker"]) or r["sender"] != cfg.sender:
        return "recipient or sender no longer matches"
    return ""


def send_approved(store, cfg, deliver=mailer.deliver) -> list:
    """Run by the app's own loop. Returns what happened to each item it looked at."""
    results = []
    while True:
        with store.tx() as c:
            midnight = int(datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
            today = c.execute("SELECT COUNT(*) n FROM items WHERE status IN ('sent','sending') AND COALESCE(sent_at, approved_at) >= ?",
                              (midnight,)).fetchone()["n"]
            r = c.execute("SELECT * FROM items WHERE status='approved' ORDER BY id LIMIT 1").fetchone()
            if not r:
                return results
            why = check(cfg, r)
            if why:
                c.execute("UPDATE items SET status='void', approval_mac=NULL, note=? WHERE id=?", (why, r["id"]))
                db.audit(c, "sender", "void", r["id"], why)
                results.append((r["id"], "void", why))
                continue
            if cfg.dry_run:
                c.execute("UPDATE items SET status='dry_run', note='dry run: nothing was sent' WHERE id=?", (r["id"],))
                db.audit(c, "sender", "dry_run", r["id"], r["hash"])
                results.append((r["id"], "dry_run", ""))
                continue
            if not cfg.smtp_ready or today >= cfg.daily_cap:
                return results
            # Claimed before the network call: a crash leaves it 'sending', which is never retried on its own.
            message_id = make_msgid(domain=r["sender"].rsplit("@", 1)[-1])
            c.execute("UPDATE items SET status='sending', message_id=? WHERE id=?", (message_id, r["id"]))
            db.audit(c, "sender", "sending", r["id"], r["hash"])
            item = dict(r)
        try:
            deliver(cfg, mailer.build(cfg, item, message_id))
            status, note = "sent", ""
        except Exception as problem:  # any failure: stop, record the type only, no retry
            status, note = "failed", type(problem).__name__
            log.warning("send of item %s failed: %s", item["id"], note)
        with store.tx() as c:
            now = int(time.time())
            c.execute("UPDATE items SET status=?, note=?, sent_at=?, due_at=? WHERE id=?",
                      (status, note, now if status == "sent" else None,
                       now + item["deadline_days"] * DAY if status == "sent" else None, item["id"]))
            db.audit(c, "sender", status, item["id"], note)
        results.append((item["id"], status, note))
        if status == "failed":
            return results


def status(store, cfg) -> dict:
    """What an agent may see. No profile, no letter text, no addresses."""
    with store.tx() as c:
        me = profile(c)
        rows = c.execute("SELECT * FROM items ORDER BY id DESC").fetchall()
        intact = db.chain_intact(c)
    now = int(time.time())
    counts = {}
    for r in rows:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    items = [{"id": r["id"], "batch": r["batch"], "broker_key": r["broker"], "broker": brokers.name(r["broker"]),
              "status": r["status"], "outcome": r["note"] if r["status"] == "sent" else "",
              "created": r["created_at"], "sent": r["sent_at"], "due": r["due_at"],
              "overdue": bool(r["status"] == "sent" and r["due_at"] and r["due_at"] < now and r["note"] not in ("done", "replied"))}
             for r in rows[:200]]
    pending = [r for r in rows if r["status"] == "proposed"]
    return {
        "dry_run": cfg.dry_run, "profile_entered": bool(me), "dashboard_ready": cfg.access_ready, "mail_configured": cfg.smtp_ready,
        "counts": counts,
        "pending": {"letters": len(pending), "batches": sorted({r["batch"] for r in pending}),
                    "oldest": min((r["created_at"] for r in pending), default=None)},
        "exceptions": [i for i in items if i["overdue"] or i["status"] in ("failed", "void", "sending")
                       or i["outcome"] in ("refused", "bounced", "id_demanded")],
        "coverage": brokers.coverage(me) if me else None,
        "audit_chain_intact": intact, "items": items,
    }
