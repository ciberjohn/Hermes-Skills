"""The only file that touches the pinned upstream package. Used for the broker list and the letter text.

Upstream's sending, mailbox, form and storage code is never called. No network: the shipped list is used as is.
"""
import json
import re
from functools import lru_cache

from fuck_data_brokers import addresses, coverage as evidence, errors, laws, person, regions, registry, templates

from . import places


class BadProfile(ValueError):
    pass


def clean(text: str) -> str:
    """Broker names come from public registries and reports: strip anything that could pose as a link or a command."""
    text = "".join(c for c in str(text) if c.isprintable())
    text = re.sub(r"https?://\S+|www\.\S+|[<>`@|*_\[\]]", " ", text)
    return " ".join(text.split())[:80]


@lru_cache(maxsize=1)
def catalog() -> dict:
    shipped = json.loads(registry.BUNDLED_LIST.read_text(encoding="utf-8"))
    data, _ = registry.gather(shipped, fetcher=lambda url, known=None: (None, known), conditional=False)
    found = registry.usable(data["brokers"])
    found.update(evidence.market_sellers())
    return found


def documented(profile: dict) -> set:
    """Companies with written evidence that they cover the owner's country. The only ones proposed without being named.
    Anything unclear gives the empty set."""
    try:
        place = profile["place"]
        code = places.PLUGINS[place]["market"] if place in places.PLUGINS else evidence.market(profile)
        return set(evidence.reviewed(code))
    except (errors.Oops, KeyError):
        return set()


def place_choices() -> dict:
    out = {k: v[0] for k, v in laws.PLACES.items() if k not in regions.PLACES}
    out.update({k: v["label"] for k, v in places.PLUGINS.items()})
    return out


def make_profile(fields: dict) -> dict:
    place = fields.get("place", "")
    values = {k: " ".join(str(fields.get(k, "")).split())[:200] for k in ("name", "city", "region", "country")}
    if place in places.PLUGINS:
        if not values["name"]:
            raise BadProfile("A name is needed.")
        return dict(values, place=place)
    if place not in place_choices():
        raise BadProfile("Choose where you live.")
    state = {"profile": None, "brokers": {}, "requests": {}}
    try:
        # Upstream insists on an address; letters take it from the sender identity, so this one is thrown away.
        person.set_profile(state, values["name"], "placeholder@example.invalid", values["city"], values["region"],
                           values["country"], place)
    except errors.Oops as problem:
        raise BadProfile(str(problem)) from None
    return {k: v for k, v in state["profile"].items() if k != "email"}


def recipient(key: str) -> str:
    """The broker's address on the pinned list, or '' when it may not be written to by email."""
    broker = catalog().get(key)
    if not broker or key.startswith(("app-", "tel-", "step-")) or broker.get("regional"):
        return ""
    return addresses.clean_email(broker.get("email")) or ""


def eligible(profile: dict, key: str) -> bool:
    if not recipient(key):
        return False
    broker, place = catalog()[key], profile["place"]
    if place in places.PLUGINS:
        return bool(places.PLUGINS[place]["covers"](key, broker))
    return place in laws.PLACES and laws.covers(place, broker, key) and evidence.permitted(profile, key, broker)


def letter(profile: dict, key: str, ref: str, address: str) -> tuple:
    """-> (subject, body, deadline_days). The letter names one address only: the one it is sent from."""
    profile = {**{k: v for k, v in profile.items() if k != "email2"}, "email": address}
    broker, place = catalog()[key], profile["place"]
    if place in places.PLUGINS:
        plugin = places.PLUGINS[place]
        subject, body = plugin["letter"](profile, broker, ref)
        return subject, body, int(plugin["deadline_days"])
    law = laws.applicable(laws.PLACES[place][1])
    subject, body = templates.first_letter(person.for_broker(profile, broker), broker, law, ref, None)
    return subject, body, laws.DEADLINE_DAYS[law]


def name(key: str) -> str:
    return clean(catalog().get(key, {}).get("name", key))


def coverage(profile: dict) -> dict:
    known = documented(profile)
    return {"listed": len(catalog()), "documented_for_you": len(known),
            "documented_by_email": sum(1 for k in known if eligible(profile, k))}
