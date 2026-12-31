"""The broker list: official registries, reviewed reports and platforms, merged into one entry per company."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import urllib.error
import urllib.request
from pathlib import Path
from collections.abc import Callable, Iterable
from typing import Any

from . import VERSION, addresses, clock, errors, laws, storage
from .shapes import Broker


REGISTRY_URL = 'https://cppa.ca.gov/data_broker_registry/registry.csv'


def rows_of(text: str) -> tuple[list[list[str]], Callable[[Callable[[str], object]], int]]:
    """Split a registry CSV into its rows and a way to find a column by its heading."""
    rows = list(csv.reader(io.StringIO(text.lstrip('\ufeff'))))
    if not rows:
        raise errors.Oops('The registry file is empty.')
    header = [' '.join(h.lower().split()) for h in rows[0]]

    def column(test):
        for index, title in enumerate(header):
            if test(title):
                return index
        raise errors.Oops('The registry changed its columns. Nothing was imported.')

    return rows[1:], column


def cell(row: list[str], index: int) -> str:
    return row[index].strip() if index < len(row) else ''


def reader(prefix: str, source: str, good: Callable[[str], object], columns: Iterable[Callable[[str], object]], rights_of: Callable[[str, str], str]) -> Callable[[str], dict[str, Broker]]:
    """One reader for every registry. Nothing is invented: a row without a proper number and a name is skipped.
    `columns` finds the number, name, email, website and rights headings, in that order."""
    def read(text):
        rows, column = rows_of(text)
        at, brokers = [column(test) for test in columns], {}
        for row in rows:
            number, name, mail, site, rights = (cell(row, index) for index in at)
            site, rights = (addresses.printable(page).strip() for page in (site, rights))  # shown and opened: kept without what cannot be seen
            if good(number) and name.split():
                brokers[prefix + number.lower()] = {'name': ' '.join(addresses.printable(name).split())[:200], 'email': addresses.clean_email(mail), 'website': site[:300], 'rights_url': rights_of(rights, site[:300]), 'source': source}
        return brokers
    return read


def page_or_site(rights: str, site: str) -> str:
    return rights[:300] if addresses.web_address(rights[:300]) else site


read_registry = reader('ca-', 'california registry', str.isdigit, [lambda h: h.startswith('broker id'), lambda h: h.startswith('data broker name'), lambda h: 'primary contact email' in h,
                       lambda h: h.startswith('data broker primary website') and 'exercise' not in h, lambda h: 'how consumers can exercise' in h], lambda rights, site: rights.split()[0][:300] if rights else '')
read_oregon = reader('or-', 'oregon registry', re.compile(r'[A-Za-z]+-\d+').fullmatch, ['license no.'.__eq__, 'facility name'.__eq__, 'opt out email'.__eq__, 'opt out website'.__eq__, 'opt out other methods'.__eq__], page_or_site)
read_texas = reader('tx-', 'texas registry', str.isdigit, ['registration number'.__eq__, 'full legal name'.__eq__, 'data broker email address'.__eq__, 'website'.__eq__, 'consumer rights link'.__eq__], page_or_site)


# Every place the list comes from. Each is an official public registry: a company is on this list because a
# government record says it is a data broker, never because a program guessed. Earlier sources win when the same
# company is registered in more than one place. To add a registry, add a reader above and one line here.
#
# "url" is set only where the registry's website allows programs to fetch the file. Oregon's website asks
# programs not to fetch from it, and Texas offers its list only as a download from a web page, so a person
# downloads those two from the official page and runs:  update-list --from or=file.csv --from tx=file.csv
SOURCES = [
    {'key': 'ca', 'name': 'California Privacy Protection Agency data broker registry', 'page': 'https://cppa.ca.gov/data_broker_registry/', 'url': REGISTRY_URL, 'read': read_registry, 'least': 100},
    {'key': 'or', 'name': 'Oregon Division of Financial Regulation data broker registry', 'page': 'https://dfr.oregon.gov/business/licensing/data-broker-registry', 'url': '', 'read': read_oregon, 'least': 50},
    {'key': 'tx', 'name': 'Texas Secretary of State data broker registry', 'page': 'https://texas-sos.appianportalsgov.com/data-broker-registry', 'url': '', 'read': read_texas, 'least': 50},
]
REGISTRY_CREDIT = ('Official registries: ' + '; '.join(source['name'] for source in SOURCES) + '.\n'
                   'Additional sources: reviewed international broker reports and platforms checked against their own pages.')
BUNDLED_LIST = storage.DATA / 'brokers.json'
MORE_LIST, APPS_LIST, TEL_LIST = storage.DATA / 'more_brokers.json', storage.DATA / 'platforms.json', storage.DATA / 'telecom.json'
# A phone company serves one country, so nobody living elsewhere writes to it.
COUNTRY_PLACES = {'us': laws.US_PLACES, 'ca': ('quebec', 'canada_other')}


def shipped() -> str:
    """A fingerprint of the lists that came with this copy of the tool. An update, or a newer list pulled, changes it."""
    return hashlib.sha256(b'\0'.join(file.read_bytes() if file.exists() else b'' for file in (BUNDLED_LIST, MORE_LIST, APPS_LIST, TEL_LIST))).hexdigest()[:16]


def name_key(name: object) -> str:
    """A company name boiled down, so "Acme Data, Inc." and "ACME DATA LLC" are seen as the same company."""
    text = re.sub(r'\bd/?b/?a\b.*$', '', str(name).lower())
    text = re.sub(r'[^a-z0-9 ]', ' ', text)
    text = re.sub(r'\b(?:inc|incorporated|llc|corp|corporation|co|company|ltd|limited|lp|llp|plc|gmbh|bv|the)\b', ' ', text)
    return ' '.join(text.split())


# The legal forms name_key drops, by the kind of company each makes: "Atlas Data, Inc." and "Atlas Data GmbH" boil down
# alike, and are two companies in two countries.
LEGAL_FORMS = {'inc': 'us', 'incorporated': 'us', 'llc': 'us', 'corp': 'us', 'corporation': 'us', 'co': 'us', 'company': 'us', 'lp': 'us', 'llp': 'us',
               'ltd': 'uk', 'limited': 'uk', 'plc': 'uk', 'gmbh': 'de', 'bv': 'nl'}
# Domains many companies share, so naming the same one says nothing about being one company.
SHARED_DOMAINS = {'gmail.com', 'outlook.com', 'hotmail.com', 'yahoo.com', 'onetrust.com'}


def legal_forms(name: object) -> set[str]:
    """The kinds of company a name's legal form says it is, if it says: {'us'} for "Atlas Data, Inc.", {'de'} for "Atlas Data GmbH"."""
    text = re.sub(r'[^a-z0-9 ]', ' ', re.sub(r'\bd/?b/?a\b.*$', '', str(name).lower()))
    return {LEGAL_FORMS[word] for word in text.split() if word in LEGAL_FORMS}


def domains(entry: Broker) -> set[str]:
    """The domains an entry names in its address, website and rights page, each as the name a company registers:
    privacy.atlas.example.com and atlas.example.com are both example.com's, and shop.example.co.uk is example.co.uk."""
    out = set()
    for value in (entry.get('email'), entry.get('website'), entry.get('rights_url')):
        for part in re.split(r'[;,\s]+', str(value or '').lower()):
            labels = [label for label in (part.rpartition('@')[2] if '@' in part else re.sub(r'^[a-z]+://', '', part).split('/')[0]).split('.') if label]
            size = 3 if len(labels) >= 3 and len(labels[-1]) == 2 and labels[-2] in ('co', 'com', 'org', 'net', 'ac', 'gov') else 2
            if len(labels) >= size:
                out.add('.'.join(labels[-size:]))
    return out - SHARED_DOMAINS


def one_company(first: Broker, other: Broker) -> bool:
    """Whether `other`, whose name boils down like `first`'s, is the same company: then it gets no letter of its own, and
    `first`'s letter may go to the address `other` lists. A wrong yes sends one company's letter, with the person's name
    and lookup details, to another company's mailbox (issue 112). A wrong no sends one company two letters, each to an
    address it registered itself. On the lists today, 19 entries share a name with an earlier one and no domain: a
    parent's address, a privacy-request service's, an older domain."""
    # Kept apart only when the legal forms say two countries' companies and no domain joins them: a shared domain alone
    # would split all 19, and their letters already reach the right company.
    a, b = legal_forms(first['name']), legal_forms(other['name'])
    return not a or not b or bool(a & b) or bool(domains(first) & domains(other))


def fetch(url: str, known: dict[str, Any] | None = None) -> tuple[str | None, dict[str, Any] | None]:
    """Download a registry politely: say who is asking, and tell the server what we already have so an
    unchanged file costs it nothing. Returns (None, known) when the file has not changed."""
    headers = {'Accept': 'text/csv,*/*', 'User-Agent': 'fuck_data_brokers/' + VERSION + ' (public registry list updater)'}
    for field, header in (('etag', 'If-None-Match'), ('last_modified', 'If-Modified-Since')):
        if known and known.get(field):
            headers[header] = known[field]
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as response:  # nosec B310
            text = response.read(16 * 1024 * 1024).decode('utf-8', 'replace')
            return text, {'etag': response.headers.get('ETag') or '', 'last_modified': response.headers.get('Last-Modified') or ''}
    except urllib.error.HTTPError as problem:
        if problem.code == 304:
            return None, known
        raise


def read_more(problems: list[str] | None = None) -> dict[str, Broker]:
    """Companies on no registry. A reported broker needs a name, a way to reach it, and evidence. A platform (its key
    starts with "app-") is a company you may hold an account with; what is listed was read on its own pages, linked as evidence. One that holds people of one place says so in "only"; nobody living elsewhere writes to it.
    A phone company (its key starts with "tel-") says which country it serves in "country", which sets "only".
    One that sells the contact details of people at work says so with "business": nobody writes to it unless they turn that on (issue #94).
    An entry that is left out is named in `problems`, when one is given, so a bad line in the list is seen instead of vanishing silently."""
    brokers = {}
    for file, group, prefix, source in ((MORE_LIST, 'brokers', 'more-', 'reported, with evidence'), (APPS_LIST, 'platforms', 'app-', 'platform, read on its own pages'),
                                        (TEL_LIST, 'carriers', 'tel-', 'phone company, read on its own pages')):
        for entry in json.loads(file.read_text(encoding='utf-8')).get(group, []) if file.exists() else []:
            name, email = ' '.join(addresses.printable(entry.get('name', '')).split()), addresses.clean_email(entry.get('email'))
            if name_key(name) and (email or addresses.web_address(entry.get('rights_url')) or addresses.web_address(entry.get('website'))) and addresses.web_address(entry.get('evidence')):
                key = prefix + name_key(name).replace(' ', '-')
                brokers[key] = {'name': name[:200], 'email': email, 'website': str(entry.get('website') or '')[:300], 'rights_url': str(entry.get('rights_url') or '')[:300], 'source': source,
                                **{k: addresses.web_address(entry.get(k)) for k in ('delete_url', 'export_url') if addresses.web_address(entry.get(k))}, **({'only': sorted(set(entry.get('only') or COUNTRY_PLACES[entry['country']]) & set(laws.PLACES))} if entry.get('only') or entry.get('country') in COUNTRY_PLACES else {}), **({'business': True} if entry.get('business') is True else {})}
                # Some published email routes specify the wording to use in the subject (issue 24).
                if group in ('brokers', 'carriers') and email and entry.get('request_subject'):
                    brokers[key]['request_subject'] = ' '.join(addresses.printable(entry['request_subject']).split())[:150]
                if group == 'brokers' and entry.get('language') == 'de':
                    brokers[key]['language'] = 'de'
            elif problems is not None:
                if not name_key(name):
                    reason = 'it has no name'
                elif not (email or addresses.web_address(entry.get('rights_url')) or addresses.web_address(entry.get('website'))):
                    reason = 'it has no way to reach it (no email, rights_url or website)'
                else:
                    reason = 'its evidence is not a web address'
                problems.append(source + ': left out ' + (name or 'an unnamed entry') + ' because ' + reason)
    return brokers


def gather(old: dict[str, Any] | None = None, fetcher: Callable[..., tuple[str | None, dict[str, Any] | None]] | None = None, conditional: bool = True, files: dict[str, str | Path] | None = None) -> tuple[dict[str, Any], list[str]]:
    """Build the list from every source. A source that fails, or comes back nearly empty, keeps what it had
    last time, so one broken registry never empties the list. `files` gives a downloaded file for a source
    that is refreshed by hand. Returns the list and what went wrong."""
    old, fetcher, files = old or {}, fetcher or fetch, files or {}
    old_brokers, old_sources = old.get('brokers') or {}, old.get('sources') or {}
    brokers, sources, problems = {}, {}, []
    for source in SOURCES:
        key = source['key']
        kept = {k: dict(v) for k, v in old_brokers.items() if k.startswith(key + '-')}
        known = old_sources.get(key) or {}
        seen, captured = known, known.get('captured', '')
        try:
            if key in files:
                found, captured = source['read'](Path(files[key]).read_text(encoding='utf-8-sig', errors='replace')), clock.day(clock.now())
            elif source['url']:
                text, seen = fetcher(source['url'], known if conditional and kept else None)
                found = kept if text is None else source['read'](text)
            else:
                found = kept  # refreshed by hand; nothing is fetched
            if found is not kept and len(found) < source['least']:
                raise errors.Oops('it returned only ' + str(len(found)) + ' brokers')
        except Exception as problem:
            problems.append(source['name'] + ': ' + (str(problem) or type(problem).__name__)[:160])
            found, seen, captured = kept, known, known.get('captured', '')
        brokers.update(found)
        sources[key] = {'name': source['name'], 'page': source['page'], 'url': source['url'], 'brokers': len(found),
                        'etag': (seen or {}).get('etag', ''), 'last_modified': (seen or {}).get('last_modified', ''), 'captured': captured}
    brokers.update(read_more(problems))
    # The same company registered in two places is written to once. The first source to list it keeps it. A name alone does
    # not make two entries one company: one_company decides, and companies it keeps apart each keep their own letter.
    order, first, aliases = [source['key'] for source in SOURCES] + ['more'], {}, corrections().get('same', {})
    for key in sorted(brokers, key=lambda k: (order.index(k.split('-')[0]) if k.split('-')[0] in order else len(order), k)):
        broker = brokers[key]
        broker.pop('same_as', None)
        name = name_key(broker['name']) or key
        same = next((kept for kept in first.get(name, []) if one_company(brokers[kept], broker)), key)
        if same == key:
            first.setdefault(name, []).append(key)
        # A registry's typo can hide the same company from the name match; "same" in more_brokers.json says so by hand.
        alias = str((aliases.get(key) or {}).get('as', ''))
        if alias in brokers and alias != key and not brokers[alias].get('same_as'):
            same = alias
            first[name] = [alias if kept == key else kept for kept in first[name]]  # later entries with this name point at the company, not at this copy
        if same != key:
            broker['same_as'] = same
    return {'brokers': brokers, 'sources': sources}, problems


def corrections() -> dict[str, Any]:
    """Reviewed routes, duplicate registrations and exclusions from more_brokers.json."""
    return json.loads(MORE_LIST.read_text(encoding='utf-8')) if MORE_LIST.exists() else {}


def left_out(fixes: dict[str, Any]) -> set[str]:
    """A second registration can stand alone if the first drops out of a later registry download."""
    entries = fixes.get('left_out', {})
    return set(entries) | {key for entry in entries.values() for key in entry.get('also', ())}


def identifier_steps(place: str) -> list[str]:
    """Show each company's own page once, without putting it in the letter or form queue."""
    steps = []
    for entry in corrections().get('left_out', {}).values():
        step = entry.get('identifier_step')
        page = addresses.web_address(entry.get('rights_url'))
        if step and page.startswith('https://') and laws.covers(place, entry):
            steps.append(entry['name'] + ' — ' + step + ' ' + page)
    return steps


def designated(listed: list[tuple[str, str]]) -> str:
    """The one address a company is written to, out of every working address the registries list for it.
    `listed` holds (registry, address) pairs, the company's own entry first: 'ca' is California's "primary contact
    email address", 'or' is Oregon's "opt out email", 'tx' is Texas's "data broker email address". Dead addresses
    are already left out, and the list is empty when none is left.
    Oregon's is the only one a registry asks for as the place to send an opt-out, so it wins, unless the company
    wrote another department's mailbox there (accounts, billing, sales, tax). Otherwise the first one listed."""
    for registry, address in listed:
        if registry == 'or' and not re.search(r'account|billing|sales|tax', address.split('@')[0].lower()):
            return address
    return listed[0][1] if listed else ''


def usable(brokers: dict[str, Broker], fixes: dict[str, Any] | None = None) -> dict[str, Broker]:
    """One entry per company. An address in "dead" (more_brokers.json) cannot receive mail, or answers that it is not read
    for privacy requests: the company keeps the address another registry lists for it, or none, and then its form is the way in.
    A company left with no address takes the one in "found", read on its own pages. A registry address normally wins.
    A "found" marked "preferred" follows the company's own current privacy instructions instead: its email or form
    replaces the registry route, even if the registry still lists another address.
    A "preferred_page" changes just the form for the named company on its own domain, preserving its email.
    Entries in "left_out" receive no letters or form sheets, including services that need a browser or device ID."""
    if fixes is None:
        fixes = corrections()
    excluded = left_out(fixes)
    # Filter before choosing addresses. Even a secondary registration can otherwise supply a mailbox.
    brokers = {key: broker for key, broker in brokers.items() if key not in excluded}
    # An entry that lists no address keeps none: its registry names a page, and that page is the way in.
    dead, found = {a.lower() for a in fixes.get('dead', {})}, fixes.get('found', {})
    listed = lambda key: [(k.split('-')[0], b['email']) for k, b in [(key, brokers[key])] + [(k, b) for k, b in brokers.items() if b.get('same_as') == key] if b.get('email') and b['email'].lower() not in dead]
    out = {key: {k: designated(listed(key)) if k == 'email' and v else v for k, v in broker.items() if k != 'same_as'} for key, broker in brokers.items() if not broker.get('same_as')}
    for key, fix in found.items():
        email, page = addresses.clean_email(fix.get('email')), addresses.web_address(fix.get('rights_url'))
        if fix.get('preferred_page') is True:
            if (key in out and page.startswith('https://') and out[key]['name'] == fix.get('name')
                    and domains({'rights_url': page}) & (domains(out[key]) - SHARED_DOMAINS)):
                out[key]['rights_url'] = page
            continue
        if key in out and (not out[key].get('email') or fix.get('preferred') is True) and (email or page) and email not in dead:
            if email or fix.get('preferred') is True:
                out[key]['email'] = email
            if page:
                out[key]['rights_url'] = page
            if email and fix.get('request_subject'):
                out[key]['request_subject'] = ' '.join(addresses.printable(fix['request_subject']).split())[:150]
    if 'ca-1460' in out:
        broker = out['ca-1460']
        old = addresses.web_address(broker.get('rights_url'))
        page = addresses.published_form(old, broker)
        if page != old:
            broker['rights_url'] = page
    return out


def write_list(file: str | Path, files: dict[str, str | Path] | None = None) -> dict[str, Any]:
    """Used by the scheduled GitHub Action: rebuild brokers.json from every source and say what changed."""
    target = Path(file)
    old = json.loads(target.read_text(encoding='utf-8')) if target.exists() else {}
    new, problems = gather(old, files=files)
    if not new['brokers']:
        raise errors.Oops('No source could be reached and there is no earlier list. Nothing was written.')
    before, after = usable(old.get('brokers') or {}), usable(new['brokers'])
    added, gone = (sorted(b[key]['name'] + ' (a platform, not a broker)' * key.startswith('app-') for key in b if key not in a) for a, b in ((before, after), (after, before)))
    with open(target, 'w', encoding='utf-8', newline='\n') as out:  # the same bytes on every system, so the file only changes when a registry does
        out.write(json.dumps({'credit': REGISTRY_CREDIT, **new}, indent=1, ensure_ascii=False, sort_keys=True) + '\n')
    line = 'Broker list: ' + str(len(after)) + ' brokers'
    if added or gone:
        line += ', ' + str(len(added)) + ' new, ' + str(len(gone)) + ' gone'
    return {'brokers': len(after), 'with_email': sum(1 for b in after.values() if b['email']), 'listed_twice': len(new['brokers']) - len(after),
            'new': added, 'gone': gone, 'problems': problems, 'line': line}
