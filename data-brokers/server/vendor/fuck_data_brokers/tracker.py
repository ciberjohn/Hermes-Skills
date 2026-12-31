"""Each request from draft to done: writing, sending, chasing, the whole routine, and where things stand."""

from __future__ import annotations

import os
import smtplib
from collections.abc import Callable, Iterable
from typing import Any

from . import addresses, clock, cloudmail, company_groups, errors, formcheck, inbound, kinds, laws, mailsettings, outbound, pages, person, records, regions, replies, roster, simplelogin, storage, telecom, templates
from .shapes import Broker, Profile, Request, State


LETTERS_WARNING = 'Some of these companies may not have you yet. This letter gives them your name and email.'


def needs_letters_warning(state: State) -> bool:
    """True until the person has answered the warning before the first batch of letters. Someone who sent a letter
    before the warning existed has already made that choice. A one-time regional batch grants no ongoing consent."""
    return not state.get('letters_warning_accepted') and not any(
        request.get('sent_at') and not request.get('regional_batch') for request in state.get('requests', {}).values())


def accept_letters_warning(state: State) -> None:
    state['letters_warning_accepted'] = True


def asked_keys(state: State, forms: bool) -> set[str]:
    """Block duplicate first requests, including another listing of the same company."""
    # Ask again after AGAIN_DAYS when a broker said "done" or "nothing here". Forms stay off the list.
    asked = {r['broker'] for r in state['requests'].values() if forms or r['state'] not in ('done', 'no_record')
             or r['sent_at'] > clock.now() - AGAIN_DAYS * clock.DAY}
    return asked | ({state['brokers'][k].get('same_as') for k in asked if k in state['brokers']} - {None})


def eligible_first(state: State, key: str, broker: Broker, want: str, forms: bool, batch: bool = False) -> Any:
    """Apply the same location, channel and opt-in checks to previews and actual drafts."""
    route = (not broker.get('email') and addresses.form_url(broker)) if forms else broker.get('email')
    if not regions.visible(state, key):
        return False
    if batch:
        from . import coverage
        covered = coverage.covers(state['profile'], key, broker)
    else:
        covered = laws.covers(state['profile']['place'], broker, key)
    return (route and not broker.get('same_as') and not broker.get('left_out') and regions.contains(broker, want)
            and app_ok(state, key, want) and telecom.tel_ok(state, key)
            and covered and business_ok(state, broker, want, key))


def prepare(state: State, limit: int = 20, match: str | None = '', forms: bool = False, everything: bool = False, confirm: Callable[[], bool] | None = None, keys: Iterable[str] | None = None, my_number: str | Callable[[Broker], str] | None = None, batch: bool = False, registered: bool = False, kind: str = '') -> list[Request]:
    """Write first letters for brokers that have an email address and no request yet. `match` keeps it to
    brokers whose name contains that text. With `forms`, it is the brokers with no email address instead.
    `confirm` is asked once, before the first letter is written, and returns whether to go ahead. `keys` keeps it to those entries.
    `registered` keeps it to brokers on a government registry, as "registered on" does for every run.
    `kind` keeps it to one type of company. It only narrows: a company you must name or switch on still needs that."""
    kind = kinds.chosen(kind)
    profile, law = person.need_profile(state), person.law_of(state)
    if regions.region(profile) and not regions.consistent(profile):
        raise errors.Oops(regions.CHECK)
    if my_number is not None:
        choice = str(match or '').strip().lower()
        targets = {k for k, b in regions.reviewed(profile['place']).items()
                   if regions.number_email(b) and regions.exact(b, choice)}
        if forms or len(targets) != 1:
            raise errors.Oops('Use --my-number only with the full name of a local phone review service listed by find.')
        keys = targets if keys is None else targets.intersection(keys)
    asked = asked_keys(state, forms)
    skipped, want, made = set(state.get('skip', [])), str(match or '').strip().lower(), []
    on_registry = roster.registered_keys(state) if registered or state.get('registered') else None
    selected = state['brokers'].items() if keys is None else ((k, state['brokers'][k]) for k in keys if k in state['brokers'])
    for key, broker in sorted(selected, key=lambda item: item[1]['name'].lower()):
        if len(made) >= limit:
            break
        if key in asked or key in skipped or not kinds.fits(key, broker, kind):
            continue
        if on_registry is not None and key not in on_registry and not roster.chosen_by_name(key, broker, want, keys):
            continue
        if not eligible_first(state, key, broker, want, forms, batch):
            continue
        if regions.number_email(broker) and my_number is None:
            raise errors.Oops('This service needs your own number. Add --my-number to enter it privately for this request.')
        if not made and confirm is not None and not confirm():
            break
        ref = records.new_ref()
        mine = telecom.with_phone(state, key, person.for_broker(profile, broker))
        if regions.number_email(broker):
            number = my_number(broker) if callable(my_number) else my_number
            mine = dict(mine, regional_number=regions.own_number(profile['place'], number))
        subject, body = write_letter(mine, broker, key, law, ref, forms, everything)
        request = {'ref': ref, 'broker': key, 'law': law, 'state': 'draft', 'subject': subject, 'body': body, 'sent_at': 0, 'due_at': 0, 'answers': []}
        if profile['place'] in regions.PLACES:
            request['regional_place'] = profile['place']
            request['regional_target'] = broker['email'] or broker['rights_url']
        request.update({'via': 'form'} if forms else {'draft': outbound.write_draft(mine, broker['email'], subject, body, ref, 'request')})
        records.log(request, 'Form sheet written.' if forms else 'Letter written.')
        state['requests'][ref] = request
        made.append(request)
    return made


def telecom_letter(state: State, key: str) -> Request | None:
    """Your carrier's letter, or its form sheet when it publishes no privacy email. One already written is left as it is,
    and so is one written again since your details changed. Returns the request, or None when nothing may be written."""
    made = prepare(state, 1, keys={key}) or prepare(state, 1, forms=True, keys={key})
    return made[0] if made else next((r for r in sorted(state['requests'].values(), key=lambda r: -(r.get('sent_at') or 0)) if r['broker'] == key and regions.allowed(state, r)), None)


def app_ok(state: State, key: str, want: str) -> bool:
    """A platform (app-*) is never written to unless named with --match, and never at all when app emails are off."""
    if not roster.is_app(key):
        return True
    return not roster.apps_avoided(state) and bool(want)


def business_ok(state: State, broker: Broker, want: str, key: str = '') -> bool:
    """Issue #94: a company that sells the contact details of people at work (B2B lists for sales teams) is a class of
    its own. It gets a letter only when the person asked for that class. Any other broker is always fine here.
    state.get('business') is True once they ran "business on"; `want` is the text given to letters --match, lower case, '' if none.
    Naming one in full writes to that one only: a word that merely appears in its name ("data") never opens the class."""
    if broker.get('regional'):
        return regions.exact(broker, want) or (broker['mode'] == 'work' and bool(state.get('business'))
                                                and key in state.get('regional_work', ()))
    return not broker.get('business') or bool(state.get('business')) or want == broker['name'].lower()


def write_letter(profile: Profile, broker: Broker, key: str, law: str, ref: str, forms: bool, everything: bool = False) -> tuple[str, str]:
    """A first letter, or the text for the broker's own form. A platform letter asks for everything only when told to."""
    if forms:
        return laws.LAW_NAME[law] + ' [' + ref + ']', templates.form_text(profile, law, ref, key)
    return templates.first_letter(profile, broker, law, ref, everything if key.startswith('app-') else 'tel' if telecom.is_tel(key) else None)


def not_gone_out(request: Request) -> bool:
    """True for a request whose letter or form text no broker has seen yet, so it can still be written again:
    a first letter or form sheet not sent, or the form waiting after a first letter bounced."""
    return not request['sent_at'] and request['state'] in ('draft', 'form', 'form_blocked')


def redraft(state: State) -> list[str]:
    """Your details changed (issue #52): every letter and form text that has not gone out is written again from them,
    so no broker is sent an old name, address or law. One for a broker that holds no one from where you live now is dropped."""
    profile, law, done = person.need_profile(state), person.law_of(state), []
    if regions.region(profile):
        roster.load_regional(state)
    records.clear_mail(state, lambda item: item['ref'] in state['requests'] and
                       not regions.allowed(state, state['requests'][item['ref']]), sent=False)
    for ref, request in list(state.get('requests', {}).items()):
        broker, forms = state.get('brokers', {}).get(request['broker']), records.form_waiting(request) or request['state'] == 'form_blocked'
        if not broker or not not_gone_out(request):
            if broker and request['law'] != law and request['law'] in laws.EU_LETTER and law in laws.EU_LETTER and regions.allowed(state, request):
                request['law'] = law  # the letter they have is this one word for word; what changes is where you complain
                records.log(request, 'Follow-ups now use the complaint route for ' + laws.PLACES[profile['place']][0] + '.')
            continue
        if roster.apps_avoided(state) and roster.is_app(request['broker']):
            del state['requests'][ref]
            continue
        if not regions.allowed(state, request) or (not request.get('batch_market') and not laws.covers(profile['place'], broker, request['broker'])):
            if not request['sent_at']:  # never reached them: thrown away, as forget() does. One that went out keeps its record.
                del state['requests'][ref]
            continue
        if regions.number_email(broker) and not request['sent_at']:
            # Never carry a private number into a new profile or regenerate from another saved phone.
            del state['requests'][ref]
            continue
        mine = telecom.with_phone(state, request['broker'], person.for_broker(profile, broker))
        if templates.ID_WALL in request['body']:
            mine = dict(mine, language='')
        subject, body = write_letter(mine, broker, request['broker'], law, ref, forms, templates.APP_ALL in request['body'])
        if not forms and templates.ID_WALL in request['body']:  # it goes by email because their form demanded ID, and still says so
            body = templates.with_id_wall(body, ref)
        if (subject, body, law) == (request['subject'], request['body'], request['law']):
            continue
        request.update(law=law, subject=subject, body=body, **({} if forms else {'draft': outbound.write_draft(mine, broker['email'], subject, body, ref, 'request')}))
        records.log(request, 'Written again with your new details.')
        done.append(ref)
    return done


def prepare_forms(state: State, limit: int = 10, match: str | None = '', registered: bool = False, kind: str = '') -> list[Request]:
    """For brokers with no email address: the form you fill in yourself, with everything ready to paste.
    You are the person, so you press submit and you do any CAPTCHA. Nothing is bypassed and nothing is submitted for you."""
    return prepare(state, limit, match, forms=True, registered=registered, kind=kind)


def first_wait(law: str, sent: float) -> int:
    """A reminder interval, not an exact legal deadline. Pause over the New Zealand summer break."""
    days = laws.DEADLINE_DAYS[law]
    if law == 'nz_privacy':
        elapsed = 0
        while days:
            elapsed += 1
            if '01-15' < clock.day(sent + elapsed * clock.DAY)[5:] < '12-25':
                days -= 1
        return elapsed
    return days


def mark_sent(state: State, refs: Iterable[str]) -> list[str]:
    """Record what the person sent themselves. A reference stands for what waits to go for that request: its first
    letter or form, or its follow-up; REF:LABEL names one of several follow-ups waiting under it."""
    wanted = list(dict.fromkeys(str(ref).strip().partition(':')[::2] for ref in refs))
    unknown = [ref for ref, _ in wanted if ref not in state['requests']]
    if unknown:  # a mistyped reference recorded nothing and said so only as "nothing"
        raise errors.Oops('No request with reference ' + ', '.join(unknown) + '. Nothing was changed. "list" shows yours.')
    for ref, _ in wanted:
        regions.require(state, state['requests'][ref])
    first = lambda ref, label: not label and state['requests'].get(ref, {}).get('state') in ('draft', 'form')
    # Every reference is checked before any is recorded: one that does not say which of its emails went records nothing.
    picks = [(ref, None if first(ref, label) else records.follow_up(state, ref, label, 'sent')) for ref, label in wanted]
    done = []
    for ref, pick in picks:
        request = state['requests'].get(ref)
        if not pick and request and request['state'] in ('draft', 'form'):
            reminder = bool(request.get('reminded'))
            words = ('Reminder form' if reminder else 'Form') + ' submitted' if records.form_waiting(request) else 'Sent'
            request.pop('email_body', None)
            days = SILENCE_DAYS if reminder else first_wait(request['law'], clock.now())
            request.update(state='sent', sent_at=request['sent_at'] or clock.now(), due_at=clock.now() + days * clock.DAY, **({'reminded': clock.now()} if reminder else {}))
            records.log(request, words + '. They have until ' + clock.day(request['due_at']) + '.')
            done.append(ref)
        done += records.clear_mail(state, pick or (lambda item: item['ref'] == ref))
    return done


HELD = ('An assistant added these companies, so nobody has checked their addresses, and the tool does not send to them on its own. '
        'Their letters are on your send page: look at each address and send it yourself, or run "add" with the same name and address to say you have seen it.')


def held(state: State) -> dict[str, str]:
    """Mail waiting for a company an assistant added and the person has not seen: {reference: company}."""
    return {item['ref']: item['broker'] for item in records.unsent(state) if state['brokers'][state['requests'][item['ref']]['broker']].get('unseen')}


def send_queue(state: State, limit: int, first_letters: bool = True, *, first_refs: Iterable[str] | None = None, scheduled: bool = False) -> list[dict[str, Any]]:
    """A reviewed batch is limited to those exact first letters, even when the set is empty."""
    blocked = held(state)
    items = [item for item in records.unsent(state) if item['ref'] not in blocked and (first_letters or item['label'] != 'request')]
    # One the mail server refused goes last, so it never takes the place of one that was not tried.
    refused = lambda item: bool(state['requests'][item['ref']].get('send_refused'))
    items.sort(key=refused)
    if first_refs is not None:
        items = [i for i in items if i['label'] == 'request' and i['ref'] in first_refs]
    if scheduled:
        items = [i for i in items if i['label'] != 'request' or not state['requests'][i['ref']].get('regional_batch')]
    return sorted([i for i in items if i['label'] != 'request'] + ([i for i in items if i['label'] == 'request'][:max(0, limit)] if first_letters else []), key=refused)


REFUSED = ' (refused: '  # marks a result of send_all that did not go out


def send_all(state: State, limit: int = 20, password: str | None = None, interactive: bool = False, first_letters: bool = True, *, first_refs: Iterable[str] | None = None, scheduled: bool = False) -> list[str]:
    """Send what is waiting: follow-ups first, then first letters, up to the limit. Each one is recorded the moment
    the mail server accepts it and the record is saved, so stopping half way never sends anything twice.
    An address the server refuses is a bounce, as if they had written back, and never holds up the rest. A letter it
    refuses for another reason stays queued, behind the others, and is named in the result with the server's words."""
    profile = person.need_profile(state)
    items, done = send_queue(state, limit, first_letters=first_letters, first_refs=first_refs, scheduled=scheduled), []
    not_taken = []
    items = [dict(i, sender=person.for_broker(profile, state['brokers'][state['requests'][i['ref']]['broker']])['email']) for i in items]

    def accepted(item, bounced=False, refused=''):
        request = state['requests'][item['ref']]
        if refused:
            request['send_refused'] = True
            records.log(request, 'Your mail server refused this email: ' + refused)
            not_taken.append(item['ref'] + REFUSED + refused + '; still queued)')
            storage.save(state)
            return
        request.pop('send_refused', None)
        if bounced and item.get('relay'):
            raise errors.Oops('The mail server rejected the SimpleLogin reverse alias. The broker address and queued letter are unchanged.')
        if bounced:  # as a bounce reply: their form if they have one, otherwise the address is dead
            records.clear_mail(state, lambda m: m['ref'] == item['ref'], sent=False)
            request['bounced_to'] = item['to']
            request.update(state='form', via='form', body=templates.form_text(profile, request['law'], item['ref'], request['broker'])) if addresses.form_url(state['brokers'][request['broker']]) else request.update(state='bounced')
            records.log(request, 'Bounced: ' + item['to'] + ' does not exist.')
            done.append(item['ref'] + ' (bounced: ' + item['to'] + ' does not exist)')
            storage.save(state)
            return
        if item.get('message_id'):  # the last few IDs its letters went out with: a bounce that carries one is believed
            request['sent_ids'] = (request.get('sent_ids') or [])[-9:] + [item['message_id']]
        if item['label'] == 'request':
            mark_sent(state, [item['ref']])
            done.append(item['ref'])
        else:
            done.extend(records.clear_mail(state, lambda m: m['ref'] == item['ref'] and m['label'] == item['label']))
            if item['label'] != 'reminder':
                request['answered_at'] = clock.now()  # a reply that came before anyone could read it answers nothing
        storage.save(state)

    settings = mailsettings.load(profile)
    try:
        if not items:
            return done
        if state.get('simplelogin'):
            items = (simplelogin.route(state, item) for item in items)
        if settings.get('transport') in cloudmail.PROVIDERS:
            outbound.api_send(cloudmail.connect(settings, interactive), profile, items, accepted)
        else:
            outbound.smtp_send(profile, items, password, accepted)
    except errors.Oops as problem:
        if done:
            raise errors.Oops(str(len(done)) + ' recorded before stopping. ' + str(problem)) from None
        raise
    except (OSError, smtplib.SMTPException) as problem:
        if done:
            raise errors.Oops(str(len(done)) + ' sent and recorded, then it stopped: ' + outbound.explain(problem) + ' Run "send" again for the rest; nothing will be sent twice.')
        if outbound.limited(problem):  # said plainly to the person and to an AI over MCP, not as a raw server code
            raise errors.Oops(outbound.explain(problem)) from None
        raise
    return done + not_taken


def form_problem(state: State, ref: Any, reason: str) -> dict[str, Any]:
    """Report a problem by choice. Reading a form or a verification email never triggers this."""
    profile = person.need_profile(state)
    ref = str(ref or '').strip()
    request = state['requests'].get(ref)
    if not request:
        raise errors.Oops('No request with reference ' + ref + '.')
    regions.require(state, request)
    broker = state['brokers'][request['broker']]
    # Use the saved reference for instructions, never a value pasted at the prompt.
    ref = request['ref']
    result = {'ref': ref, 'broker': broker['name'], 'kind': 'form_' + reason, 'answer': None}
    if broker.get('left_out'):
        raise errors.Oops('This broker is off the list. No follow-up will be written.')
    if request['broker'] in state.get('skip', ()):
        raise errors.Oops('You skipped this broker. Nothing was changed.')
    if not request['sent_at'] and roster.apps_avoided(state) and roster.is_app(request['broker']):
        raise errors.Oops('App platforms are currently excluded.')
    if reason == 'retry':
        if request['state'] != 'form_blocked':
            raise errors.Oops('Only a request on hold can be resumed.')
        request['state'] = request.pop('form_previous')
        records.log(request, 'Form problem set aside. Resumed the request.')
        result['meaning'] = 'The request is back on your forms page.' if records.form_waiting(request) else 'The request is open again.'
        return result
    if reason not in ('broken', 'details'):
        raise errors.Oops('Choose broken, details or retry.')
    if not (records.form_waiting(request) or (request['sent_at'] and request['state'] in ('sent', 'acknowledged', 'answered'))):
        raise errors.Oops('Choose a pending form or an open request you already sent. See "list".')
    if result['kind'] in request['answers']:
        raise errors.Oops('You already reported this problem to the broker.')
    if any(m['ref'] == ref and m['label'] != 'reminder' for m in state.get('mail', [])):
        raise errors.Oops('This request already has mail waiting. Review it before writing another answer.')

    # A registry can still list an address that bounced. Older records only have the log.
    to = broker.get('email')
    bounced = (request['bounced_to'] == to if 'bounced_to' in request else
               any('  Reply: bounced.' in line or '  Bounced: ' in line for line in request.get('log', ())))
    previous = request['state']
    if not request['sent_at'] or not to or bounced:
        # Issue 164: say which of the three it is. A submitted form sets sent_at too, so "sent" alone does not mean emailed;
        # and a refresh of the list can take away an address after a letter went to it.
        emailed = any('  Sent. ' in line for line in request.get('log', ()))
        why = ('Your letter to ' + to + ' bounced.' if bounced and to else
               'Your letter went out, but the broker list no longer has a working email address for them.' if emailed and not to else
               'They take requests only through their form, and nothing went to them by email.' if not to else
               'Nothing has gone to them by email yet.')
        request.update(state='form_blocked', form_previous=previous)
        result['meaning'] = ('This request is on hold. ' + why + ' So there is no email thread to follow up on. '
                             'Check the broker’s privacy page for another route. Run "formproblem ' + ref + ' retry" to resume.')
    else:
        kind = result['kind']
        subject, body = templates.answer_letter(profile, broker, request['law'], request, kind)
        draft = records.queue(state, profile, broker, ref, 'answer-' + kind, subject, body)
        request['answers'].append(kind)
        request.update(state='form_followup', form_previous=previous)
        result['answer'] = {'to': to, 'subject': subject, 'body': body, 'draft': draft, 'kind': kind}
        result['meaning'] = 'A follow-up is ready for review. Nothing has been sent. Use "send" to send queued mail.'
    records.clear_mail(state, lambda item: item['ref'] == ref and item['label'] == 'reminder', sent=False)
    records.log(request, ('Form or verification link broken.' if reason == 'broken' else 'Declined extra personal details.'))
    return result


WALL_WHY = 'takes requests only through a form that demands an identity document'


def form_demands_id(state: State, ref: str) -> dict[str, Any]:
    """Their form wants a photo of your ID. Closing the tab is right, and it is not the end: the request goes on
    in writing, and if they still refuse it goes to the regulator. Refusing to hand over ID is not giving up."""
    profile = person.need_profile(state)
    request = state['requests'].get(str(ref or '').strip())
    if not request:
        raise errors.Oops('No request with reference ' + str(ref) + '.')
    regions.require(state, request)
    if not (records.form_waiting(request) or (request.get('via') == 'form' and request['state'] in ('sent', 'acknowledged', 'answered'))):
        raise errors.Oops('That request is not waiting on a form.')
    if roster.apps_avoided(state) and roster.is_app(request['broker']) and not request['sent_at']:
        raise errors.Oops('App platforms (app-*) are currently excluded. Run "apps on" first if you want to email this platform.')
    broker = state['brokers'][request['broker']]
    if broker.get('left_out'):
        raise errors.Oops('This broker is off the list. No follow-up will be written.')
    profile = person.for_broker(profile, broker)
    records.log(request, 'Their form demands an identity document.')
    if request['sent_at'] and broker.get('email'):
        # They already have the request by email and sent you to the form: answer the demand as any ID demand.
        return replies.read_reply(state, request['ref'], 'Your form requires a government-issued photo ID.')
    result = {'ref': request['ref'], 'broker': broker['name'], 'kind': 'wants_id', 'answer': None}
    if broker.get('email'):
        subject, body = templates.first_letter(dict(profile, language=''), broker, request['law'], request['ref'])
        body = templates.with_id_wall(body, request['ref'])
        request.pop('via', None)
        request.update(state='draft', subject=subject, body=body, draft=outbound.write_draft(profile, broker['email'], subject, body, request['ref'], 'request'))
        result['meaning'] = 'You did the right thing. Your request now goes to them by email instead, and says why. It is on your send page.'
        return result
    request['state'] = 'id_wall'
    regulator, how = laws.REGULATOR[request['law']]
    result['meaning'] = ('This broker publishes no email address and its only form demands your ID. ' +
                         ('That is a refusal. Complain to ' + regulator + '. ' + how if regulator else how))
    return result


SILENCE_DAYS, AGAIN_DAYS = 14, 180


def opt_out_settles(request: Request) -> bool:
    """A successful opt-out settles a removal form, and a letter to your own phone company, which asked for the opt-out and
    for your account to stay. A letter to a broker also asked for deletion."""
    return request.get('via') == 'form' or telecom.is_tel(request['broker'])


def waiting_for_reply(request: Request) -> bool:
    return request['state'] in ('sent', 'acknowledged', 'answered') or (request['state'] == 'suppressed' and not opt_out_settles(request))


def chase(state: State) -> dict[str, Any]:
    """Reminders for brokers that went quiet, and where to complain about the ones that refused twice or never answered."""
    profile, out, skipped = person.need_profile(state), {'reminders': [], 'complaints': []}, set(state.get('skip', []))
    queued = {item['ref'] for item in state.get('mail', [])}
    for request in [r for r in state['requests'].values() if r['broker'] not in skipped]:  # a broker you skip is never written to
        if not regions.allowed(state, request):
            continue
        broker, waiting = state['brokers'][request['broker']], waiting_for_reply(request)
        if broker.get('left_out'):
            continue
        if waiting and request['due_at'] and request['due_at'] < clock.now() and not request.get('reminded'):
            subject, body = templates.reminder_letter(profile, broker, request['law'], request)
            if broker.get('email'):
                request['reminded'] = clock.now()
                records.log(request, 'Reminder written.')
                out['reminders'].append({'ref': request['ref'], 'broker': broker['name'], 'to': broker['email'], 'subject': subject, 'body': body,
                                         'draft': records.queue(state, profile, broker, request['ref'], 'reminder', subject, body)})
            elif formcheck.request_form(state, request):
                request.update(state='form', via='form', body=body, reminded=clock.now())
                records.log(request, 'Reminder placed on your forms page.')
                out['reminders'].append({'ref': request['ref'], 'broker': broker['name'], 'form': formcheck.request_form(state, request), 'body': body})
            continue
        if request['ref'] in queued:  # a reminder or notice still waiting to go has not been ignored: nobody has it yet (issue 113)
            continue
        regulator, how = laws.REGULATOR[request['law']]
        why = ('refused twice and ignored the final notice' if 'final_notice' in request['answers'] and request.get('notice_due', 0) < clock.now() and request['state'] not in ('done', 'no_record', 'suppressed') else
               ('never answered' if request['state'] == 'sent' else 'did not carry it out') + ', even after a reminder' if waiting and request.get('reminded') and request['reminded'] + SILENCE_DAYS * clock.DAY < clock.now() else WALL_WHY if request['state'] == 'id_wall' else '')
        if why and regulator:
            out['complaints'].append({'ref': request['ref'], 'broker': broker['name'], 'why': why, 'regulator': regulator, 'how': how,
                                      'include': 'A screenshot of the form demanding the document, and the address of that page.' if why == WALL_WHY else
                                      'Your original request (' + clock.day(request['sent_at']) + '), anything the broker wrote back, and your reminder or final notice.'})
    return out


def routine(state: State, limit: int = 20, send: bool = False, read: bool = False) -> dict[str, Any]:
    """Everything that needs no decision from you, in one go: refresh the broker list, write the next letters,
    write reminders for brokers that are late, rebuild your pages, and send if you asked for that. Safe to run
    as often as you like and built to be put on a schedule; it never writes to the same broker twice."""
    person.need_profile(state)
    done: dict[str, Any] = {'new_brokers': 0, 'letters_written': 0, 'forms_waiting': 0, 'reminders_written': 0, 'complaints_ready': 0, 'sent': [], 'notes': []}
    try:
        done['new_brokers'] = roster.load_brokers(state)['new']
    except Exception as problem:  # the list you already have is still good
        done['notes'].append('The broker list was not refreshed: ' + (str(problem) or type(problem).__name__)[:120])
    if regions.region(state['profile']) and not state.get('business'):
        done['notes'].append(regions.TIP)
    done['letters_written'] = len(prepare(state, limit))
    if done['letters_written'] and needs_letters_warning(state):
        done['notes'].append(LETTERS_WARNING + ' Run "send" once to answer; a scheduled run goes by that answer.')
    prepare_forms(state, limit)
    if read:
        try:
            missing = []
            done['replies'] = inbound.inbox(state, missing=missing)
            inbound.set_aside(state, done['replies'])
            done['notes'].append(str(len(done['replies'])) + ' new replies read from your mailbox.')
            if missing:
                done['notes'].append(inbound.MISSING_FOLDERS + ', '.join(missing))
        except Exception as problem:  # whatever went wrong there, the rest of the run still happens
            done['notes'].append('Your mailbox was not read: ' + (str(problem) or type(problem).__name__)[:200])
    chased = chase(state)
    done['forms_waiting'] = len(records.forms_waiting(state))
    done['reminders_written'], done['complaints_ready'] = len(chased['reminders']), len(chased['complaints'])
    done['waiting_to_send'], done['send_page'], done['forms_page'] = len(records.unsent(state)), pages.write_send_page(state), pages.write_forms_page(state)
    if send:
        settings = mailsettings.load(state['profile'])
        limit_now = max(limit, 20)
        allow_new = not needs_letters_warning(state)
        waiting_new = any(item['label'] == 'request' for item in send_queue(state, limit_now, scheduled=True))
        if settings.get('transport') not in cloudmail.PROVIDERS and not os.environ.get('FDB_SMTP_PASS') and not settings.get('remember'):
            done['notes'].append('Nothing was sent: set FDB_SMTP_PASS to your app password to send on a schedule, or open the send page.')
        else:
            done['sent'] = send_all(state, limit_now, first_letters=allow_new, scheduled=True)  # letters already waiting go out whatever today's limit for new ones
            done['waiting_to_send'] = len(records.unsent(state))
            if not allow_new and waiting_new:
                done['notes'].append('New letters were not sent: run "send" once and answer the warning about companies that may not hold you yet.')
    return done


STATE_WORDS = {'id_wall': 'their only form demands ID', 'form': 'they want their form filled in', 'draft': 'letter written, not sent', 'sent': 'sent, waiting', 'acknowledged': 'they said "received"', 'answered': 'you answered their excuse',
               'answer_waiting': 'answer written, not sent', 'refused': 'refused twice', 'bounced': 'their address is dead', 'done': 'they say deleted', 'no_record': 'they hold nothing',
               'suppressed': 'opted out, deletion unconfirmed', 'form_blocked': 'on hold, no email follow-up',
               'form_followup': 'form follow-up written, not sent'}


def request_states(state: State) -> dict[str, str]:
    """A draft can be a form sheet. Use the same words on the list, in search and in the totals."""
    waiting = {item['ref'] for item in state.get('mail', []) if item['label'].startswith('answer-')}
    shown = {}
    for request in state['requests'].values():
        key, ref = request['state'], request['ref']
        if not regions.allowed(state, request) and key not in ('done', 'no_record', 'suppressed', 'bounced'):
            shown[ref] = 'outside current regional coverage, no further requests'
        elif state['brokers'].get(request['broker'], {}).get('left_out') and key not in ('done', 'no_record', 'suppressed', 'bounced'):
            shown[ref] = 'off the list, no further requests'
        elif key == 'draft' and records.form_waiting(request):
            shown[ref] = 'form sheet written, not submitted'
        elif key == 'answered' and ref in waiting:
            shown[ref] = STATE_WORDS['answer_waiting']
        elif key == 'suppressed' and telecom.is_tel(request['broker']):
            shown[ref] = 'they say opted out'
        else:
            shown[ref] = STATE_WORDS.get(key, key)
    return shown


def status(state: State) -> dict[str, Any]:
    counts = {}
    for words in request_states(state).values():
        counts[words] = counts.get(words, 0) + 1
    brokers = regions.available(state)
    shared = shared_emails(state)
    shared_lines = [email + ' -> ' + ', '.join(names) for email, names in shared.items()]
    groups = company_groups.for_requests(state)
    return {'you': (state['profile'] or {}).get('name', ''), 'brokers_known': len(brokers), 'brokers_with_email': sum(1 for b in brokers.values() if b.get('email')),
            'requests': len(state['requests']), 'by_state': dict(sorted(counts.items())),
            'overdue': sum(1 for r in state['requests'].values() if regions.allowed(state, r) and waiting_for_reply(r) and r['due_at'] and r['due_at'] < clock.now() and not brokers.get(r['broker'], {}).get('left_out')),
            'work_contact_sellers': 'written to' if state.get('business') else 'not written to (run "business on" to change it)',
            'who_gets_letters': 'only brokers on a government registry (run "registered off" to change it)' if state.get('registered') else 'every broker on the list (run "registered on" for only those on a government registry)',
            'app_platforms': 'excluded; no app-* emails or forms (run "apps on" to change it)' if roster.apps_avoided(state) else 'only when named with --match (run "apps off" to exclude all app-*)',
            **({'read_yourself': state['to_read']} if state.get('to_read') else {}),
            **({'shared_addresses': shared_lines} if shared_lines else {}),
            **({'reported_company_groups': groups} if groups else {}),
            'note':'A sent letter is not a deletion. "Done" means the broker said so.'}


def listing(state: State, text: str = '', page: int = 1, hide: bool = False, size: int = 50) -> dict[str, Any]:
    """Every request on one line (issue 115): our reference, when it went, where it stands, the broker's own number for
    it once a reply gave one, and the company. By company, then by when the letter went. `hide` leaves the companies and
    their numbers out, for a list to share: the companies a person wrote to say a lot about that person."""
    want = str(text or '').strip().lower()
    company = lambda r: (state['brokers'].get(r['broker']) or {}).get('name', r['broker'])
    every = sorted(state['requests'].values(), key=lambda r: (company(r).lower(), r.get('sent_at') or 0, r['ref']))
    numbered = {key: n for n, key in enumerate(dict.fromkeys(r['broker'] for r in every), 1)}
    chosen = [r for r in every if want in company(r).lower()]
    pages = max(1, -(-len(chosen) // size))
    page = min(max(1, int(page or 1)), pages)
    shown = request_states(state)
    shared = {} if hide else shared_emails(state)
    groups = {} if hide else {key: group for group in company_groups.for_requests(state) for key in group['members']}
    rows = []
    for r in chosen[(page - 1) * size:page * size]:
        siblings = shared.get(request_address(state, r), [])
        others = [name for name in siblings if name != company(r)]
        notes = ['Shares an email address with ' + ', '.join(others)] if others else []
        group = groups.get(r['broker'])
        if group:
            related = [name for key, name in group['members'].items() if key != r['broker']]
            names = ', '.join(related[:2]) + (' and %d more' % (len(related) - 2) if len(related) > 2 else '')
            parent, date = group['parent'], group['as_of']
            if company(r) == parent:
                note = 'Parent company of %s (as of %s)' % (names, date)
            elif parent in related:
                note = 'Subsidiary of %s (as of %s)' % (parent, date)
            else:
                note = 'Same parent as %s (%s, as of %s)' % (names, parent, date)
            notes.append(note + '. Each request stays separate.')
        rows.append({'ref': r['ref'], 'sent': clock.day(r['sent_at']) if r.get('sent_at') else '', 'state': shown[r['ref']],
                     'theirs': ('on record' if r.get('their_ref') else '') if hide else r.get('their_ref', ''),
                     'company': 'company ' + str(numbered[r['broker']]) if hide else company(r),
                     'shared': ' | '.join(notes)})
    return {'requests': len(chosen), 'page': page, 'pages': pages, 'rows': rows}


def request_address(state: State, request: Request) -> str:
    """The current broker address for a letter that went out, excluding drafts and forms."""
    if not request.get('sent_at') or request.get('via') == 'form' or request['state'] in ('draft', 'form'):
        return ''
    return (state['brokers'].get(request['broker'], {}).get('email') or '').lower()


def shared_emails(state: State) -> dict[str, list[str]]:
    """Group brokers with sent letters by the address they currently list."""
    by_email = {}
    for request in state['requests'].values():
        email = request_address(state, request)
        if email:
            by_email.setdefault(email, set()).add(state['brokers'][request['broker']]['name'])
    return {email: sorted(names) for email, names in by_email.items() if len(names) > 1}


def set_their_ref(state: State, ref: str, number: str) -> Request:
    """The broker's own number for a request, given by hand: from a reply read somewhere else, or one the reader missed."""
    request = state['requests'].get(str(ref).strip())
    if not request:
        raise errors.Oops('No request with reference ' + str(ref) + '. "list" shows them all.')
    number = ' '.join(str(number).split())
    if not number or len(number) > 60:
        raise errors.Oops('Give their number as they wrote it, up to 60 characters.')
    request['their_ref'] = number
    records.log(request, 'Their reference, given by hand: ' + number + '.')
    return request


def record_sent(state: State, refs: list[str]) -> list[str]:
    if refs == ['all']:
        drafts = [item['ref'] for item in records.unsent(state) if item['label'] == 'request']
        return mark_sent(state, drafts) + records.clear_mail(state, lambda item: item['ref'] in state['requests'] and regions.allowed(state, state['requests'][item['ref']]))
    return mark_sent(state, refs)
