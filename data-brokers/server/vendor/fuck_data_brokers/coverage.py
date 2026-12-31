"""Positive geography for optout-all. Never infer coverage from a missing restriction."""

from __future__ import annotations

import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path
from collections.abc import Iterator
from typing import Any, cast

from . import addresses, errors, laws, regions, registry
from .shapes import Broker, Profile, Request


DATA = Path(__file__).with_name('data')
EEA = frozenset('AT BE BG HR CY CZ DK EE FI FR DE GR HU IS IE IT LV LI LT LU MT NL NO PL PT RO SK SI ES SE'.split())
STATES: dict[str, str] = dict(zip(
    'AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC'.split(),
    ('alabama alaska arizona arkansas california colorado connecticut delaware florida georgia hawaii idaho illinois indiana iowa '
     'kansas kentucky louisiana maine maryland massachusetts michigan minnesota mississippi missouri montana nebraska nevada '
     'new_hampshire new_jersey new_mexico new_york north_carolina north_dakota ohio oklahoma oregon pennsylvania rhode_island '
     'south_carolina south_dakota tennessee texas utah vermont virginia washington west_virginia wisconsin wyoming district_of_columbia').split()))
REGISTRIES = {'US-CA': 'ca', 'US-OR': 'or', 'US-TX': 'tx'}
CHECK = 'The location is missing, unsupported or inconsistent. Check your actual residence in setup before using optout-all.'


@lru_cache(maxsize=1)
def markets() -> dict[str, Any]:
    try:
        return json.loads((DATA / 'batch_markets.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        raise errors.Oops(regions.BLOCKED) from None


def plain(value: object) -> str:
    return re.sub('[^a-z0-9]', '', unicodedata.normalize('NFKD', str(value)).casefold())


@lru_cache(maxsize=1)
def country_names() -> dict[str, str]:
    countries = markets()['countries']
    names = {plain(label): code for code, label in countries.items()}
    names.update({code.lower(): code for code in countries})
    names.update({'usa': 'US', 'unitedstatesofamerica': 'US', 'can': 'CA', 'uk': 'GB', 'greatbritain': 'GB',
                  'unitedkingdom': 'GB', 'england': 'GB', 'wales': 'GB', 'scotland': 'GB', 'northernireland': 'GB',
                  'turkiye': 'TR', 'thebahamas': 'BS', 'czechrepublic': 'CZ', 'deutschland': 'DE', 'espana': 'ES',
                  'osterreich': 'AT', 'italia': 'IT', 'nederland': 'NL', 'thenetherlands': 'NL', 'holland': 'NL', 'sverige': 'SE', 'brasil': 'BR', 'newzealand': 'NZ'})
    return names


def state_code(value: object) -> str:
    text = plain(value)
    if text in ('washingtondc', 'districtofcolumbia'):
        return 'DC'
    return next((key for key, name in STATES.items() if text in (key.lower(), plain(name), 'us' + key.lower())), '')


def choice(text: object) -> dict[str, str]:
    """A setup location, explicit country, or spelled-out US state. Never guess from the computer's locale."""
    key = plain(text)
    place = regions.alias(text) or next((k for k, (name, _) in laws.PLACES.items() if key in (plain(k), plain(name))), '')
    if place:
        return {'place': place}
    code = country_names().get(key)
    if code and code in markets()['countries'] and code not in ('US', 'CA'):
        selected = next((k for k, c in markets()['places'].items() if c == code), 'eu' if code in EEA else 'other')
        return {'place': selected, 'batch_country': code}
    state = state_code(text)
    if state and (len(key) > 2 or key.startswith('us')):
        place = STATES[state] if STATES[state] in laws.US_PLACES else 'us_other'
        return {'place': place, 'batch_state': state}
    raise errors.Oops(CHECK)


def market(profile: Profile | None) -> str:
    if not profile:
        raise errors.Oops(CHECK)
    return resolve(profile.get('place'), profile.get('country') or profile.get('batch_country', ''),
                   profile.get('region') or profile.get('batch_state', ''))


@lru_cache(maxsize=512)
def resolve(place: Any, country: Any, region: Any) -> str:
    """A broad place can be narrowed by residence, never by the language of the template."""
    if place not in laws.PLACES or regions.region({'place': place, 'country': country}):
        raise errors.Oops(CHECK)
    code = country_names().get(plain(country))
    if place in laws.US_PLACES:
        state = state_code(region)
        if (code and code != 'US') or (place == 'us_other' and region and not state):
            raise errors.Oops(CHECK)
        if state and place != (STATES[state] if STATES[state] in laws.US_PLACES else 'us_other'):
            raise errors.Oops(CHECK)
        return 'US-' + (state or state_code(place)) if place != 'us_other' or state else 'US'
    if place in ('quebec', 'canada_other'):
        province = plain(region)
        outside = {'ab', 'bc', 'mb', 'nb', 'nl', 'ns', 'nt', 'nu', 'on', 'pe', 'sk', 'yt', 'ontario', 'alberta',
                   'britishcolumbia', 'manitoba', 'newbrunswick', 'newfoundlandandlabrador', 'novascotia',
                   'saskatchewan', 'yukon', 'nunavut', 'princeedwardisland', 'northwestterritories'}
        if ((code and code != 'CA') or (place != 'quebec' and province in ('qc', 'quebec'))
                or (place == 'quebec' and province in outside)):
            raise errors.Oops(CHECK)
        return 'CA-QC' if place == 'quebec' else 'CA'
    if place == 'eu':
        if plain(country) in ('', 'eu', 'eea', 'europeanunion'):
            return 'EEA'
        if code in EEA:
            return code
        raise errors.Oops(CHECK)
    if place == 'other':
        if code and code in markets()['countries'] and code not in ('US', 'CA'):
            return code
        raise errors.Oops(CHECK)
    expected = markets()['places'].get(place)
    if not expected or (code and code != expected):
        raise errors.Oops(CHECK)
    return expected


def label(code: str) -> str:
    if code == 'EEA':
        return 'EEA-wide coverage only'
    if code == 'CA-QC':
        return 'Quebec'
    if code.startswith('US-'):
        return STATES[code[3:]].replace('_', ' ').title().replace(' Of ', ' of ')
    return markets()['countries'][code]


@lru_cache(maxsize=1)
def catalog() -> tuple[dict[str, Broker], dict[str, Broker], set[str]]:
    """The shipped snapshot is the authority. Local additions and later registry downloads cannot grant access."""
    try:
        data = json.loads((DATA / 'brokers.json').read_text(encoding='utf-8'))['brokers']
        fixes = json.loads((DATA / 'more_brokers.json').read_text(encoding='utf-8'))
    except (OSError, ValueError, KeyError):
        raise errors.Oops(regions.BLOCKED) from None
    usable = registry.usable(data, fixes)
    blocked = registry.left_out(fixes)
    for key in ('more-arounddeal', 'more-moltsets'):
        row = fixes['regional'].get(key, {})
        if key not in blocked and row.get('mode') == 'work' and row.get('checked') and not row.get('email'):
            usable[key] = dict(name=row['name'], email='', rights_url=row['rights_url'], website=row['website'],
                               source='Reviewed directory', business=True, batch_only=True)  # an older name: only in reviewed markets
    return data, usable, blocked


def market_sellers() -> dict[str, Broker]:
    """Work-contact sellers whose evidence covers only named markets. They join the ordinary list and permitted() keeps them there."""
    return {key: dict(row) for key, row in catalog()[1].items() if row.get('batch_only')}


def registrations(code: str, data: dict[str, Broker], usable: dict[str, Broker], blocked: set[str]) -> Iterator[tuple[str, str, str]]:
    """Use the original registration ID as evidence, even when a different registry owns the primary key."""
    prefix = REGISTRIES.get(code)
    if not prefix:
        return
    page = next(source['page'] for source in registry.SOURCES if source['key'] == prefix)
    for number, row in data.items():
        if (not number.startswith(prefix + '-') or row.get('source') != label(code).lower() + ' registry'
                or number in blocked):
            continue
        key = row.get('same_as', number)
        if key in usable and key.startswith(('ca-', 'or-', 'tx-')):
            yield key, page, number


@lru_cache(maxsize=320)
def reviewed(code: str) -> dict[str, Broker]:
    """One canonical broker per market. An EEA-wide result needs evidence in every member country."""
    if code not in markets()['countries'] and code not in ('EEA', 'CA-QC') and not (
            code.startswith('US-') and code[3:] in STATES):
        return {}
    data, usable, blocked = catalog()
    sources = {}
    for key, page, number in registrations(code, data, usable, blocked):
        sources.setdefault(key, (page, number))
    for key, proof in markets()['providers'].items():
        broker = usable.get(key)
        if (key in markets()['withheld'] or not broker or broker['name'] != proof['name']
                or not key.startswith(('more-', 'ca-'))):
            continue
        links = {market: row['url'] for row in proof['sources'] if row.get('url', '').startswith('https://')
                 for market in row.get('markets', ())}
        if code == 'EEA':
            if EEA.issubset(links):
                sources[key] = (links['FR'], 'EEA')
        elif code in links or (code != 'US-DC' and code.split('-')[0] in links):
            sources[key] = (links.get(code) or links[code.split('-')[0]], code)
    result = {}
    for key, (evidence, proof) in sources.items():
        row = usable[key]
        if key in blocked or row.get('left_out') or row.get('same_as'):
            continue
        email = row.get('email', '')
        if email and (addresses.clean_email(email) != email or email.split('@')[0] in ('sales', 'accounting', 'billing', 'marketingtechnology')):
            continue
        if not email and not addresses.form_url(row).startswith('https://'):
            continue
        result[key] = dict(row, evidence=evidence, proof=proof)
    return result


def covers(profile: Profile, key: str, row: Broker) -> bool:
    """A legacy general-policy profile can still have a specific, verified country of residence."""
    place = profile['place']
    if place == 'other':
        code = market(profile)
        if key not in reviewed(code):
            return False
        place = next((name for name, iso in markets()['places'].items() if iso == code),
                     'eu' if code in EEA else 'other')
    return laws.covers(place, row, key)


def same_route(current: Broker, expected: Broker | None) -> bool:
    return (bool(expected) and not any(current.get(k) for k in ('left_out', 'unseen', 'same_as'))
            and all(current.get(k) == expected.get(k) for k in ('name', 'email', 'rights_url', 'website', 'request_subject')))


def instructions(key: str) -> str:
    """Instructions for a dedicated form on the provider's site."""
    return markets()['providers'].get(key, {}).get('instructions', '') if key.startswith('more-') else ''


def permitted(profile: Profile, key: str, current: Broker) -> bool:
    """Keep reviewed geographic restrictions on ordinary letters, forms and old queues as well."""
    try:
        rules = markets()
        if key in rules['withheld']:
            return False
        if not current.get('batch_only') and not rules['providers'].get(key, {}).get('enforce_market'):
            return True
        expected = reviewed(market(profile)).get(key)
        return same_route(current, expected) and covers(profile, key, cast('Broker', expected))
    except errors.Oops:
        return False


def same_home(place: str, asked: Any, code: str) -> bool:
    """The EU choice or "anywhere else" with a country named, and that country's own choice, are one home, so a request made under one is still followed up under the other."""
    own, wide = next((name for name, iso in markets()['places'].items() if iso == code), ''), 'eu' if code in EEA else 'other'
    return asked == place or (bool(own) and (asked, place) in ((wide, own), (own, wide)))


def allowed(profile: Profile, key: str, current: Broker, request: Request) -> bool:
    """Recheck all saved batch requests at delivery, after moving or refreshing, and on a retry."""
    try:
        code = market(profile)
        expected = reviewed(code).get(key)
    except errors.Oops:
        return False
    if not expected or not same_home(profile['place'], request.get('batch_place'), code) or request.get('batch_market') != code:
        return False
    return (same_route(current, expected)
            and request.get('regional_target') == (expected['email'] or addresses.form_url(expected))
            and covers(profile, key, expected))
