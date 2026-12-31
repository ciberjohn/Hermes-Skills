"""The gate. Propose (agent or owner), approve (owner only), send (approved and unchanged only)."""
import hashlib
import hmac
import json
import logging
import re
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


def content_hash(sender: str, recipient: str, subject: str, body: str, name: str) -> str:
    """`name` is the person the letter is sent for."""
    return hashlib.sha256(json.dumps([sender, recipient, subject, body, name]).encode()).hexdigest()


def item_hash(r) -> str:
    return content_hash(r["sender"], r["recipient"], r["subject"], r["body"], r["person_name"])


def approval_mac(cfg, item_id: int, digest: str, who: str, when: int, person: int, attested: int) -> str:
    if len(cfg.approval_key) < 32:
        raise Refused("APPROVAL_KEY is not set; nothing can be approved or sent.")
    return hmac.new(cfg.approval_key.encode(), json.dumps([item_id, digest, who, when, person, attested]).encode(), hashlib.sha256).hexdigest()


def person(c, person_id):
    r = c.execute("SELECT * FROM people WHERE id=?", (person_id,)).fetchone()
    return dict(r, details=json.loads(r["data"])) if r else None


def people(c) -> list:
    return [dict(r, details=json.loads(r["data"])) for r in c.execute("SELECT * FROM people ORDER BY id")]


def first_name(name: str) -> str:
    return brokers.clean(name.split()[0])[:40] if name.split() else ""


def void_unsent(c, actor: str, column: str, value: int, why: str) -> None:
    for r in c.execute(f"SELECT id FROM items WHERE {column}=? AND status IN ('proposed','approved')", (value,)).fetchall():
        c.execute("UPDATE items SET status='void', approval_mac=NULL, note=? WHERE id=?", (why, r["id"]))
        db.audit(c, actor, "void", r["id"], why)


def save_person(store, actor: str, fields: dict, person_id: int = 0, is_owner: bool = False) -> int:
    """Owner only (dashboard). is_owner marks the signed-in owner; only one person can be it, and it is never moved."""
    details = brokers.make_profile(fields)
    with store.tx() as c:
        owner = c.execute("SELECT id FROM people WHERE is_owner=1").fetchone()
        if is_owner and owner and owner["id"] != person_id:
            raise Refused("Another person is already marked as you.")
        if person_id:
            old = person(c, person_id)
            if not old:
                raise Refused("Unknown person.")
            if old["details"] != details:  # letters written from the old details must not go out
                void_unsent(c, actor, "person_id", person_id, "person's details changed")
            c.execute("UPDATE people SET name=?, data=?, is_owner=MAX(is_owner, ?) WHERE id=?",
                      (details["name"], json.dumps(details), int(is_owner), person_id))
        else:
            person_id = c.execute("INSERT INTO people (name, data, is_owner, created_by, created_at) VALUES (?,?,?,?,?)",
                                  (details["name"], json.dumps(details), int(is_owner), actor, int(time.time()))).lastrowid
        db.audit(c, actor, "person_saved", None, f"person {person_id}" + (" (marked as the signed-in owner)" if is_owner else ""))
    return person_id


def assign_identity(store, who: str, identity: int, person_id: int) -> None:
    """Owner only. 0 unassigns. Moving an address voids its unsent letters."""
    with store.tx() as c:
        row = c.execute("SELECT person_id FROM identities WHERE id=?", (identity,)).fetchone()
        if not row or (person_id and not person(c, person_id)):
            raise Refused("Unknown address or person.")
        if (row["person_id"] or 0) == person_id:
            return
        c.execute("UPDATE identities SET person_id=? WHERE id=?", (person_id or None, identity))
        db.audit(c, who, "identity_assign", None, f"identity {identity} to person {person_id or 'nobody'}")
        void_unsent(c, who, "identity", identity, "address moved to another person")


def blocked_pairs(c) -> set:
    """(broker, identity) already waiting or recently written to. identity None (old rows) blocks every identity."""
    since = int(time.time()) - ASK_AGAIN_DAYS * DAY
    rows = c.execute("SELECT broker, identity FROM items WHERE status IN ('proposed','approved','sending') "
                     "OR (status='sent' AND sent_at > ?)", (since,))
    return {(r["broker"], r["identity"]) for r in rows}


MAX_SUGGESTIONS = 10


def mask(address: str) -> str:
    local, _, domain = address.partition("@")
    return local[:1] + "***@" + domain


def clean_address(address: str) -> str:
    a = str(address).strip().lower()
    if len(a) > 254 or not a.isascii() or not re.fullmatch(r"[a-z0-9._%+-]+@[a-z0-9-]+(\.[a-z0-9-]+)+", a):
        raise Refused("That is not an email address.")
    return a


def identities(c, status: str = "") -> list:
    rows = c.execute("SELECT * FROM identities ORDER BY id").fetchall()
    return [dict(r) for r in rows if not status or r["status"] == status]


def add_identity(store, who: str, address: str) -> int:
    """Owner only (dashboard or the console seed): the address is confirmed at once."""
    a = clean_address(address)
    with store.tx() as c:
        c.execute("INSERT INTO identities (address, status, added_by, created_at, confirmed_by, confirmed_at) "
                  "VALUES (?,'confirmed',?,?,?,?) ON CONFLICT(address) DO UPDATE SET status='confirmed', "
                  "confirmed_by=excluded.confirmed_by, confirmed_at=excluded.confirmed_at",
                  (a, who, int(time.time()), who, int(time.time())))
        i = c.execute("SELECT id FROM identities WHERE address=?", (a,)).fetchone()["id"]
        db.audit(c, who, "identity_confirm", None, f"identity {i}")
    return i


def suggest_identity(store, who: str, address: str) -> dict:
    """Anyone with the agent token may suggest. A suggestion can be used for nothing until the owner confirms it."""
    a = clean_address(address)
    with store.tx() as c:
        r = c.execute("SELECT * FROM identities WHERE address=?", (a,)).fetchone()
        if r and r["status"] != "removed":
            return {"id": r["id"], "address": mask(a), "status": r["status"]}
        if len(identities(c, "suggested")) >= MAX_SUGGESTIONS:
            raise Refused("Too many suggestions already wait for the owner.")
        c.execute("INSERT INTO identities (address, status, added_by, created_at) VALUES (?,'suggested',?,?) "
                  "ON CONFLICT(address) DO UPDATE SET status='suggested', added_by=excluded.added_by",
                  (a, who, int(time.time())))
        i = c.execute("SELECT id FROM identities WHERE address=?", (a,)).fetchone()["id"]
        db.audit(c, who, "identity_suggest", None, f"identity {i}")
    return {"id": i, "address": mask(a), "status": "suggested"}


def confirm_identity(store, who: str, identity: int) -> None:
    with store.tx() as c:
        if c.execute("UPDATE identities SET status='confirmed', confirmed_by=?, confirmed_at=? WHERE id=? AND status='suggested'",
                     (who, int(time.time()), identity)).rowcount:
            db.audit(c, who, "identity_confirm", None, f"identity {identity}")


def remove_identity(store, who: str, identity: int) -> None:
    """Marked removed, never deleted. Anything not yet sent from it is voided."""
    with store.tx() as c:
        if not c.execute("UPDATE identities SET status='removed' WHERE id=? AND status!='removed'", (identity,)).rowcount:
            return
        db.audit(c, who, "identity_remove", None, f"identity {identity}")
        void_unsent(c, who, "identity", identity, "identity removed")


def sender_confirmed(c, r) -> bool:
    row = c.execute("SELECT address, status, person_id FROM identities WHERE id=?", (r["identity"],)).fetchone()
    return (bool(row) and row["status"] == "confirmed" and row["address"] == r["sender"]
            and row["person_id"] is not None and row["person_id"] == r["person_id"])


def person_current(c, r):
    """The person the letter is for, if they still exist under the same name; else None."""
    p = person(c, r["person_id"])
    return p if p and p["name"] == r["person_name"] else None


def propose(store, cfg, actor: str, person_id: int, keys=None, limit: int = 10, match: str = "", identity_ids=()) -> dict:
    """A batch is for one person. The caller chooses brokers and that person's confirmed identities only. Recipient and text come from the pinned list and
    templates; each letter is from, and about, one identity. Without `keys` (companies named one by one) only those
    documented to cover the owner are picked; never the whole list."""
    with store.tx() as c:
        who = person(c, person_id)
        if not who:
            raise Refused("Unknown person. The owner adds people on the dashboard.")
        me = who["details"]
        confirmed = {i["id"]: i["address"] for i in identities(c, "confirmed") if i["person_id"] == person_id}
        chosen = list(dict.fromkeys(identity_ids))
        if not chosen:
            raise Refused("Choose at least one confirmed identity.")
        if any(i not in confirmed for i in chosen):
            raise Refused("Each address must be confirmed and assigned to that person.")
        pending = c.execute("SELECT COUNT(*) n FROM items WHERE status='proposed'").fetchone()["n"]
        room = min(cfg.batch_max, cfg.pending_max - pending)
        if room <= 0:
            raise Refused("Too many letters already wait for approval.")
        blocked = blocked_pairs(c)
        skipped, seen = [], set()
        if keys:
            wanted = list(dict.fromkeys(keys))[:cfg.batch_max]
        else:
            room = min(room, max(1, limit))
            # A dry run sent nothing, so once live those letters are proposed again.
            skip = ("rejected", "dry_run" if cfg.dry_run else "rejected")
            seen = {(r["broker"], r["identity"]) for r in
                    c.execute("SELECT broker, identity FROM items WHERE status IN (?,?)", skip)}
            known, want = brokers.documented(me), match.strip().lower()
            wanted = sorted((k for k, b in brokers.catalog().items() if k in known and want in b["name"].lower()),
                            key=lambda k: brokers.catalog()[k]["name"].lower())
        batch, made, left = "b-" + secrets.token_hex(4), [], 0
        for key in wanted:
            if not brokers.eligible(me, key):
                if keys:
                    skipped.append(brokers.clean(key))
                continue
            for ident in chosen:
                if (key, ident) in blocked or (key, None) in blocked or (key, ident) in seen:
                    continue
                if len(made) >= room:
                    left += 1
                    continue
                ref, sender = "req-" + secrets.token_hex(4), confirmed[ident]
                subject, body, days = brokers.letter(me, key, ref, sender)
                to = brokers.recipient(key)
                cur = c.execute(
                    "INSERT INTO items (batch, broker, ref, sender, recipient, subject, body, hash, status, proposed_by, created_at, deadline_days, identity, person_id, person_name) "
                    "VALUES (?,?,?,?,?,?,?,?,'proposed',?,?,?,?,?,?)",
                    (batch, key, ref, sender, to, subject, body, content_hash(sender, to, subject, body, who["name"]), actor,
                     int(time.time()), days, ident, person_id, who["name"]))
                db.audit(c, actor, "propose", cur.lastrowid, f"{batch} {key} identity {ident}")
                made.append(cur.lastrowid)
    return {"batch": batch if made else None, "proposed": len(made), "ids": made, "skipped": skipped, "did_not_fit": left}


def approve(store, cfg, who: str, seen: dict, consented=()) -> dict:
    """`seen` maps item id to the hash shown on the page the owner approved. `consented` holds the ids of batches
    whose person the owner attests agreed; needed for everyone but the signed-in owner. The app cannot verify the attestation."""
    done, refused, unconfirmed = [], [], []
    with store.tx() as c:
        for item_id, shown in seen.items():
            r = c.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
            now = int(time.time())
            subject = person_current(c, r) if r else None
            if (not r or r["status"] != "proposed" or shown != r["hash"] or item_hash(r) != r["hash"] or not subject
                    or not sender_confirmed(c, r) or r["recipient"] != brokers.recipient(r["broker"])):
                refused.append(item_id)
                db.audit(c, who, "approve_refused", item_id, "changed or not pending")
                continue
            attested = 0
            if not subject["is_owner"]:
                if r["batch"] not in consented:
                    unconfirmed.append(item_id)
                    db.audit(c, who, "approve_refused", item_id, "no consent attestation")
                    continue
                attested = 1
                db.audit(c, who, "consent_attested", item_id,
                         f"owner states person {r['person_id']} agreed to this being sent in their name; not verified")
            c.execute("UPDATE items SET status='approved', approved_by=?, approved_at=?, approved_hash=?, approval_mac=?, attested=? WHERE id=?",
                      (who, now, r["hash"], approval_mac(cfg, r["id"], r["hash"], who, now, r["person_id"], attested),
                       attested, r["id"]))
            db.audit(c, who, "approve", r["id"], r["hash"])
            done.append(item_id)
    return {"approved": done, "refused": refused, "needs_consent": unconfirmed}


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


def check(cfg, c, r) -> str:
    """Why an approved item may NOT be sent; '' when it may."""
    digest = item_hash(r)
    if digest != r["approved_hash"] or digest != r["hash"]:
        return "content changed after approval"
    if not r["approval_mac"] or not hmac.compare_digest(
            r["approval_mac"], approval_mac(cfg, r["id"], digest, r["approved_by"], r["approved_at"], r["person_id"], r["attested"])):
        return "approval signature invalid"
    if r["approved_by"] != cfg.allowed_email:
        return "approver is not the allowed owner"
    if time.time() - r["approved_at"] > cfg.approval_ttl:
        return "approval expired"
    subject = person_current(c, r)
    if not subject:
        return "person or their name changed"
    if not subject["is_owner"] and r["attested"] != 1:
        return "no consent attestation"
    if not sender_confirmed(c, r):
        return "sender is not this person's confirmed identity"
    if r["recipient"] != brokers.recipient(r["broker"]):
        return "recipient no longer matches"
    return ""


def send_approved(store, cfg, deliver=mailer.deliver) -> list:
    """Run by the app's own loop. The daily cap counts all identities together."""
    results = []
    while True:
        item = None
        with store.tx() as c:
            midnight = int(datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
            today = c.execute("SELECT COUNT(*) n FROM items WHERE status IN ('sent','sending') AND COALESCE(sent_at, approved_at) >= ?",
                              (midnight,)).fetchone()["n"]
            for r in c.execute("SELECT * FROM items WHERE status='approved' ORDER BY id").fetchall():
                why = check(cfg, c, r)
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
                route = cfg.for_sender(r["sender"])
                if not route or today >= cfg.daily_cap:
                    continue  # waits; the approval expires if no mail account for this sender appears
                # Claimed before the network call: a crash leaves it 'sending', which is never retried on its own.
                message_id = make_msgid(domain=r["sender"].rsplit("@", 1)[-1])
                c.execute("UPDATE items SET status='sending', message_id=? WHERE id=?", (message_id, r["id"]))
                db.audit(c, "sender", "sending", r["id"], r["hash"])
                item = dict(r)
                break
        if item is None:
            return results
        try:
            deliver(route, mailer.build(route, item, message_id))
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


def identity_view(c, cfg) -> list:
    return [{"id": i["id"], "address": mask(i["address"]), "status": i["status"], "person_id": i["person_id"],
             "can_send_live": bool(cfg.for_sender(i["address"]))} for i in identities(c) if i["status"] != "removed"]


def people_view(c) -> list:
    """For the agent: a first name to tell people apart, nothing about where they live."""
    idents = identities(c, "confirmed")
    return [{"id": p["id"], "first_name": first_name(p["name"]), "is_owner": bool(p["is_owner"]),
             "approval_needs_consent_confirmation": not p["is_owner"],
             "identity_ids": [i["id"] for i in idents if i["person_id"] == p["id"]]} for p in people(c)]


def status(store, cfg) -> dict:
    """What an agent may see. No profile, no letter text, no addresses."""
    with store.tx() as c:
        everyone = people(c)
        unassigned = sum(1 for i in identities(c, "confirmed") if i["person_id"] is None)
        rows = c.execute("SELECT * FROM items ORDER BY id DESC").fetchall()
        intact = db.chain_intact(c)
        idents = identity_view(c, cfg)
    now = int(time.time())
    counts = {}
    for r in rows:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    items = [{"id": r["id"], "batch": r["batch"], "broker_key": r["broker"], "broker": brokers.name(r["broker"]),
              "identity": r["identity"], "person_id": r["person_id"],
              "status": r["status"], "outcome": r["note"] if r["status"] == "sent" else "",
              "created": r["created_at"], "sent": r["sent_at"], "due": r["due_at"],
              "overdue": bool(r["status"] == "sent" and r["due_at"] and r["due_at"] < now and r["note"] not in ("done", "replied"))}
             for r in rows[:200]]
    pending = [r for r in rows if r["status"] == "proposed"]
    return {
        "dry_run": cfg.dry_run, "people": len(everyone), "unassigned_identities": unassigned, "dashboard_ready": cfg.access_ready, "mail_configured": cfg.smtp_ready,
        "counts": counts,
        "identities": idents,
        "pending": {"letters": len(pending), "batches": sorted({r["batch"] for r in pending}),
                    "oldest": min((r["created_at"] for r in pending), default=None)},
        "exceptions": [i for i in items if i["overdue"] or i["status"] in ("failed", "void", "sending")
                       or i["outcome"] in ("refused", "bounced", "id_demanded")],
        "coverage": {p["id"]: brokers.coverage(p["details"]) for p in everyone},
        "audit_chain_intact": intact, "items": items,
    }
