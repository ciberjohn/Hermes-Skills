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

PAGE = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Data brokers</title><style>
body{font:15px system-ui,sans-serif;max-width:60rem;margin:1rem auto;padding:0 1rem}table{border-collapse:collapse;width:100%}
td,th{border-bottom:1px solid #8884;padding:.3rem;text-align:left;vertical-align:top}pre{white-space:pre-wrap;background:#8881;padding:.6rem}
.banner{padding:.6rem;border:2px solid #c60}input,select,button{font:inherit;padding:.3rem}:root{color-scheme:light dark}</style>
<h1>Data brokers</h1><p><a href="/">Approve</a> | <a href="/history">History</a> | <a href="/profile">My details</a> | <a href="/audit">Audit</a> | {{ who }}</p>
{% if dry_run %}<p class="banner">DRY RUN: approving sends nothing.</p>{% else %}<p class="banner">LIVE: approved letters are emailed to brokers.</p>{% endif %}
{% if message %}<p class="banner">{{ message }}</p>{% endif %}{% block body %}{% endblock %}</html>"""

PENDING = """{% extends "page" %}{% block body %}
<h2>Waiting for your approval ({{ items|length }})</h2>
{% if not items %}<p>Nothing is waiting.</p>{% else %}
<form method="post" action="/decide"><input type="hidden" name="csrf" value="{{ csrf }}">
<p>Read the letters, tick the ones you approve. An approval covers exactly this recipient and text, and expires after 24 hours.</p>
<table><tr><th></th><th>Broker, recipient and letter</th></tr>{% for i in items %}
<tr><td><input type="checkbox" name="id" value="{{ i.id }}" aria-label="select {{ i.name }}"><input type="hidden" name="h{{ i.id }}" value="{{ i.hash }}"></td>
<td><b>{{ i.name }}</b> to <code>{{ i.recipient }}</code> ({{ i.batch }}, proposed by {{ i.proposed_by }})
<br>{% if i.broker in documented %}Documented to cover your country.{% else %}<strong>Named company: no evidence it holds data on people where you live. This letter gives it your name and email.</strong>{% endif %}
<details {% if loop.first %}open{% endif %}><summary>{{ i.subject }}</summary><pre>From: {{ i.sender }}

{{ i.body }}</pre></details></td></tr>{% endfor %}</table>
<p><button name="action" value="approve">Approve selected</button> <button name="action" value="reject">Reject selected</button></p></form>{% endif %}
{% if approved %}<h2>Approved, not sent yet</h2><form method="post" action="/decide"><input type="hidden" name="csrf" value="{{ csrf }}">
{% for i in approved %}<label><input type="checkbox" name="id" value="{{ i.id }}"> {{ i.name }}</label><br>{% endfor %}
<button name="action" value="reject">Revoke selected</button></form>{% endif %}
<h2>Propose letters yourself</h2><p>Leave the name empty for the companies documented to cover your country. Type at least 3 letters of a name to add a specific company.</p><form method="post" action="/propose"><input type="hidden" name="csrf" value="{{ csrf }}">
<label>Name contains <input name="match"></label> <label>How many <input name="limit" type="number" min="1" max="25" value="5"></label> <button>Propose</button></form>
{% if coverage %}<p>{{ coverage.documented_for_you }} companies are documented to cover your country, {{ coverage.documented_by_email }} of them reachable by email.
The others need their own web form, which this app does not do. The full list has {{ coverage.listed }} entries and is never written to in bulk.</p>{% endif %}
{% endblock %}"""

HISTORY = """{% extends "page" %}{% block body %}<h2>History</h2><table><tr><th>Broker</th><th>Status</th><th>Sent</th><th>Due</th><th>Outcome</th></tr>
{% for i in items %}<tr><td>{{ i.name }}<details><summary>letter</summary><pre>To: {{ i.recipient }}
Subject: {{ i.subject }}

{{ i.body }}</pre></details></td><td>{{ i.status }}{% if i.note and i.status != 'sent' %}<br><small>{{ i.note }}</small>{% endif %}</td><td>{{ i.sent_at|day }}</td><td>{{ i.due_at|day }}</td>
<td>{% if i.status == 'sent' %}<form method="post" action="/outcome"><input type="hidden" name="csrf" value="{{ csrf }}"><input type="hidden" name="id" value="{{ i.id }}">
<select name="value">{% for o in ['replied','done','refused','bounced','id_demanded'] %}<option {% if i.note==o %}selected{% endif %}>{{ o }}</option>{% endfor %}</select><button>Save</button></form>{% endif %}</td></tr>{% endfor %}</table>
<p>Never send an identity document to a broker.</p>{% endblock %}"""

PROFILE = """{% extends "page" %}{% block body %}<h2>My details</h2><p>Stored only in this app's database. They go into letters you approve.
Saving voids every letter not yet sent.</p><form method="post" action="/profile"><input type="hidden" name="csrf" value="{{ csrf }}">
{% for k, label in [('name','Full legal name'),('email','Email brokers know (and reply to)'),('email2','Other emails, comma separated'),('city','City'),('region','Region or state'),('country','Country')] %}
<p><label>{{ label }}<br><input name="{{ k }}" value="{{ me.get(k,'') }}" size="50" autocomplete="off"></label></p>{% endfor %}
<p>If you live in an EU country that is not listed, choose "European Union" and type your country under Country.</p><p><label>Where you live<br><select name="place">{% for k, v in places.items() %}<option value="{{ k }}" {% if me.get('place')==k %}selected{% endif %}>{{ v }}</option>{% endfor %}</select></label></p>
<button>Save</button></form>{% endblock %}"""

AUDIT = """{% extends "page" %}{% block body %}<h2>Audit log</h2><p>Hash chain: {{ 'intact' if intact else 'BROKEN' }}</p>
<table><tr><th>When (UTC)</th><th>Who</th><th>What</th><th>Item</th><th>Detail</th></tr>{% for r in rows %}
<tr><td>{{ r.ts|stamp }}</td><td>{{ r.actor }}</td><td>{{ r.action }}</td><td>{{ r.item or '' }}</td><td><small>{{ r.detail }}</small></td></tr>{% endfor %}</table>{% endblock %}"""

env = Environment(loader=DictLoader({"page": PAGE, "pending": PENDING, "history": HISTORY, "profile": PROFILE, "audit": AUDIT}),
                  autoescape=select_autoescape(default=True, default_for_string=True))
env.filters["day"] = lambda t: time.strftime("%Y-%m-%d", time.gmtime(t)) if t else ""
env.filters["stamp"] = lambda t: time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(t)) if t else ""

HEADERS = {
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'",
    "X-Frame-Options": "DENY", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "same-origin", "Cache-Control": "no-store",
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
            me = service.profile(c)
        return render(request, "pending", items=rows("status='proposed' ORDER BY id"), approved=rows("status='approved' ORDER BY id"),
                      coverage=brokers.coverage(me) if me else None, documented=brokers.documented(me) if me else set())

    @app.get("/history")
    def history(request: Request):
        return render(request, "history", items=rows("status NOT IN ('proposed') ORDER BY id DESC LIMIT 300"))

    @app.get("/profile")
    def profile_page(request: Request):
        with store.tx() as c:
            me = service.profile(c) or {}
        return render(request, "profile", me=me, places=brokers.place_choices())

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
        if form.get("action") == "reject":
            service.reject(store, request.state.who, ids)
            return back("/", "Rejected.")
        if form.get("action") != "approve":
            return refuse()
        try:
            result = service.approve(store, cfg, request.state.who, {i: str(form.get(f"h{i}", "")) for i in ids})
        except service.Refused:
            return back("/", "Approval is not configured.")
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
            made = service.propose(store, cfg, request.state.who, keys=named or None,
                                   limit=int(limit) if limit.isdigit() else 5)
        except service.Refused:
            return back("/profile", "Enter your details first, or clear the letters already waiting.")
        return back("/", "Proposed." if made["proposed"] else "No matching broker.")

    @app.post("/profile")
    async def profile_save(request: Request):
        form = await checked_form(request)
        if form is None:
            return refuse()
        try:
            service.save_profile(store, request.state.who, {k: str(v) for k, v in form.items()})
        except brokers.BadProfile:
            return back("/profile", "Not saved: check name, email and place.")
        return back("/profile", "Saved.")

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
            "Some letters had changed and were not approved.", "Not saved: check name, email and place.",
            "Enter your details first, or clear the letters already waiting."}
