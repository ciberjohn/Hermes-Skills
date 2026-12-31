"""What each menu item and command does when a person runs it."""

from __future__ import annotations

import hashlib
import http.client
import json
import os
import re
import smtplib
import sys
import urllib.request
from pathlib import Path
from collections.abc import Callable, Iterable
from typing import TYPE_CHECKING, Any, cast

from . import VERSION, addresses, batch, cloudmail, coverage, errors, formcheck, inbound, kinds, laws, mailsettings, outbound, pages, person, prompts, records, regions, registry, replies, roster, storage, telecom, templates, tracker
from .shapes import Profile, State


if TYPE_CHECKING:
    import argparse


def pick_place(default: str) -> str:
    keys = list(laws.PLACES)
    print('Which location should the tool use for your request? Choose Anywhere else for a general privacy-policy request.')
    for number, key in enumerate(keys, 1):
        label, law = laws.PLACES[key]
        print('   ' + str(number) + '. ' + label + (' (privacy policy)' if laws.applicable(law) == 'policy' and key != 'other' else ''))
    while True:
        answer = prompts.ask('Pick a number', str(keys.index(default) + 1 if default in keys else len(keys))).lower()
        if answer in ('/back', '/forward'):
            return answer
        if regions.alias(answer):
            return regions.alias(answer)
        number = prompts.menu_number(answer, len(keys))
        if number:
            return keys[number - 1]
        for key in keys:
            if answer in (key, laws.PLACES[key][0].lower()):
                return key
        print('Pick one number from the list. If you move around, pick where you live most of the year. Not sure? Pick ' + str(len(keys)) + '.')


def region_prompt(country: str) -> str:
    country = ' '.join(country.casefold().replace('.', '').split())
    if country in ('uk', 'gb', 'gbr', 'united kingdom', 'great britain', 'england',
                   'scotland', 'wales', 'northern ireland',
                   'united kingdom of great britain and northern ireland'):
        return 'County or local area'
    if country in ('us', 'usa', 'united states', 'united states of america', 'au', 'aus', 'australia'):
        return 'State or territory'
    if country in ('ca', 'can', 'canada'):
        return 'Province or territory'
    if country in ('jp', 'jpn', 'japan', '日本'):
        return 'Prefecture'
    return 'County, province, state or other region'


def do_setup(state: State, mail: str | None = None, remember: bool = False) -> None:
    if remember and mail in (None, 'clear'):
        raise errors.Oops('Use --remember with setup --mail and a provider.')
    configure = cloudmail.configure if mail in cloudmail.PROVIDERS else mailsettings.configure
    if mail and (state.get('profile') or mail == 'clear'):
        return configure(cast('Profile', state.get('profile')), mail, remember)
    old = dict(state.get('profile') or {})
    print('\nWhose details should the brokers remove? Your answers are saved on this computer.')
    print('When you send a request, the broker receives the details in that letter.')
    print('Enter to continue | Ctrl+Q to quit')
    print('Location details are optional. Leave them blank if they do not apply, or type - to clear a saved value.')
    fields = [('name', 'Your full legal name'), ('email', 'Your email address (brokers reply here)'),
              ('email2', 'Other emails brokers may have, separated by commas (optional; - to clear)'),
              ('reply_only', 'Is your first address new, made only for these requests? Then letters give brokers only the other one (y/n)'),
              ('alias_domain', 'Your own catch-all domain, such as optout.example.com, to give each broker its own address (optional; - to clear)'),
              ('own_domain', 'A domain only you use, such as example.com, to also ask for records under any address at it (optional; - to clear)'),
              ('country', 'Country or territory (optional)'), ('city', 'Town, city, village or other locality (optional)'),
              ('region', ''), ('place', '')]
    index, back = 0, False
    while True:
        field, label = fields[index]
        if field == 'reply_only' and not old.get('email2', '').strip():
            old['reply_only'] = False  # only one address: brokers are given it whatever it is
            index += -1 if back else 1
            continue
        back = False
        if index == 1:
            print('/back for the previous field | /forward to keep an answer')
        if field == 'region':
            label = region_prompt(old.get('country', '')) + ' (optional)'
        default = ('y' if old.get(field) is True else 'n') if field == 'reply_only' else old.get(field, '')
        answer = pick_place(default) if field == 'place' else prompts.ask(label, default)
        if answer.lower() == '/back':
            if index == 0:
                print('This is the first field.')
            index, back = max(0, index - 1), True
            continue
        if answer.lower() == '/forward':
            if field not in old:
                print('Answer this field first, or press Enter to leave an optional field blank.')
                continue
        elif field == 'reply_only':
            # Kept as a real yes or no, so a "n" kept with Enter when setup asks again stays no.
            if answer.strip().lower() not in ('y', 'yes', 'n', 'no'):
                print('Answer y or n.')
                continue
            old[field] = answer.strip().lower() in ('y', 'yes')
        else:
            answer = person.unmarked(answer)  # a mark nobody can see is no answer, here as where it is saved
            answer = '' if field in ('city', 'region', 'country', 'email2', 'alias_domain', 'own_domain') and answer == '-' else answer
            wrong = person.slip(field, answer, old.get('email', ''), old.get('email2', ''), old.get('reply_only') is True, old.get('alias_domain', ''))
            if wrong:  # asked again here, while it is one answer to retype; an earlier answer stays the one Enter keeps
                print(wrong + ' Press Enter to leave it blank.' * (field in ('email2', 'alias_domain', 'own_domain') and not old.get(field))
                      + ' Type - to clear it.' * (field == 'own_domain' and bool(old.get(field))))  # another answer can make the saved one wrong
                continue
            old[field] = answer
        index += 1
        if index < len(fields):
            continue
        index = 0
        try:
            person.set_profile(state, old['name'], old['email'], old['city'], old['region'], old['country'], old['place'], '' if old['email2'].strip() == '-' else old['email2'],
                               old.get('reply_only') is True, old.get('alias_domain', ''), old.get('own_domain', ''))
            break
        except errors.Oops as problem:
            print('\n' + str(problem) + ' Try again; press Enter to keep an answer.\n')
    saved, known = state['profile'], person.lookup_emails(state['profile'])
    print('Saved. No street address, no birthday, no ID. They get the minimum.'
          + ('\nEach broker is written from an address of its own at ' + saved['alias_domain'] + ', which it is asked not to add to your records. Letters give brokers '
             + ', '.join(known) + ' to find you by.' if saved.get('alias_domain')
             else '\nLetters give brokers only ' + ', '.join(known) + ' to find you by, and are sent from ' + saved['email'] + ', which they are asked not to add to your records.' if saved.get('reply_only')
             else ('\nLetters will list both email addresses so brokers can find either one.' if len(known) == 2 else '\nLetters will list all ' + str(len(known)) + ' email addresses so brokers can find any of them.') * ('email2' in saved)))
    if saved.get('own_domain') and saved['place'] not in regions.PLACES:
        print('Letters also ask for records under any other address at ' + saved['own_domain'] + '.')
    rewritten = tracker.redraft(state)
    if saved['place'] in regions.PLACES:
        print('\n' + regions.TIP)
    else:
        print('Use "optout-all --preview" to see brokers with evidence for your location and "optout-all" to review them together.')
    if rewritten:
        print(str(len(rewritten)) + ' letter' + 's' * (len(rewritten) != 1) + ' not sent yet now carry these details.')
    if person.law_of(state) in templates.GERMAN_LAWS and not saved.get('language'):
        print('Read German? German-speaking brokers can get their first letter in German: run "setup --language de".')
    if old['place'] == 'california':
        print('\n' + person.DROP_TIP)
    if mail:
        configure(saved, mail, remember)


def do_language(state: State, language: str) -> None:
    profile = person.need_profile(state)
    if language == 'de' and person.law_of(state) not in templates.GERMAN_LAWS:
        raise errors.Oops('The German letter is only for people who chose the European Union, Austria, the Netherlands, Sweden or France in setup. Letters for the place you chose stay as they are.')
    profile.pop('language', None)
    if language == 'de':
        profile['language'] = language
    rewritten = len(tracker.redraft(state))
    # Said where the choice is made: a broker that answers in German is not read yet, and would get a reminder as if it had not answered.
    print('First letters to German-speaking brokers are now written in German. Other brokers, reminders, answers and forms stay in English.\n'
          'Most replies in German are not read yet. They are shown to you as unclear: read those yourself.' if language == 'de'
          else 'First letters are no longer written in German.')
    print(str(rewritten) + ' unsent letter' + 's' * (rewritten != 1) + ' written again.')


def do_import(state: State) -> None:
    print('\nLoading brokers and platforms from public registries and reviewed sources...')
    result = roster.load_brokers(state)
    print('Loaded {in_registry:,} entries from {from}.'.format(**result))
    print('New to your list: {new:,} | With an email address: {with_email:,} | Removed: {dropped:,}'.format(**result))
    print(registry.REGISTRY_CREDIT)


BROKER_REGIONS = {
    'Africa': {'south_africa'},
    'Asia': {'india', 'nepal', 'bhutan', 'israel', 'japan', 'turkey', 'south_korea', 'singapore', 'hong_kong', 'taiwan', 'thailand', 'vietnam', 'china', 'macao', 'philippines'},  # Türkiye with Israel under Western Asia, as the UN M49 regions place them
    'Europe': {'eu', 'spain', 'austria', 'netherlands', 'sweden', 'france', 'uk', 'switzerland', 'albania', 'bosnia_herzegovina', 'kosovo', 'montenegro', 'north_macedonia', 'serbia', 'ukraine', 'moldova'},
    'North America': {*laws.US_PLACES, 'quebec', 'canada_other', 'mexico', 'costa_rica', 'el_salvador', 'nicaragua', 'panama', 'dominican_republic', 'jamaica', 'barbados', 'bahamas',
                      'belize', 'guatemala', 'honduras', 'trinidad_tobago'},
    'Oceania': {'australia', 'new_zealand'},
    'South America': {'argentina', 'brazil', 'chile', 'colombia', 'ecuador', 'peru', 'uruguay', 'guyana', 'suriname', 'paraguay'},
}


def browse_brokers(state: State) -> None:
    options = list(BROKER_REGIONS) + ['Region unspecified', 'All brokers']
    print('\nChoose a region')
    for number, label in enumerate(options, 1):
        print('  {}. {}'.format(number, label))
    print('  0. Back to menu')
    while True:
        answer = prompts.ask('Region').strip().lower()
        if answer in ('0', 'b', 'back'):
            return
        number = int(answer) if len(answer) == 1 and answer.isdecimal() else 0
        if 1 <= number <= len(options):
            break
        print('Choose a region number, or 0 to go back.')

    label = options[number - 1]
    print('\nLoading the broker list...')
    roster.load_brokers(state)
    known_places = set().union(*BROKER_REGIONS.values())
    matches = []
    for key, broker in regions.available(state).items():
        if key.startswith(('app-', 'tel-')) or broker.get('same_as') or broker.get('left_out'):
            continue
        places = set(broker.get('only') or ())
        if (label == 'All brokers' or places.intersection(BROKER_REGIONS.get(label, ()))
                or (label == 'Region unspecified' and not places.intersection(known_places))):
            matches.append(broker)
    print('\n{} ({} brokers)'.format(label, len(matches)))
    for number, broker in enumerate(sorted(matches, key=lambda b: b['name'].casefold()), 1):
        contact = broker.get('email') or addresses.form_url(broker)
        print('  {}. {}{}'.format(number, broker['name'], ' | ' + contact if contact else ''))
    if label in BROKER_REGIONS:
        print('Based on recorded coverage. Brokers without a known region are under Region unspecified.')


def forms_hint(state: State) -> None:
    count = len(records.forms_waiting(state))
    if count:
        print('Forms waiting for you: ' + str(count) + '. Run "forms --limit 0" to see them. After submitting each one, run "sent REF" with its reference.')


def do_control(state: State, name: str) -> None:
    """Open a fixed, reviewed destination only after an exact interactive choice."""
    import webbrowser
    profile = person.need_profile(state)
    choice = str(name or '').strip().lower()
    rows = [b for b in regions.manual(profile['place'], choice) if regions.exact(b, choice)]
    if not regions.consistent(profile) or len(rows) != 1:
        raise errors.Oops('No matching local control. Run find to see the options for your location.')
    row, = rows
    print(row['name'] + '  ' + row['rights_url'])
    print(row['instructions']['en'] + ' ' + row['instructions']['zh-Hans' if profile['place'] == 'china' else 'zh-Hant'])
    if not webbrowser.open_new_tab(row['rights_url']):
        print('Open the link above in the affected browser.')
    print('Check the result on the official service. No request was marked sent or completed.')


def do_letters(state: State, limit: int = 20, match: str | None = None, everything: bool = False, my_number: bool = False, registered: bool = False, kind: str = '') -> None:
    kind = kinds.chosen(kind)
    if person.need_profile(state) and not state['brokers']:  # no list yet (the region menu can be left without one): get it now
        print('\nGetting the list of data brokers first...')
        roster.load_brokers(state)
    if match is None:
        match = prompts.ask('\nWrite to every broker, or only names containing a word? (Enter for every broker)')
    declined = False

    def confirm():
        nonlocal declined
        if not tracker.needs_letters_warning(state):
            return True
        print('\n' + tracker.LETTERS_WARNING)
        if prompts.ask('Write to them anyway? (y/N)').strip().lower() in ('y', 'yes'):
            tracker.accept_letters_warning(state)
            return True
        declined = True
        return False

    def ask_number(broker):
        print('Only for ' + broker['name'] + '. Your number will appear in the local draft and request history. '
              'Use your own number only. Do not enter a code or send proof by email.')
        prefix = '+852' if state['profile']['place'] == 'hong_kong' else '+886'
        return prompts.read_prompt('Your number including ' + prefix + ' (hidden): ', secret=True)

    made = tracker.prepare(state, limit, match, everything=everything, confirm=confirm,
                           my_number=ask_number if my_number else None, registered=registered, kind=kind)
    if declined:
        print('\nNothing was written. Look the companies up with "find", skip any you do not want, then run "letters" again.')
        return
    for name in telecom.not_yours(state, match):
        print('\n' + name + ' is a phone company. It is written to only once you say it is yours, with the number you have with it: telecom "' + name + '"')
    if everything and made and not regions.region(state['profile']):
        print('\nYou asked for everything. A platform that gets one of these letters is asked to close your account and delete all of it. Download your data first: run "apps".')
    if not made and limit == 0:
        print('\nNothing was written: --limit 0 asks for no letters.')
        return
    if not made:
        scope = ' for this filter' if match or kind else ''
        print('\nNo new letters to write' + scope + '. Run "list" to see existing requests or "forms" for brokers without email.')
        type_hint(state, kind, match)
        forms_hint(state)
        if regions.region(state['profile']):
            print(regions.TIP)
        want = str(match or '').strip().lower()
        if want and roster.apps_avoided(state) and not regions.region(state['profile']):
            skipped_apps = [b['name'] for k, b in sorted(state['brokers'].items(), key=lambda item: item[1]['name'].lower())
                            if roster.is_app(k) and not b.get('same_as') and b.get('email') and want in b['name'].lower()]
            if skipped_apps:
                print('Skipped app-* platform' + 's' * (len(skipped_apps) != 1) + ' (app-* platforms are turned off; run "apps on" to allow named ones): '
                      + ', '.join(skipped_apps[:5]) + (' ... and ' + str(len(skipped_apps) - 5) + ' more' if len(skipped_apps) > 5 else '') + '.')
        return
    if regions.region(state['profile']):
        print('\nReview both languages and the details included before sending.')
        for request in made:
            broker = state['brokers'][request['broker']]
            if broker['mode'] == 'named':
                print('  ' + broker['instructions']['en'] + ' ' + broker['rights_url'])
    elif state['profile'].get('reply_only'):
        print('\nEach letter lists your name, lookup addresses and any location details you supplied.')
    else:
        print('\nEach letter includes your name and email address, plus any second email, locality, region and country or territory you supplied.')
    print('\nWrote ' + str(len(made)) + ' letter' + 's' * (len(made) != 1) + '. Drafts are in ' + str(storage.home() / 'outbox') + '\n')
    for request in made[:5]:
        broker = state['brokers'][request['broker']]
        print('  ' + request['ref'] + '  ' + broker['name'] + '  <' + broker['email'] + '>')
    if len(made) > 5:
        print('  ... and ' + str(len(made) - 5) + ' more.')
    if state.get('simplelogin'):
        print('\nReview the letters here, then run "send" to use SimpleLogin. Opening a draft manually bypasses your alias.\n  ' + pages.write_send_page(state))
        return
    settings = mailsettings.load()
    if settings:
        print('\nReview the letters here, then run "send" with your saved mail settings.\n  ' + pages.write_send_page(state))
        return
    print('\nSending costs nothing. Use the free mailbox you already have. Two ways:')
    print('  1. Open this page and click one button per letter, then run "sent all" (in the menu: "' + pages.MENU_SEND + '", then yes):')
    print('       ' + pages.write_send_page(state))
    print('  2. Or run "send" and let this tool send them all. ' + outbound.SMTP_HELP)
    print('\nTip: a separate free address just for this keeps their replies out of your real inbox.')


def do_forms(state: State, limit: int = 10, match: str = '', registered: bool = False, kind: str = '') -> None:
    kind = kinds.chosen(kind)
    if match and any(regions.exact(row, match.strip().lower()) for row in regions.manual(person.need_profile(state)['place'], match)):
        return do_find(state, match)
    tracker.prepare_forms(state, limit, match, registered, kind)
    waiting = [r for r in records.forms_waiting(state) if kinds.fits(r['broker'], state['brokers'][r['broker']], kind)]
    if not waiting:
        type_hint(state, kind, match)
        if regions.region(state['profile']):
            print(regions.TIP)
            return
        print('\nNo form-only brokers' + (' matching "' + match + '"' if match else '') + ' waiting. Either you did them all, or run "brokers" first.')
        want = str(match or '').strip().lower()
        if want and roster.apps_avoided(state) and not regions.region(state['profile']):
            skipped_apps = [b['name'] for k, b in sorted(state['brokers'].items(), key=lambda item: item[1]['name'].lower())
                            if roster.is_app(k) and not b.get('same_as') and not b.get('email') and addresses.form_url(b) and want in b['name'].lower()]
            if skipped_apps:
                print('Skipped app-* platform' + 's' * (len(skipped_apps) != 1) + ' (app-* platforms are turned off; run "apps on" to allow named ones): '
                      + ', '.join(skipped_apps[:5]) + (' ... and ' + str(len(skipped_apps) - 5) + ' more' if len(skipped_apps) > 5 else '') + '.')
        return
    if regions.region(state['profile']):
        print('\nOpen the local form sheets and follow the provider instructions:\n  ' + pages.write_forms_page(state))
        print('Enter private verification details only on the provider site. Run "sent REF" only after submitting each request.')
        return
    print('\n' + str(len(waiting)) + (' broker insists' if len(waiting) == 1 else ' brokers insist') + ' on their own form. Of course they do.')
    print('Open this page. It has each form and your details ready to paste:\n  ' + pages.write_forms_page(state))
    print('You press submit and you do the CAPTCHA. Then run "sent" with the references you finished (in the menu: "' + pages.MENU_SEND + '", then yes).')
    print('If a form demands a photo of your ID, close the tab and run "noid" with its reference. The request carries on without it.')
    print('If the form fails, run "formproblem REF broken". To decline other required personal details, run "formproblem REF details".')


def mail_password(profile: Profile, protocol: str) -> str:
    return mailsettings.password(profile, protocol) or prompts.read_prompt('App password for ' + profile['email'] + ' (not saved): ', secret=True)


def deliver(state: State, limit: int, allow_new: bool, *, first_refs: Iterable[str] | None = None) -> list[str]:
    """Use the configured mailbox after the caller has reviewed the exact scope."""
    profile = person.need_profile(state)
    scope: dict[str, Any] = {} if first_refs is None else {'first_refs': first_refs}
    if mailsettings.load(profile).get('transport') in cloudmail.PROVIDERS:
        return tracker.send_all(state, limit, interactive=True, first_letters=allow_new, **scope)
    if not outbound.smtp_host(profile):
        host = prompts.ask('Sending (SMTP) server (host or host:port) for ' + addresses.email_domain(profile['email'])
                           + ', from your provider\'s help pages (Enter if you do not know it)')
        if host:  # never guessed, kept for this run only
            mailsettings.endpoint(profile, 'SMTP', env={**os.environ, 'FDB_SMTP_HOST': host})
            os.environ['FDB_SMTP_HOST'] = host
    outbound.check_sign_in(profile)
    password = mail_password(profile, 'SMTP') if outbound.smtp_host(profile) else None
    if first_refs is not None and not password:
        raise errors.Oops('Your drafts are saved. Run "optout-all" again when you have your mailbox details.')
    return tracker.send_all(state, limit, password, first_letters=allow_new, **scope)


def review_all(review: dict[str, Any], preview: bool = False) -> None:
    title = laws.PLACES[review['place']][0]
    if review['place'] not in regions.PLACES:
        market = coverage.label(review['market'])
        if market != title:
            title += ' / ' + market
    print('\n' + title + ' - one-time regional opt-out')
    print('Coverage describes the market, not a match to your record. Use --preview to see sources.')
    print('First emails (' + str(len(review['letters'])) + ')')
    for item in review['letters']:
        note = ' (needs your own number)' if item['number_required'] else ' (saved draft)' if item['ref'] else ''
        if item['includes_number']:
            note = ' (saved draft with your number)'
        print('  ' + item['name'] + ' <' + item['to'] + '>' + note)
        if preview:
            print('    ' + item['proof'] + '  ' + item['evidence'])
    print('Forms you submit yourself (' + str(len(review['forms'])) + ')')
    for item in review['forms']:
        print('  ' + item['name'] + (' (already waiting)' if item['ref'] else ''))
        if preview:
            print('    ' + item['proof'] + '  ' + item['evidence'])
    for key, label in [('controls', 'Browser or phone steps you complete yourself'),
                       ('skipped', 'Skipped by you'), ('unchanged', 'Already handled or unavailable')]:
        if review[key]:
            names = [row['name'] for row in review[key]] if key == 'controls' else review[key]
            print(label + ': ' + ', '.join(names))
    if review['sellers_left_out']:
        print('Sellers of work contacts left out (' + str(len(review['sellers_left_out'])) + '): ' + ', '.join(review['sellers_left_out'])
              + '\n  To include everyone, add --everyone.')
    if len(review['letters']) > 100:
        print('Large batch. Your mailbox may have a daily limit. You can resume with "optout-all".')
    if review['letters']:
        print(tracker.LETTERS_WARNING + ' To exclude a broker, cancel and run "skip NAME" after setup.')


def do_optout_all(state: State, preview: bool = False, everyone: bool = False) -> None:
    fresh = not state.get('profile')
    if fresh:
        residence = prompts.ask('Where do you live? Enter your country, US state, Quebec or setup location (list for options)')
        if residence.lower() == 'list':
            residence = pick_place('')
        if coverage.plain(residence) in ('us', 'usa', 'unitedstates', 'unitedstatesofamerica'):
            state_code = coverage.state_code(prompts.ask('Which US state or DC?'))
            if not state_code:
                raise errors.Oops(coverage.CHECK)
            residence = 'US-' + state_code
        elif coverage.plain(residence) in ('ca', 'can', 'canada'):
            quebec = prompts.ask('Do you live in Quebec? (y/n)').lower()
            if quebec not in ('yes', 'y', 'no', 'n'):
                raise errors.Oops(coverage.CHECK)
            residence = 'quebec' if quebec.startswith('y') else 'canada_other'
        state['profile'] = coverage.choice(residence)
    profile = state['profile']
    place = profile['place']
    if place in ('eu', 'other') and not (profile.get('country') or profile.get('batch_country')):
        country = prompts.ask('Country for local coverage' + (' (needed for most brokers)' if place == 'eu' else ''))
        if country:
            code = coverage.country_names().get(coverage.plain(country))
            if not code:
                raise errors.Oops(coverage.CHECK)
            profile['batch_country'] = code
    if place == 'us_other' and not (profile.get('region') or profile.get('batch_state')):
        state_name = prompts.ask('US state for local directories (Enter for nationwide lists only)')
        if state_name:
            if not coverage.state_code(state_name):
                raise errors.Oops(coverage.CHECK)
            profile['batch_state'] = coverage.state_code(state_name)
    review = batch.plan(state, everyone)
    review_all(review, preview)
    if preview:
        print('Preview only. Nothing saved or sent.')
        return
    def nothing_new():
        return not review['letters'] and not any(not item['ref'] for item in review['forms'])
    answer = None
    if review['sellers_left_out'] and (prompts.can_ask() or not nothing_new()):  # the menu has no flags, so the choice is offered here too
        more = 'E for everyone, adding the ' + str(len(review['sellers_left_out'])) + (' seller' if len(review['sellers_left_out']) == 1 else ' sellers') + ' of work contacts'
        rest = ('Enter to leave them out' if nothing_new() else 'S to send these emails and prepare forms, D for drafts and forms only, Enter to cancel'
                if review['letters'] else 'Y to prepare the form sheets, Enter to cancel')
        answer = prompts.ask(more + ', ' + rest).lower()
        if answer in ('e', 'everyone'):
            answer, review = None, batch.plan(state, True)
            review_all(review)
    if nothing_new():
        print('No new requests or unsent first letters.')
        if not fresh:
            print('Remaining steps: ' + pages.write_forms_page(state, place not in regions.PLACES))
        return
    if review['letters']:
        answer = answer if answer is not None else prompts.ask('S to send these emails and prepare forms, D for drafts and forms only, Enter to cancel').lower()
        send = answer in ('s', 'send')
        proceed = send or answer in ('d', 'draft', 'drafts')
    else:
        send = False
        proceed = (answer if answer is not None else prompts.ask('Prepare the form sheets? (y/N)').lower()) in ('y', 'yes')
    if not proceed:
        print('Cancelled. Nothing saved or sent.')
        return
    if fresh:
        person.set_profile(state, prompts.ask('Full name'), prompts.ask('Email address'), '', '', '', place)
        state['profile'].update(profile)
    number = ''
    for item in review['letters']:
        if item['number_required']:
            prefix = '+852' if review['place'] == 'hong_kong' else '+886'
            raw = prompts.read_prompt('Your own ' + prefix + ' number for ' + item['name'] +
                                      ' only, saved in that request (Enter to skip it): ', secret=True).strip()
            if raw:
                try:
                    number = regions.own_number(review['place'], raw)
                except errors.Oops as problem:
                    print(problem)
    result = batch.prepare(state, review, number)
    if result['deferred']:
        print('Left out for now: ' + ', '.join(result['deferred']))
    print('Open for the remaining steps: ' + result['forms_page'])
    print('Submit each form yourself, then run "sent REF" for that form. No site was opened.')
    refs = result['first_refs']
    if not refs:
        print('No email to send.')
    elif send:
        print('Drafts saved before sending: ' + result['send_page'])
        done = deliver(state, len(refs), True, first_refs=set(refs))
        print('Email results: ' + ', '.join(done))
    else:
        print('Drafts saved. Nothing sent. Run "optout-all" again to send these together.\n  ' + result['send_page'])


def do_send(state: State, limit: int = 20) -> None:
    person.need_profile(state)
    queue = tracker.send_queue(state, limit)
    allow_new = not tracker.needs_letters_warning(state)
    declined_new, held_new = False, False
    if queue and not allow_new and any(item['label'] == 'request' for item in queue):
        print('\n' + tracker.LETTERS_WARNING)
        if prompts.can_ask():
            allow_new = prompts.ask('Write to them anyway? (y/N)').strip().lower() in ('y', 'yes')
            if allow_new:
                tracker.accept_letters_warning(state)
            else:
                declined_new = True
        else:
            held_new = True
    if not queue or (not allow_new and not any(item['label'] != 'request' for item in queue)):
        done = []
    else:
        done = deliver(state, limit, allow_new)
    refused = [line for line in done if tracker.REFUSED in line]
    done = [line for line in done if line not in refused]
    if refused:
        print('Not sent: ' + ', '.join(refused))
    if done:
        print('Sent: ' + ', '.join(done) + '\nThe clock is running. They hate that.')
    elif declined_new:
        print('\nNothing was sent. Look the companies up with "find", skip any you do not want, then run "send" or "letters" again.')
    elif held_new:
        print('\nNew first letters were not sent: nobody was there to answer. Run "send" at a terminal once to answer; follow-ups are sent without it.')
    elif not refused:
        print('No email to send with this limit.' if limit <= 0 else 'No email is waiting for automatic sending.')
        forms_hint(state)
    if declined_new and done:
        print('\nNew letters were not sent. Run "send" again when you are ready to write to companies that may not hold you yet.')
    if held_new and done:
        print('\nNew first letters were not sent: nobody was there to answer. Run "send" at a terminal once to answer; follow-ups still went.')
    held = tracker.held(state)
    if held:
        print('\nNot sent: ' + ', '.join(sorted(set(held.values()))) + '. ' + tracker.HELD + '\n  ' + pages.write_send_page(state))


def send_menu(state: State) -> None:
    """The menu's send step. The free way is the send page's buttons, and the menu had no way to say they were used: a
    letter sent from the page stayed a draft, nothing chased it, and the broker's reply to it was refused (issue #96)."""
    if records.unsent(state) or records.forms_waiting(state):
        question = ('Did you already send letters or submit forms yourself?' if state.get('simplelogin') else
                    'Did you send them yourself, with the buttons on your send page or forms page?')
        if prompts.ask('\n' + question + ' (y/N)').lower() in ('y', 'yes'):
            refs = prompts.ask('Which ones? Their references, with spaces between them (Enter for every letter on your send page)').split()
            print('Marked as sent: ' + (', '.join(tracker.record_sent(state, refs or ['all'])) or 'nothing') + '\nThe clock is running. They hate that.')
            return
    do_send(state)


def do_reply(state: State, ref: str | None = None, file: str | None = None) -> None:
    if ref and not file and not re.fullmatch(r'req-[0-9a-f]{8}', ref) and Path(ref).is_file():
        ref, file = None, ref  # they gave the file and left the reference to be found in it
    elif ref and not file and not ref.lower().startswith('req-'):  # a mistyped file name is not a reference: say so before they paste a reply to it
        raise errors.Oops('There is no file called ' + ref + '. Give the req-... reference, the file with the reply, or both.')
    if file:
        if not Path(file).is_file():
            raise errors.Oops('There is no file called ' + str(file) + '. Nothing was recorded.')
        text = inbound.saved_reply(Path(file))
    else:
        print('Paste the reply. Finish with a line containing only a dot.')
        text = ''.join(iter(lambda: (lambda line: '' if line.strip() == '.' else line)(sys.stdin.readline()), ''))  # type: ignore
    if not ref and not replies.find_ref(state, text) and text.strip():
        maybe = replies.maybe_refs(state, text)  # issue 115: the broker rewrote the subject line and the reference went with it
        if maybe:
            print('\nThere is no reference in it, but it names a company you wrote to. It may answer:\n' + ''.join('  ' + str(n) + '. ' + replies.about(state, key) + '\n' for n, key in enumerate(maybe, 1)))
        answer = prompts.ask('Which request is this about? Type its number, or the req-... reference' if maybe else
                             'Which request is this about (the req-... reference in the subject line; "find" with the company\'s name shows it)')
        number = prompts.menu_number(answer, len(maybe))
        ref = maybe[number - 1] if number else answer
    result = replies.read_reply(state, ref, text, sender=inbound.saved_sender(Path(file)) if file else '')
    print('\n' + result['broker'] + ': ' + result['meaning'])
    if result['answer']:
        answer = result['answer']
        if answer.get('to') and state.get('simplelogin'):
            print('\nReview your answer here, then run "send" to use SimpleLogin.\n  ' + pages.write_send_page(state))
        elif answer.get('to'):
            print('\nYour answer is written. Reply to their email with this text. It is also on your send page:\n  ' + pages.write_send_page(state) + '\n\n' + answer['body'])
        else:
            print('\nYour answer is written. Reply to their email with this text:\n\n' + answer['body'])


def do_chase(state: State) -> None:
    out = tracker.chase(state)
    if not out['reminders'] and not out['complaints']:
        print('\nNobody to chase today. Come back when they are late. They will be late.')
    print(''.join('\nReminder for ' + item['broker'] + (' placed on your forms page.\n' if item.get('form') else ' written.\n') for item in out['reminders']), end='')
    if any(item.get('to') for item in out['reminders']):
        print('\nReview your reminders here, then run "send".\n  ' + pages.write_send_page(state))
    if any(item.get('form') for item in out['reminders']):
        print('\nSubmit the form reminders from your forms page, then run "sent" with their references:\n  ' + pages.write_forms_page(state))
    for item in out['complaints']:
        print('\n' + item['broker'] + ' ' + item['why'] + '.\nComplain to ' + item['regulator'] + '. ' + item['how'] + '\nInclude: ' + item['include'])


def do_inbox(state: State) -> None:
    missing = []
    if mailsettings.load(person.need_profile(state)).get('transport') in cloudmail.PROVIDERS:
        found = inbound.inbox(state, missing=missing, interactive=True)
    else:
        inbound.imap_host(state['profile'])
        found = inbound.inbox(state, mail_password(state['profile'], 'IMAP'), missing=missing)
    print('\n\n'.join(item['broker'] + ': ' + item['meaning'] for item in found) or 'No new replies.')
    if state.get('to_read'):
        print('\nSet aside by an earlier run, for you to read in your mailbox:\n' + '\n'.join(state.pop('to_read')))
    if missing:
        print('\n' + inbound.MISSING_FOLDERS + ', '.join(missing))
    if any(item['answer'] and item['answer'].get('to', True) for item in found):
        print('\nReview your answers here, then run "send".\n  ' + pages.write_send_page(state))


def do_telecom(state: State, text: str = '', phone: str | None = None, drop: bool = False) -> None:
    """Your phone company: say which one is yours, and see the steps only you can do in your own account."""
    person.need_profile(state)
    if not any(telecom.is_tel(key) for key in state['brokers']):
        print('\nGetting the list first...')
        roster.load_brokers(state)
    if str(text or '').strip():
        key = telecom.one(state, text)
        name = state['brokers'][key]['name']
        if drop:
            telecom.choose(state, key, drop=True)
            print('\n' + name + ' is not yours now: nothing new is written to it. A letter already sent carries on.')
            return
        if phone is None and not (state.get('telecom') or {}).get(key, {}).get('phone'):
            phone = prompts.ask('The phone number you have with ' + name + ', so it can find your account (Enter to leave it out)')
        telecom.choose(state, key, phone)
        tracker.redraft(state)  # a letter not sent yet takes the number too
        request = tracker.telecom_letter(state, key)
        print('\n' + name + ' is yours.')
        if request is None:
            print('Nothing was written to it.')
        elif request['sent_at']:
            print('Already asked: ' + request['ref'] + ' (' + tracker.request_states(state)[request['ref']] + ').')
        elif records.form_waiting(request):
            print('It publishes no privacy email, so its own form is the way in. Open this page:\n  ' + pages.write_forms_page(state))
            print('Use its "Fill with my details" button on their form, check every box, do the CAPTCHA and submit it yourself. Then run "sent ' + request['ref'] + '".')
        else:
            print('Letter ' + request['ref'] + ' is written to ' + state['brokers'][key]['email'] + '. It keeps your account and service, and stops the selling, sharing and marketing.')
            print('Run "send" to send it from your own mailbox, or open this page:\n  ' + pages.write_send_page(state))
    out = telecom.listing(state)
    print('\nPhone companies for where you live. One is written to only once you say it is yours: telecom NAME')
    for row in out['carriers']:
        print('  ' + row['name'] + (' (also ' + ', '.join(row['covers']) + ')' if row['covers'] else '') + ('   [yours]' if row['yours'] else ''))
    for row in [row for row in out['carriers'] if row['yours'] and row['steps']]:
        print('\nOnly you can do these for ' + row['name'] + ', in your own account or from your own phone:')
        for step in row['steps']:
            print('  - ' + step['do'] + '\n    ' + step['where'])
    if out['not_on_the_list_yet']:
        print('\nNot on the list yet: ' + '; '.join(x['name'] + ' (' + x['why'] + ')' for x in out['not_on_the_list_yet']) + '.')
        print('Know its privacy page? Open an issue with the link.')


def do_more(state: State) -> None:
    print('\n' + ('\n\n'.join(person.more(state)) or 'Nothing checked for where you live yet. The letters are still yours to send.'))


PYPI = 'https://pypi.org/pypi/fuck-data-brokers/json'


def how_installed(package: str | Path | None = None, prefix: str | Path | None = None) -> tuple[str, str]:
    """How this copy got here: (way, the line that gets the newest). A release's number is set only when PyPI's copy is
    built, so a copy run from the repository's own files says 1.0.0 whatever its age, and cannot tell how old it is."""
    package, prefix = Path(package or Path(__file__).resolve().parent), Path(prefix or sys.prefix)
    top = package.parent.parent
    if package.parent.name == 'src' and (top / 'fuck_data_brokers.py').is_file():
        if 'Cellar' in package.parts:  # Homebrew installs the launcher and src from PyPI's source copy
            return 'homebrew', 'brew upgrade fuck-data-brokers'
        return ('git', 'git -C "' + str(top) + '" pull') if (top / '.git').exists() else ('download', 'pip install fuck-data-brokers')
    parts = {part.lower() for part in prefix.parts}
    if 'pipx' in parts:
        return 'pipx', 'pipx upgrade fuck-data-brokers'
    if 'archive-v0' in parts:  # uvx keeps the copy it ran in its cache
        return 'uvx', 'uvx fuck-data-brokers@latest'
    if {'uv', 'tools'} <= parts:
        return 'uv', 'uv tool upgrade fuck-data-brokers'
    return 'pip', 'pip install -U fuck-data-brokers'


def version_line() -> str:
    return 'fuck_data_brokers ' + VERSION + (' (an undated copy from the repository)' if how_installed()[0] in ('download', 'git') else '')


def newer(installed: str, latest: str) -> bool:
    """True when PyPI's newest release, `latest`, comes after `installed`, the version running here. Both look like
    1.0.0 or 1.0.0.post202612081119: a list update is a post-release stamped with the minute it was built."""
    def rank(version):  # 1.0.0 < 1.0.0.post202612081119 < 1.0.1, the order publish.yml numbers releases in
        release, _, post = version.partition('.post')
        numbers = [int(part) for part in release.split('.')]
        while numbers and numbers[-1] == 0:  # 1.0 and 1.0.0 are the same release
            numbers.pop()
        return numbers, int(post) if post else -1
    try:  # a copy AHEAD of PyPI's answer (its JSON can lag a minute behind a release pip already installed) is not told to go back
        return rank(latest) > rank(installed)
    except ValueError:  # a kind of number this project never publishes: any difference is worth mentioning
        return latest != installed


def do_update(state: State | None = None) -> None:
    """Which version this is, whether PyPI has a newer one, and the one line that gets it. It only looks: the person's
    own installer fetches and checks the new copy, and the tool never changes its own files (issue #101)."""
    way, line = how_installed()
    data = os.environ.get('FDB_HOME') or str(Path.home() / '.fuck_data_brokers')
    if way == 'download':
        print('This copy came from a download of the repository. Those copies do not record when they were made, so this one\n'
              'cannot tell whether a newer one is out. Install it once with pip, and "update" can tell you from then on:\n    ' + line +
              '\nYour details, letters and replies stay where they are, in ' + data + '.')
        return
    if way == 'git':
        print('This copy is a clone of the repository. The newest version is one pull away:\n    ' + line)
        return
    asked = urllib.request.Request(PYPI, headers={'User-Agent': 'fuck_data_brokers/' + VERSION + ' (checks for a newer version)', 'Accept': 'application/json'})
    try:
        with urllib.request.urlopen(asked, timeout=15) as answer:  # nosec B310
            latest = str(json.loads(answer.read(32 * 1024 * 1024))['info']['version'])
            if not re.fullmatch(r'[0-9A-Za-z.+!-]{1,60}', latest):
                raise ValueError('its answer was not a version number')
    except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException) as problem:
        raise errors.Oops('Could not ask PyPI for the newest version (' + str(problem) + '). Nothing was changed.') from problem
    if not newer(VERSION, latest):
        print('This is version ' + VERSION + ', the newest on PyPI.')
        return
    print('This is version ' + VERSION + '. PyPI has a newer one, ' + latest + '. Get it with:\n    ' + line +
          ('\nHomebrew\'s copy follows PyPI once a day, so it can be up to a day behind.' if way == 'homebrew' else '') +
          '\nYour details, letters and replies stay where they are, in ' + data + '.')


PWNED_RANGE = 'https://api.pwnedpasswords.com/range/'


def times_leaked(password: str) -> int:
    """How many times Have I Been Pwned has seen this exact password in leaks. Only the first five characters of its
    SHA-1 fingerprint leave this computer. The service answers with every fingerprint that starts with them, padded
    with dummies so even the answer's size says nothing, and the match is made here."""
    fingerprint = hashlib.sha1(password.encode('utf-8')).hexdigest().upper()  # nosec B324: the service's lookup format, not a password store
    asked = urllib.request.Request(PWNED_RANGE + fingerprint[:5], headers={'User-Agent': 'fuck_data_brokers/' + VERSION + ' (password leak check)', 'Add-Padding': 'true'})
    try:
        with urllib.request.urlopen(asked, timeout=15) as answer:  # nosec B310
            lines = [line.strip() for line in answer.read(4 * 1024 * 1024).decode('ascii').splitlines() if line.strip()]
    except (OSError, ValueError, http.client.HTTPException) as problem:
        raise errors.Oops('Could not ask Have I Been Pwned (' + str(problem) + '). At most the first five characters of the fingerprint went out.')
    if not lines or not all(re.fullmatch(r'[0-9A-F]{35}:[0-9]+', line) for line in lines):  # a captive portal's page is not "never leaked"
        raise errors.Oops('Have I Been Pwned answered with something that is not its list of fingerprints. Nothing was decided; try again later.')
    return next((int(line[36:]) for line in lines if line[:35] == fingerprint[5:]), 0)  # padding lines count 0


def verdict(count: int) -> str:
    """What to tell the person once the count is in."""
    if count:
        return 'Leaked. This exact password shows up ' + format(count, ',') + ' times in known breaches. Change it everywhere you use it.'
    return 'Not in any known leak. That means nobody has leaked it yet, not that it is a good password.'


def do_password(state: State | None = None) -> None:
    """Asks for a password without showing it, checks it, and forgets it. It is never kept or written anywhere, and
    MCP has no tool for it: an AI that drives this tool would read the password."""
    print('Check whether a password of yours is in a known leak. It is not shown, not kept, and never leaves this computer:\n'
          'only the first five characters of its SHA-1 fingerprint go to Have I Been Pwned.')
    password = prompts.read_prompt('Password (Enter to skip): ', secret=True)
    if not password:
        print('Nothing checked.')
        return
    print(verdict(times_leaked(password)))


def attempt(action: Callable[[], Any], gap: str = '') -> int:
    try:
        return action() and 0 or 0  # whatever a command returns, working is 0
    except errors.Oops as problem:
        print(gap + str(problem))
    except (EOFError, KeyboardInterrupt):
        print('\nStopped. Nothing was lost.')
        return 130
    except (OSError, smtplib.SMTPException) as problem:
        print(gap + outbound.explain(problem))
    return 1


def do_update_list(args: argparse.Namespace) -> int:
    try:
        files = dict(item.split('=', 1) for item in args.files)
        if any(key not in [source['key'] for source in registry.SOURCES] for key in files) or any('=' not in item for item in args.files):
            raise errors.Oops('Use --from KEY=FILE with one of: ' + ', '.join(source['key'] for source in registry.SOURCES))
        report = registry.write_list(args.file, files)
    except (errors.Oops, ValueError) as problem:
        print(str(problem))
        return 1
    print(''.join(label + name + '\n' for label, key in (('new:  ', 'new'), ('gone: ', 'gone'), ('problem: ', 'problems')) for name in report[key]) + report['line'])
    return 0


def type_hint(state: State, kind: str, match: str | None) -> None:
    """Why a type can come back empty: some companies are only written to once you name them or switch them on."""
    if kind == 'work-contacts' and not state.get('business'):
        print('Some companies that sell work contacts are written to only after "business on".')
    elif kind == 'platform' and not match:
        print('Platforms are written to one at a time. Name one with --match.')
    elif kind == 'phone-company':
        print('Phone companies have their own command: telecom.')


def do_types(state: State) -> None:
    """What is on your list, by type and by way in."""
    if not state['brokers']:
        return print('You have no broker list yet. Run "brokers" to download it.')
    total = kinds.count(regions.available(state))
    show = lambda names, counts: ''.join('  ' + str(counts[name]).rjust(5) + '  ' + name.ljust(16) + names[name] + '\n' for name in names if counts[name])
    print('What the companies on your list do:\n' + show(kinds.TYPES, total['types'])
          + '\nHow they take an opt-out (one company can take more than one):\n' + show(kinds.OPTOUTS, total['optout'])
          + '\nSee one group: find --type people-search, or find --optout listing. Write to one group: letters --type people-search.')


def do_find(state: State, text: str, registered: bool = False, kind: str = '', way: str = '') -> None:
    found = roster.find_brokers(state, text, registered=registered, kind=kind, way=way)
    shown = tracker.request_states(state)
    # Self-service links never receive saved identity details.
    lang = 'zh-Hans' if (state.get('profile') or {}).get('place') == 'china' else 'zh-Hant'

    def guidance(b):
        note = b['instructions']
        return ('      ' + regions.action(b) + '\n      ' + note['en'] + ' ' + note[lang] + '\n'
                '      Coverage: ' + b['evidence'] + ' (checked ' + b['checked'] + ')\n'
                '      Request: ' + b['rights_url'] + '\n'
                + ('      Instructions: ' + b['contact_source'] + '\n' if b['rights_url'] != b['contact_source'] else ''))

    def label(b):
        return b['name'] + (' (' + b['alias'] + ')' if b.get('alias') else '')

    # Issue 115: each letter's reference under its company, for a reply whose subject line lost it.
    print(''.join('  ' + label(broker) + '  <' + (broker['email'] or 'no email, form only') + '>  ' + broker['status'] + ('  (registered)' if broker['registered'] else '') + '  [' + '; '.join(filter(None, (broker['type'], ', '.join(broker['optout'])))) + ']\n'
                  + (guidance(broker) if broker.get('evidence') else '')
                  + ''.join('      ' + '  '.join(part for part in (r['ref'], 'sent ' + r['sent'] if r['sent'] else '', shown[r['ref']], 'their number ' + r['theirs'] if r['theirs'] else '') if part) + '\n' for r in broker['requests'])
                  for broker in found['brokers'])
          + str(found['matching']) + (' broker matches.' if found['matching'] == 1 else ' brokers match.') + (' Showing the first 50.' if found['matching'] > 50 else ''))
    if found.get('self_service'):
        print('\nSelf-service only. No drafts, automatic submissions or follow-ups.')
        for row in found['self_service']:
            print('  ' + label(row) + '\n' + guidance(row), end='')


def do_list(state: State, text: str = '', page: int = 1, hide: bool = False, theirs: list[str] | None = None, html: bool = False) -> None:
    """Every request on one line, with the broker's own number for it (issue 115)."""
    if html:
        return print('Written: ' + pages.write_status_page(state, hide))
    if theirs:
        request = tracker.set_their_ref(state, theirs[0], theirs[1])
        return print('Noted: ' + request['ref'] + ' is ' + request['their_ref'] + ' to them.')
    shown = tracker.listing(state, text, page, hide)
    if not shown['rows']:
        return print('No requests' + (' to a company whose name contains "' + text + '"' if text else ' yet. Run "letters" to write the first ones') + '.')
    head = {'ref': 'reference', 'sent': 'sent', 'state': 'where it stands', 'theirs': 'their number', 'company': 'company', 'shared': ''}
    rows = [head] + [dict(row, sent=row['sent'] or 'not sent') for row in shown['rows']]
    width = {key: max(len(row[key]) for row in rows) for key in ('ref', 'sent', 'state', 'theirs')}
    print(''.join('  ' + '  '.join(row[key].ljust(width[key]) for key in width) + '  ' + row['company'] + ('  ' + row['shared'] if row['shared'] else '') + '\n' for row in rows)
          + str(shown['requests']) + (' request.' if shown['requests'] == 1 else ' requests.') + (' Page ' + str(shown['page']) + ' of ' + str(shown['pages']) + '.' if shown['pages'] > 1 else '')
          + (' Next: list --page ' + str(shown['page'] + 1) + '.' if shown['page'] < shown['pages'] else '')
          + ('' if hide else ' Their number shows once a reply gives one; "list --theirs REF NUMBER" notes one by hand.'))


def do_skip(state: State, text: str, undo: bool) -> None:
    done = roster.skip_brokers(state, text, undo)
    if 'set_aside' in done:
        return print('Set aside, not sent: ' + (', '.join(done['set_aside']) or 'nothing was waiting to go for that request') + '.')
    names = done['brokers']
    if not names:  # a misspelled name would otherwise pass for a company that is never written to
        raise errors.Oops('No broker on your list has "' + text.strip() + '" in its name, so nothing was changed. "find" shows the names.')
    print(('No longer skipping ' if undo else 'Skipping ') + str(len(names)) + ' broker' + 's' * (len(names) != 1) + (': ' + ', '.join(names[:8]) + (' ...' if len(names) > 8 else '')))


def do_fix(state: State, text: str, email: str | None, page: str | None, undo: bool) -> None:
    done = roster.fix_broker(state, text, email, page, undo)
    if not done['fixed']:
        return print(done['broker'] + ': your correction is dropped. The list\'s own value comes back the next time the list is read.')
    print(done['broker'] + ': ' + ', '.join(('email ' if field == 'email' else 'request page ') + value for field, value in done['fixed'].items()) + '. Kept every time the list is read.'
          + (' Ready to go to the new address: ' + ', '.join(done['readdressed']) + '. Run "send", or use your send page.' if done['readdressed'] else ''))


def do_business(state: State, switch: str | None = None) -> None:
    """Turn letters to work-contact sellers on or off. From the menu (no switch given) it explains and asks."""
    if switch is None:
        now = roster.business(state)
        print('\n' + now['what'] + '\n\nRight now they are ' + ('written to.' if now['written_to'] else 'not written to.'))
        switch = {'y': 'on', 'n': 'off'}.get(prompts.ask('Write to them? (y/n, Enter to leave it as it is)').lower()[:1], '')
    done = roster.business(state, {'on': True, 'off': False}.get(switch))
    print(str(done['companies']) + ' companies on your list sell work contacts. They are ' + ('written to: the next "letters" or "auto" includes them.' if done['written_to'] else 'not written to.')
          + ('' if switch else ' Run "business on" or "business off" to change it.'))


def do_registered(state: State, switch: str | None = None) -> None:
    """Write to every broker, or only to those on a government registry. From the menu (no switch given) it explains and asks."""
    if switch is None:
        now = roster.registered(state)
        print('\n' + now['what'] + '\n\nRight now you write to ' + ('registered brokers only.' if now['registered_only'] else 'all of them.'))
        switch = {'y': 'on', 'n': 'off'}.get(prompts.ask('Write only to registered brokers? (y/n, Enter to leave it as it is)').lower()[:1], '')
    done = roster.registered(state, {'on': True, 'off': False}.get(switch))
    print((str(done['registered']) + ' of the ' + str(done['brokers']) + ' companies on your list are on a government registry.' if done['brokers']
           else 'You have no broker list yet. Run "brokers" to download it.') + ' You write to '
          + ('registered brokers only. Name any other one in full to write to it too.' if done['registered_only'] else 'all of them.')
          + ('' if switch else ' Run "registered on" or "registered off" to change it.'))
    if done['removed_drafts']:
        print('Threw away ' + str(done['removed_drafts']) + ' unsent request' + 's' * (done['removed_drafts'] != 1) + ' to brokers on no registry. Anything already sent carries on.')


def do_apps(state: State, text: str = '', off: bool = False, on: bool = False) -> None:
    """View social media, shops and big tech (app-*) pages, or turn avoiding all app-* emails and forms on or off."""
    if off and on:
        raise errors.Oops('Choose either --off or --on, not both.')
    raw = str(text or '').strip()
    if (off or on) and raw:
        raise errors.Oops('Use "apps --off" or "apps --on" by itself to change the setting, or "apps TEXT" to search platforms.')
    if not off and not on and raw.lower() in ('off', 'on'):
        off, on, raw = raw.lower() == 'off', raw.lower() == 'on', ''
    if off or on:
        done = roster.app_policy(state, True if off else False)
        if done['avoid_apps']:
            counts = (' (' + str(done['platforms']) + ' platforms, ' + str(done['with_email']) + ' with email)' if done['platforms'] else '')
            print('\nApp platforms (app-*): OFF — avoiding all app-* entries' + counts + '.')
            print('No new letters or forms will be written to any app-* platform, even with --match. Requests already sent carry on.')
            if done['removed_drafts']:
                print('Removed ' + str(done['removed_drafts']) + ' unsent app-* draft' + 's' * (done['removed_drafts'] != 1) + '.')
            print('Run "apps on" (or "apps --on") to allow named app-* platforms again.')
        else:
            print('\nApp platforms (app-*): ON only when named with --match.')
            print('Plain "letters", "forms" and "auto" still skip them. Run "apps off" (or "apps --off") to avoid all app-* platforms completely.')
        return
    if roster.apps_avoided(state):
        print('\nApp platforms (app-*): OFF — avoiding new app-* letters and forms. Run "apps on" to allow named ones.')
    else:
        print('\nApp platforms (app-*): ON only when named with --match. Run "apps off" to avoid all app-* entries.')
    prompts.show(roster.apps(state, raw))


def apps_menu(state: State) -> None:
    """Show the platforms' own pages first, then offer the switch below them."""
    prompts.show(roster.apps(state))
    now = roster.app_policy(state)
    counts = (' (' + str(now['platforms']) + ' platforms, ' + str(now['with_email']) + ' with email)' if now['platforms'] else '')
    print('\n' + now['what'])
    if now['avoid_apps']:
        print('\nRight now: avoiding all app-* platforms' + counts + ' (no new app-* letters or forms; requests already sent carry on).')
    else:
        print('\nRight now: app-* platforms' + counts + ' are written to only when named with --match.')
    choice = {'y': 'on', 'n': 'off'}.get(prompts.ask('Allow writing to app-* platforms when named with --match? (y/n, Enter to leave it as it is)').strip().lower()[:1], '')
    if choice:
        do_apps(state, off=choice == 'off', on=choice == 'on')


def do_noid(state: State, ref: str) -> None:
    result = tracker.form_demands_id(state, ref)
    print('\n' + result['broker'] + ': ' + result['meaning'])
    if result.get('answer'):
        print('\nYour answer is written and on your send page:\n  ' + pages.write_send_page(state) + '\n\n' + result['answer']['body'])


def do_form_problem(state: State, ref: str | None = None, reason: str | None = None) -> None:
    ref = ref if ref is not None else prompts.ask('Request reference (req-...)')
    if reason is None:
        reason = prompts.ask('Type broken for a failed form or verification link, details to decline extra information, or retry to resume').lower()
    result = tracker.form_problem(state, ref, reason)
    if result['answer']:
        print('\nA follow-up is ready for review. Nothing has been sent. Use "send" to send queued mail.')
        print(pages.write_send_page(state))
    elif reason == 'retry':
        print('\nThe request is open again.')
        if records.form_waiting(state['requests'][result['ref']]):
            print(pages.write_forms_page(state))
    else:
        print('\n' + result['meaning'])


def do_checkform(state: State, ref: str, url: str = '') -> None:
    found = formcheck.form_check(state, ref, url)
    print('\n' + found['broker'] + ': ' + found['url'] + '\n' + found['meaning'])
    for field in found['fields']:
        if field['required'] != 'no' or field['asks'] not in ('', *formcheck.LETTER_GIVES):
            mark = {'yes': 'marked required', 'sometimes': 'conditional', 'no': 'not marked required'}[field['required']]
            print('  ' + mark.ljust(19) + '  ' + field['label'] + ('  (' + field['asks'] + ')' if field['asks'] else ''))


def do_auto(state: State, limit: int, send: bool, read: bool) -> None:
    done = tracker.routine(state, limit, send, read)
    for label, value, page in [('Brokers new to the list: ', done['new_brokers'], None), ('Letters written:         ', done['letters_written'], None), ('Reminders written:       ', done['reminders_written'], None),
                               ('Sent:                    ', sum('(bounced' not in s and tracker.REFUSED not in s for s in done['sent']), None), ('Waiting for you to send: ', done['waiting_to_send'], 'send_page'), ('Forms waiting for you:   ', done['forms_waiting'], 'forms_page')]:
        print(label + str(value) + ('   ' + done[page] if page and value else ''))
    print(''.join('Not sent: ' + line + '\n' for line in done['sent'] if tracker.REFUSED in line), end='')
    if done['complaints_ready']:
        print('Brokers to complain about: ' + str(done['complaints_ready']) + '   run "chase" to see where')
    print('\n'.join(done['notes']), end='\n' if done['notes'] else '')
    if done.get('replies'):
        print('\n' + '\n\n'.join(item['broker'] + ': ' + item['meaning'] for item in done['replies']))
