"""What a broker's web form would take from you, read before you fill it in. Fills in nothing."""

from __future__ import annotations

import base64
import html
import html.parser
import http.client
import ipaddress
import json
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from typing import Any

from . import VERSION, addresses, clock, errors, records, regions
from .shapes import Broker, Profile, Request, State


# Companies that run privacy request forms for many brokers. A link in a broker's reply is kept, and a form page is
# read, only when it is on the broker's own domain or on one of these. Anything else (a click tracker, a link
# shortener, a stranger's site) is left alone.
FORM_HOSTS = ('onetrust.com', 'dporganizer.com', 'datagrail.io', 'ketch.com', 'transcend.io', 'securiti.ai', 'truyo.com', 'osano.com', 'trustarc.com')
GOOGLE_FORMS = re.compile(r'https://docs\.google\.com/forms/', re.IGNORECASE)
GOOGLE_FORM_ID = re.compile(r'https://docs\.google\.com/forms/d/(?:e/)?([A-Za-z0-9_-]{10,})', re.IGNORECASE)

# What a field asks for, read from its label. The first match wins, so "Email address" is an email, not an address.
ASKS = [
    ('identity document', r'\b(?:government|passport|driver.?s?.licen[cs]e|national.?id|identity (?:document|card|number)|photo id|id (?:card|document|file)|social security|ssn|uniqueid|sin|in?dentification)\b|nationalid'),
    ('photo of you', r'\b(?:photo|photograph|selfie|picture|image of your face)\b'),
    ('date of birth', r'\b(?:(?:date|year) of birth|birth ?(?:date|year)|birthday|dob)\b|dateofbirth'),
    ('email', r'e-?mail'),
    ('phone number', r'\b(?:phone|telephone|mobile|cell)\b|phonenumber'),
    ('postal code', r'\b(?:zip|postal(?! address)|post ?code)\b'),
    ('street address', r'\b(?:address|street)\b'),
    ('name', r'\bname\b|firstname|lastname'),
    ('city', r'\b(?:city|town|locality)\b'),
    ('region', r'\b(?:(?<!please )state(?! (?:the|what|which|why|your|any))|province|region|territor(?:y|ies)|county)\b'),  # "please state what..." is a verb
    ('country', r'\bcountry\b'),
]
# What every letter already gives a broker. A form asking for anything else is asking for more than it needs to find you.
LETTER_GIVES = {'name', 'email', 'city', 'region', 'country'}
FORM_CHOICES = ('Multiselect', 'Select', 'TextBlock')


def asks_for(label: object, kind: str = '') -> str:
    """What a question wants from you. A list to pick from only counts when it asks where you live, or for a document or photo."""
    text = ' '.join(str(label).lower().split())
    what = next((what for what, pattern in ASKS if re.search(pattern, text)), '')
    if kind == 'File':
        return what if what in ('identity document', 'photo of you') else 'file upload'
    return what if kind not in FORM_CHOICES or what in ('identity document', 'photo of you', 'region', 'country') else ''


def registered_domain(host: object) -> str:
    parts = str(host).lower().strip('.').split('.')
    return '.'.join(parts[-3:] if len(parts) > 2 and len(parts[-1]) == 2 and parts[-2] in ('co', 'com', 'org', 'net', 'gov', 'ac') else parts[-2:])


def google_form(url: object) -> str:
    """Which Google Form a link opens, or nothing."""
    found = GOOGLE_FORM_ID.match(str(url or '').strip())
    return found.group(1) if found else ''


def their_domains(broker: Broker) -> set[str]:
    """The broker's own domains: its mail domain and the sites in its record. A Google Form in its record does not make
    all of google.com theirs."""
    sites = [addresses.web_address(broker.get(k)) for k in ('website', 'rights_url')]
    return ({registered_domain(addresses.email_domain(broker.get('email')))} | {registered_domain(urllib.parse.urlsplit(site).hostname or '') for site in sites if not GOOGLE_FORMS.match(site)}) - {''}


def form_host_allowed(url: str, broker: Broker, vouched: str = '') -> bool:
    """A form page we may read: https, and on the broker's own domain or a known privacy form service. Anyone can make
    a Google Form, so one counts only when it is the very form the broker's record names, or the one `vouched` for:
    where their own site sent us, or a form the person gave us to read themselves."""
    parsed = urllib.parse.urlsplit(str(url))
    host = (parsed.hostname or '').lower()
    # A browser reads "\" as "/", and what stands before "@" as a sign-in name: https://elsewhere.example\@broker.example/
    # opens elsewhere.example while its host reads as the broker's. Neither belongs in a form's address.
    if parsed.scheme != 'https' or not host or '\\' in str(url) or '@' in parsed.netloc or re.search(r'[\x00-\x20\x7f]', str(url)):
        return False
    if GOOGLE_FORMS.match(url):
        return bool(google_form(url)) and google_form(url) in {google_form(broker.get(k)) for k in ('rights_url', 'website')} | {google_form(vouched)}
    return registered_domain(host) in their_domains(broker) or any(host == h or host.endswith('.' + h) for h in FORM_HOSTS)


def strangers_forms(text: object, broker: Broker) -> list[str]:
    """Google Forms a reply links to that are not the broker's own, as far as anyone can tell: set aside, and named."""
    found = (url.rstrip('.,;:!?') for url in re.findall(r'https://[^\s"<>\'\])]+', html.unescape(str(text))))
    return sorted({url for url in found if GOOGLE_FORMS.match(url) and not form_host_allowed(url, broker)})


def deletion_page(url: str, broker: Broker) -> str:
    """Resolve known landing pages, including a policy link saved by an older copy.
    Only the published deletion form is substituted. Never crawl a reply or follow a page's other links."""
    if url.rstrip('/').lower() in ('https://www.33across.com', 'https://www.33across.com/privacy-policy',
                                   'https://www.33across.com/opt-out', 'https://udp.33across.com/udp_opt_out'):
        page = 'https://udp.33across.com/udp_opt_out/submit_request?type=delete'
        if form_host_allowed(page, broker):
            return page
    return addresses.published_form(url, broker)


def form_link(text: str, broker: Broker, profile: Profile, ref: str = '') -> str:
    """The form a reply sends you to, if it names one we may read. A link carrying your email address or the request's
    reference was made for you alone, so it is never kept: following it would tell them you read their mail."""
    text = html.unescape(str(text))
    mine = [v.strip().lower() for v in ','.join(filter(None, (profile.get('email'), profile.get('email2'), ref))).split(',') if v.strip()]
    best, score, previous = '', -1, 0
    for found in re.finditer(r'https://[^\s"<>\'\])]+', text):
        url = found.group(0).rstrip('.,;:!?')
        before = text[max(previous, found.start() - 120):found.start()].lower()
        previous = found.end()
        if '\u2026' in found.group(0) or '..' in found.group(0)[len(url):]:
            continue  # shown cut short, with "…" or dots where the rest was: not the address of their form (issue 297)
        try:
            if not form_host_allowed(url, broker) or any(v in urllib.parse.unquote(url).lower() for v in mine):
                continue
        except ValueError:  # malformed URL in an email
            continue
        # Rank the actual destination, not a tracking query or the text belonging to the previous link.
        target = urllib.parse.urlsplit(url)
        path = urllib.parse.unquote(target.path).lower()
        if re.search(r'\bunsubscribe\b', path):
            continue
        if re.search(r'/(?:privacy[-_]?policy|privacy[-_]?notice)(?:\.html?)?/?$', path):
            points = 0
        elif re.search(r'(?:^|[/_-])(?:delete|deletion|erase|erasure)(?:[/_.-]|$)', path) or (path.endswith('/submit_request') and target.query == 'type=delete'):
            points = 6
        elif re.search(r'\bunsubscribe\b', before):
            continue
        elif re.search(r'delet|eras', before):
            points = 5
        elif re.search(r'(?:^|[/_-])(?:opt[-_]?out|portal)(?:[/_.-]|$)', path):
            points = 4
        else:
            points = 1 + bool(re.search(r'form|portal|request|privacy', before + path))
        if points > score:
            best, score = url, points
    return best


# Some special-purpose ranges count as global on older Pythons. None is needed for a website.
SPECIAL = tuple(map(ipaddress.ip_network, ('192.0.0.0/24', '192.88.99.0/24', '2001::/23', '2002::/16', '3fff::/20')))
UNICAST_V6 = ipaddress.ip_network('2000::/3')
NAT64 = ipaddress.ip_network('64:ff9b::/96')


def public_web_address(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """For mapped addresses and the standard NAT64 prefix, check the IPv4 destination too."""
    if ip.version == 6:
        if ip.ipv4_mapped is not None:
            ip = ip.ipv4_mapped
        elif ip in NAT64:
            ip = ipaddress.IPv4Address(ip.packed[-4:])
        elif ip not in UNICAST_V6:
            return False
    return ip.is_global and not ip.is_multicast and not any(ip in block for block in SPECIAL)


def public_addresses(host: str, port: int) -> list[str]:
    """Use a form host only if every address it returns is on the public internet."""
    found = []
    for _, _, _, _, address in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM):
        # An IPv6 scope can be in the address itself or in the fourth field of the socket address.
        if '%' in address[0] or (len(address) == 4 and address[3]) or not public_web_address(ipaddress.ip_address(address[0])):  # type: ignore
            raise OSError(host + ' points to this computer, your own network or another address that is not a public website.')
        found.append(address[0])
    if not found:
        raise OSError('No address for ' + host)
    return found


class PublicOnly(http.client.HTTPSConnection):
    """A connection made only to an address that was just checked, so a name cannot give one answer to the check
    and another to the connection."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._create_connection = self.connect_public

    def connect_public(self, address: tuple[str, int], *rest: Any) -> socket.socket:
        if self._tunnel_host:  # type: ignore
            # The proxy would look up the name again. Never let it choose another address or bypass it.
            raise OSError('Cannot verify the website address through an HTTPS proxy.')
        problem = OSError('No address for ' + str(address[0]))
        for ip in public_addresses(*address):
            try:
                return socket.create_connection((ip, address[1]), *rest)
            except OSError as failed:
                problem = failed
        raise problem


class PublicHTTPS(urllib.request.HTTPSHandler):
    def https_open(self, req: urllib.request.Request) -> http.client.HTTPResponse:
        return self.do_open(PublicOnly, req, context=self._context)  # type: ignore


class StayOnTheirSite(urllib.request.HTTPRedirectHandler):
    """Every hop of a redirect is checked before it is asked for, not only the page it ends on."""

    def __init__(self, broker: Broker) -> None:
        self.broker = broker

    def redirect_request(self, req: urllib.request.Request, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> urllib.request.Request | None:
        sent_by_them = registered_domain(urllib.parse.urlsplit(req.full_url).hostname or '') in their_domains(self.broker)  # their own site vouches for a Google Form
        if not form_host_allowed(newurl, self.broker, newurl if sent_by_them else ''):  # refused before it is asked for: no request ever reaches it
            where = urllib.parse.urlsplit(newurl)
            raise errors.Oops('Their page sent me on to ' + where.scheme + '://' + (where.hostname or '') + ', which is not ' + self.broker['name'] + '\'s own https site or a privacy form service, so I stopped.')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


UNSENDABLE = ('I could not send that form\'s address as it is written, so the page was not read. That is a limit of this check, not a sign '
              'that their form is broken: open the address in your browser.')


def as_sent(url: str) -> str:
    """The address in the plain characters a web request is made of. A long dash or an accented letter after the site
    name goes out in its percent form, the way a browser sends it; the rest stays exactly as written. A site name with
    such a letter is not sent: turned into plain letters here, it could name another site than the one a browser opens."""
    site, rest = re.match(r'([^/?#]*//[^/?#]*)(.*)', url, re.DOTALL).groups()  # type: ignore
    if not site.isascii():
        raise errors.Oops(UNSENDABLE)
    return site + re.sub(r'[^\x00-\x7f]+', lambda found: urllib.parse.quote(found.group(0)), rest)


def read_page(url: str, broker: Broker, vouched: str = '') -> str:
    """Fetch one form page, the way a browser asks for it, but with no cookies and nothing about you. A redirect is
    followed only while every hop stays on the broker's domain or the form services."""
    if not form_host_allowed(url, broker, vouched):
        raise errors.Oops('That page is not on ' + broker['name'] + '\'s own website or a privacy form service, so it is not read.')
    asked = urllib.request.Request(as_sent(url), headers={'User-Agent': 'fuck_data_brokers/' + VERSION + ' (reads what a privacy form asks for)', 'Accept': 'text/html,*/*'})
    with urllib.request.build_opener(StayOnTheirSite(broker), PublicHTTPS).open(asked, timeout=30) as response:  # nosec B310
        return response.read(8 * 1024 * 1024).decode('utf-8', 'replace')


def onetrust_fields(page: str) -> dict[str, Any] | None:
    """OneTrust forms carry their whole setup in the page: every question, whether it is required, the rules that show
    it, and the checks after you submit."""
    found = re.search(r'<script id="dsar-components-state" type="application/json">(.*?)</script>', page, re.DOTALL)
    if not found:
        return None
    raw = found.group(1)
    for coded, plain in (('&q;', '"'), ('&s;', "'"), ('&l;', '<'), ('&g;', '>'), ('&a;', '&')):
        raw = raw.replace(coded, plain)
    body = next((v.get('body') for k, v in json.loads(raw).items() if '/webform/' in k and isinstance(v, dict)), None)
    if not isinstance(body, dict):
        return None
    words = next((body.get('formTranslations', {}).get(code) for code in ('en-us', 'en') if body.get('formTranslations', {}).get(code)), {})
    deletion = {t['fieldName'] for t in body.get('requestTypes', []) if t.get('isSelected') and re.search(r'delet|eras', str(words.get(t['fieldName'], '')), re.IGNORECASE)}
    fields = []
    for field in body.get('formFields', []):
        if not field.get('isSelected') or field.get('isHidden') or field.get('inputType') == 'TextBlock':
            continue
        required = 'yes' if field.get('isRequired') else 'no'
        if required == 'yes' and field.get('hasVisibilityRule'):
            rules = (field.get('visibilityRules') or {}).get('rules') or []
            conditions = [c for rule in rules for c in rule.get('ruleConditions', [])]
            if rules and all(c.get('selectedField') == 'requestTypes' for c in conditions) and all(a.get('action') == 'SHOW_QUESTION' for rule in rules for a in rule.get('actions', [])):
                if not any(s.get('valueToCompareWith') in deletion for c in conditions for s in c.get('ruleSubConditions', [])):
                    continue  # shown only for other kinds of request, never for a deletion
            else:
                required = 'sometimes'
        fields.append({'label': addresses.printable(words.get(field.get('fieldKey')) or field.get('fieldKey'))[:120], 'type': field.get('inputType', ''), 'required': required})
    checks = body.get('idVerification') or {}
    if any(s.get('fieldName') == 'AttachmentSubmission' and s.get('value') for s in body.get('formSettingInputs', [])):
        fields.append({'label': 'Attach a file', 'type': 'File', 'required': 'no'})
    return {'made_with': 'OneTrust', 'fields': fields, 'email_check': bool(checks.get('EmailVerification')), 'phone_check': bool(checks.get('EnablePhoneNumberVerification')),
            'id_check': bool(checks.get('IdVerificationEnabled')) and 'NoVerificationApplied' not in (checks.get('DefaultIdVerification') or [])}


def google_form_fields(page: str) -> dict[str, Any] | None:
    """A Google Form lists its questions in the page. Questions after the first section may be skipped, depending on
    the answers, so there they count as asked only sometimes."""
    found = re.search(r'FB_PUBLIC_LOAD_DATA_\s*=\s*(\[.*?\]);\s*</script>', page, re.DOTALL)
    if not found:
        return None
    fields, section = [], 0
    for item in json.loads(found.group(1))[1][1] or []:
        if item[3] == 8:
            section += 1
        if item[3] in (6, 8, 11, 12) or len(item) < 5 or not item[4]:
            continue
        required = bool(item[4][0][2]) if len(item[4][0]) > 2 else False
        fields.append({'label': ' '.join(addresses.printable(item[1] or '').split())[:120], 'type': 'File' if item[3] == 13 else 'Select' if item[3] in (2, 3, 4, 5, 7) else 'Text',
                       'required': ('sometimes' if section else 'yes') if required else 'no'})
    return {'made_with': 'Google Forms', 'fields': fields, 'email_check': False, 'phone_check': False, 'id_check': False}


class FormReader(html.parser.HTMLParser):
    """Read the fields and requirement marks in each HTML form without running the page."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.labels, self.controls, self.label, self.waiting, self.form, self.musts, self.searches = {}, [], None, '', 0, {}, set()
        self.purpose, self.button = {}, False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k: v or '' for k, v in attrs}
        kind = a.get('type', '').lower()
        if tag == 'form':
            self.form, self.waiting, self.label, self.button = len(self.purpose) + 1, '', None, False
            self.purpose[self.form] = [a.get(k, '') for k in ('action', 'name', 'id', 'class', 'aria-label')]
            if re.search(r'(?<![a-z])search', ' '.join(a.get(k, '') for k in ('action', 'role', 'id', 'class')), re.IGNORECASE):  # not "research"
                self.searches.add(self.form)
        elif not self.form:
            return
        elif tag == 'button' or (tag == 'input' and kind == 'submit'):
            self.button = tag == 'button'
            self.purpose[self.form].extend(a.get(k, '') for k in ('value', 'id', 'name', 'aria-label'))
        elif tag == 'label':
            self.label = {'for': a.get('for', ''), 'text': [], 'controls': []}
        elif tag == 'span' and 'required' in a.get('class', '').lower().split() and self.label is not None:
            self.label['text'].append('*')
        elif tag == 'input' and kind == 'hidden' and a.get('name', '').lower() == 'required':
            # Mail-a-form scripts list the fields that must be filled in a hidden box.
            self.musts.setdefault(self.form, set()).update(n.strip().lower() for n in a.get('value', '').split(',') if n.strip())
        elif tag in ('input', 'select', 'textarea') and kind not in ('hidden', 'submit', 'button', 'reset', 'image', 'search'):
            control = {**a, 'tag': tag, 'form': self.form, 'label': ''}
            if self.label is not None:
                self.label['controls'].append(control)
            elif kind not in ('radio', 'checkbox'):
                control['label'] = self.waiting  # <label>Name</label><input>: the label just before it, if any
            self.waiting = ''
            self.controls.append(control)

    def handle_data(self, data: str) -> None:
        if self.button and self.form:
            self.purpose[self.form].append(data)
        if self.label is not None:
            self.label['text'].append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == 'form':
            self.form, self.label, self.waiting, self.button = 0, None, '', False
        elif tag == 'button':
            self.button = False
        elif tag == 'label' and self.label is not None:
            text = ' '.join(''.join(self.label['text']).split())
            if self.label['for']:
                self.labels[self.form, self.label['for']] = text
            elif self.label['controls']:
                for control in self.label['controls']:
                    control['label'] = text
            else:
                self.waiting = text
            self.label = None


def field_name(name: str) -> str:
    """A field's name as the site knows it; some hide it in base64 to put off robots."""
    try:
        plain = base64.b64decode(name, validate=True).decode('ascii')
    except (ValueError, UnicodeDecodeError):
        return name
    return plain if re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*', plain) else name


PRIVACY_ACTION = re.compile(r'opt[-_ ]?out|do[-_ ]?not[-_ ]?sell|delet|eras(?:e|ure)|remov|dsar|ccpa|privacy[-_ ]?(?:request|form|choice|right)|data[-_ ]?(?:subject|request)', re.I)
OTHER_ACTION = re.compile(r'(?<![a-z])trial|(?:start|free)trial|sign[-_ ]?up|quickreg|subscribe|newsletter|log[-_ ]?in|sign[-_ ]?in|buy credits|(?:book|request|get) (?:a )?demo', re.I)


def html_form_fields(page: str, url: str = '') -> dict[str, Any] | None:
    reader = FormReader()
    reader.feed(page)
    forms = {}
    for control in reader.controls:
        if control.get('type', '').lower() in ('radio', 'checkbox') or control['form'] in reader.searches:
            continue
        label = reader.labels.get((control['form'], control.get('id', ''))) or control['label'] or control.get('aria-label') or control.get('placeholder') or ''
        forms.setdefault(control['form'], []).append((label, control))
    path = urllib.parse.urlsplit(url).path
    candidates = []
    for number, controls in forms.items():
        labels = [label for label, _ in controls if label]
        if labels and all(re.search(r'\bsearch\b|what can we help you find', label, re.IGNORECASE) for label in labels):
            continue
        purpose = ' '.join(reader.purpose[number])
        if OTHER_ACTION.search(purpose) or any(c.get('type', '').lower() == 'password' for _, c in controls):
            continue
        # A privacy button or form action is stronger evidence than a page address.
        # A home page and a lone email box give no reason to assume deletion.
        specific = bool(PRIVACY_ACTION.search(purpose))
        if not specific and not PRIVACY_ACTION.search(path):
            if url and not path.strip('/'):
                continue
            if len(controls) == 1 and (controls[0][1].get('type', '').lower() == 'email'
                                      or asks_for(controls[0][0] or controls[0][1].get('name', '')) == 'email'):
                continue
        candidates.append(((specific, len(labels), len(controls)), number))
    if not candidates:
        return None
    number = max(candidates, key=lambda item: item[0])[1]
    controls = forms[number]
    labelled = any(label for label, _ in controls)
    musts, fields, seen = reader.musts.get(number, set()), [], set()
    for label, control in controls:
        marked = 'required' in control or 'required' in control.get('class', '').lower().split() or control.get('aria-required') == 'true' or field_name(control.get('name', '')).lower() in musts
        if labelled and not label and not marked:
            continue  # a box nobody can see the question for, and nobody must fill, is a trap for robots
        label = label or control.get('name', '')
        name = control.get('name') or label
        if not label or name in seen:
            continue
        seen.add(name)
        required = marked or '*' in label or '(required)' in label.lower()
        fields.append({'label': addresses.printable(re.sub(r'\(required\)', '', label, flags=re.IGNORECASE).replace('*', '')).strip()[:120], 'type': 'File' if control.get('type', '').lower() == 'file' else 'Text', 'required': 'yes' if required else 'no'})
    return {'made_with': 'a plain web form', 'fields': fields, 'email_check': False, 'phone_check': False, 'id_check': False} if fields else None


def check_form(url: str, broker: Broker, read: Callable[[str, Broker], str] | None = None) -> dict[str, Any]:
    """Read their form and say what it would take from you, compared with what your letter already gave them.
    Nothing is filled in or sent; the page is only read."""
    url = deletion_page(url, broker)
    page = (read or read_page)(url, broker)
    try:
        form = onetrust_fields(page) or google_form_fields(page) or html_form_fields(page, url)
    except (LookupError, TypeError, AttributeError, ValueError, RecursionError):  # a page shaped unlike any we know is unknown, not a crash
        form = None
    if not form or not form['fields'] or not any(asks_for(f['label'], f['type']) for f in form['fields']):
        return {'url': url, 'made_with': 'unknown', 'fields': [], 'needs': [], 'may_need': [], 'optional': [], 'checked': clock.day(clock.now()),
                'requirements_verified': False,
                'meaning': 'I could not identify a privacy request form at this address. Open it and look for a deletion or opt-out form before entering anything. A trial or signup will not submit a privacy request.'}
    for field in form['fields']:
        field['asks'] = asks_for(field['label'], field['type'])
        if field['required'] == 'yes' and re.search(r'\bagent\b|authori[sz]|on (?:someone|somebody)(?: else)?.s behalf|behalf of', field['label'], re.IGNORECASE):
            field['required'] = 'sometimes'  # asked of someone acting for you, not of you
    beyond = lambda level: sorted({f['asks'] for f in form['fields'] if f['required'] == level and f['asks'] and f['asks'] not in LETTER_GIVES})
    needs, may_need = beyond('yes'), [a for a in beyond('sometimes') if a not in beyond('yes')]
    optional = [a for a in beyond('no') if a not in needs + may_need]
    if form['id_check']:
        needs = sorted(set(needs) | {'identity document'})
    words = ['Made with ' + form['made_with'] + '.']
    if needs:
        words.append('The page marks these extra details as required: ' + ', '.join(needs) + '.')
        if 'identity document' in needs or 'photo of you' in needs:
            words.append('Close the form and run "noid" with its reference.')
    else:
        words.append('I found no extra personal details marked as required on this page.')
    if may_need:
        words.append('Depending on your answers it may also ask for: ' + ', '.join(may_need) + '.')
    if optional:
        words.append('Not marked as required on this page: ' + ', '.join(optional) + '.')
    words.append('This check only reads the page. JavaScript, later steps or the server may require more. Check each step before sharing any details.')
    words += ['It sends a link to your email to confirm.'] * form['email_check'] + ['It wants to confirm your phone number.'] * form['phone_check']
    return {'url': url, 'made_with': form['made_with'], 'fields': form['fields'], 'needs': needs, 'may_need': may_need, 'optional': optional,
            'requirements_verified': False, 'email_check': form['email_check'], 'phone_check': form['phone_check'], 'checked': clock.day(clock.now()), 'meaning': ' '.join(words)}


def request_form(state: State, request: Request) -> str:
    """The form for this request: the one their reply named, or their privacy page."""
    broker = state['brokers'][request['broker']]
    if not regions.allowed(state, request):
        return ''
    if broker.get('regional'):
        return broker['rights_url']
    if regions.private_form(broker, request['broker']):
        return addresses.form_url(broker)
    named = request.get('form_url') or ''
    # A link kept from a mail that showed it cut short is no address: their own page is used, as if the mail named none.
    return deletion_page(('' if '\u2026' in named else named) or addresses.form_url(broker), broker)


def saved_check(state: State, request: Request) -> tuple[str, bool]:
    """Return the note and whether to withhold copyable details until the page is checked again."""
    check = request.get('form_check') or {}
    if not check:
        return '', False
    if check.get('url') != request_form(state, request) or 'requirements_verified' not in check:
        return 'This check is out of date. Run "checkform ' + request['ref'] + '" again before sharing details.', True
    return check['meaning'], check.get('made_with') == 'unknown'


def form_check(state: State, ref: str, url: str = '') -> dict[str, Any]:
    """Read the form for a request (or another page of the same broker's that you give) and keep what it asks for with the request."""
    request = state['requests'].get(str(ref or '').strip())
    if not request:
        raise errors.Oops('No request with reference ' + str(ref) + '.')
    broker = state['brokers'][request['broker']]
    regions.require(state, request)
    if broker.get('regional') and url and url != broker['rights_url']:
        raise errors.Oops(regions.BLOCKED)
    given = str(url or '').strip()  # a Google Form the person gives is read for them; reading it does not make it the broker's
    url = given or request_form(state, request)
    if not url:
        raise errors.Oops(broker['name'] + ' has no form page on record. Give its address.')
    try:
        found = check_form(url, broker, read=lambda page, whose: read_page(page, whose, given))
    except UnicodeError:  # the request could not be written, so nothing was asked of their site
        raise errors.Oops(UNSENDABLE) from None
    except (urllib.error.URLError, OSError, ValueError, http.client.HTTPException) as problem:
        raise errors.Oops('Their form could not be read: ' + (str(getattr(problem, 'reason', '') or problem) or type(problem).__name__)[:160]
                          + '. If it also fails for you, run "formproblem ' + request['ref'] + ' broken".') from None
    if found['needs'] and not {'identity document', 'photo of you'}.intersection(found['needs']):
        found['meaning'] += ' To decline the extra details, run "formproblem ' + request['ref'] + ' details".'
    if GOOGLE_FORMS.match(url) and not form_host_allowed(url, broker):
        found['meaning'] = ('This Google Form is not the one in ' + broker['name'] + '\'s record, and anyone can make one: fill it in only if you know it is theirs. ') + found['meaning']
    request['form_check'] = {k: found[k] for k in ('url', 'made_with', 'needs', 'may_need', 'optional', 'requirements_verified', 'checked', 'meaning')}
    records.log(request, 'Page check: ' + (', '.join(found['needs']) + ' marked required. ' if found['needs'] else '')
                + ('No privacy form identified.' if found['made_with'] == 'unknown' else 'Requirements at submission are unverified.'))
    return {'ref': request['ref'], 'broker': broker['name'], **found}
