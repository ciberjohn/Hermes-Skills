"""SimpleLogin turns a broker contact into a reverse alias at send time only."""

from __future__ import annotations

import json
import os
import re
from typing import Any

from . import addresses, errors, mailapi, person, storage
from .shapes import State


def configure(state: State, choice: str) -> None:
    if choice == 'off':
        state.pop('simplelogin', None)
        print('SimpleLogin is off. Future direct mail uses your normal sender.')
        return
    profile = person.need_profile(state)
    if profile.get('alias_domain'):
        raise errors.Oops('Clear the catch-all domain in setup before enabling SimpleLogin.')
    if choice != 'auto' and not re.fullmatch('[1-9][0-9]{0,17}', choice):
        raise errors.Oops('Use setup --simplelogin auto, a numeric alias ID, or off.')
    state['simplelogin'] = {'mailbox': profile['email'], 'choice': choice}
    print('SimpleLogin is on for send and auto --send. Set FDB_SIMPLELOGIN_API_KEY before sending. '
          'SimpleLogin receives the broker address and relays the letter. Manual drafts still go directly to the broker.')
    if not profile.get('reply_only'):
        print('Your first mailbox is listed in the letter for lookup. Mark it reply-only in setup to leave it out.')


def api(path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    token = os.environ.get('FDB_SIMPLELOGIN_API_KEY')
    if not token:
        raise errors.Oops('SimpleLogin is on. Set FDB_SIMPLELOGIN_API_KEY before sending. No direct mail was attempted.')
    return mailapi.request('app.simplelogin.io', '/api/' + path, {'Authentication': token, 'Content-Type': 'application/json'},
                           json.dumps(payload).encode() if payload is not None else None, expect=(200, 201))


def plain(value: object) -> str | bool:
    return isinstance(value, str) and bool(value) and addresses.clean_email(value) == value.lower() and addresses.plain_domain(value)


def route(state: State, item: dict[str, Any]) -> dict[str, Any]:
    config = state.get('simplelogin')
    if not config:
        return item
    profile = state['profile']
    mailbox = profile['email']
    if mailbox.lower() != config['mailbox'].lower() or profile.get('alias_domain'):
        raise errors.Oops('Your sender changed. Configure SimpleLogin again before sending.')
    request = state['requests'][item['ref']]
    broker = request['broker']
    known = state.get('simplelogin_aliases', {}).get(broker, {}) if config['choice'] == 'auto' else {}
    number = known.get('id') or (int(config['choice']) if config['choice'] != 'auto' else None)
    if number is not None and (type(number) is not int or number <= 0):
        raise errors.Oops('Invalid saved SimpleLogin alias ID.')
    alias = api('aliases/' + str(number)) if number else api('alias/random/new', {})
    forward = alias.get('mailboxes') or [alias.get('mailbox')]
    source: Any = alias.get('email')
    if (not plain(source) or alias.get('enabled') is not True or type(alias.get('id')) is not int or alias['id'] <= 0
            or (number and number != alias['id']) or (known and known['email'] != source)
            or not isinstance(forward, list) or len(forward) != 1 or not isinstance(forward[0], dict)
            or str(forward[0].get('email')).lower() != mailbox.lower()):
        raise errors.Oops('SimpleLogin must return an enabled alias forwarding only to your configured mailbox. Check the alias and default mailbox.')
    if not number:
        # Persist before asking for a contact, so retrying a failed send reuses this broker's identity.
        state.setdefault('simplelogin_aliases', {})[broker] = {'id': alias['id'], 'email': source}
        storage.save(state)
    if profile.get('reply_only') and profile.get('own_domain') and source.lower().endswith('@' + profile['own_domain']):
        raise errors.Oops('This SimpleLogin alias is at ' + profile['own_domain'] + ', where the letter asks for every address. Use an alias at another domain, or clear that domain in setup.')
    contact = api('aliases/' + str(alias['id']) + '/contacts', {'contact': item['to']})
    reverse: Any = contact.get('reverse_alias_address')
    if (not plain(reverse) or addresses.sender(contact.get('contact')) != item['to'].lower()
            or contact.get('block_forward') or reverse.lower() in (item['to'].lower(), mailbox.lower(), source.lower())):
        raise errors.Oops('SimpleLogin did not return a usable reverse alias for this broker. The letter is still queued.')
    body = item['body']
    if profile.get('reply_only'):
        body = body.replace(person.reply_only_note(profile), person.reply_only_note(dict(profile, email=source)))
        if mailbox.lower() in body.lower():
            raise errors.Oops('This letter contains your reply-only mailbox. Review it before sending.')
    return dict(item, sender=mailbox, to=reverse, body=body, relay=True)
