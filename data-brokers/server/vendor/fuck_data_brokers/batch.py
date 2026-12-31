"""One-time first requests for exactly the reviewed destinations in one region."""

from __future__ import annotations

from typing import Any

from . import addresses, coverage, errors, pages, person, records, regions, roster, storage, tracker
from .shapes import Broker, Profile, State


def without_sellers(rows: dict[str, Broker]) -> dict[str, Broker]:
    return {key: row for key, row in rows.items() if not regions.sells_work(row)}


def wanted(state: State, key: str, row: Broker, everyone: bool) -> bool:
    """Sellers of work contacts join only by choice: everyone for this batch, "business on", or a draft they already chose."""
    return (not regions.sells_work(row) or everyone or tracker.business_ok(state, state['brokers'].get(key, {}), '', key)
            or any(r['broker'] == key and r.get('batch_seller') and not r['sent_at'] for r in state['requests'].values()))


def load_rows(state: State, profile: Profile) -> tuple[str, dict[str, Broker]]:
    """Install only shipped, eligible records. Do not retarget outstanding mail on a list change."""
    place = profile['place']
    if regions.region(profile):
        if not regions.consistent(profile):
            raise errors.Oops(regions.CHECK)
        roster.load_regional(state)
        return regions.PLACES[place], regions.reviewed(place)
    code = coverage.market(profile)
    rows = coverage.reviewed(code)
    history = {r['broker'] for r in state['requests'].values()}
    for key, row in rows.items():
        current = state['brokers'].get(key)
        if not current or current.get('regional'):
            state['brokers'][key] = dict(row)
        elif (key not in history and coverage.markets()['providers'].get(key, {}).get('enforce_market')
              and current.get('email') and not any(current.get(k) for k in ('unseen', 'same_as', 'left_out'))
              and all(current.get(k) == row.get(k) for k in ('name', 'website', 'source'))
              and (not row['email'] or (current['email'] == row['email'] and row.get('request_subject')
                                        and not current.get('request_subject')))):
            # Offline upgrade from a general mailbox to a form or a new subject. Never change an email recipient.
            state['brokers'][key] = dict(row)
    return code, rows


def plan(state: State, everyone: bool = False) -> dict[str, Any]:
    """No writes, network calls or personal details in the preview."""
    profile = person.need_profile(state)
    place = profile['place']
    code, rows = load_rows(state, profile)
    if not rows:
        raise errors.Oops(regions.BLOCKED)
    result = dict(place=place, market=code, letters=[], forms=[], controls=[], skipped=[], unchanged=[],
                  everyone=bool(everyone), sellers_left_out=[])
    asked = {forms: tracker.asked_keys(state, forms) for forms in (False, True)}
    on_registry = roster.registered_keys(state) if state.get('registered') else None
    pending = {r['broker']: r['ref'] for r in records.forms_waiting(state)}
    drafts = {}
    for item in tracker.send_queue(state, len(state['requests'])):
        request = state['requests'][item['ref']]
        if item['label'] == 'request' and request['state'] == 'draft' and not request['sent_at']:
            drafts[request['broker']] = request['ref']

    for key, row in sorted(rows.items(), key=lambda pair: pair[1]['name'].casefold()):
        name = row['name']
        broker = state['brokers'].get(key, {})
        details = dict(key=key, name=name, evidence=row['evidence'], proof=row.get('proof', code))
        if key in state.get('skip', ()):
            result['skipped'].append(name)
        elif on_registry is not None and key not in on_registry and row.get('mode') != 'manual':
            result['skipped'].append(name)  # "registered on" is your choice too
        elif not wanted(state, key, row, everyone):
            form = not row['email']
            if (key not in asked[form] and coverage.same_route(broker, row)
                    and tracker.eligible_first(state, key, broker, name.lower(), form, batch=True)):
                result['sellers_left_out'].append(name)
        elif row.get('mode') == 'manual':
            result['controls'].append(dict(name=name, url=row['rights_url'], kind=row['category']))
        elif not coverage.same_route(broker, row) or not coverage.covers(profile, key, row):
            result['unchanged'].append(name)
        elif key in pending:
            result['forms'].append(dict(details, ref=pending[key]))
        else:
            form = not row['email']
            ref = drafts.get(key)
            if ((key in asked[form] and not ref)
                    or not tracker.eligible_first(state, key, broker, name.lower(), form, batch=True)):
                result['unchanged'].append(name)
            elif form:
                result['forms'].append(dict(details, ref=None))
            else:
                result['letters'].append(dict(details, ref=ref, to=row['email'],
                                              number_required=not ref and bool(regions.number_email(row)),
                                              includes_number=bool(ref and regions.number_email(row))))
    return result


def prepare(state: State, review: dict[str, Any], number: str = '') -> dict[str, Any]:
    """Reuse existing drafts. Defer only a missing number's request. Save before any delivery."""
    if review != plan(state, review['everyone']):
        raise errors.Oops('The regional list changed. Review it again before continuing.')
    place = review['place']
    if number:
        if not any(item['number_required'] for item in review['letters']):
            raise errors.Oops('No request in this batch needs a phone number.')
        number = regions.own_number(place, number)
    refs, deferred = [], []
    for item in review['letters'] + review['forms']:
        key, ref = item['key'], item['ref']
        if item.get('number_required') and not number:
            deferred.append(item['name'])
            continue
        if not ref:
            made = tracker.prepare(state, 1, match=item['name'], forms='to' not in item, keys={key},
                                   my_number=number if item.get('number_required') else None, batch=True)
            if not made:
                raise errors.Oops('This request is no longer eligible. Review the list again.')
            ref = made[0]['ref']
        request, broker = state['requests'][ref], state['brokers'][key]
        request.update(regional_batch=True, regional_target=broker['email'] or addresses.form_url(broker))
        if regions.sells_work(broker):
            request['batch_seller'] = True  # chosen for this batch, so it may go out with "business" off
        if place not in regions.PLACES:
            request.update(batch_market=review['market'], batch_place=place)
        regions.require(state, request)
        if 'to' in item:
            refs.append(ref)
    storage.save(state)
    separate = place not in regions.PLACES
    return dict(first_refs=refs, deferred=deferred, forms_page=pages.write_forms_page(state, separate),
                send_page=pages.write_send_page(state, separate) if refs else None)
