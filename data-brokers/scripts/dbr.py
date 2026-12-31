#!/usr/bin/env python3
"""The agent's client: status, people, search, identities, suggest, propose. The app offers this token nothing else.

Settings are read from data/databrokers.env in the Hermes profile home that holds this script
(or from the file named by DATABROKERS_CONFIG): AGENT_TOKEN, and optionally API_URL, DASHBOARD_URL, HOST_LABEL.
"""
import argparse
import json
import os
import pathlib
import sys
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_API = "http://127.0.0.1:8932"


def config_file() -> pathlib.Path:
    if os.environ.get("DATABROKERS_CONFIG"):
        return pathlib.Path(os.environ["DATABROKERS_CONFIG"])
    for parent in pathlib.Path(__file__).resolve().parents:
        if (parent / "data/databrokers.env").is_file():
            return parent / "data/databrokers.env"
    raise FileNotFoundError("data/databrokers.env not found in this profile")


def settings() -> dict:
    lines = config_file().read_text().splitlines()
    return dict(line.split("=", 1) for line in lines if "=" in line and not line.startswith("#"))


def call(path, body=None):
    conf = settings()
    token = conf["AGENT_TOKEN"].strip()
    request = urllib.request.Request(conf.get("API_URL", DEFAULT_API).strip().rstrip("/") + path, data=None if body is None else json.dumps(body).encode(),
                                     headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=30) as response:
            return json.load(response)
    except urllib.error.HTTPError as problem:
        return {"error": problem.code, "detail": problem.read().decode("utf-8", "replace")[:300]}


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status")
    search = sub.add_parser("search")
    search.add_argument("text")
    search.add_argument("--person", type=int, default=0)
    sub.add_parser("people")
    sub.add_parser("identities")
    sub.add_parser("suggest").add_argument("address")
    propose = sub.add_parser("propose")
    propose.add_argument("--person", type=int, required=True)
    propose.add_argument("--identity", type=int, nargs="+", required=True)
    propose.add_argument("--limit", type=int, default=20)
    propose.add_argument("--match", default="")
    propose.add_argument("--keys", nargs="+", default=[])
    a = parser.parse_args()
    if a.command == "status":
        out = call("/v1/status")
    elif a.command == "people":
        out = call("/v1/people")
    elif a.command == "identities":
        out = call("/v1/identities")
    elif a.command == "suggest":
        out = call("/v1/identities/suggest", {"address": a.address})
    elif a.command == "search":
        out = call("/v1/brokers?q=" + urllib.parse.quote(a.text) + "&person=" + str(a.person))
    else:
        out = call("/v1/batches", {"person_id": a.person, "limit": a.limit, "match": a.match, "broker_keys": a.keys, "identity_ids": a.identity})
    print(json.dumps(out, indent=1))
    return 1 if "error" in out else 0


if __name__ == "__main__":
    sys.exit(main())
