"""What each company on the list does with people's data, and how it takes an opt-out.

Labels only. A type or an opt-out flag never makes anyone write to a company: location, "business on", "skip" and the
other choices still decide that. data/broker_types.json says where the
types come from. One nobody could settle stays "unsorted"."""

from __future__ import annotations

import json
from functools import lru_cache
from typing import Any

from . import addresses, errors, storage
from .shapes import Broker


TYPES = {
    'people-search': 'look people up by name, phone number or address',
    'public-records': 'publish court, arrest or property records',
    'marketing': 'sell consumer lists, leads or audiences for mail, email and phone marketing',
    'advertising': 'online advertising and measurement, mostly by cookie or device',
    'location': 'sell where phones and people go',
    'work-contacts': 'sell the contact details of people at work',
    'risk': 'identity checks, fraud, credit, background and debt tracing',
    'health': 'sell data about patients, health or care professionals',
    'platform': 'social media, shops and big tech you may have an account with',
    'phone-company': 'phone carriers',
    'other': 'sell data in another way',
    'unsorted': 'not settled from the company\'s own pages yet',
}
OPTOUTS = {
    'email': 'a letter by email',
    'form': 'its own form or privacy page',
    'listing': 'its page asks for the address of your listing',
    'device': 'only a browser or device setting; it cannot match a name',
}
# The categories of the regional list, in the words used here.
REGIONAL: dict[Any, str] = {'profile': 'work-contacts', 'contacts': 'work-contacts', 'marketing': 'work-contacts', 'directory': 'work-contacts',
            'listing': 'public-records', 'verification': 'public-records', 'device': 'advertising', 'advertising': 'advertising',
            'browser': 'advertising', 'number': 'people-search', 'call': 'people-search'}


@lru_cache(maxsize=1)
def shipped() -> dict[str, Any]:
    file = storage.DATA / 'broker_types.json'
    return json.loads(file.read_text(encoding='utf-8')) if file.exists() else {'types': {}, 'listing': {}}


def kind(key: str, broker: Broker) -> str:
    if key.startswith('app-'):
        return 'platform'
    if key.startswith('tel-'):
        return 'phone-company'
    if broker.get('regional'):
        return REGIONAL.get(broker.get('category'), 'unsorted')
    return 'work-contacts' if broker.get('business') else shipped()['types'].get(key, 'unsorted')


def optout(key: str, broker: Broker) -> list[str]:
    """Every way in, the one this tool uses first."""
    if broker.get('left_out') or broker.get('mode') == 'manual':
        return ['device']
    ways = ['email'] if broker.get('email') else []
    if addresses.form_url(broker):
        ways.append('listing' if key in shipped()['listing'] else 'form')
    return ways


def chosen(text: object) -> str:
    """One type by its name, or '' for all. A word that is not a type is an error, never "everything"."""
    want = str(text or '').strip().lower().replace(' ', '-').replace('_', '-')
    if want and want not in TYPES:
        raise errors.Oops('"' + str(text) + '" is not a type. Choose one of: ' + ', '.join(TYPES) + '.')
    return want


def fits(key: str, broker: Broker, want: str = '', way: str = '') -> bool:
    return (not want or kind(key, broker) == want) and (not way or way in optout(key, broker))


def count(brokers: dict[str, Broker]) -> dict[str, dict[str, int]]:
    """How many companies there are of each type and by each way in."""
    kinds, ways = dict.fromkeys(TYPES, 0), dict.fromkeys(OPTOUTS, 0)
    for key, broker in brokers.items():
        kinds[kind(key, broker)] += 1
        for way in optout(key, broker):
            ways[way] += 1
    return {'types': kinds, 'optout': ways}
