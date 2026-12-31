"""Your copy of the broker list: who is on it, who you skip, and what changed since your copy was made."""

from __future__ import annotations

import copy
import json
import secrets
from typing import Any

from . import addresses, clock, errors, kinds, laws, outbound, person, records, regions, registry, templates
from .shapes import Broker, State


def import_registry(state: State, text: str | None = None) -> dict[str, Any]:
    """With text: read one California registry file (used by the tests). Without: fetch every source."""
    if text is None or regions.region(state.get('profile')):
        return load_brokers(state)
    found = registry.read_registry(text)
    if len(found) < 20:
        raise errors.Oops('The registry returned almost nothing, so nothing was imported.')
    forget(state, dict.fromkeys(registry.left_out(registry.corrections()), ''))
    return take(state, registry.usable(found))


def take(state: State, found: dict[str, Broker]) -> dict[str, Any]:
    if regions.region(state.get('profile')):
        return load_regional(state)
    added = sum(1 for key in found if key not in state['brokers'])
    old_addresses = {key: broker.get('email') for key, broker in state['brokers'].items()}
    old_subjects = {key: broker.get('request_subject') for key, broker in state['brokers'].items()}
    found = dict(found)  # a newer address from a reply replaces the list's below, in this copy only
    dead_ends = {(request['broker'], request.get('bounced_to')) for request in state['requests'].values()}
    fixed = state.get('fixed', {})
    for key, broker in list(found.items()):
        existing = state['brokers'].get(key, {})
        if fixed.get(key):  # what you corrected stays corrected (fix_broker), and is read below as if the list gave it
            broker = found[key] = {**broker, **fixed[key]}
        if existing.get('moved_to') and (key, existing['moved_to']) not in dead_ends and (broker.get('email') or '').lower() == existing.get('moved_from', '').lower():
            # A reply named a newer address (replies.py) and the list still gives the one they sent us away from.
            broker = found[key] = {**broker, 'email': existing['moved_to'], 'moved_from': existing['moved_from'], 'moved_to': existing['moved_to']}
        state['brokers'][key] = dict(broker) if existing.get('regional') else {**existing, **broker}
        if 'moved_to' not in broker:  # the list changed the address itself, or the newer one bounced: the list is believed again
            state['brokers'][key].pop('moved_from', None)
            state['brokers'][key].pop('moved_to', None)
        state['brokers'][key].pop('left_out', None)
        for field in ('request_subject', 'language'):
            if field not in broker:
                state['brokers'][key].pop(field, None)
        if not broker.get('email'):
            records.clear_mail(state, lambda item, k=key: item['ref'] in state['requests'] and state['requests'][item['ref']]['broker'] == k, sent=False)
    state['lists'] = registry.shipped()  # the lists this copy was brought up to date with: see keep_current
    dead = registry.corrections().get('dead', {})
    # A company the list now reaches only through its own page gets each first letter still waiting for it as a form sheet,
    # so no letter is left addressed to nobody.
    for request in state['requests'].values():
        if not regions.allowed(state, request):
            continue
        broker = found.get(request['broker'])
        old = old_addresses.get(request['broker'])
        if (broker and broker['email'] and old in dead and old != broker['email'] and request['state'] in ('sent', 'acknowledged')
                and request.get('via') != 'form' and request['broker'] not in state.get('skip', ())):
            # Issue 173: the letter went to a mailbox the list now knows is not read for requests ("dead"), and a reminder to
            # the new address would point to a letter it never had. The same letter goes there instead; any other change of
            # address leaves a sent letter alone.
            records.clear_mail(state, lambda item, ref=request['ref']: item['ref'] == ref, sent=False)
            profile = person.for_broker(person.need_profile(state), broker)
            request.update(state='draft', draft=outbound.write_draft(profile, broker['email'], request['subject'], request['body'], request['ref'], 'request'))
            records.log(request, 'The list now gives ' + broker['email'] + ' for requests: the same letter is ready to go there.')
        elif broker and not broker['email'] and addresses.form_url(broker) and request['state'] == 'draft' and request.get('via') != 'form':
            request.pop('draft', None)
            request.update(via='form', subject=laws.LAW_NAME[request['law']] + ' [' + request['ref'] + ']',
                           body=templates.form_text(person.need_profile(state), request['law'], request['ref'], request['broker']))
            records.log(request, 'The list now gives only their form: written as a form sheet.')
        elif broker and broker['email'] and request['state'] == 'draft' and (
                old_addresses.get(request['broker']) != broker['email'] or old_subjects.get(request['broker']) != broker.get('request_subject')):
            profile = person.for_broker(person.need_profile(state), broker)
            if request.get('via') == 'form':
                # Only a first, unsent form can switch to a newly published address. A broker may have
                # explicitly sent someone to a form after a letter, and a submitted form needs no second copy.
                if (request['sent_at'] or old_addresses.get(request['broker']) != '' or request['broker'] in state.get('skip', ())
                        or is_app(request['broker']) or (broker.get('business') and not state.get('business'))
                        or not laws.covers(profile['place'], broker)):
                    continue
                subject, body = templates.first_letter(profile, broker, request['law'], request['ref'])
                request['draft'] = outbound.write_draft(profile, broker['email'], subject, body, request['ref'], 'request')
                request.update(subject=subject, body=body)
                request.pop('via')
                records.log(request, 'The broker now accepts email. Replaced the unsent form with a letter.')
                continue
            if not request['sent_at'] and old_subjects.get(request['broker']) != broker.get('request_subject'):
                request['subject'] = templates.first_letter(profile, broker, request['law'], request['ref'])[0]
            request['draft'] = outbound.write_draft(profile, broker['email'], request['subject'], request['body'], request['ref'], 'request')
    return {'in_registry': len(found), 'new': added, 'with_email': sum(1 for b in found.values() if b['email'])}


def load_regional(state: State) -> dict[str, Any]:
    """Use the shipped snapshot independently of the worldwide registry and cached addresses."""
    place = state['profile']['place']
    found = {k: copy.deepcopy(b) for k, b in regions.reviewed(place).items() if b['mode'] != 'manual'}
    # Reconfirm an older blanket choice before enlarging its scope on upgrade.
    if state.get('business') and 'regional_work' not in state:
        state['business'] = False
    added = sum(key not in state['brokers'] for key in found)
    state['brokers'].update(found)
    state['lists'] = 'regional:' + place  # leaving the region requires an ordinary refresh
    return {'in_registry': len(found), 'new': added, 'with_email': sum(bool(b['email']) for b in found.values()),
            'dropped': 0, 'from': 'reviewed regional coverage' if place in regions.PLACES else regions.CHECK}


def load_brokers(state: State) -> dict[str, Any]:
    """Get the broker list: live from every registry, with the copy shipped with this tool standing in for any
    registry that cannot be reached."""
    if regions.region(state.get('profile')):
        return load_regional(state)
    # Apply local exclusions first. Even if a refresh fails, the old queue must respect the new list.
    excluded = registry.left_out(registry.corrections())
    dropped = forget(state, dict.fromkeys(excluded, ''))
    shipped = json.loads(registry.BUNDLED_LIST.read_text(encoding='utf-8')) if registry.BUNDLED_LIST.exists() else {}
    data, problems = registry.gather(shipped, conditional=False)
    found = registry.usable(data['brokers'])
    if not found:
        raise errors.Oops('Could not reach any registry and there is no bundled list. Check your connection and try again.')
    live = [source for source in registry.SOURCES if source['url']]
    where = 'the live registry and the list shipped with this tool' if len(problems) < len(live) else 'the list shipped with this tool'
    from . import coverage
    found.update(coverage.market_sellers())
    taken = take(state, found)
    gone = {key: broker['same_as'] if broker['same_as'] not in excluded else ''
            for key, broker in data['brokers'].items() if broker.get('same_as') and key not in excluded}
    dropped += forget(state, gone)
    unwanted_business(state, refresh=True)  # a company the list now marks as a seller of work contacts: its unsent first letter goes, unless turned on
    unwanted_apps(state)  # when avoiding all app-* platforms, any unsent draft or form for one is discarded on refresh
    return {**taken, 'dropped': dropped, 'from': where}


def keep_current(state: State) -> State:
    """Issue 104: your copy of the list is what letters are written from and sent to, and only "brokers" and "auto" used
    to bring it up to date. Someone who updated the tool and went on with "letters" and "send" kept writing to addresses
    the new lists had found dead. Now the copy is brought up to date first, whenever outdated() says so."""
    if regions.region(state.get('profile')):
        load_regional(state)
    elif outdated(state):
        try:
            load_brokers(state)
        except Exception:  # the copy you have still works, and the next run tries again
            pass
    for ref in [ref for ref, r in state['requests'].items() if r['state'] == 'draft' and regions.leftover(state, r)]:
        del state['requests'][ref]  # the batch no longer includes this seller, so its unsent draft must not block a later choice
    return state


def outdated(state: State) -> bool:
    """Whether your copy of the list must be brought up to date before this run uses it. Bringing it up to date
    downloads California's registry again (the other lists come with the tool), so it costs a few seconds and a
    connection. state['lists'] is registry.shipped() as it was when the copy was last brought up to date, if ever:
    a copy made by a version older than this fix has none. state['brokers'] is empty before the first list, and holds
    only keys starting 'me-' when the person added brokers by hand ("add") and never loaded the list."""
    # After a change of lists only, never on a timer: corrections (a dead address and its replacement, a company left out)
    # live in more_brokers.json and arrive only with the tool, and "brokers" or "auto" fetch California's registry whenever asked.
    return any(not key.startswith('me-') for key in state['brokers']) and state.get('lists') != registry.shipped()


def forget(state: State, gone: dict[str, str]) -> int:
    """A company found to be one already listed, or left out on purpose, after your copy of the list was made leaves
    your copy too, so it is not written to twice. A letter for it not yet sent is thrown away. One that already went out
    keeps the broker's record for its replies. A merged copy marks its other registration as asked.
    A company left out altogether gets no more mail, including reminders already waiting to go."""
    dropped = 0
    excluded = {key for key, same in gone.items() if not same}
    if excluded and state.get('mail'):
        records.clear_mail(state, lambda item: state['requests'].get(item['ref'], {}).get('broker') in excluded, sent=False)
    for key, same in sorted(gone.items()):
        if key not in state['brokers']:
            continue
        for ref in [ref for ref, r in state['requests'].items() if r['broker'] == key and not r['sent_at'] and r['state'] in ('draft', 'form', 'form_blocked')]:
            del state['requests'][ref]
        if any(r['broker'] == key for r in state['requests'].values()):
            if same:
                state['brokers'][key]['same_as'] = same
            else:
                state['brokers'][key]['left_out'] = True
        else:
            del state['brokers'][key]
            dropped += 1
    return dropped


def add_broker(state: State, name: object, email: object, website: object = '', by_assistant: bool = False) -> str:
    """A company on no list. One an AI assistant adds is `unseen`: its letter carries your name, email and city to an address
    nobody has checked, so the tool never sends it on its own. It waits on your send page, where you see the address and
    press send yourself; adding the same address yourself ("add") says you have seen it."""
    if regions.region(state.get('profile')):
        raise errors.Oops(regions.BLOCKED)
    name, email = ' '.join(addresses.printable(name).split())[:200], addresses.clean_email(email)
    if not name or not email:
        raise errors.Oops('A broker needs a name and a privacy email address.')
    if not by_assistant:
        for key, broker in state['brokers'].items():
            if broker.get('unseen') and broker.get('email') == email:
                del broker['unseen']
                return key
    key = 'me-' + secrets.token_hex(4)
    state['brokers'][key] = {'name': name, 'email': email, 'website': ' '.join(addresses.printable(website).split()), 'rights_url': '', 'source': 'added by an assistant' if by_assistant else 'added by you', **({'unseen': True} if by_assistant else {})}
    return key


APP_PLATFORMS = ('Social media, shops and big tech (entries starting "app-", such as X (Twitter), Discord and Spotify) '
                 'are platforms where you may hold an account, not data brokers. Normally they are written to only when you name '
                 'one with --match. Turn app emails off to stop new letters and forms to every app-* entry (even with --match) and '
                 'discard unsent app-* drafts; requests already sent carry on. Their privacy, data download and account deletion links '
                 'stay available under "apps".')


def is_app(key: object) -> bool:
    return str(key or '').startswith('app-')


def apps_avoided(state: State) -> bool:
    return bool(state.get('avoid_apps'))


def unwanted_apps(state: State) -> int:
    """When app-* platforms are avoided, discard only unsent first-letter drafts and form sheets for them.
    Requests that already went out (and any queued answers or reminders for them) carry on."""
    if not apps_avoided(state):
        return 0
    gone = [ref for ref, r in state.get('requests', {}).items()
            if is_app(r.get('broker')) and not r.get('sent_at') and r.get('state') in ('draft', 'form', 'form_blocked')]
    for ref in gone:
        del state['requests'][ref]
    return len(gone)


def app_policy(state: State, avoid: bool | None = None) -> dict[str, Any]:
    """Say whether app-* platforms are avoided, or turn avoiding all app-* emails and forms on or off."""
    if avoid is not None:
        state['avoid_apps'] = bool(avoid)
    removed = unwanted_apps(state) if avoid is True else 0
    brokers = regions.available(state)
    platforms = sum(1 for k, b in brokers.items() if is_app(k) and not b.get('same_as'))
    with_email = sum(1 for k, b in brokers.items() if is_app(k) and not b.get('same_as') and b.get('email'))
    return {
        'avoid_apps': apps_avoided(state),
        'written_to': not apps_avoided(state),
        'platforms': platforms,
        'with_email': with_email,
        'removed_drafts': removed,
        'what': APP_PLATFORMS,
    }


def apps(state: State, text: object = '') -> list[dict[str, Any]]:
    """Social media, shops and big tech. Nothing is ever written to one of these unless you name it: letters --match NAME.
    That letter leaves your account alone. With --everything it asks for all of it, account included; download your data first.
    When avoid_apps is enabled, all app-* entries are excluded from letters and forms even if named."""
    avoided = apps_avoided(state)
    return [{'name': b['name'],
             'letter': ('excluded (app-* emails are off; use their page, or run "apps on" to allow)' if avoided
                        else 'letters --match "' + b['name'] + '"' if b.get('email') else 'they publish no privacy email; use their page'),
             'their_privacy_page': addresses.form_url(b),
             'download_your_data_first': b.get('export_url', ''), 'close_your_account_yourself': b.get('delete_url', '')}
            for key, b in sorted(regions.available(state).items(), key=lambda item: item[1]['name'].lower()) if is_app(key) and str(text).strip().lower() in b['name'].lower()]


TEL_STATUS = 'phone company (tel-*); written to only once it is yours: telecom NAME'


def registered_keys(state: State) -> set[str]:
    """The companies on a government registry of data brokers. One registered in several places, or under a second entry, counts once."""
    return {key for k, b in state['brokers'].items() if str(b.get('source', '')).endswith(' registry') for key in (k, b.get('same_as')) if key}


def chosen_by_name(key: str, broker: Broker, want: str, keys: object = None) -> bool:
    """With only registered brokers wanted, a company you name in full still gets its letter, and so does the phone company you said is yours."""
    return want == broker['name'].lower() or (key.startswith('tel-') and keys is not None)


def registered(state: State, on: bool | None = None) -> dict[str, Any]:
    """Say whether only brokers on a government registry are written to, or turn that on or off. Turned on, a first letter or
    form sheet for any other broker that has not gone out is thrown away, as skip does; one that went out carries on.
    Phone companies and app-* platforms are there because you named them, so theirs stay."""
    if on is not None:
        state['registered'] = bool(on)
    known, removed = registered_keys(state), 0
    if on is True:
        gone = [ref for ref, r in state['requests'].items() if r['broker'] not in known and not is_app(r['broker']) and not r['broker'].startswith('tel-')
                and not r.get('sent_at') and r['state'] in ('draft', 'form', 'form_blocked')]
        removed = len(gone)
        for ref in gone:
            del state['requests'][ref]
    companies = [k for k, b in regions.available(state).items() if not b.get('same_as') and not b.get('left_out')]
    return {'registered_only': bool(state.get('registered')), 'registered': sum(1 for k in companies if k in known), 'brokers': len(companies),
            'removed_drafts': removed, 'what': REGISTERED}


REGISTERED = ('Some states make data brokers sign a public registry. The rest of the list is there because somebody reported them, with evidence. '
              'You can write to all of them, or only to the ones on a registry.')


def find_brokers(state: State, text: str = '', limit: int = 50, registered: bool = False, kind: str = '', way: str = '') -> dict[str, Any]:
    """Look through the list by name, so you can see who is on it before you write to anyone."""
    kind = kinds.chosen(kind)
    if way and way not in kinds.OPTOUTS:
        raise errors.Oops('"' + str(way) + '" is not a way to opt out. Choose one of: ' + ', '.join(kinds.OPTOUTS) + '.')
    skipped, want = set(state.get('skip', [])), str(text).strip().lower()
    went = lambda r: r['state'] != 'draft' or bool(r['sent_at'])
    # A first letter or form sheet only written still waits on your send or forms page. Sorted, so that a request that
    # went out has the last word for its broker.
    asked = {r['broker']: 'already asked' if went(r) else 'form sheet written, not submitted' if r.get('via') == 'form' else 'letter written, not sent'
             for r in sorted(state['requests'].values(), key=went)}
    asked.update({key: 'off the list, no further requests' for key, broker in state['brokers'].items() if broker.get('left_out')})
    later = 'not asked yet' if state.get('business') else 'sells work contacts; written to only after "business on"'
    app_status = 'platform (app-*); excluded while app emails are off' if apps_avoided(state) else 'platform (app-*); written to only when named with --match'
    known, only = registered_keys(state), bool(state.get('registered'))
    letters = {}  # issue 115: the reference a reply needs, when the broker rewrote the subject line
    for r in sorted(state['requests'].values(), key=lambda r: r.get('sent_at') or 0):
        letters.setdefault(r['broker'], []).append({'ref': r['ref'], 'state': r['state'], 'sent': clock.day(r['sent_at']) if r.get('sent_at') else '', 'theirs': r.get('their_ref', '')})
    def unasked(key, broker):
        if broker.get('regional'):
            if broker['mode'] == 'named':
                return ('choose by full name, even with business on' if regions.sells_work(broker)
                        else 'use optout-all or choose by full name, even with business on')
            return 'not asked yet' if state.get('business') and key in state.get('regional_work', ()) else 'choose by full name or run business on'
        if only and key not in known and not is_app(key) and not key.startswith('tel-'):
            return 'not on a registry; written to only by its full name, or after "registered off"'
        return app_status if is_app(key) else TEL_STATUS if key.startswith('tel-') else later if broker.get('business') else 'not asked yet'

    found = [{'name': b['name'], 'email': b.get('email', ''), 'website': b.get('website', ''), 'from': b.get('source', ''), 'registered': key in known,
              'type': kinds.kind(key, b), 'optout': kinds.optout(key, b),
              **({k: b[k] for k in ('rights_url', 'evidence', 'contact_source', 'checked', 'mode', 'category', 'instructions', 'alias') if k in b} if b.get('regional') else {}),
              'status': 'skipped by you' if key in skipped else asked.get(key, unasked(key, b)), 'requests': letters.get(key, [])}
             for key, b in sorted(regions.available(state).items(), key=lambda item: item[1]['name'].lower()) if regions.contains(b, want) and (not registered or key in known) and kinds.fits(key, b, kind, way)]
    result = {'matching': len(found), 'brokers': found[:limit]}
    place = (state.get('profile') or {}).get('place')
    if place in regions.PLACES:
        result['self_service'] = [dict(row, type=kinds.kind('', dict(row, regional=True)), optout=['device']) for row in regions.manual(place, want)
                                  if kinds.fits('', dict(row, regional=True), kind, way)][:limit] if regions.consistent(state['profile']) else []
    return result


WORK_CONTACTS = ('Some companies sell the contact details of people at work: name, job, work email and phone, to sales teams. '
                 'They are on the list, but nobody writes to them unless they choose to. Turn it on if a work address of yours could be in such a list.')


def business(state: State, on: bool | None = None) -> dict[str, Any]:
    """Companies that sell work contacts (issue #94): say where things stand, or turn letters to them on or off.
    Turned off, a first letter written for one of them and not yet sent is thrown away, as skip does; one that went out carries on."""
    place = (state.get('profile') or {}).get('place')
    if on is not None:
        state['business'] = bool(on)
        if place in regions.PLACES:
            state['regional_work'] = [k for k, b in regions.reviewed(place).items() if on and b['mode'] == 'work']
    if on is False:
        unwanted_business(state)
    return {'written_to': bool(state.get('business')), 'companies': sum(1 for b in regions.available(state).values() if b.get('business') and b.get('mode') != 'named' and not b.get('same_as')), 'what': regions.TIP if place in regions.PLACES else WORK_CONTACTS}


def unwanted_business(state: State, refresh: bool = False) -> int:
    """Unless the person turned work-contact sellers on, a first letter to one that nobody has seen yet is thrown away:
    after "business off", and after a list update marks a company already on their list as one. Returns how many."""
    if state.get('business'):
        return 0
    gone = [ref for ref, r in state['requests'].items() if state['brokers'].get(r['broker'], {}).get('business')
            and r['state'] == 'draft' and not r['sent_at'] and not (refresh and r.get('regional_batch'))]
    for ref in gone:
        del state['requests'][ref]
    return len(gone)


def skip_brokers(state: State, text: str, undo: bool = False) -> dict[str, Any]:
    """Leave brokers out. You decide who gets a letter: a broker you skip is never written to, and a letter
    already written for it but not yet sent is thrown away. Given a request's reference instead: a first letter not yet
    sent leaves that one broker out the same way; after that, it sets aside only the answer, reminder or notice written
    for that request and not yet sent, and does not count it as sent. REF:LABEL sets aside one of several."""
    want = str(text).strip().lower()
    ref, label = want.partition(':')[::2]
    request = state['requests'].get(ref)
    if request and (label or request['state'] != 'draft' or request['sent_at']):
        return {'set_aside': records.clear_mail(state, records.follow_up(state, ref, label, 'skip'), sent=False)}
    if not want:
        raise errors.Oops('Say which brokers: a word from their name.')
    if not request and state.get('profile') and not regions.region(state['profile']):
        # The preview does not save its roster. Still allow skipping a directory exclusive to a batch.
        from . import coverage
        try:
            for key, row in coverage.reviewed(coverage.market(state['profile'])).items():
                if row.get('batch_only') and regions.contains(row, want):
                    state['brokers'].setdefault(key, dict(row))
        except errors.Oops:
            pass  # An unrecognised market never disables the normal skip command.
    keys = [request['broker']] if request else [key for key, b in regions.available(state).items() if regions.contains(b, want)]
    skipped = set(state.get('skip', []))
    skipped = skipped - set(keys) if undo else skipped | set(keys)
    state['skip'] = sorted(skipped)
    if not undo:
        for ref in [ref for ref, r in state['requests'].items() if r['broker'] in keys and r['state'] == 'draft' and not r['sent_at']]:
            del state['requests'][ref]
        records.clear_mail(state, lambda item: item['ref'] in state['requests'] and state['requests'][item['ref']]['broker'] in keys, sent=False)
    return {'brokers': sorted(state['brokers'][key]['name'] for key in keys), 'skipped_now': not undo}


def fix_broker(state: State, text: str, email: str | None = None, page: str | None = None, undo: bool = False) -> dict[str, Any]:
    """Correct one broker's privacy email address or request page, for good. A registry can be wrong: an inbox that no
    longer takes requests, a "privacy page" that is only the policy. The list is read again on every run (take), so a
    correction made by editing your copy would be gone by the next one. One made here is kept apart in state['fixed'] and
    laid over every reading. With undo it is dropped, and the list's own value comes back the next time the list is read.

    A new address takes the letter with it: an unsent one is readdressed, and one sent to the old address with no answer
    yet goes again, the same letter, to the new one, as when the list itself finds an address dead (issue 173). A broker
    that has answered got the letter, so its request is left alone; its reminders go to the new address."""
    if regions.region(state.get('profile')):
        raise errors.Oops(regions.BLOCKED)
    want = ' '.join(str(text).split()).lower()
    brokers = regions.available(state)
    keys = ([key for key, b in brokers.items() if want and want in (b['name'].lower(), b.get('alias', '').lower())]
            or [key for key, b in brokers.items() if want and regions.contains(b, want)])  # a whole name wins over longer names that hold it
    if len(keys) != 1:
        raise errors.Oops('Say which broker, with words from its name that match only that one. ' + ('None matches.' if not keys else
                          str(len(keys)) + ' match: ' + ', '.join(sorted(brokers[key]['name'] for key in keys)[:8]) + '.'))
    key, broker = keys[0], state['brokers'][keys[0]]
    if undo:
        state.get('fixed', {}).pop(key, None)
        return {'broker': broker['name'], 'fixed': {}, 'readdressed': []}
    change = {}
    if email is not None:
        change['email'] = addresses.clean_email(email)
        if not change['email']:
            raise errors.Oops('That is not an email address.')
    if page is not None:
        change['rights_url'] = addresses.web_address(page)
        if not change['rights_url']:
            raise errors.Oops('That is not a web address.')
    if not change:
        raise errors.Oops('Give the corrected email address (--email), the corrected request page (--page), or both.')
    fixed = state.setdefault('fixed', {})
    fixed[key] = {**fixed.get(key, {}), **change}
    old = (broker.get('email') or '').lower()
    broker.update(change)
    readdressed = []
    if change.get('email', old) != old:
        broker.pop('moved_from', None)  # your correction wins over an address a reply named
        broker.pop('moved_to', None)
        for request in state['requests'].values():
            if request['broker'] != key or request.get('via') == 'form' or request['state'] not in ('draft', 'sent'):
                continue
            records.clear_mail(state, lambda item, ref=request['ref']: item['ref'] == ref, sent=False)
            profile = person.for_broker(person.need_profile(state), broker)
            request.update(state='draft', draft=outbound.write_draft(profile, broker['email'], request['subject'], request['body'], request['ref'], 'request'))
            if request['sent_at']:
                records.log(request, 'You corrected their address to ' + broker['email'] + ': the same letter is ready to go there.')
            readdressed.append(request['ref'])
    return {'broker': broker['name'], 'fixed': fixed[key], 'readdressed': readdressed}
