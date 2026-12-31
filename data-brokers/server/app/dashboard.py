"""The owner's pages. Every route except /healthz needs a valid Access token."""
import hashlib
import hmac
import logging
import time

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse
from jinja2 import DictLoader, Environment, select_autoescape

from . import brokers, db, service
from .access import Denied

log = logging.getLogger("databrokers")

PAGE = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><!--email_off-->
<title>Data brokers</title><style>
body{font:15px system-ui,sans-serif;max-width:60rem;margin:1rem auto;padding:0 1rem}table{border-collapse:collapse;width:100%}
td,th{border-bottom:1px solid #8884;padding:.3rem;text-align:left;vertical-align:top}pre{white-space:pre-wrap;background:#8881;padding:.6rem}
.banner{padding:.6rem;border:2px solid #c60}input,select,button{font:inherit;padding:.3rem}:root{color-scheme:light dark}</style>
<h1>Data brokers</h1><p><a href="/">Approve</a> | <a href="/history">History</a> | <a href="/people">People</a> | <a href="/identities">Addresses</a> | <a href="/audit">Audit</a> | {{ who }}</p>
{% if dry_run %}<p class="banner">DRY RUN: approving sends nothing.</p>{% else %}<p class="banner">LIVE: approved letters are emailed to brokers.</p>{% endif %}
{% if message %}<p class="banner">{{ message }}</p>{% endif %}{% block body %}{% endblock %}</html><!--/email_off-->"""

PENDING = """{% extends "page" %}{% block body %}
<h2>Waiting for your approval ({{ items|length }})</h2>
{% if not items %}<p>Nothing is waiting.</p>{% else %}
<form method="post" action="/decide"><input type="hidden" name="csrf" value="{{ csrf }}">
<p>Read the letters, tick the ones you approve. An approval covers exactly this person, recipient and text, and expires after 24 hours.</p>
{% for batch, group in items|groupby('batch') %}
<h3 class="banner">Sent in the name of {{ group[0].person_name }}{% if group[0].person_id in others %} (not you){% endif %} <small>{{ batch }}, proposed by {{ group[0].proposed_by }}</small></h3>
{% if group[0].person_id in others %}<p class="banner"><label><input type="checkbox" name="consent" value="{{ batch }}">
I confirm that {{ group[0].person_name }} agreed to these letters being sent in their name.</label><br>
<small>This records that you said so. The app cannot check it. Without it nothing in this group is approved.</small></p>{% endif %}
<table><tr><th></th><th>Company, recipient and letter</th></tr>{% for i in group %}
<tr><td><input type="checkbox" name="id" value="{{ i.id }}" aria-label="select {{ i.name }}"><input type="hidden" name="h{{ i.id }}" value="{{ i.hash }}"></td>
<td><b>{{ i.name }}</b> to <code>{{ i.recipient }}</code>
<br>For <b>{{ i.person_name }}</b>, sent from and about <b>{{ i.sender }}</b>{% if i.sender not in sendable %} <small>(no mail account for this address: it cannot be sent live)</small>{% endif %}
<br>{% if i.broker in documented.get(i.person_id, []) %}Documented to cover their country.{% else %}<strong>Named company: no evidence it holds data on people where this person lives. This letter gives it their name and email.</strong>{% endif %}
<details {% if loop.first %}open{% endif %}><summary>{{ i.subject }}</summary><pre>From: {{ i.sender }}

{{ i.body }}</pre></details></td></tr>{% endfor %}</table>{% endfor %}
<p><button name="action" value="approve">Approve selected</button> <button name="action" value="reject">Reject selected</button></p></form>{% endif %}
{% if approved %}<h2>Approved, not sent yet</h2><form method="post" action="/decide"><input type="hidden" name="csrf" value="{{ csrf }}">
{% for i in approved %}<label><input type="checkbox" name="id" value="{{ i.id }}"> {{ i.person_name }}: {{ i.name }}</label><br>{% endfor %}
<button name="action" value="reject">Revoke selected</button></form>{% endif %}
<h2>Propose letters yourself</h2><p>One person at a time. Leave the name empty for the companies documented to cover their country. Type at least 3 letters of a name to add a specific company.</p>
{% for p in proposers %}<form method="post" action="/propose"><input type="hidden" name="csrf" value="{{ csrf }}"><input type="hidden" name="person" value="{{ p.id }}">
<fieldset><legend>For {{ p.name }}</legend>
{% for a in p.addresses %}<label><input type="checkbox" name="identity" value="{{ a.id }}"> {{ a.address }}</label><br>{% endfor %}
<label>Company name contains <input name="match"></label> <label>How many letters <input name="limit" type="number" min="1" max="25" value="5"></label> <button>Propose</button>
<p><small>{{ p.coverage.documented_for_you }} companies are documented to cover their country, {{ p.coverage.documented_by_email }} reachable by email.</small></p></fieldset></form>
{% else %}<p><a href="/people">Add a person</a>, then <a href="/identities">give them an address</a>.</p>{% endfor %}
<p>The full company list is never written to in bulk. Web-form companies are not handled.</p>
{% endblock %}"""

HISTORY = """{% extends "page" %}{% block body %}<h2>History</h2><table><tr><th>For</th><th>Broker</th><th>Status</th><th>Sent</th><th>Due</th><th>Outcome</th></tr>
{% for i in items %}<tr><td>{{ i.person_name }}</td><td>{{ i.name }}<details><summary>letter</summary><pre>To: {{ i.recipient }}
Subject: {{ i.subject }}

{{ i.body }}</pre></details></td><td>{{ i.status }}{% if i.note and i.status != 'sent' %}<br><small>{{ i.note }}</small>{% endif %}</td><td>{{ i.sent_at|day }}</td><td>{{ i.due_at|day }}</td>
<td>{% if i.status == 'sent' %}<form method="post" action="/outcome"><input type="hidden" name="csrf" value="{{ csrf }}"><input type="hidden" name="id" value="{{ i.id }}">
<select name="value">{% for o in ['replied','done','refused','bounced','id_demanded'] %}<option {% if i.note==o %}selected{% endif %}>{{ o }}</option>{% endfor %}</select><button>Save</button></form>{% endif %}</td></tr>{% endfor %}</table>
<p>Never send an identity document to a broker.</p>{% endblock %}"""

PEOPLE = """{% extends "page" %}{% block body %}<h2>People</h2><p>Each person's letters carry their own name and country. Only you can add or edit people.
Changing someone's details voids their letters that have not been sent.</p>
{% for p in rows %}<form method="post" action="/people"><input type="hidden" name="csrf" value="{{ csrf }}"><input type="hidden" name="id" value="{{ p.id }}">
<fieldset><legend>{{ p.name }}{% if p.is_owner %} (you){% endif %}</legend>
{% for k, label in fields %}<label>{{ label }} <input name="{{ k }}" value="{{ p.details.get(k,'') }}" autocomplete="off"></label><br>{% endfor %}
<label>Where they live <select name="place">{% for k, v in places.items() %}<option value="{{ k }}" {% if p.details.get('place')==k %}selected{% endif %}>{{ v }}</option>{% endfor %}</select></label><br>
{% if not has_owner %}<label><input type="checkbox" name="is_owner" value="1"> This person is me, the one signing in</label><br>{% endif %}
<button>Save</button></fieldset></form>{% endfor %}
<h3>Add a person</h3><p>If you live in an EU country that is not listed, choose "European Union" and type the country under Country.</p>
<form method="post" action="/people"><input type="hidden" name="csrf" value="{{ csrf }}">
{% for k, label in fields %}<label>{{ label }} <input name="{{ k }}" autocomplete="off"></label><br>{% endfor %}
<label>Where they live <select name="place">{% for k, v in places.items() %}<option value="{{ k }}">{{ v }}</option>{% endfor %}</select></label><br>
{% if not has_owner %}<label><input type="checkbox" name="is_owner" value="1"> This person is me, the one signing in</label><br>{% endif %}
<button>Add</button></form>{% endblock %}"""

IDENTITIES = """{% extends "page" %}{% block body %}<h2>Addresses</h2>
<p>Each address belongs to one person. A letter is sent from one address and asks about that one only. An address with no person cannot be used.
Your assistant can suggest an address; only you can confirm, assign or remove. Moving or removing one voids its letters that have not been sent.</p>
<table><tr><th>Address</th><th>State</th><th>Person</th><th>Live sending</th><th></th></tr>{% for i in rows %}<tr><td>{{ i.address }}</td>
<td>{{ i.status }}{% if i.status == 'suggested' %} (by {{ i.added_by }}: check it really belongs to one of you){% endif %}</td>
<td>{% if i.status != 'removed' %}<form method="post" action="/identities"><input type="hidden" name="csrf" value="{{ csrf }}"><input type="hidden" name="id" value="{{ i.id }}">
<select name="person"><option value="0">nobody yet</option>{% for p in people %}<option value="{{ p.id }}" {% if i.person_id==p.id %}selected{% endif %}>{{ p.name }}</option>{% endfor %}</select>
<button name="action" value="assign">Assign</button></form>{% endif %}</td>
<td>{{ 'mail account configured' if i.address in sendable else 'no mail account' }}</td><td>
<form method="post" action="/identities"><input type="hidden" name="csrf" value="{{ csrf }}"><input type="hidden" name="id" value="{{ i.id }}">
{% if i.status == 'suggested' %}<button name="action" value="confirm">Confirm it is real</button>{% endif %}
{% if i.status != 'removed' %}<button name="action" value="remove">Remove</button>{% endif %}</form></td></tr>{% endfor %}</table>
<form method="post" action="/identities"><input type="hidden" name="csrf" value="{{ csrf }}">
<label>Add an address <input name="address" type="email" size="40" autocomplete="off"></label>
<label>for <select name="person"><option value="0">nobody yet</option>{% for p in people %}<option value="{{ p.id }}">{{ p.name }}</option>{% endfor %}</select></label>
<button name="action" value="add">Add</button></form>{% endblock %}"""

AUDIT = """{% extends "page" %}{% block body %}<h2>Audit log</h2><p>Hash chain: {{ 'intact' if intact else 'BROKEN' }}</p>
<table><tr><th>When (UTC)</th><th>Who</th><th>What</th><th>Item</th><th>Detail</th></tr>{% for r in rows %}
<tr><td>{{ r.ts|stamp }}</td><td>{{ r.actor }}</td><td>{{ r.action }}</td><td>{{ r.item or '' }}</td><td><small>{{ r.detail }}</small></td></tr>{% endfor %}</table>{% endblock %}"""

env = Environment(loader=DictLoader({"page": PAGE, "pending": PENDING, "history": HISTORY, "people": PEOPLE, "identities": IDENTITIES, "audit": AUDIT}),
                  autoescape=select_autoescape(default=True, default_for_string=True))
env.filters["day"] = lambda t: time.strftime("%Y-%m-%d", time.gmtime(t)) if t else ""
env.filters["stamp"] = lambda t: time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(t)) if t else ""

HEADERS = {
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'",
    "X-Frame-Options": "DENY", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "same-origin",
    # no-transform and email_off stop a CDN rewriting addresses, which the CSP would then leave unreadable.
    "Cache-Control": "no-store, no-transform",
}


def create(cfg, store, verifier) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    def csrf_token(who: str, day: int) -> str:
        return str(day) + "." + hmac.new(cfg.csrf_key.encode(), f"{who}|{day}".encode(), hashlib.sha256).hexdigest()

    def csrf_ok(who: str, given: str) -> bool:
        today = int(time.time()) // 86400
        return any(hmac.compare_digest(given.encode(), csrf_token(who, d).encode()) for d in (today, today - 1))

    @app.middleware("http")
    async def gate(request: Request, call_next):
        if request.url.path != "/healthz":
            try:
                request.state.who = verifier.email(request.headers.get("cf-access-jwt-assertion", ""))
            except Denied as why:
                log.warning("dashboard denied %s %s: %s", request.method, request.url.path[:60], why)
                return PlainTextResponse("Forbidden", status_code=403, headers=HEADERS)
        response = await call_next(request)
        response.headers.update(HEADERS)
        return response

    def render(request, name, **data):
        who = request.state.who
        return HTMLResponse(env.get_template(name).render(
            who=who, csrf=csrf_token(who, int(time.time()) // 86400), dry_run=cfg.dry_run,
            message=request.query_params.get("m", "")[:200] if request.query_params.get("m", "") in MESSAGES else "", **data))

    async def checked_form(request: Request):
        """Same-origin and a token bound to the signed-in email. None means refuse."""
        if request.headers.get("origin", "") != cfg.public_origin:
            return None
        if request.headers.get("sec-fetch-site", "same-origin") != "same-origin":
            return None
        form = await request.form()
        return form if csrf_ok(request.state.who, str(form.get("csrf", ""))) else None

    def back(path, message=""):
        from urllib.parse import urlencode
        return RedirectResponse(path + ("?" + urlencode({"m": message}) if message else ""), status_code=303)

    refuse = lambda: PlainTextResponse("Forbidden: form check failed", status_code=403)

    def rows(where: str):
        with store.tx() as c:
            return [dict(r, name=brokers.name(r["broker"])) for r in c.execute("SELECT * FROM items WHERE " + where)]

    @app.get("/healthz")
    def healthz():
        return PlainTextResponse("ok")

    @app.get("/")
    def pending(request: Request):
        with store.tx() as c:
            everyone = service.people(c)
            confirmed = service.identities(c, "confirmed")
        proposers = [dict(p, addresses=[a for a in confirmed if a["person_id"] == p["id"]],
                          coverage=brokers.coverage(p["details"])) for p in everyone]
        return render(request, "pending", items=rows("status='proposed' ORDER BY batch, id"),
                      approved=rows("status='approved' ORDER BY id"), proposers=[p for p in proposers if p["addresses"]],
                      others={p["id"] for p in everyone if not p["is_owner"]},
                      documented={p["id"]: brokers.documented(p["details"]) for p in everyone},
                      sendable={a["address"] for a in confirmed if cfg.for_sender(a["address"])})

    @app.get("/history")
    def history(request: Request):
        return render(request, "history", items=rows("status NOT IN ('proposed') ORDER BY id DESC LIMIT 300"))

    @app.get("/people")
    def people_page(request: Request):
        with store.tx() as c:
            data = service.people(c)
        return render(request, "people", rows=data, places=brokers.place_choices(), has_owner=any(p["is_owner"] for p in data),
                      fields=[("name", "Full legal name"), ("city", "City"), ("region", "Region or state"), ("country", "Country")])

    @app.get("/identities")
    def identities_page(request: Request):
        with store.tx() as c:
            data, everyone = service.identities(c), service.people(c)
        return render(request, "identities", rows=data, people=everyone, sendable={i["address"] for i in data if cfg.for_sender(i["address"])})

    @app.post("/identities")
    async def identities_change(request: Request):
        form = await checked_form(request)
        if form is None:
            return refuse()
        action, ident, owner_of = form.get("action"), str(form.get("id", "")), str(form.get("person", "0"))
        owner_of = int(owner_of) if owner_of.isdigit() else 0
        try:
            if action == "add":
                new = service.add_identity(store, request.state.who, str(form.get("address", "")))
                if owner_of:
                    service.assign_identity(store, request.state.who, new, owner_of)
            elif action == "assign" and ident.isdigit():
                service.assign_identity(store, request.state.who, int(ident), owner_of)
            elif action == "confirm" and ident.isdigit():
                service.confirm_identity(store, request.state.who, int(ident))
            elif action == "remove" and ident.isdigit():
                service.remove_identity(store, request.state.who, int(ident))
            else:
                return refuse()
        except service.Refused:
            return back("/identities", "Not saved: that is not an email address.")
        return back("/identities", "Saved.")

    @app.get("/audit")
    def audit_page(request: Request):
        with store.tx() as c:
            data = [dict(r) for r in c.execute("SELECT * FROM audit ORDER BY id DESC LIMIT 500")]
            intact = db.chain_intact(c)
        return render(request, "audit", rows=data, intact=intact)

    @app.post("/decide")
    async def decide(request: Request):
        form = await checked_form(request)
        if form is None:
            return refuse()
        ids = [int(v) for v in form.getlist("id") if str(v).isdigit()]
        consented = {str(v) for v in form.getlist("consent")}
        if form.get("action") == "reject":
            service.reject(store, request.state.who, ids)
            return back("/", "Rejected.")
        if form.get("action") != "approve":
            return refuse()
        try:
            result = service.approve(store, cfg, request.state.who, {i: str(form.get(f"h{i}", "")) for i in ids}, consented)
        except service.Refused:
            return back("/", "Approval is not configured.")
        if result["needs_consent"]:
            return back("/", "Not approved: tick the confirmation that this person agreed.")
        return back("/", "Some letters had changed and were not approved." if result["refused"] else "Approved.")

    @app.post("/propose")
    async def propose(request: Request):
        form = await checked_form(request)
        if form is None:
            return refuse()
        limit, name = str(form.get("limit", "5")), str(form.get("match", "")).strip().lower()
        if name and len(name) < 3:
            return back("/", "No matching broker.")
        named = [k for k, b in brokers.catalog().items() if name and name in b["name"].lower()][:25]
        if name and not named:
            return back("/", "No matching broker.")
        try:
            person = str(form.get("person", ""))
            made = service.propose(store, cfg, request.state.who, int(person) if person.isdigit() else 0, keys=named or None,
                                   limit=int(limit) if limit.isdigit() else 5,
                                   identity_ids=[int(v) for v in form.getlist("identity") if str(v).isdigit()])
        except service.Refused:
            return back("/", "Tick at least one address, or clear the letters already waiting.")
        return back("/", "Proposed." if made["proposed"] else "No matching broker.")

    @app.post("/people")
    async def people_save(request: Request):
        form = await checked_form(request)
        if form is None:
            return refuse()
        ident = str(form.get("id", ""))
        try:
            service.save_person(store, request.state.who, {k: str(v) for k, v in form.items()},
                                int(ident) if ident.isdigit() else 0, is_owner=form.get("is_owner") == "1")
        except (brokers.BadProfile, service.Refused):
            return back("/people", "Not saved: check name and place.")
        return back("/people", "Saved.")

    @app.post("/outcome")
    async def outcome(request: Request):
        form = await checked_form(request)
        if form is None or not str(form.get("id", "")).isdigit():
            return refuse()
        try:
            service.outcome(store, request.state.who, int(form["id"]), str(form.get("value", "")))
        except service.Refused:
            return refuse()
        return back("/history", "Saved.")

    return app


MESSAGES = {"Rejected.", "Approved.", "Saved.", "Proposed.", "No matching broker.", "Approval is not configured.",
            "Some letters had changed and were not approved.", "Not saved: check name and place.",
            "Tick at least one address, or clear the letters already waiting.",
            "Not approved: tick the confirmation that this person agreed.",
            "Not saved: that is not an email address."}
