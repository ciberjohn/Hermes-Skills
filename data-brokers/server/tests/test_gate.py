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
    cfg = replace(cfg, smtp_from="testina@example.test")
    store = db.DB(cfg.db_path)
    assert service.save_person(store, OWNER, {"name": "Testina Madeup", "place": "eu", "country": "Portugal",
                                              "city": "Nowhere"}, is_owner=True) == 1
    assert service.add_identity(store, OWNER, "testina@example.test") == 1
    service.assign_identity(store, OWNER, 1, 1)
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
    r = world[3].post("/v1/batches", json={"person_id": 1, "limit": n, "identity_ids": [1]}, headers=AGENT)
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
    for path in ("/", "/history", "/people", "/identities", "/audit"):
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
    for path in ("/decide", "/approve", "/send", "/v1/approve", "/v1/send", "/v1/decide", f"/v1/batches/{ids[0]}/approve", "/people", "/v1/people"):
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
    for private in ("Testina", "Madeup", "testina", "Nowhere"):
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
    new = service.content_hash(r["sender"], r["recipient"], r["subject"], "forged", r["person_name"])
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
    service.save_person(store, OWNER, {"name": "Testina Other", "place": "uk"}, 1)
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
    service.save_person(store, OWNER, {"name": "Testina Madeup", "place": "dummy"}, 1)
    a = service.propose(store, cfg, "agent", 1, limit=1, identity_ids=[1])["ids"][0]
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
    made = api.post("/v1/batches", json={"person_id": 1, "limit": 25, "identity_ids": [1]}, headers=AGENT).json()
    assert made["proposed"] == 6 and all(item(store, i)["broker"] in known for i in made["ids"])
    assert api.post("/v1/batches", json={"person_id": 1, "limit": 25, "match": "a", "identity_ids": [1]}, headers=AGENT).json()["proposed"] == 0
    other = next(k for k in brokers.catalog() if k not in known and brokers.eligible({"place": "eu", "country": "Portugal"}, k))
    assert api.post("/v1/batches", json={"person_id": 1, "broker_keys": [other], "identity_ids": [1]}, headers=AGENT).json()["proposed"] == 1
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
    ids = service.propose(store, dry, "agent", 1, limit=25, identity_ids=[1])["ids"]
    service.approve(store, dry, OWNER, {i: item(store, i)["hash"] for i in ids})
    service.send_approved(store, dry, world[5])
    assert service.propose(store, dry, "agent", 1, limit=25, identity_ids=[1])["proposed"] == 0
    assert service.propose(store, cfg, "agent", 1, limit=25, identity_ids=[1])["proposed"] == len(ids) == 6


def owner_post(web, path, data, origin=ORIGIN):
    page = web.get("/identities", headers={"cf-access-jwt-assertion": token()}).text
    csrf = page.split('name="csrf" value="')[1].split('"')[0]
    return web.post(path, data=dict(data, csrf=csrf), headers={"cf-access-jwt-assertion": token(), "origin": origin})


def test_agent_can_only_suggest_identities(world):
    cfg, store, web, api = world[:4]
    made = api.post("/v1/identities/suggest", json={"address": "Second@Example.test"}, headers=AGENT).json()
    assert made == {"id": 2, "address": "s***@example.test", "status": "suggested"}
    assert api.post("/v1/identities/suggest", json={"address": "x@example.test", "status": "confirmed"}, headers=AGENT).status_code == 422
    for bad in ("<script>@x.test", "a@b", "a b@example.test", "\u0430@example.test", "a@example.test\nBcc: z@evil.test"):
        assert api.post("/v1/identities/suggest", json={"address": bad}, headers=AGENT).status_code == 409, bad
    assert api.post("/v1/batches", json={"person_id": 1, "identity_ids": [2]}, headers=AGENT).status_code == 409
    for path in ("/identities", "/v1/identities", "/v1/identities/2/confirm", "/v1/identities/confirm", "/v1/identities/remove"):
        assert api.post(path, json={"id": 2, "action": "confirm"}, headers=AGENT).status_code in (404, 405), path
    for path in ("/v1/identities/1", "/v1/identities/2"):
        assert api.delete(path, headers=AGENT).status_code in (404, 405)
    assert web.post("/identities", data={"action": "confirm", "id": "2"}, headers=dict(AGENT, origin=ORIGIN)).status_code == 403
    assert owner_post(web, "/identities", {"action": "confirm", "id": "2"}, origin="https://evil.test").status_code == 403
    with store.tx() as c:
        assert [i["status"] for i in service.identities(c)] == ["confirmed", "suggested"]
    listed = api.get("/v1/identities", headers=AGENT).text + api.get("/v1/status", headers=AGENT).text
    assert "testina@" not in listed and "second@" not in listed and "t***@example.test" in listed
    assert owner_post(web, "/identities", {"action": "confirm", "id": "2"}).status_code == 303
    assert api.post("/v1/batches", json={"person_id": 1, "identity_ids": [2]}, headers=AGENT).status_code == 409  # nobody's yet
    assert owner_post(web, "/identities", {"action": "assign", "id": "2", "person": "1"}).status_code == 303
    assert api.post("/v1/batches", json={"person_id": 1, "identity_ids": [2], "limit": 1}, headers=AGENT).json()["proposed"] == 1


def test_no_identity_no_letter_and_suggestions_are_capped(world):
    api = world[3]
    assert api.post("/v1/batches", json={"person_id": 1, "limit": 1}, headers=AGENT).status_code == 409
    assert api.post("/v1/batches", json={"person_id": 1, "limit": 1, "identity_ids": [99]}, headers=AGENT).status_code == 409
    codes = [api.post("/v1/identities/suggest", json={"address": f"s{i}@example.test"}, headers=AGENT).status_code for i in range(12)]
    assert codes == [200] * 10 + [409] * 2


def test_one_letter_per_identity_one_address_each(world):
    cfg, store, web, api = world[:4]
    b = service.add_identity(store, OWNER, "other@second.test")
    service.assign_identity(store, OWNER, b, 1)
    made = api.post("/v1/batches", json={"person_id": 1, "limit": 25, "identity_ids": [1, b]}, headers=AGENT).json()
    assert made["proposed"] == 12 and made["did_not_fit"] == 0
    for i in made["ids"]:
        r = item(store, i)
        mine, theirs = ("testina@example.test", "other@second.test") if r["identity"] == 1 else ("other@second.test", "testina@example.test")
        assert r["sender"] == mine and mine in r["body"] and theirs not in r["body"] and "placeholder@" not in r["body"]
    page = web.get("/", headers={"cf-access-jwt-assertion": token()}).text
    assert "sent from and about <b>other@second.test</b>" in page


def test_daily_cap_spans_identities_and_accounts_are_not_borrowed(world):
    cfg, store, web, api, sent, deliver = world
    b = service.add_identity(store, OWNER, "other@second.test")
    service.assign_identity(store, OWNER, b, 1)
    c_ = service.add_identity(store, OWNER, "third@third.test")
    service.assign_identity(store, OWNER, c_, 1)
    cfg2 = replace(cfg, daily_cap=3, smtp_accounts={"other@second.test": {"host": "smtp.second.invalid", "user": "o", "pass": "p"}})
    ids = service.propose(store, cfg2, "agent", 1, limit=18, identity_ids=[c_, 1, b])["ids"]
    service.approve(store, cfg2, OWNER, {i: item(store, i)["hash"] for i in ids})
    routes = []
    service.send_approved(store, cfg2, lambda c, m: routes.append((m["From"], c.smtp_host)))
    assert len(routes) == 3
    assert set(routes) == {("testina@example.test", "smtp.invalid"), ("other@second.test", "smtp.second.invalid")}
    assert all(item(store, i)["status"] == "approved" for i in ids if item(store, i)["identity"] == c_)


def test_sender_swap_and_identity_removal_void(world):
    cfg, store, web, api, sent, deliver = world
    b = service.add_identity(store, OWNER, "other@second.test")
    service.assign_identity(store, OWNER, b, 1)
    a, d = propose(world)
    form(world, [a, d])
    with store.tx() as c:  # another confirmed address, swapped in after approval
        c.execute("UPDATE items SET sender='other@second.test', identity=? WHERE id=?", (b, a))
    assert owner_post(web, "/identities", {"action": "remove", "id": "1"}).status_code == 303
    service.send_approved(store, cfg, deliver)
    assert not sent and item(store, a)["status"] == "void" and item(store, d)["status"] == "void"
    assert api.post("/v1/batches", json={"person_id": 1, "identity_ids": [1]}, headers=AGENT).status_code == 409


def old_schema():
    import re
    s = re.sub(r"CREATE TABLE IF NOT EXISTS people \(.*?\);\nCREATE UNIQUE INDEX[^\n]*\n", "", db.SCHEMA, flags=re.S)
    s = s.replace(",\n  person_id INTEGER\n", "\n")
    s = s.replace(",\n  identity INTEGER,\n  person_id INTEGER, person_name TEXT NOT NULL DEFAULT '', attested INTEGER NOT NULL DEFAULT 0", "")
    assert "people" not in s and "person_id" not in s and "identity INTEGER" not in s
    return s


def test_old_database_migrates_without_assigning(tmp_path):
    import sqlite3
    path = str(tmp_path / "old.db")
    conn = sqlite3.connect(path)
    conn.executescript(old_schema())
    conn.execute("INSERT INTO profile VALUES (1, ?)", (json.dumps({"name": "Old Madeup", "email": "old@example.test", "place": "uk"}),))
    conn.execute("INSERT INTO identities (address, status, added_by, created_at) VALUES ('old@example.test','confirmed','x',1)")
    conn.execute("INSERT INTO items (batch,broker,ref,sender,recipient,subject,body,hash,status,proposed_by,created_at,deadline_days) "
                 "VALUES ('b','k','r','s','t','u','v','h','approved','x',1,30)")
    conn.commit()
    conn.close()
    store = db.DB(path)
    db.DB(path)  # running it twice changes nothing
    with store.tx() as c:
        people = service.people(c)
        assert [(p["name"], p["is_owner"], "email" in p["details"]) for p in people] == [("Old Madeup", 1, False)]
        assert [i["person_id"] for i in service.identities(c)] == [None]
        assert c.execute("SELECT status FROM items").fetchone()["status"] == "void"
        assert db.chain_intact(c)


def test_broken_account_setting_means_no_account():
    assert config.accounts("not json") == {} and config.accounts('["a"]') == {}


def test_seed_from_stdin(tmp_path, monkeypatch, capsys):
    import io
    from app import seed
    monkeypatch.setenv("DB_PATH", str(tmp_path / "s.db"))
    monkeypatch.setattr("sys.stdin", io.StringIO("one@example.test\n\nnot-an-address\n"))
    assert seed.main() == 1
    assert "one@" not in capsys.readouterr().out
    with db.DB(str(tmp_path / "s.db")).tx() as c:
        assert [i["status"] for i in service.identities(c)] == ["confirmed"]


SECOND = {"name": "Placeholder Partner", "place": "uk", "city": "Elsewhere"}


def second_person(world, address="partner@example.test"):
    store = world[1]
    p = service.save_person(store, OWNER, SECOND)
    i = service.add_identity(store, OWNER, address)
    service.assign_identity(store, OWNER, i, p)
    return p, i


def propose_for(world, p, i, n=1):
    return world[3].post("/v1/batches", json={"person_id": p, "identity_ids": [i], "limit": n}, headers=AGENT)


def test_batch_holds_one_person_with_their_own_name_and_coverage(world):
    cfg, store, web, api = world[:4]
    p, i = second_person(world)
    assert propose_for(world, p, 1).status_code == 409 and propose_for(world, 1, i).status_code == 409
    assert api.post("/v1/batches", json={"person_id": 1, "identity_ids": [1, i]}, headers=AGENT).status_code == 409
    assert api.post("/v1/batches", json={"identity_ids": [1]}, headers=AGENT).status_code == 422
    r = item(store, propose_for(world, p, i).json()["ids"][0])
    assert r["person_name"] == SECOND["name"] and SECOND["name"] in r["body"] and "Testina" not in r["body"]
    assert r["broker"] in brokers.documented({"place": "uk"})
    page = web.get("/", headers={"cf-access-jwt-assertion": token()}).text
    assert "Sent in the name of Placeholder Partner (not you)" in page and 'name="consent"' in page


def test_other_person_needs_attestation(world):
    cfg, store, web, api, sent, deliver = world
    cfg = replace(cfg, smtp_accounts={"partner@example.test": {"host": "smtp.invalid", "user": "u", "pass": "p"}})
    p, i = second_person(world)
    a = propose_for(world, p, i).json()["ids"][0]
    assert "tick+the+confirmation" in form(world, [a]).headers["location"] and item(store, a)["status"] == "proposed"
    assert service.approve(store, cfg, OWNER, {a: item(store, a)["hash"]}, {"b-other"})["needs_consent"] == [a]
    assert form(world, [a], data={"consent": item(store, a)["batch"]}).status_code == 303
    assert item(store, a)["status"] == "approved" and item(store, a)["attested"] == 1
    with store.tx() as c:
        assert c.execute("SELECT COUNT(*) n FROM audit WHERE action='consent_attested' AND item=?", (a,)).fetchone()["n"] == 1
    service.send_approved(store, cfg, deliver)
    assert len(sent) == 1 and sent[0]["From"] == "partner@example.test"


@pytest.mark.parametrize("sql", ["UPDATE items SET attested=1", "UPDATE items SET person_name='Someone Else'",
                                 "UPDATE items SET person_id=1", "UPDATE people SET name='Someone Else' WHERE id=2"])
def test_tampering_with_who_or_consent_voids(world, sql):
    cfg, store, web, api, sent, deliver = world
    p, i = second_person(world)
    a = propose_for(world, p, i).json()["ids"][0]
    service.approve(store, cfg, OWNER, {a: item(store, a)["hash"]}, {item(store, a)["batch"]})
    with store.tx() as c:
        if sql == "UPDATE items SET attested=1":
            c.execute("UPDATE items SET attested=0")
        else:
            c.execute(sql)
    service.send_approved(store, cfg, deliver)
    assert not sent and item(store, a)["status"] == "void"


def test_name_change_and_reassignment_void_only_that_person(world):
    cfg, store = world[:2]
    p, i = second_person(world)
    mine, theirs = propose(world, 1)[0], propose_for(world, p, i).json()["ids"][0]
    service.save_person(store, OWNER, dict(SECOND, name="Placeholder Renamed"), p)
    assert item(store, theirs)["status"] == "void" and item(store, mine)["status"] == "proposed"
    service.assign_identity(store, OWNER, 1, p)
    assert item(store, mine)["status"] == "void"
    with pytest.raises(service.Refused):
        service.save_person(store, OWNER, SECOND, p, is_owner=True)


def test_agent_cannot_touch_people_and_sees_little(world):
    cfg, store, web, api = world[:4]
    second_person(world)
    for path in ("/people", "/v1/people", "/v1/people/2", "/v1/identities/assign"):
        assert api.post(path, json=SECOND, headers=AGENT).status_code in (404, 405), path
    assert web.post("/people", data=SECOND, headers=dict(AGENT, origin=ORIGIN)).status_code == 403
    assert owner_post(web, "/people", SECOND, origin="https://evil.test").status_code == 403
    assert api.post("/v1/identities/suggest", json={"address": "z@example.test", "person_id": 2}, headers=AGENT).status_code == 422
    got = api.get("/v1/people", headers=AGENT).json()["people"]
    assert set(got[0]) == {"id", "first_name", "is_owner", "approval_needs_consent_confirmation", "identity_ids"}
    assert [(g["first_name"], g["is_owner"]) for g in got] == [("Testina", True), ("Placeholder", False)]
    text = api.get("/v1/people", headers=AGENT).text + api.get("/v1/status", headers=AGENT).text
    for private in ("Madeup", "Partner", "Elsewhere", "Nowhere"):
        assert private not in text, private


def test_consent_tick_covers_its_own_batch_only(world):
    store = world[1]
    p, i = second_person(world)
    other = service.add_identity(store, OWNER, "partner2@example.test")
    service.assign_identity(store, OWNER, other, p)
    a, b = propose_for(world, p, i).json()["ids"][0], propose_for(world, p, other).json()["ids"][0]
    form(world, [a, b], data={"consent": item(store, a)["batch"]})
    assert item(store, a)["status"] == "approved" and item(store, b)["status"] == "proposed"


def test_addresses_are_not_rewritten_by_the_cdn(world):
    """Cloudflare's email obfuscation would hide addresses, and the CSP blocks its decode script."""
    for path in ("/", "/identities", "/people", "/history", "/audit"):
        r = world[2].get(path, headers={"cf-access-jwt-assertion": token()})
        assert r.headers["cache-control"] == "no-store, no-transform", path
        assert r.text.index("<!--email_off-->") < r.text.index("<body" if "<body" in r.text else "<h1>")
        assert r.text.rstrip().endswith("<!--/email_off-->"), path
