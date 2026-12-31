"""Adversarial tests of the approval gate. All data is made up; mail delivery is a fake that records calls."""
import json
import time
from dataclasses import replace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from app import agent_api, brokers, config, dashboard, db, places, service
from app.access import Verifier

OWNER, ORIGIN = "owner@example.test", "https://databrokers.example.test"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
ATTACKER = rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture()
def world(tmp_path):
    cfg = config.Config(db_path=str(tmp_path / "t.db"), dry_run=False, team_domain="team.cloudflareaccess.com", aud="aud-1",
                        allowed_email=OWNER, public_origin=ORIGIN, csrf_key="c" * 64, approval_key="a" * 64,
                        agent_token="t" * 64, smtp_host="smtp.invalid", smtp_user="u", smtp_pass="p",
                        smtp_from="requests@example.test")
    store = db.DB(cfg.db_path)
    service.save_profile(store, OWNER, {"name": "Testina Madeup", "email": "testina@example.test", "place": "eu", "country": "Portugal", "city": "Nowhere"})
    sent = []
    web = TestClient(dashboard.create(cfg, store, Verifier(cfg, key_for=lambda t: KEY.public_key())), follow_redirects=False)
    api = TestClient(agent_api.create(cfg, store))
    return cfg, store, web, api, sent, lambda c, m: sent.append(m)


def token(key=KEY, alg="RS256", **over):
    now = int(time.time())
    claims = {"aud": "aud-1", "iss": "https://team.cloudflareaccess.com", "email": OWNER, "iat": now, "exp": now + 600}
    claims.update(over)
    claims = {k: v for k, v in claims.items() if v is not None}
    return jwt.encode(claims, key, algorithm=alg)


AGENT = {"Authorization": "Bearer " + "t" * 64}


def propose(world, n=2):
    r = world[3].post("/v1/batches", json={"limit": n}, headers=AGENT)
    assert r.status_code == 200 and r.json()["proposed"] == n, r.text
    return r.json()["ids"]


def item(store, i):
    with store.tx() as c:
        return dict(c.execute("SELECT * FROM items WHERE id=?", (i,)).fetchone())


def form(world, ids, tok=None, **over):
    cfg, store, web = world[:3]
    headers = {"cf-access-jwt-assertion": tok or token(), "origin": ORIGIN}
    page = web.get("/", headers={"cf-access-jwt-assertion": token()}).text
    csrf = page.split('name="csrf" value="')[1].split('"')[0]
    data = {"csrf": csrf, "action": "approve", "id": [str(i) for i in ids], **{f"h{i}": item(store, i)["hash"] for i in ids}}
    data.update(over.pop("data", {}))
    headers.update(over.pop("headers", {}))
    return web.post("/decide", data=data, headers=headers)


@pytest.mark.parametrize("name,tok", [
    ("none", ""), ("garbage", "abc.def.ghi"),
    ("unsigned alg=none", jwt.encode({"aud": "aud-1", "iss": "https://team.cloudflareaccess.com", "email": OWNER, "iat": 1, "exp": 9999999999}, None, algorithm="none")),
    ("forged with attacker key", token(ATTACKER)),
    ("HS256 with a guessed secret", token("x" * 64, "HS256")),
    ("wrong audience", token(aud="other")), ("wrong issuer", token(iss="https://evil.cloudflareaccess.com")),
    ("expired", token(exp=int(time.time()) - 3600)), ("no exp", token(exp=None)),
    ("other email", token(email="someone@example.test")), ("no email (service token)", token(email=None)),
])
def test_bad_tokens_refused_everywhere(world, name, tok):
    web = world[2]
    ids = propose(world)
    h = {"cf-access-jwt-assertion": tok, "origin": ORIGIN, "cf-access-authenticated-user-email": OWNER}
    for path in ("/", "/history", "/profile", "/audit"):
        assert web.get(path, headers=h).status_code == 403, (name, path)
    assert web.post("/decide", data={"action": "approve", "id": ids}, headers=h).status_code == 403
    assert {item(world[1], i)["status"] for i in ids} == {"proposed"}


def test_unconfigured_access_fails_closed(world):
    cfg, store = world[:2]
    for broken in (dict(public_origin=""), dict(public_origin="http://plain.example.test"), dict(aud=""), dict(team_domain=""), dict(allowed_email=""), dict(csrf_key=""), dict(team_domain="evil.example")):
        c = replace(cfg, **broken)
        web = TestClient(dashboard.create(c, store, Verifier(c, key_for=lambda t: KEY.public_key())))
        assert web.get("/", headers={"cf-access-jwt-assertion": token()}).status_code == 403, broken


def test_agent_token_cannot_approve_or_send(world):
    cfg, store, web, api, sent, deliver = world
    ids = propose(world)
    for path in ("/decide", "/approve", "/send", "/v1/approve", "/v1/send", "/v1/decide", f"/v1/batches/{ids[0]}/approve", "/profile"):
        assert api.post(path, json={"id": ids}, headers=AGENT).status_code in (404, 405), path
        assert web.post(path, data={"action": "approve", "id": ids}, headers=AGENT).status_code == 403, path
    assert web.post("/decide", data={"action": "approve", "id": ids}, headers={"cf-access-jwt-assertion": "t" * 64, "origin": ORIGIN}).status_code == 403
    for extra in ({"recipient": "me@evil.test"}, {"body": "hello"}, {"status": "approved"}):
        assert api.post("/v1/batches", json=extra, headers=AGENT).status_code == 422, extra
    assert api.get("/v1/status").status_code == 401
    assert api.get("/v1/status", headers={"Authorization": "Bearer nope"}).status_code == 401
    service.send_approved(store, cfg, deliver)
    assert not sent and {item(store, i)["status"] for i in ids} == {"proposed"}


def test_agent_view_has_no_pii(world):
    propose(world)
    text = world[3].get("/v1/status", headers=AGENT).text + world[3].get("/v1/brokers?q=a", headers=AGENT).text
    for private in ("Testina", "Madeup", "testina@", "Nowhere", "@"):
        assert private not in text, private


def test_csrf(world):
    ids = propose(world)
    assert form(world, ids, headers={"origin": "https://evil.test"}).status_code == 403
    assert form(world, ids, headers={"origin": ""}).status_code == 403
    assert form(world, ids, headers={"sec-fetch-site": "cross-site"}).status_code == 403
    assert form(world, ids, data={"csrf": "0.deadbeef"}).status_code == 403
    assert {item(world[1], i)["status"] for i in ids} == {"proposed"}


def test_owner_approves_then_only_those_send(world):
    cfg, store, web, api, sent, deliver = world
    a, b = propose(world)
    assert form(world, [a]).status_code == 303
    service.send_approved(store, cfg, deliver)
    assert len(sent) == 1 and sent[0]["To"] == item(store, a)["recipient"]
    assert item(store, a)["status"] == "sent" and item(store, b)["status"] == "proposed"
    service.send_approved(store, cfg, deliver)
    assert len(sent) == 1


@pytest.mark.parametrize("column,value", [("body", "changed"), ("recipient", "me@evil.test"), ("subject", "changed"), ("sender", "x@evil.test")])
def test_change_after_approval_voids(world, column, value):
    cfg, store, web, api, sent, deliver = world
    a, _ = propose(world)
    form(world, [a])
    with store.tx() as c:
        c.execute(f"UPDATE items SET {column}=? WHERE id=?", (value, a))
    service.send_approved(store, cfg, deliver)
    assert not sent and item(store, a)["status"] == "void"


def test_change_then_rehash_still_refused(world):
    """Someone who can write the database updates every hash too, but lacks the approval key."""
    cfg, store, web, api, sent, deliver = world
    a, b = propose(world)
    form(world, [a])
    r = item(store, a)
    new = service.content_hash(r["sender"], r["recipient"], r["subject"], "forged")
    with store.tx() as c:
        c.execute("UPDATE items SET body='forged', hash=?, approved_hash=? WHERE id=?", (new, new, a))
        c.execute("UPDATE items SET status='approved', approved_hash=hash, approved_by=?, approved_at=?, approval_mac=? WHERE id=?",
                  (OWNER, int(time.time()), "f" * 64, b))
    service.send_approved(store, cfg, deliver)
    assert not sent and item(store, a)["status"] == item(store, b)["status"] == "void"


def test_change_before_approval_refused(world):
    cfg, store = world[:2]
    a, _ = propose(world)
    shown = item(store, a)["hash"]
    with store.tx() as c:
        c.execute("UPDATE items SET body='swapped' WHERE id=?", (a,))
    assert service.approve(store, cfg, OWNER, {a: shown})["refused"] == [a]


def test_expiry_revoke_and_profile_change(world):
    cfg, store, web, api, sent, deliver = world
    a, b = propose(world)
    form(world, [a, b])
    service.reject(store, OWNER, [a])
    service.send_approved(store, replace(cfg, approval_ttl=-1), deliver)
    assert not sent and item(store, a)["status"] == "rejected" and item(store, b)["status"] == "void"
    c_, _ = propose(world)
    form(world, [c_])
    service.save_profile(store, OWNER, {"name": "Testina Other", "email": "testina@example.test", "place": "uk"})
    service.send_approved(store, cfg, deliver)
    assert not sent and item(store, c_)["status"] == "void"


def test_dry_run_never_delivers_even_after_going_live(world):
    cfg, store, web, api, sent, deliver = world
    a, _ = propose(world)
    form(world, [a])
    service.send_approved(store, replace(cfg, dry_run=True), deliver)
    service.send_approved(store, cfg, deliver)
    assert not sent and item(store, a)["status"] == "dry_run"


def test_daily_cap_and_failure(world):
    cfg, store, web, api, sent, deliver = world
    ids = propose(world, 3)
    form(world, ids)
    service.send_approved(store, replace(cfg, daily_cap=2), deliver)
    assert len(sent) == 2 and item(store, ids[2])["status"] == "approved"

    def boom(c, m):
        raise OSError("secret detail")
    service.send_approved(store, cfg, boom)
    assert item(store, ids[2])["status"] == "failed" and item(store, ids[2])["note"] == "OSError"


def test_audit_append_only_and_tamper_evident(world):
    store = world[1]
    propose(world)
    for sql in ("UPDATE audit SET actor='x'", "DELETE FROM audit"):
        with pytest.raises(Exception, match="append-only"):
            with store.tx() as c:
                c.execute(sql)
    with store.tx() as c:
        assert db.chain_intact(c)


def test_letters_escaped_on_page(world):
    cfg, store, web = world[:3]
    a, _ = propose(world)
    with store.tx() as c:
        c.execute("UPDATE items SET body='<script>x</script>' WHERE id=?", (a,))
    page = web.get("/", headers={"cf-access-jwt-assertion": token()}).text
    assert "<script>x" not in page and "&lt;script&gt;" in page


def test_place_plugin(world, monkeypatch):
    cfg, store = world[:2]
    monkeypatch.setitem(places.PLUGINS, "dummy", {"id": "dummy", "label": "Dummy", "deadline_days": 7, "market": "PT",
                        "covers": lambda k, b: True, "letter": lambda p, b, ref: ("Teste " + ref, "Corpo para " + p["name"])})
    service.save_profile(store, OWNER, {"name": "Testina Madeup", "email": "testina@example.test", "place": "dummy"})
    a = service.propose(store, cfg, "agent", limit=1)["ids"][0]
    assert item(store, a)["subject"].startswith("Teste ") and item(store, a)["deadline_days"] == 7


def test_real_key_lookup_path(world, monkeypatch):
    """No injected key: PyJWKClient picks the key by kid from the team's certs document."""
    cfg = world[0]
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(KEY.public_key()))
    monkeypatch.setattr(jwt.PyJWKClient, "fetch_data", lambda self: {"keys": [dict(jwk, kid="k1", alg="RS256", use="sig")]})
    now = int(time.time())
    claims = {"aud": "aud-1", "iss": cfg.issuer, "email": OWNER, "iat": now, "exp": now + 60}
    assert Verifier(cfg).email(jwt.encode(claims, KEY, algorithm="RS256", headers={"kid": "k1"})) == OWNER
    for bad in (jwt.encode(claims, ATTACKER, algorithm="RS256", headers={"kid": "k1"}),
                jwt.encode(claims, ATTACKER, algorithm="RS256", headers={"kid": "unknown"})):
        with pytest.raises(Exception, match="Error"):
            Verifier(cfg).email(bad)


def test_notifier_says_counts_only():
    import importlib.util
    import pathlib
    import sys
    scripts = pathlib.Path(__file__).parents[2] / "scripts"
    sys.path.insert(0, str(scripts))
    spec = importlib.util.spec_from_file_location("notify", scripts / "databrokers_notify.py")
    notify = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(notify)
    now = time.time()
    s = {"dashboard_ready": True, "pending": {"letters": 3, "batches": ["b-1"], "oldest": now}, "exceptions": []}
    lines, seen = notify.decide(s, {}, now, "https://dash.example.test")
    assert len(lines) == 1 and "3 letter(s)" in lines[0]
    assert notify.decide(s, seen, now + 3600, "u")[0] == []
    lines, seen = notify.decide(s, seen, now + 5 * 86400, "u")
    assert "reminder" in lines[0]
    assert notify.decide(s, seen, now + 6 * 86400, "u")[0] == []
    assert notify.decide(dict(s, dashboard_ready=False), {}, now, "u")[0] == []


def test_default_scope_is_documented_sellers_only(world):
    cfg, store, web, api = world[:4]
    known = brokers.documented({"place": "eu", "country": "Portugal"})
    assert len(known) == 9
    made = api.post("/v1/batches", json={"limit": 25}, headers=AGENT).json()
    assert made["proposed"] == 6 and all(item(store, i)["broker"] in known for i in made["ids"])
    assert api.post("/v1/batches", json={"limit": 25, "match": "a"}, headers=AGENT).json()["proposed"] == 0
    other = next(k for k in brokers.catalog() if k not in known and brokers.eligible({"place": "eu", "country": "Portugal"}, k))
    assert api.post("/v1/batches", json={"broker_keys": [other]}, headers=AGENT).json()["proposed"] == 1
    assert "no evidence it holds data" in web.get("/", headers={"cf-access-jwt-assertion": token()}).text


def test_no_network_and_names_are_neutralised(monkeypatch):
    import urllib.request

    def no_network(*a, **k):
        raise AssertionError("network used")
    monkeypatch.setattr(urllib.request, "urlopen", no_network)
    brokers.catalog.cache_clear()
    assert len(brokers.catalog()) > 500
    nasty = brokers.clean("Acme\n**APPROVE NOW** <@123> https://evil.test/x `rm`")
    assert not any(c in nasty for c in "\n*<>@`") and "http" not in nasty


def test_dry_run_brokers_are_offered_again_when_live(world):
    cfg, store = world[:2]
    dry = replace(cfg, dry_run=True)
    ids = service.propose(store, dry, "agent", limit=25)["ids"]
    service.approve(store, dry, OWNER, {i: item(store, i)["hash"] for i in ids})
    service.send_approved(store, dry, world[5])
    assert service.propose(store, dry, "agent", limit=25)["proposed"] == 0
    assert service.propose(store, cfg, "agent", limit=25)["proposed"] == len(ids) == 6
