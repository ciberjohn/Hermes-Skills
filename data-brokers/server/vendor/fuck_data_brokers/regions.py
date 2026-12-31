"""A positive list for places where generic registry coverage is not evidence.

Keep the global registry intact. The regional routes come only from the shipped
review, never a downloaded registry, a saved profile, a reply or a manual add.
"""

from __future__ import annotations

import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import Any

from . import errors
from .shapes import Broker, Profile, Request, State


PLACES = {'china': 'cn', 'hong_kong': 'hk', 'macao': 'mo', 'taiwan': 'tw'}
COUNTRIES = {
    'china': ('china', 'cn', 'chn', 'prc', 'mainlandchina', 'chinamainland', 'peoplesrepublicofchina',
              '中国', '中國', '中国大陆', '中國大陸', '中华人民共和国', '中華人民共和國', '大陆', '大陸'),
    'hong_kong': ('hongkong', 'hongkongsar', 'hongkongchina', 'hongkongsarchina', 'hksar', 'hk', 'hkg', '香港', '中国香港', '中國香港', '香港特別行政區', '香港特别行政区'),
    'macao': ('macao', 'macau', 'mo', 'mac', 'macaosar', 'macausar', 'macaosarchina', 'macaochina', 'macauchina', '澳門', '澳门', '中国澳门', '中國澳門', '澳門特別行政區', '澳门特别行政区'),
    'taiwan': ('taiwan', 'tw', 'twn', 'taiwanroc', 'taiwanprovinceofchina', '台灣', '臺灣', '台湾', '中華民國'),
}
TIP = ('Run optout-all for a one-time batch or find for reviewed brokers, evidence and self-service steps. '
       'Choose one with letters --match "Lusha Systems, Inc" or forms --match AroundDeal. '
       'Use business on only to include all current work-contact brokers. For individual requests use the full name. '
       'Use letters --match NAME --my-number for a number review by email or control NAME for local steps. '
       'Never send an old exported draft.')
CHECK = 'Choose the correct location in setup before preparing or sending any requests.'
BLOCKED = 'No verified route for this request in your current region. No action was taken.'


@lru_cache(maxsize=128)
def alias(text: object) -> str:
    plain = re.sub(r'[\W_]+', '', unicodedata.normalize('NFKC', str(text)).casefold())
    return next((place for place, names in COUNTRIES.items() if plain in names), '')


def region(profile: Profile | None) -> str:
    """Old 'Anywhere else' profiles with a known country must not keep mailing the global list."""
    if not profile:
        return ''
    place = profile.get('place')
    if place in PLACES:
        return place
    return alias(place) or alias(profile.get('country', ''))


def consistent(profile: Profile) -> bool:
    """A conflicting saved country is a reason to repeat setup before using a route."""
    place = profile.get('place')
    return place in PLACES and alias(profile.get('country', '')) in ('', place)


def channel(row: Broker) -> str:
    if row['mode'] == 'manual':
        return 'control'
    return 'letters' if row.get('email') else 'forms'


def action(row: Broker) -> str:
    command = channel(row)
    target = row.get('alias', row['name'])
    flag = ' --my-number' if command == 'letters' and row['category'] == 'number' else ''
    return command + (' ' if command == 'control' else ' --match ') + '"' + target + '"' + flag


def private_form(row: Broker, key: str = '') -> bool:
    """Keep identifiers for specialist forms on the provider's page."""
    if row.get('regional'):
        return row.get('category') in ('verification', 'number', 'device', 'advertising')
    from . import coverage
    return bool(coverage.instructions(key))


def route_ok(row: Broker, place: str) -> bool:
    """A missing address must not turn an email into a general-purpose web form."""
    mode, kind, email = row.get('mode'), row.get('category'), row.get('email')
    from . import person  # person imports this module
    if not isinstance(email, str) or (email and not person.address_like(email)):
        return False
    if mode == 'work':
        return kind == 'profile'
    if mode == 'manual':
        return not email and kind in ('browser', 'call')
    if mode != 'named':
        return False
    if kind == 'number':
        return (place == 'china' and not email) or (place in ('hong_kong', 'taiwan') and bool(email))
    if kind == 'marketing':
        return (place == 'china' and bool(email)) or (place == 'hong_kong' and not email)
    if kind in ('listing', 'device'):
        return place == 'china' and bool(email)
    if kind == 'advertising':
        return place in ('hong_kong', 'taiwan') and not email
    if kind == 'contacts':
        return place == 'taiwan' and bool(email)
    return not email and (kind == 'directory' or (kind == 'verification' and place == 'china'))


def number_email(broker: Broker) -> Any:
    return broker.get('regional') and broker.get('category') == 'number' and bool(broker.get('email'))


def own_number(place: str, value: object) -> str:
    """Accept only an explicit international number for the service's own market."""
    number = re.sub(r'[ -]', '', str(value).strip())
    pattern = {'hong_kong': r'\+852[2-9][0-9]{7}', 'taiwan': r'\+886[2-9][0-9]{7,8}'}.get(place)
    if not pattern or not re.fullmatch(pattern, number):
        raise errors.Oops('Enter your own local number with ' + ('+852' if place == 'hong_kong' else '+886') +
                          ' and no leading domestic zero. Never enter a verification code.')
    return number


def select(data: dict[str, Any], place: str) -> dict[str, Broker]:
    """Project one region from the source. Missing proof means no route, even under an exact match."""
    if place not in PLACES:
        return {}
    excluded = {key for primary, item in data.get('left_out', {}).items() for key in (primary, *item.get('also', ()))}
    found = {}
    for key, row in data.get('regional', {}).items():
        links = row.get('coverage')
        evidence = links.get(place) if isinstance(links, dict) else None
        mode = row.get('mode')
        urls = [evidence, row.get('website'), row.get('rights_url'), row.get('contact_source')]
        if (key in excluded or not row.get('checked') or not row.get('name')
                or not all(isinstance(url, str) and url.startswith('https://') for url in urls)
                or not all(row.get('instructions', {}).get(lang) for lang in ('en', 'zh-Hans', 'zh-Hant', 'pt'))
                or not route_ok(row, place) or row['email'] in data.get('dead', {})):
            continue
        entry = {k: v for k, v in row.items() if k != 'coverage'}
        found[key] = dict(entry, evidence=evidence, only=[place], regional=True,
                          business=mode != 'manual', source='Reviewed regional coverage')
    return found


@lru_cache(maxsize=len(PLACES))
def reviewed(place: str) -> dict[str, Broker]:
    source = Path(__file__).with_name('data') / 'more_brokers.json'
    try:
        data = json.loads(source.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return select(data, place)


def exact(broker: Broker, want: str) -> bool:
    return bool(want) and want in (broker['name'].lower(), broker.get('alias', '').lower())


def contains(broker: Broker, want: str) -> bool:
    return want in broker['name'].lower() or want in broker.get('alias', '').lower()


def manual(place: str, text: object = '') -> list[Broker]:
    """These controls never become broker records, requests, form sheets or email destinations."""
    want = str(text or '').lower().strip()
    return [entry for entry in reviewed(place).values() if entry['mode'] == 'manual' and contains(entry, want)]


def matches(place: str, key: str, broker: Broker) -> bool:
    """Both the stable registry key and destination must still match the reviewed record."""
    expected = reviewed(place).get(key)
    return bool(expected and expected['mode'] != 'manual' and not broker.get('left_out') and not broker.get('same_as')
                and all(broker.get(field) == value for field, value in expected.items()))


def sells_work(broker: Broker) -> bool:
    """Sellers of business contacts. The one-time batch leaves them out unless the person asks for everyone or has "business on"."""
    return bool(broker.get('business')) and broker.get('category', 'profile') in ('profile', 'marketing', 'contacts', 'directory')


def leftover(state: State, request: Request) -> bool:
    """A first request to such a seller that an older version prepared in the batch, and nobody has seen yet."""
    broker = state['brokers'].get(request['broker'], {})
    chosen = state.get('business') and broker.get('mode', 'work') == 'work'
    return bool(request.get('regional_batch') and not request.get('sent_at') and not request.get('batch_seller')
                and sells_work(broker) and not chosen)


def visible(state: State, key: str) -> bool:
    profile = state.get('profile') or {}
    place = region(profile)
    broker = state['brokers'].get(key, {})
    if place:
        return consistent(profile) and matches(place, key, broker)
    if key.startswith('step-') or broker.get('regional'):
        return False
    if key.startswith('more-') or broker.get('batch_only'):
        from . import coverage
        return coverage.permitted(profile, key, broker)
    return True


def allowed(state: State, request: Request) -> bool:
    """Previous drafts and pending replies cannot cross into or out of a regional campaign."""
    place = region(state.get('profile'))
    key = request['broker']
    if request.get('regional_batch') and not request.get('sent_at') and key in state.get('skip', ()):
        return False
    if leftover(state, request):
        return False
    if request.get('batch_market') or (request.get('regional_batch') and not request.get('regional_place')):
        from . import coverage
        return not place and coverage.allowed(state['profile'], key, state['brokers'].get(key, {}), request)
    if request.get('regional_place', '') != place or not visible(state, key):
        return False
    if key.startswith('step-') or 'regional_target' in request or request.get('regional_batch'):
        if not place:
            return False
        broker = reviewed(place)[key]
        return request.get('regional_target') == (broker['email'] or broker['rights_url'])
    return True


def require(state: State, request: Request) -> None:
    if not allowed(state, request):
        raise errors.Oops(BLOCKED)


def available(state: State) -> dict[str, Broker]:
    return {k: b for k, b in (state.get('brokers') or {}).items() if visible(state, k)}
