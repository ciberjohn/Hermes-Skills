#!/usr/bin/env python3
"""Client for the data-brokers agent API: status, people, identities, suggest, propose, reply, followup.

The token only opens these routes; approval and sending live on the dashboard.
"""
import argparse
import json
import os
import pathlib
import sys
import urllib.error
import urllib.parse
import urllib.request


def _here() -> pathlib.Path:
    return pathlib.Path(__file__).resolve().parent


def _config_path() -> pathlib.Path:
    stated = os.environ.get("DATA_BROKERS_CONFIG", "").strip()
    if stated:
        return pathlib.Path(stated).expanduser()
    xdg = os.environ.get("XDG_CONFIG_HOME", "").strip()
    candidates = []
    if xdg:
        candidates.append(pathlib.Path(xdg) / "databrokers" / "config.env")
    candidates += [
        pathlib.Path.home() / ".config" / "databrokers" / "config.env",
        _here().parent / "config.env",
    ]
    for path in candidates:
        if path.exists():
            return path
    return candidates[-1]


def _read_env_file(path: pathlib.Path) -> dict:
    values = {}
    if not path.exists():
        return values
    try:
        if path.stat().st_mode & 0o077:
            print(f"warning: {path} is readable by others; chmod 600 it", file=sys.stderr)
    except OSError:
        pass
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def _setting(name: str, config: dict):
    value = os.environ.get(name, "").strip()
    if value:
        return value
    return config.get(name, "").strip() or None


def _token(config: dict) -> str:
    direct = _setting("DATA_BROKERS_TOKEN", config)
    if direct:
        return direct
    token_file = _setting("DATA_BROKERS_TOKEN_FILE", config)
    if not token_file:
        raise SystemExit("DATA_BROKERS_TOKEN or DATA_BROKERS_TOKEN_FILE is required")
    path = pathlib.Path(token_file).expanduser()
    text = path.read_text().strip()
    if "=" in text:
        text = text.split("=", 1)[1].strip()
    if not text or any(ch.isspace() for ch in text) or not text.isascii():
        raise SystemExit(f"token file {path} does not hold a single ASCII token")
    return text


def _base(config: dict) -> str:
    base = _setting("DATA_BROKERS_API_URL", config)
    if not base:
        raise SystemExit("DATA_BROKERS_API_URL is required")
    return base.rstrip("/")


CONFIG = _read_env_file(_config_path())
BASE = None
TOKEN = None


def call(path, body=None):
    global BASE, TOKEN
    if BASE is None:
        BASE = _base(CONFIG)
        TOKEN = _token(CONFIG)
    request = urllib.request.Request(
        BASE + path,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Authorization": "Bearer " + TOKEN, "Content-Type": "application/json"},
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=30) as response:
            return json.load(response)
    except urllib.error.HTTPError as problem:
        return {"error": problem.code, "detail": problem.read().decode("utf-8", "replace")[:300]}
    except urllib.error.URLError as problem:
        return {"error": "unreachable", "detail": str(problem.reason)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status")
    search = sub.add_parser("search")
    search.add_argument("text")
    search.add_argument("--person", type=int, default=0)
    sub.add_parser("people")
    sub.add_parser("identities")
    sub.add_parser("suggest").add_argument("address")
    reply = sub.add_parser("reply")
    reply.add_argument("item", type=int)
    reply.add_argument("outcome")
    reply.add_argument("--note", default="")
    reply.add_argument("--thread", default="")
    sub.add_parser("followup").add_argument("item", type=int)
    propose = sub.add_parser("propose")
    propose.add_argument("--person", type=int, required=True)
    propose.add_argument("--identity", type=int, nargs="+", required=True)
    propose.add_argument("--limit", type=int, default=20)
    propose.add_argument("--match", default="")
    propose.add_argument("--keys", nargs="+", default=[])
    a = parser.parse_args()
    if a.command == "status":
        out = call("/v1/status")
    elif a.command == "reply":
        out = call(f"/v1/items/{a.item}/reply", {"outcome": a.outcome, "note": a.note, "thread_id": a.thread})
    elif a.command == "followup":
        out = call(f"/v1/items/{a.item}/followup", {})
    elif a.command == "people":
        out = call("/v1/people")
    elif a.command == "identities":
        out = call("/v1/identities")
    elif a.command == "suggest":
        out = call("/v1/identities/suggest", {"address": a.address})
    elif a.command == "search":
        q = urllib.parse.quote(a.text) + "&person=" + str(a.person)
        out = call("/v1/brokers?q=" + q)
    else:
        out = call("/v1/batches", {
            "person_id": a.person,
            "limit": a.limit,
            "match": a.match,
            "broker_keys": a.keys,
            "identity_ids": a.identity,
        })
    print(json.dumps(out, indent=1))
    return 1 if "error" in out else 0


if __name__ == "__main__":
    sys.exit(main())
