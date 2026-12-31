"""You: the details a letter carries, and free official steps for where you live."""

from __future__ import annotations

import re

from . import errors, laws, regions
from .shapes import Broker, Profile, State


LETTERS = frozenset('abcdefghijklmnopqrstuvwxyz')
LABEL = LETTERS | frozenset('0123456789-')


def domain_like(text: str) -> bool:
    """Whether text, already in lower case, has the shape of a domain: one or more labels of a-z, 0-9 and "-" with a dot
    after each, then an ending of two or more letters. Read once from left to right, like an address below."""
    *labels, ending = text.split('.')
    return bool(labels) and all(label and LABEL.issuperset(label) for label in labels) and len(ending) > 1 and LETTERS.issuperset(ending)


def address_like(text: str) -> bool:
    """Whether text has the shape of an email address: something, one "@", then a domain with a dot inside it, and no
    space anywhere. Read once from left to right. A pattern for the same shape tried every way to split the text, which
    took seconds on a long run of dots, and an assistant can hand setup such a run."""
    local, at, domain = text.partition('@')
    return bool(local and at) and '@' not in domain and '.' in domain[1:-1] and not any(c.isspace() for c in text)


UNSHOWABLE = 'That has a control character in it, which cannot be shown or sent. Type it again without it.'


def showable(text: str) -> bool:
    """False when text holds a control character. Printed at a prompt, one can clear or rename the window, and an
    assistant could save one in your details. Asked of a detail as it is saved, with its tabs and line ends already
    made into spaces."""
    return not any(c < ' ' or '\x7f' <= c <= '\x9f' for c in text)


def unmarked(text: str) -> str:
    """text without the marks that turn the letters after them around. They cannot be seen, they come along with an
    address copied from a page, and one can show an address backwards. Left out, so nobody has to type an answer again
    for a character they cannot see."""
    return ''.join(c for c in text if not ('\u202a' <= c <= '\u202e' or '\u2066' <= c <= '\u2069'))


def shown(text: str) -> str:
    """A detail saved before control characters were refused, as every command reads it from now on: each of them a
    space, and those marks gone."""
    return ''.join(c if showable(c) else ' ' for c in unmarked(text))


# Mail providers and internet companies where anyone can have an address. Only setup reads this list, as a second check on
# the domain only you use: no list is complete, so that domain must also be one you have an address at.
PROVIDERS = frozenset("""
    gmail.com googlemail.com icloud.com me.com mac.com aol.com aol.de aol.co.uk aol.fr aim.com proton.me protonmail.com protonmail.ch pm.me passmail.net
    outlook.com outlook.de outlook.at outlook.fr outlook.es outlook.it outlook.pt outlook.dk outlook.be outlook.ie outlook.jp outlook.co.id outlook.com.br outlook.com.au
    hotmail.com hotmail.co.uk hotmail.de hotmail.fr hotmail.it hotmail.es hotmail.nl hotmail.be hotmail.ca hotmail.se hotmail.no hotmail.dk hotmail.ch hotmail.com.br hotmail.com.au hotmail.co.jp
    live.com live.co.uk live.de live.at live.fr live.it live.nl live.be live.ca live.se live.no live.dk live.ie live.jp live.com.au live.com.pt msn.com passport.com windowslive.com
    yahoo.com yahoo.co.uk yahoo.de yahoo.fr yahoo.it yahoo.es yahoo.ca yahoo.ie yahoo.gr yahoo.se yahoo.no yahoo.dk yahoo.pl yahoo.ro yahoo.in yahoo.co.in yahoo.co.jp yahoo.co.id
    yahoo.co.nz yahoo.co.za yahoo.co.kr yahoo.com.au yahoo.com.br yahoo.com.mx yahoo.com.ar yahoo.com.sg yahoo.com.hk yahoo.com.tw yahoo.com.ph yahoo.com.vn yahoo.com.tr ymail.com rocketmail.com myyahoo.com
    gmx.com gmx.net gmx.de gmx.at gmx.ch gmx.eu gmx.org gmx.info gmx.biz gmx.li gmx.fr gmx.es gmx.co.uk gmx.us web.de email.de mail.de mail.com email.com mail.ru inbox.ru list.ru bk.ru internet.ru
    t-online.de magenta.de freenet.de arcor.de vodafone.de vodafonemail.de online.de onlinehome.de kabelmail.de unitybox.de o2online.de o2mail.de alice.de alice-dsl.net netcologne.de ewetel.net ewe.net
    osnanet.de versanet.de posteo.de posteo.net posteo.at posteo.ch mailbox.org mail.ch bluewin.ch hispeed.ch sunrise.ch aon.at a1.net chello.at drei.at inode.at utanet.at
    fastmail.com fastmail.fm fastmail.co.uk fastmail.de zoho.com zoho.eu zohomail.com zohomail.eu hey.com hushmail.com tutanota.com tutanota.de tutamail.com tuta.io tuta.com keemail.me runbox.com
    disroot.org riseup.net mailfence.com startmail.com duck.com mozmail.com simplelogin.com simplelogin.co slmail.me aleeas.com anonaddy.com anonaddy.me addy.io relay.firefox.com privaterelay.appleid.com
    comcast.net xfinity.com att.net sbcglobal.net bellsouth.net pacbell.net ameritech.net verizon.net cox.net charter.net spectrum.net roadrunner.com rr.com earthlink.net mindspring.com netzero.net juno.com
    centurylink.net centurytel.net windstream.net frontier.com frontiernet.net optonline.net optimum.net suddenlink.net embarqmail.com q.com
    rogers.com bell.net sympatico.ca shaw.ca telus.net videotron.ca cogeco.ca eastlink.ca
    btinternet.com btopenworld.com bt.com sky.com talktalk.net tiscali.co.uk virginmedia.com virgin.net ntlworld.com blueyonder.co.uk plusnet.com plus.net o2.co.uk eircom.net
    orange.fr wanadoo.fr free.fr sfr.fr neuf.fr laposte.net bbox.fr numericable.fr club-internet.fr libero.it virgilio.it alice.it tin.it tim.it tiscali.it fastwebnet.it inwind.it iol.it email.it
    telefonica.net movistar.es orange.es ono.com terra.es sapo.pt mail.pt ziggo.nl kpnmail.nl kpnplanet.nl planet.nl hetnet.nl home.nl xs4all.nl upcmail.nl casema.nl chello.nl tele2.nl
    telenet.be skynet.be proximus.be scarlet.be telia.com bredband.net spray.se comhem.se online.no tele2.se mail.dk tdcadsl.dk jubii.dk ofir.dk elisanet.fi kolumbus.fi luukku.com suomi24.fi
    wp.pl o2.pl onet.pl onet.eu op.pl poczta.onet.pl interia.pl interia.eu gazeta.pl tlen.pl seznam.cz email.cz centrum.cz post.cz volny.cz centrum.sk azet.sk zoznam.sk freemail.hu citromail.hu
    abv.bg mail.bg dir.bg yandex.com yandex.ru ya.ru rambler.ru ukr.net i.ua mail.ee otenet.gr mynet.com
    bigpond.com bigpond.net.au optusnet.com.au iinet.net.au tpg.com.au internode.on.net westnet.com.au xtra.co.nz slingshot.co.nz
    qq.com foxmail.com 163.com 126.com yeah.net sina.com sina.cn sohu.com aliyun.com 139.com 189.cn naver.com daum.net hanmail.net kakao.com nate.com docomo.ne.jp ezweb.ne.jp au.com softbank.ne.jp i.softbank.jp nifty.com
    rediffmail.com singnet.com.sg pchome.com.tw hinet.net netvigator.com uol.com.br bol.com.br terra.com.br ig.com.br globo.com walla.co.il walla.com
""".split())
# Endings that domains are registered under, such as co.uk: nobody owns one, so nobody is alone at one.
ENDINGS = frozenset(('ac', 'co', 'com', 'edu', 'gob', 'gov', 'mil', 'net', 'org'))  # with any two-letter country after it
MORE_ENDINGS = frozenset(('me.uk', 'ltd.uk', 'plc.uk', 'nhs.uk', 'sch.uk', 'or.at', 'gv.at', 'id.au', 'asn.au', 'ne.jp', 'or.jp', 'go.jp', 'ne.kr', 'or.kr', 'go.kr', 'pe.kr',
                          'nom.br', 'nom.es', 'web.za', 'gen.nz', 'geek.nz', 'in.th', 'firm.in', 'gen.in', 'ind.in', 'uk.com', 'us.com', 'eu.com', 'de.com', 'uk.net', 'eu.org'))


def ending_only(domain: str) -> bool:
    first, _, rest = domain.partition('.')
    return domain in MORE_ENDINGS or first in ENDINGS and len(rest) == 2


def institution(domain: str) -> bool:
    """A school, university, government or armed force, such as example.edu, example.ac.uk or example.gov.au. Nobody is
    alone at one, and an address there is often the one a person uses for everything."""
    *_, before, last = [''] + domain.split('.')
    return last in ('edu', 'gov', 'mil') or len(last) == 2 and before in ('ac', 'edu', 'gov', 'gob', 'mil') or domain.endswith(('.sch.uk', '.nhs.uk'))


def bare_domain(answer: object) -> str:
    return unmarked(str(answer or '')).strip().lower().lstrip('*').lstrip('@')


def own_domain_slip(domain: str, email: object, email2: object = '', reply_only: object = False, alias_domain: object = '') -> str:
    """What is wrong with the domain you say only you use, or ''. The letter says so in your name and asks for every record
    under it, so at a shared domain it would be untrue and would ask for other people's records."""
    if not domain:
        return ''
    if not domain_like(domain):
        return 'That does not look like a domain, such as example.com.'
    if ending_only(domain):
        return 'Many domains end in ' + domain + '. Enter yours in full, such as example.' + domain + '.'
    if domain in PROVIDERS or institution(domain):
        return 'Other people have addresses at ' + domain + ' too. Enter only a domain nobody else uses.'
    at = '@' + domain
    if reply_only and unmarked(str(email or '')).strip().lower().endswith(at) or bare_domain(alias_domain) == domain:
        return ('Your letters are sent from an address at ' + domain + ' and say that it is not in the broker\'s records, so they cannot also ask for every address there. '
                'Send them from another domain, or leave ' + domain + ' out here.')
    if not any(address.lower().endswith(at) for address in own_emails({'email': unmarked(str(email or '')), 'email2': unmarked(str(email2 or ''))})):
        return 'None of the email addresses you gave is at ' + domain + '. Enter a domain that one of them is at.'
    return ''


def slip(field: str, answer: object, email: object = '', email2: object = '', reply_only: object = False, alias_domain: object = '') -> str:
    """What is wrong with one setup answer taken on its own, or '' when nothing is. Setup asks that question again at
    once, so a slip is put right where it was made and not after the last question. `email` is the first address; the
    answers after it are read only to judge the domain only you use."""
    answer, email = unmarked(str(answer or '')).strip(), unmarked(str(email))
    addresses = [part.strip() for part in answer.split(',') if part.strip()] if field == 'email2' else [answer]
    if field == 'name' and not any(c.isalpha() for c in answer):
        return 'Enter your full legal name as you use it.'
    if field in ('email', 'email2') and not all(address_like(address) for address in addresses):
        return 'That does not look like an email address.'
    if field == 'email2' and email.strip().lower() in (address.lower() for address in addresses):
        return 'The other email has to be different from the first one.'
    if field == 'alias_domain' and answer and not domain_like(answer.lower().lstrip('@')):
        return 'That does not look like a domain, such as optout.example.com.'
    if field == 'own_domain':
        return own_domain_slip(bare_domain(answer), email, email2, reply_only, alias_domain)
    if not showable(' '.join(answer.split())):
        return UNSHOWABLE
    return ''


def set_profile(state: State, name: object, email: object, city: object, region: object, country: object, place: str, email2: object = '', reply_only: object = False, alias_domain: object = '', own_domain: object = '') -> Profile:
    """reply_only: `email` is a mailbox made only for these requests, so no broker can hold it. Letters then give
    brokers only the addresses in `email2` to find you by, and ask them not to add the new address to your records.
    alias_domain: your own catch-all domain; each broker is then written from an address of its own there.
    own_domain: a domain only you use; letters then also ask for records under any other address at it."""
    name, email, email2, city, region, country, alias_domain = (unmarked(detail) if isinstance(detail, str) else detail for detail in (name, email, email2, city, region, country, alias_domain))
    place = regions.alias(str(place)) or place
    location = regions.alias(str(country))
    if location and location != place:
        raise errors.Oops(regions.CHECK + ' Country or territory matches ' + laws.PLACES[location][0] + '.')
    name = ' '.join(name.split()) if isinstance(name, str) else ''
    email, reply_only, alias_domain = str(email).strip(), reply_only is True, str(alias_domain or '').strip().lower().lstrip('@')
    own_domain = bare_domain(own_domain)
    others = [address.strip() for address in str(email2 or '').split(',') if address.strip()]  # brokers may hold several
    email2 = ', '.join(others)
    checks = [(any(c.isalpha() for c in name), 'Enter your full legal name as you use it.'), (all(address_like(address) for address in [email] + others), 'That does not look like an email address.'),
              (email.lower() not in (address.lower() for address in others), 'The other email has to be different from the first one.'), (place in laws.PLACES, 'Where you live must be one of: ' + ', '.join(laws.PLACES)),
              (email2 or not reply_only, 'An address used only for privacy requests needs the address brokers know as the other email, so they can find you.'),
              (not alias_domain or domain_like(alias_domain), 'That does not look like a domain, such as optout.example.com.'),
              (all(showable(' '.join(str(detail).split())) for detail in (name, email, email2, city, region, country)), UNSHOWABLE)]
    wrong_domain = own_domain_slip(own_domain, email, email2, reply_only, alias_domain)
    checks.append((not wrong_domain, wrong_domain))
    if not all(fine for fine, _ in checks):
        raise errors.Oops(next(why for fine, why in checks if not fine))
    previous = state.get('profile') or {}
    if previous.get('place') != place and (place in regions.PLACES or regions.region(previous)):
        state.pop('regional_work', None)
        state['business'] = False  # no carry-over of a broad work-contact choice to a new region
    profile = {'name': name, 'email': email, **({'email2': email2} if email2 else {}), **({'alias_domain': alias_domain} if alias_domain else {}), **({'own_domain': own_domain} if own_domain else {}), 'city': ' '.join(str(city).split()), 'region': ' '.join(str(region).split()), 'country': ' '.join(str(country).split()), 'place': place, **({'reply_only': True} if reply_only else {})}
    if previous.get('place') == place:
        if previous.get('batch_country') and not profile['country']:
            profile['batch_country'] = previous['batch_country']
        if previous.get('batch_state') and not profile['region']:
            profile['batch_state'] = previous['batch_state']
    if previous.get('language'):
        profile['language'] = previous['language']
    state['profile'] = profile
    return state['profile']


def own_emails(profile: Profile) -> list[str]:
    return [address.strip() for address in [profile.get('email') or ''] + str(profile.get('email2') or '').split(',') if address.strip()]


LEGAL = {'inc', 'llc', 'ltd', 'pty', 'limited', 'co', 'corp', 'corporation', 'lp', 'llp', 'plc', 'gmbh', 'bv', 'sa', 'and', 'its', 'the', 'of', 'subsidiaries', 'affiliates', 'formerly'}


def for_broker(profile: Profile, broker: Broker) -> Profile:
    """With your own catch-all domain, each broker gets an address of its own, such as spokeo@optout.example.com, named after it: mail
    sold on from it names the broker that sold it. It is reply-only: the letter still finds you by the addresses brokers know."""
    if not profile.get('alias_domain'):
        return profile
    words = [w for w in re.findall(r'[a-z0-9]+', str(broker.get('name', '')).lower().replace('.', '')) if w not in LEGAL]
    local = '-'.join(words[:3])[:40].strip('-') or 'broker'
    return {**profile, 'email': local + '@' + profile['alias_domain'], 'email2': ', '.join(lookup_emails(profile)), 'reply_only': True}


def lookup_emails(profile: Profile) -> list[str]:
    """The addresses a broker is given to find you by. A mailbox made only for these requests is never one of them:
    no broker can hold it, and listing it would hand them a new address tied to your name."""
    return own_emails({'email2': profile['email2']}) if profile.get('reply_only') and profile.get('email2') else own_emails(profile)


def reply_only_note(profile: Profile) -> str:
    return ('I am writing from ' + profile['email'] + ', an address I use only for privacy requests. It is not in your records; '
            'please do not add it to them or link it to me, and use it only to reply to this request.') if profile.get('reply_only') else ''


def own_domain_note(profile: Profile) -> str:
    return ('I am the only person who uses the domain ' + profile['own_domain'] + '. This request also covers records under any other email address ending in @'
            + profile['own_domain'] + ', including variants such as name+tag.') if profile.get('own_domain') else ''


DROP_TIP = ('You live in California, so use the state\'s own free service as well: DROP, at https://privacy.ca.gov/drop/ . One request there reaches every data broker '
            'registered in California, and they have to check it again at least every 45 days. It asks for your name, date of birth and ZIP code. '
            'This tool still covers brokers registered elsewhere, and it reads and answers what brokers write back.')


MORE = [(('california',), DROP_TIP),  # more than brokers: each step is free, and each line was read on the official page it links to
        (('california',), 'Turn on Global Privacy Control in your browser; Brave, DuckDuckGo and Firefox have it built in. California says covered businesses must honour it as your request not to sell or share your data. https://oag.ca.gov/privacy/ccpa/gpc'),
        (('new_jersey',), 'Turn on Global Privacy Control in your browser; Brave, DuckDuckGo and Firefox have it built in. Since 15 July 2025, a company that sells personal data or uses it for targeted advertising must let New Jersey consumers opt out through a user-selected universal opt-out mechanism (N.J.S.A. 56:8-166.11(b)(1), six months after the Act took effect on 15 January 2025). https://pub.njleg.gov/bills/2022/PL23/266_.HTM'),
        (('minnesota',), 'Turn on Global Privacy Control in your browser; Brave, DuckDuckGo and Firefox have it built in. Since 31 July 2025, a controller must let Minnesota consumers opt out of targeted advertising and the sale of their personal data through an opt-out preference signal (Minnesota Statutes, section 325M.14, subdivision 3). https://www.revisor.mn.gov/statutes/cite/325M.14'),
        (('new_hampshire',), 'Turn on Global Privacy Control in your browser; Brave, DuckDuckGo and Firefox have it built in. Since 1 January 2025, a controller must let New Hampshire consumers opt out of targeted advertising and the sale of their personal data through an opt-out preference signal (RSA 507-H:6, V(a)(1)(B)). https://gc.nh.gov/rsa/html/LII/507-H/507-H-6.htm'),
        (('oregon',), 'Turn on Global Privacy Control in your browser; Brave, DuckDuckGo and Firefox have it built in. Since 1 January 2026, a controller must let Oregon consumers send a signal that they opt out of the sale of their personal data or targeted advertising (ORS 646A.578(5)(c); Oregon Laws 2023, chapter 369, section 15(2)). https://www.oregonlegislature.gov/bills_laws/ors/ors646A.html'),
        (('delaware',), 'Turn on Global Privacy Control in your browser; Brave, DuckDuckGo and Firefox have it built in. Since 1 January 2026, a controller must let Delaware consumers opt out of targeted advertising and the sale of their personal data through an opt-out preference signal (6 Del. C. section 12D-106(e)(1)). https://delcode.delaware.gov/title6/c012d/index.html'),
        (('montana',), 'Turn on Global Privacy Control in your browser; Brave, DuckDuckGo and Firefox have it built in. Since 1 January 2025, a controller must let Montana consumers opt out of targeted advertising and the sale of their personal data through an opt-out preference signal (MCA 30-14-2809(3)(b)). https://mca.legmt.gov/bills/mca/title_0300/chapter_0140/part_0280/section_0090/0300-0140-0280-0090.html'),
        (('colorado',), 'Turn on Global Privacy Control in your browser; Brave, DuckDuckGo and Firefox have it built in. Since 1 July 2024, a controller that sells personal data or uses it for targeted advertising must let Colorado consumers opt out through a user-selected universal opt-out mechanism (C.R.S. 6-1-1306(1)(a)(IV)(B)). https://leg.colorado.gov/sites/default/files/images/olls/crs2024-title-06.pdf'),
        (('connecticut',), 'Turn on Global Privacy Control in your browser; Brave, DuckDuckGo and Firefox have it built in. Since 1 January 2025, a controller must let Connecticut consumers opt out of targeted advertising and the sale of their personal data through an opt-out preference signal (Conn. Gen. Stat. section 42-520, as amended by Public Act 25-113). https://www.cga.ct.gov/2026/sup/chap_743jj.htm'),
        (laws.US_PLACES, "Look up a broker by name or record number in Vermont's public registry. Check its listed opt-out methods before sending a request. https://bizfilings.vermont.gov/databrokersearch/Search"),
        (laws.US_PLACES, 'Stop sales calls: the National Do Not Call Registry is free and never expires. Register online, or by phone from the number you want listed. It does not stop scammers. https://consumer.ftc.gov/articles/national-do-not-call-registry-faqs'),
        (laws.US_PLACES, 'Freeze your credit: free at Equifax, Experian and TransUnion, each one separately. Nobody can open a new credit account in your name until you lift it. https://consumer.ftc.gov/articles/credit-freezes-and-fraud-alerts'),
        (laws.US_PLACES, 'Identity stolen? Report it to the FTC and get a free recovery plan with the letters already filled in. https://consumer.ftc.gov/articles/what-know-about-identity-theft'),
        (('quebec', 'canada_other'), 'Stop sales calls: the National Do Not Call List is free and your number stays on it permanently. Telemarketers get 31 days to comply; charities, political parties and pollsters are exempt. https://lnnte-dncl.gc.ca/en'),
        (('quebec', 'canada_other'), 'See what the credit bureaus hold on you: the report is free from both Equifax and TransUnion. https://www.canada.ca/en/financial-consumer-agency/services/credit-reports-score/order-credit-report.html'),
        (('uk',), 'Stop sales calls: register your landline or mobile with the Telephone Preference Service, free of charge. https://ico.org.uk/for-the-public/nuisance-calls/'),
        (('uk',), 'Stop addressed marketing mail: the Mailing Preference Service is free and takes up to three months to work fully. It does not cover mail to "The Occupier". https://www.mpsonline.org.uk/'),
        (('australia',), 'Stop telemarketing calls: register your personal phone, mobile or fax number on the Do Not Call Register. It is free, and telemarketers have 30 days to stop. Registered charities may still call, and it does not stop scams or SMS marketing. https://www.donotcall.gov.au/consumers/faqs-for-consumers/'),
        (('australia',), 'See what the credit reporting bodies hold on you: each must give you your credit report free once every 3 months. https://www.oaic.gov.au/privacy/your-privacy-rights/credit-reporting/access-your-credit-report'),
        (('australia',), 'Victim of fraud, or likely to be? Ask a credit reporting body to ban your credit report. The ban lasts 21 days and can be extended. https://www.oaic.gov.au/privacy/your-privacy-rights/credit-reporting/fraud-and-your-credit-report'),
        (('australia',), 'Identity stolen? IDCARE, the national identity and cyber support service, helps individuals free of charge. https://www.idcare.org/'),
        (('new_zealand',), 'Stop marketing calls and addressed marketing mail: the Marketing Association\'s Do Not Call and Do Not Mail lists are free for consumers. Not every company subscribes, they do not stop calls from overseas or mail from organisations you already deal with, and each person in a household registers separately. Credit providers that have a credit reporter pre-screen their marketing lists must leave out the names on the Do Not Mail list (Credit Reporting Privacy Code 2020, Schedule 10). https://marketing.org.nz/do-not-call-do-not-mail'),
        (('new_zealand',), 'See what the credit reporters hold on you: Centrix, Equifax and Experian (formerly illion) must each answer within 10 working days, and the report is free unless you ask for it within 3 working days, which may cost up to $10 (Credit Reporting Privacy Code 2020, rule 6 and clause 6). Links to all three: https://www.privacy.org.nz/privacy-principles/codes-of-practice/credit-reporting-privacy-code-2020/'),
        (('new_zealand',), 'Victim of fraud, or likely to be? Ask each credit reporter to suppress your credit report, free of charge. It lasts 10 working days at first, and you can ask for it to be extended for at least 12 months or indefinitely (Credit Reporting Privacy Code 2020, Schedule 8). https://www.privacy.org.nz/privacy-principles/codes-of-practice/credit-reporting-privacy-code-2020/credit-reporting-privacy-code-2020-in-force-1-may-2026/'),
        (('new_zealand',), 'Identity stolen, or scammed? IDCARE, the identity and cyber support service, takes calls from New Zealand on 0800 121 068. https://www.idcare.org/'),
        (('new_zealand',), 'Got a phishing email or text, or another online scam? Report it to the National Cyber Security Centre, online or by phone. https://www.ncsc.govt.nz/report/'),
        (('south_korea',), 'For a dispute over your personal information, you can apply to the Personal Information Dispute Mediation Committee online or in writing. The PIPC explains the process at https://pipc.go.kr/eng/user/lgp/ntp/dpm/introduction.do'),
        (('singapore',), 'Choose which telemarketing calls, texts and faxes to block for your Singapore number on the Do Not Call Registry. You can register for each separately at https://www.dnc.gov.sg/consumer/register'),
        (('china',), 'Use optout cn to object to marketing. For an app collecting personal information improperly, check the reporting options at https://12321.cn/user'),
        (('macao',), 'Use optout mo --lang pt or optout mo for a marketing objection. For complaints see the Personal Data Protection Bureau at https://www.dspdp.gov.mo/en/complaints.html'),
        (('hong_kong',), 'Hong Kong has separate do-not-call registers for commercial faxes, short messages and pre-recorded telephone messages. See https://www.ofca.gov.hk/en/consumer_focus/guide/others/uemo/dnc_public/public_info_dnc/index.html'),
        (('taiwan',), 'You can check your personal credit score in Chinese through the Joint Credit Information Center. The first score-only inquiry each calendar year is free. See https://www.jcic.org.tw/main_en/docDetail.aspx?docid=142&pid=393&uid=398'),
        (('philippines',), 'The NPC page on data subject rights explains access, rectification, objection and erasure or blocking, and links the complaint form. https://privacy.gov.ph/data-subject-rights/'),
        (('india',), 'Choose which sales calls and messages can reach you: register your preference with TRAI\'s Customer Preference Registration Facility by SMS or a call to 1909, or through an app TRAI has approved. You can pick categories, times of day and days of the week. https://trai.gov.in/preference-registration'),
        (('india',), 'See what the credit bureaus hold on you: under the Reserve Bank of India\'s directions, each of the four credit information companies (CRIF, Equifax, Experian and TransUnion CIBIL) must give you one free full credit report, with your credit score, once a year (January to December), and show the link for it on its home page: https://rbi.org.in/Scripts/BS_ViewMasDirections.aspx?id=12926'),
        (('turkey',), 'Planning to take a refusal to the Board? Under the Communiqué on applications to the data controller (Article 5), an email counts only if it comes from an address you gave the company before and it holds on file; otherwise send the request in writing, by registered email (KEP), or with a secure electronic or mobile signature. Article 5(2) also asks for your T.C. identity number (or, for a foreigner, nationality and passport number) and an address for notices, which this tool\'s letters leave out. https://www.resmigazete.gov.tr/eskiler/2018/03/20180310-6.htm'),
        (('eu',), 'Any organisation, not only a broker, has one month to answer a deletion request (two more for a complex one) and cannot charge for an ordinary one. No answer? Complain to your data protection authority: https://www.edpb.europa.eu/about-edpb/about-edpb/members_en'),
        (('austria',), 'The free WKO Robinsonliste covers personally addressed advertising mail from address publishers and direct marketing companies based in Austria. '
                       'WKO shares the contact details you register with those firms so they can suppress your address. '
                       'It does not cover unaddressed leaflets, email or companies based abroad. Register yourself at https://www.wko.at/robinsonliste'),
        (('netherlands',), 'The free Postfilter register covers unsolicited addressed advertising mail. '
                           'Postfilter shares the address you register, and your name if you add it, with participating companies and organisations so they can remove you from their mailing files. '
                           'It does not cover unaddressed leaflets. A company you are a customer of can still send advertising until you object to that company directly. '
                           'A registration without an account lasts 2 years, and one with an account 6 years. Register yourself at https://postfilter.nl/over-postfilter'),
        (('spain',), 'To limit unwanted advertising, you can sign up for free with Lista Robinson or Lista Stop Publicidad. Registration takes effect from the second month. Under Article 23(4) of the LOPDGDD, direct marketers must check the relevant lists unless you consented to receive their messages. The AEPD links to both lists at https://www.aepd.es/areas-de-actuacion/publicidad-no-deseada'),
        (('sweden',), 'A reklamspärr stops SPAR, the Swedish state\'s address register, from giving out your details for addressed advertising. '
                      'Register online with Swedish e-ID, or write to Skatteverket SPAR, 205 30 Malmö. No confirmation is sent. '
                      'It can take up to 3 months before you notice less advertising, and the block stays until you remove it. '
                      'It only affects advertising that takes its addresses from SPAR, not surveys, political mail or public information. '
                      'https://www.statenspersonadressregister.se/personuppgifter/reklamspaerr/'),
        (('sweden',), 'NIX-Telefon is a register of Swedish landline and mobile numbers that companies must check before sales, marketing or fundraising calls. '
                      'You pay only for the call: ring 077-228 00 00 from the number you want to block, or register a mobile number on the site. It can take up to 2 months to work fully. '
                      'Companies you are a customer of can still call. The block lasts until you remove it or the number changes hands. https://www.nixtelefon.org/sa-nixar-du/'),
        (('sweden',), 'NIX adresserat, run by the trade body SWEDMA, stops addressed advertising mail from companies you are not a customer of. '
                      'Registering with BankID is free; the paper form costs the postage. It can take up to 3 months to work fully. '
                      'It does not cover unaddressed mail, surveys, political mail or public information. '
                      'https://www.swedma.se/reklamsparr-nix-direktmarknadsforing/nix-adresserat-sparregistret-for-att-stoppa-adresserad-direktreklam/')]


def more(state: State) -> list[str]:
    from . import registry
    place = need_profile(state)['place']
    if regions.region(state['profile']) and not regions.consistent(state['profile']):
        return [regions.CHECK]
    steps = [text for places, text in MORE if place in places]
    if place in regions.PLACES:
        return steps + [b['name'] + ' — ' + b['instructions']['en'] + ' ' + b['rights_url'] for b in regions.manual(place)]
    return steps + registry.identifier_steps(place)


def need_profile(state: State) -> Profile:
    if not state.get('profile'):
        raise errors.Oops('Tell me who you are first: run "setup".')
    return state['profile']


def law_of(state: State) -> str:
    return laws.applicable(laws.PLACES[need_profile(state)['place']][1])
