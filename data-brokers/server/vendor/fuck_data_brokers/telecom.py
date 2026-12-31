"""Your phone company. It is not a data broker: you are its customer. Once you say a carrier is yours, it is asked to keep
your account and service, but to stop selling and sharing your data, stop targeted advertising, and stop marketing with
your call records and location. Some switches only you can flip, signed in or from your own phone: those are its steps."""

from __future__ import annotations

import json
import re
from typing import Any

from . import errors, laws, person, registry
from .shapes import Profile, State

PREFIX = 'tel-'


def is_tel(key: object) -> bool:
    return str(key or '').startswith(PREFIX)


def shipped() -> dict[str, Any]:
    """The telecom list as it came with the tool: carriers with their brands and steps, and the ones not on it yet."""
    return json.loads(registry.TEL_LIST.read_text(encoding='utf-8')) if registry.TEL_LIST.exists() else {}


def key_of(name: str) -> str:
    return PREFIX + registry.name_key(name).replace(' ', '-')


def yours(state: State) -> dict[str, dict[str, Any]]:
    """The carriers you said are yours: key -> {'phone': the number you have with it, or ''}."""
    return state.setdefault('telecom', {})


def tel_ok(state: State, key: str) -> bool:
    """Whether a letter or form sheet may be written to this company now: a phone company only once you said it is yours
    with "telecom NAME". Naming one with letters --match does not count: that would hand your name and email to a carrier
    you may not be with, and skip asking for the number it finds your account by. A carrier you dropped is not yours.
    Anything that is not a phone company is not this function's business."""
    return not is_tel(key) or key in (state.get('telecom') or {})


def not_yours(state: State, want: object) -> list[str]:
    """The phone companies for where you live that a letters --match names and that are not yours yet, by name."""
    want = str(want or '').strip().lower()
    return sorted(state['brokers'][key]['name'] for key in here(state) if want and not tel_ok(state, key) and want in state['brokers'][key]['name'].lower())


def form_needs(key: str) -> str:
    """What a carrier's own form asks for, as its page says, or ''."""
    return next((c.get('form_needs', '') for c in shipped().get('carriers', []) if key_of(c['name']) == key), '') if is_tel(key) else ''


def with_phone(state: State, key: str, profile: Profile) -> Profile:
    """Your details for one carrier's letter or form, with the number you have with it, when you gave one."""
    phone = (state.get('telecom') or {}).get(key, {}).get('phone', '') if is_tel(key) else ''
    return {**profile, 'phone': phone} if phone else profile


def clean_phone(text: object) -> str:
    text = ' '.join(str(text or '').split())
    if text and not (re.fullmatch(r'\+?[\d\s().-]+', text) and 7 <= len(re.sub(r'\D', '', text)) <= 15):
        raise errors.Oops('That does not look like a phone number. Use digits, spaces, dashes or a leading +, or leave it out.')
    return text


def here(state: State) -> dict[str, dict[str, Any]]:
    """The carriers on the list for where you live, each with what the telecom list says about it."""
    place, entries = person.need_profile(state)['place'], {key_of(c['name']): c for c in shipped().get('carriers', [])}
    return {key: entries.get(key, {}) for key, b in state['brokers'].items() if is_tel(key) and not b.get('same_as') and laws.covers(place, b)}


def find(state: State, text: object) -> list[str]:
    """The carriers whose name or brand is the text, or else contains it. A brand finds the company that answers for it."""
    want, found = ' '.join(str(text).lower().split()), here(state)
    names = lambda key: [state['brokers'][key]['name'].lower()] + [brand.lower() for brand in found[key].get('brands', [])]
    return [key for key in found if want in names(key)] or [key for key in found if any(want in name for name in names(key))]


def one(state: State, text: object) -> str:
    """The one carrier the text names, or a message saying why there is not exactly one."""
    found = find(state, text) if str(text or '').strip() else []
    if len(found) == 1:
        return found[0]
    raise errors.Oops('More than one phone company matches "' + str(text) + '": ' + ', '.join(sorted(state['brokers'][k]['name'] for k in found)) + '. Use the full name.' if found
                      else 'Name your phone company, such as Bell or Visible. Run "telecom" to see them.' if not str(text or '').strip()
                      else 'No phone company on the list for where you live matches "' + str(text) + '". Run "telecom" to see them.')


def choose(state: State, key: str, phone: str | None = None, drop: bool = False) -> str:
    """Say that a carrier is yours, with the number you have with it if you like (None keeps the one you gave before);
    with drop, that it is not: a letter or form sheet for it that has not gone out is thrown away."""
    mine = yours(state)
    if drop:
        mine.pop(key, None)
        for ref in [ref for ref, r in state['requests'].items() if r['broker'] == key and not r['sent_at'] and r['state'] in ('draft', 'form', 'form_blocked')]:
            del state['requests'][ref]
    else:
        mine[key] = {'phone': mine.get(key, {}).get('phone', '') if phone is None else clean_phone(phone)}
    return key


def listing(state: State) -> dict[str, Any]:
    """Every carrier for where you live: whether it is yours, how it is reached, and the steps only you can do."""
    mine, place, rows = state.get('telecom') or {}, person.need_profile(state)['place'], []
    for key, entry in sorted(here(state).items(), key=lambda item: state['brokers'][item[0]]['name'].lower()):
        broker = state['brokers'][key]
        rows.append({'name': broker['name'], 'yours': key in mine, 'phone': mine.get(key, {}).get('phone', ''), 'covers': entry.get('brands', []),
                     'letter_to': broker.get('email', ''), 'form': '' if broker.get('email') else broker.get('rights_url', ''), 'form_needs': entry.get('form_needs', ''),
                     'download_your_data': broker.get('export_url', ''), 'steps': [{'do': do, 'where': where} for do, where in entry.get('steps', [])]})
    countries = [country for country, places in registry.COUNTRY_PLACES.items() if place in places]
    return {'carriers': rows, 'not_on_the_list_yet': [{'name': x['name'], 'why': x['why']} for x in shipped().get('looked_at', []) if x.get('country') in countries]}
