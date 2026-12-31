"""The letters: first requests, reminders, answers to excuses and the final notice."""

from __future__ import annotations

from . import clock, errors, laws, optouts, person, regions
from .shapes import Broker, Profile, Request


def details(profile: Profile) -> list[str]:
    location = where(profile)
    emails = person.lookup_emails(profile)
    return (['  Full legal name: ' + profile['name'], '  Email address: ' + emails[0]] + ['  Other email address: ' + address for address in emails[1:]] + ['  Location (no street address): ' + location] * bool(location)
            + ['  Phone number I have with you: ' + profile['phone'] for _ in [1] if profile.get('phone')])


def where(profile: Profile) -> str:
    return ', '.join(profile[key] for key in ('city', 'region', 'country') if profile.get(key))


BROKER_ASK = 'This request covers all records you hold about me, not just a single listing. Please locate only records matching me and the details below; do not affect people who share my name. Delete matching personal information, opt me out of its sale or sharing, and keep only the minimum suppression record needed to prevent re-listing. If you hold no matching record, please confirm that.'
# A platform is not a broker: you probably hold an account there. By default the letter leaves the account alone.
APP_KEEP = 'I am limiting this request. I hold or may hold an account with you, and I am not asking you to close it or to delete what I keep in it. Please apply the request above to the personal information you hold about me outside that account, such as information obtained from other companies, from other websites and apps, or from other people, and to any sale, sharing or use of my personal information for targeted advertising. If you hold nothing of that kind, please confirm that.'
# A phone company is yours: the letter keeps the line and the account, and stops everything else they do with them.
TEL_KEEP = ('I am limiting this request. I am, or was, your customer, and I am not asking you to close my account, end my service, or delete what you need to provide it, '
            'bill me or meet a legal duty. Please apply the request above as follows. Stop selling and sharing my personal information, and stop using it for targeted '
            'advertising or in any advertising, marketing, analytics or insights program, including one I was placed in by default. Do not use my call records, my location '
            'or the other information your network holds about my use of it to market to me or to anyone else, and treat this as my opt-out from that use{cpni}. I withdraw any '
            'consent I gave to those uses. Remove me from your telemarketing, direct mail, marketing email and text lists. Leave my information out of anything you sell, license '
            'or share with other companies. Please apply this to every line and service on my account, and confirm what you changed.')
CPNI = ' (my customer proprietary network information, or CPNI)'
TEL_FORM = ('Opt me out of the sale and sharing of my personal information and of targeted advertising, and do not use my call records or location to market to me. '
            'Keep my account and service as they are.')
APP_ALL = 'This request covers everything: any account registered to the email address below, everything in it, and any other personal information you hold about me. I understand that this closes the account and cannot be undone. If you need me to confirm it from inside the account, tell me how.'


def regional_body(profile: Profile, law: str, ref: str, broker: Broker | None = None) -> str:
    """Select the minimum relevant details for this service, never optional location fields."""
    code = regions.PLACES[profile['place']]
    language = next(iter(optouts.REQUESTS[code]))
    local = optouts.TAIWAN_PROFILE if code == 'tw' else optouts.PROFILE[language]
    lookup = ', '.join(person.lookup_emails(profile))
    kind = (broker or {}).get('category')
    if kind == 'advertising':
        return '\n\n'.join([
            '請停止使用或分享與我在此表格中核實的資料相關的個人資料作個人化廣告用途。請刪除相關的廣告檔案，並確認處理結果。',
            'Please stop using or sharing my information for personalised advertising. Delete the advertising profile '
            'associated with the details I verify on this form and confirm the result.',
            'Reference ' + ref,
        ])
    if kind == 'device':
        return '\n\n'.join([
            '本人希望退出贵方的终端设备数据分析和个性化营销，撤回对这些用途的同意。请停止为此收集和使用本人设备数据。'
            '如需识别设备，请提供官方安全核验入口或应用内操作步骤。此邮箱仅用于回复，请勿将其与设备关联。请勿注销账号。',
            'I withdraw consent to device analytics and personalised marketing. Please stop collecting and using my device data for these purposes. '
            'If you need to identify a device, please provide secure verification or in-app steps. Use this mailbox for replies only. Leave my account open.',
            'Reference ' + ref,
        ])
    if kind == 'number':
        number = profile.get('regional_number', '')
        if code == 'cn':
            return '\n\n'.join([
                '请核查我在本表中提交的本人号码及其标记。如标记有误，请更正或移除该标记。请告知核查结果。',
                'Please review the label on my own number entered on this form. Please correct or remove any inaccurate label and confirm the result.',
                'Reference ' + ref,
            ])
        return '\n\n'.join(filter(None, [
            '請覆核下列本人使用的電話號碼。請移除公開顯示的個人資料及不正確的標記。如須核實號碼持有人身分，請提供安全的驗證方式。' if number else
            '請覆核原申請中本人電話號碼的標記，並提供安全的身分核實方式。',
            number,
            'Please review my own number, remove publicly displayed personal details and correct any inaccurate label. '
            'Please tell me how to verify ownership securely. Use my email only to respond.',
            'Reference ' + ref,
        ]))
    if kind == 'verification':
        return '\n\n'.join([
            '请从我选定的企业页面移除误用的本人联系方式。我会在贵方网站核验该联系方式。',
            'Please remove my contact details from the incorrect company listings I select after verifying the contact on your site.',
            'Reference ' + ref,
        ])
    if kind == 'directory':
        local_request = ('请从我所指的名录页面移除我的个人联系方式，并停止将其用于营销。' if code == 'cn' else
                         '請從指定的名錄頁面移除我的個人聯絡資料，並停止用於推廣。')
        return '\n\n'.join([local_request, 'Please remove my personal contact details from the listing I identify and stop using them for marketing.',
                            'Reference ' + ref])
    if kind == 'contacts':
        return '\n\n'.join(filter(None, [
            '依貴公司臺灣隱私權聲明「合作廠商行銷」一節，請將本人的個人商業聯繫資料從商業聯繫資料庫移除，並確認結果。本申請不涉及公司資料或信用紀錄。',
            lookup, 'Please remove my personal business contact details from your Taiwan business contact database and confirm removal. '
            'Leave company information and credit records unchanged.',
            person.reply_only_note(profile), profile['name'], 'Reference ' + ref,
        ]))
    if kind == 'listing':
        return '\n\n'.join(filter(None, [
            '请仅为核查本次申请使用以下邮箱：' + lookup + '。如贵方在企业名录、人员档案或销售线索中提供了我的联系方式，请停止展示和提供，并防止再次收录。'
            '如需其他信息，请先告知核验方式。本人不要求更改企业登记、他人资料或注销账号。',
            'If my contact details appear in a company listing, personal profile or sales lead, please suppress them and prevent re-listing. '
            'Use the email details above only to locate my record. Leave the official register, other people’s records and my account intact.',
            person.reply_only_note(profile), profile['name'], 'Reference ' + ref,
        ]))
    if broker and broker.get('category') == 'marketing':
        request = ('请将我的个人联系方式从贵方对外提供的企业营销名单中移除。本申请仅涉及营销名单，无需更改信用、合规或登记记录。' if code == 'cn' else
                   '請將我的個人聯絡資料從貴機構提供予客戶的商業促銷名單中移除。本要求只涉及促銷名單，毋須更改信貸、合規或登記紀錄。')
        return '\n\n'.join(filter(None, [
            request, lookup,
            'Please exclude my business contact details from all lists licensed for B2B marketing. '
            'Please confirm suppression. I am not disputing any credit, compliance or registration record.',
            person.reply_only_note(profile), profile['name'], 'Reference ' + ref,
        ]))
    return '\n\n'.join(filter(None, [
        *optouts.REQUESTS[code][language], optouts.filled(local[1], lookup),
        laws.request_text(law), optouts.filled(optouts.PROFILE['en'][1], lookup),
        person.reply_only_note(profile), profile['name'], 'Reference ' + ref,
    ]))


def local_reply(profile: Profile, request: Request, kind: str) -> str:
    code = regions.PLACES[profile['place']]
    _, body = optouts.template(code, kind=kind)
    return optouts.filled(body, clock.day(request['sent_at']) + ' (' + request['ref'] + ')')


# The text two German speakers reviewed (issue 122). docs/german-letter-review.md has it too, and a test compares them.
GERMAN_SUBJECT = 'Antrag auf Löschung (Art. 17 DSGVO) und Widerspruch gegen Direktwerbung (Art. 21 DSGVO): ['
GERMAN_REQUEST = (
    'Sehr geehrte Damen und Herren,',
    'hiermit mache ich als betroffene Person meine Rechte nach der Datenschutz-Grundverordnung (DSGVO) geltend.',
    'Ich widerspreche gemäß Art. 21 Abs. 2 DSGVO der Verarbeitung meiner personenbezogenen Daten für Zwecke der Direktwerbung, einschließlich des damit verbundenen Profilings. Nach Art. 21 Abs. 3 DSGVO dürfen meine Daten danach „nicht mehr für diese Zwecke verarbeitet“ werden. Soweit Ihre Verarbeitung auf meiner Einwilligung beruht, widerrufe ich diese gemäß Art. 7 Abs. 3 DSGVO mit Wirkung für die Zukunft.',
    'Ich verlange gemäß Art. 17 Abs. 1 DSGVO, dass Sie alle personenbezogenen Daten, die Sie über mich verarbeiten, „unverzüglich“ löschen, insbesondere nach Art. 17 Abs. 1 lit. c DSGVO aufgrund meines Widerspruchs. Bitte stellen Sie auch jede Veröffentlichung, jeden Verkauf und jede Weitergabe meiner Daten ein. Mein Antrag umfasst alle Einträge, die mich betreffen. Bitte achten Sie darauf, keine Daten namensgleicher Personen zu löschen oder zu verändern. Soweit Sie für eine dauerhafte Werbesperre Angaben über mich aufbewahren müssen, beschränken Sie diese bitte auf das unbedingt Notwendige und verwenden Sie sie ausschließlich für diesen Zweck.',
    'Bitte teilen Sie die Löschung gemäß Art. 19 DSGVO „allen Empfängern“ mit, denen Sie meine Daten offengelegt haben, es sei denn, dies erweist sich als unmöglich oder ist mit einem unverhältnismäßigen Aufwand verbunden, und nennen Sie mir diese Empfänger. Falls Sie meine Daten öffentlich gemacht haben und zur Löschung verpflichtet sind, ergreifen Sie bitte nach Art. 17 Abs. 2 DSGVO „angemessene Maßnahmen“, um andere Verantwortliche darüber zu informieren, dass ich die Löschung aller Links zu diesen Daten sowie von Kopien oder Replikationen verlange.',
    'Damit Sie meine Daten finden, nenne ich Ihnen folgende Angaben. Bitte verwenden Sie diese ausschließlich zur Bearbeitung meines Antrags.',
)
GERMAN_CLOSING = (
    'Bitte teilen Sie mir gemäß Art. 12 Abs. 3 DSGVO unverzüglich, spätestens „innerhalb eines Monats nach Eingang des Antrags“, mit, welche Maßnahmen Sie wann ergriffen haben. Sollten Sie eine zulässige Fristverlängerung benötigen, informieren Sie mich bitte innerhalb desselben Monats über die Gründe. Falls Sie meinem Antrag ganz oder teilweise nicht nachkommen, nennen Sie mir bitte die Gründe und die Möglichkeit, Beschwerde bei einer Aufsichtsbehörde einzulegen oder einen gerichtlichen Rechtsbehelf einzulegen (Art. 12 Abs. 4 DSGVO). Falls Sie keine Daten über mich gespeichert haben, genügt eine kurze Bestätigung.',
    'Mit freundlichen Grüßen',
)
GERMAN_LAWS = laws.EU_LETTER  # the EU letter word for word, so its reviewed German text


def german_letter(profile: Profile, ref: str) -> tuple[str, str]:
    emails = person.lookup_emails(profile)
    found_by = ['- Name: ' + profile['name'], '- E-Mail-Adresse: ' + emails[0]]
    if emails[1:]:
        found_by.append('- Weitere E-Mail-Adresse(n): ' + ', '.join(emails[1:]))
    if where(profile):
        found_by.append('- Wohnort: ' + where(profile))
    own_domain = ['Die Domain ' + profile['own_domain'] + ' wird ausschließlich von mir genutzt. Mein Antrag umfasst daher auch alle Daten zu allen weiteren E-Mail-Adressen, '
                  'die auf @' + profile['own_domain'] + ' enden, einschließlich Varianten wie name+zusatz@' + profile['own_domain'] + '.'] if profile.get('own_domain') else []
    reply_only = ['Ich verwende ' + profile['email'] + ' ausschließlich für Datenschutzanfragen. Bitte nutzen Sie diese Adresse nur für Ihre Antwort '
                  'und verknüpfen Sie sie nicht mit anderen Daten über mich.'] if profile.get('reply_only') else []
    return GERMAN_SUBJECT + ref + ']', '\n\n'.join([*GERMAN_REQUEST, '\n'.join(found_by), *own_domain, *reply_only, *GERMAN_CLOSING, profile['name'], 'Referenz: ' + ref])


def first_letter(profile: Profile, broker: Broker, law: str, ref: str, everything: bool | str | None = None) -> tuple[str, str]:
    """`everything` is None for a broker, True or False for a platform (all of it, or leave the account alone), and 'tel'
    for your own phone company."""
    if profile.get('place') in regions.PLACES:
        titles = {'listing': '申请屏蔽本人联系方式', 'device': '申请退出终端设备数据分析', 'number': '申請覆核本人號碼標記',
                  'contacts': '申請移除個人商業聯繫資料'}
        if broker.get('category') in titles:
            return titles[broker['category']] + ' / Privacy Request [' + ref + ']', regional_body(profile, law, ref, broker)
        kind = 'marketing' if broker.get('category') == 'marketing' else 'profile'
        title, _ = optouts.template(regions.PLACES[profile['place']], kind=kind)
        return title + ' / Privacy Request [' + ref + ']', regional_body(profile, law, ref, broker)
    if everything is None and law in GERMAN_LAWS and profile.get('language') == broker.get('language') == 'de':
        subject, body = german_letter(profile, ref)
        # A subject the company asks for on its own pages is used whatever the language of the letter (issue 24).
        return (broker['request_subject'] + ' [' + ref + ']' if broker.get('request_subject') else subject), body
    subject = (broker.get('request_subject') or laws.LAW_NAME[law] + ' from ' + profile['name']) + ' [' + ref + ']'
    body = '\n\n'.join([
        'To the privacy contact at ' + broker['name'] + ',',
        'I am ' + profile['name'] + '. This is my own request about my own personal information.',
        laws.request_text(law),
        tel_keep(broker) if everything == 'tel' else BROKER_ASK if everything is None else APP_ALL if everything else APP_KEEP,
        'Details, provided only so that you can locate my records:\n' + '\n'.join(details(profile)),
        *filter(None, [person.own_domain_note(profile), person.reply_only_note(profile)]),
        'Please reply to this address with confirmation of the action taken and the date it was completed, or the specific reason any part of this request is declined. Please do not use these details for any purpose other than processing this request.',
        'Reference ' + ref + '.',
        profile['name'],
    ])
    return subject, body


def tel_keep(broker: Broker) -> str:
    """The phone company's part of the letter. "CPNI" is a US term, so only a US carrier reads it."""
    return TEL_KEEP.format(cpni=CPNI if 'us_other' in broker.get('only', ()) else '')


def reminder_letter(profile: Profile, broker: Broker, law: str, request: Request) -> tuple[str, str]:
    local = []
    if profile.get('place') in regions.PLACES:
        if broker.get('mode') == 'named':
            local = ['请确认原申请的处理进度。如不能办理，请说明原因。' if profile['place'] == 'china' else
                     '請確認原有要求的處理進度。如未能辦理，請說明原因。']
        else:
            local = [local_reply(profile, request, 'followup')]
    if broker.get('regional') and broker.get('category') in ('device', 'number', 'verification'):
        return 'Re: ' + request['subject'], '\n\n'.join(local + [
            'Please confirm the status of my original request ' + request['ref'] + '. If any verification is outstanding, '
            'please explain how to complete it securely.'])
    return 'Re: ' + request['subject'], '\n\n'.join([
        *local,
        'To the privacy contact at ' + broker['name'] + ',',
        'I sent you a privacy request on ' + clock.day(request['sent_at']) + ' (reference ' + request['ref'] + '). That was ' + str(max(1, (clock.now() - request['sent_at']) // clock.DAY)) + ' days ago' + (' and I have no answer.' if request['state'] == 'sent' else ', and you have not confirmed that it was carried out.'),
        'Please act on it now and confirm the action taken and the date, or state the specific reason any part is declined. If you hold no record matching the details in that request, a reply saying so settles it.',
        profile['name'],
    ])


ANSWERS = {
    'form_broken': 'I could not complete your form or open the verification link. Please send a working link or tell me how to complete this request by email. Please keep the original request open.',
    'form_details': 'You have asked for additional personal information that I do not wish to provide. Please use the details in my original request and the information you already hold. If you need another way to verify the request, please offer one by email and explain what is necessary.',
    'use_form': 'You have directed this request to your web form or portal. I made it in writing to this address, which you publish for privacy matters. Please act on it using the details in my original request and the information you hold. If you will not accept a request by email, reply stating the legal requirement you rely on.',
    'wants_id': 'You have asked for an identity document. I do not agree to send one. Please verify this request from the details already provided and the information you hold. At the least, act on it as a request to stop publishing, selling and sharing the personal information that matches those details; that part discloses nothing to the requester. If you will not act without a document, reply stating the specific legal requirement you rely on.',
    'wants_details': 'Please act on my request using the details I provided and the information you already hold. If you need more information, please offer a way to proceed without it. If you found no matching record, a brief confirmation is enough.',
    'refused': 'You have declined this request. Please act on it at least as a request to stop publishing, selling and sharing the personal information that matches the details I provided. If you will not, reply stating the specific legal requirement you rely on.',
}
CCPA_OPT_OUT = 'California\'s regulations (11 CCR section 7026) do not allow a business to require a verifiable consumer request for an opt-out of sale or sharing.'


def answer_letter(profile: Profile, broker: Broker, law: str, request: Request, kind: str) -> tuple[str, str]:
    parts = ['To the privacy contact at ' + broker['name'] + ',', '', 'This concerns my privacy request ' + request['ref'] + ' of ' + clock.day(request['sent_at']) + '.', '', ANSWERS[kind]]
    if broker.get('regional') and broker.get('mode') == 'named' and kind in ('wants_id', 'refused'):
        parts[-1] = ('Please review only the contact details and purpose specified in my original request. '
                     'Please explain any refusal or offer a way to verify the request without sending an identity document.')
    if profile.get('place') in regions.PLACES and kind == 'wants_id':
        parts = [local_reply(profile, request, 'verify'), ''] + parts
    if law == 'ccpa' and kind in ('wants_id', 'refused'):
        parts += ['', CCPA_OPT_OUT]
    signature = [] if broker.get('regional') and broker.get('category') in ('device', 'number', 'verification') else ['', profile['name']]
    return 'Re: ' + request['subject'], '\n'.join(parts + signature)


def partial_letter(profile: Profile, broker: Broker, request: Request, kind: str, missing: list[str]) -> tuple[str, str]:
    """A follow-up to a confirmation that named only some of the addresses: it names only the ones left out."""
    said = {'done': 'confirmed that it was carried out', 'no_record': 'said you hold no record'}[kind]
    those = ' and '.join(missing) if len(missing) < 3 else ', '.join(missing[:-1]) + ' and ' + missing[-1]
    return 'Re: ' + request['subject'], '\n'.join([
        'To the privacy contact at ' + broker['name'] + ',', '',
        'This concerns my privacy request ' + request['ref'] + ' of ' + clock.day(request['sent_at']) + '.', '',
        'You ' + said + ' for some of the email addresses I gave you, but not for ' + ('this one' if len(missing) == 1 else 'these') + ': ' + those + '. '
        'My request covers every address in it. Please apply it to ' + ('that address' if len(missing) == 1 else 'those addresses') + ' too and confirm, '
        'or confirm that you hold no record under ' + ('it' if len(missing) == 1 else 'them') + '.', '',
        profile['name']])


def search_again_letter(profile: Profile, broker: Broker, request: Request, given: list[str]) -> tuple[str, str]:
    """A follow-up to "no data under that email address" (issue 258). It repeats only what the first letter already gave."""
    those = ' and '.join(given) if len(given) < 3 else ', '.join(given[:-1]) + ' and ' + given[-1]
    return 'Re: ' + request['subject'], '\n'.join([
        'To the privacy contact at ' + broker['name'] + ',', '',
        'This concerns my privacy request ' + request['ref'] + ' of ' + clock.day(request['sent_at']) + '.', '',
        'You said you found no data under an email address. My request also gave my full name, ' + profile['name'] + ', and '
        + ('this email address: ' if len(given) == 1 else 'these email addresses: ') + those + '. '
        + ('The address I am writing from is one I use only for privacy requests, so a search by it alone will not find my records. ' if profile.get('reply_only') else '')
        + 'Please search by all the details in my request, including my full name, and act on any record that matches me. '
        'If you have already done so, or still find nothing, a reply saying so settles it.', '',
        profile['name']])


def final_notice(profile: Profile, broker: Broker, law: str, request: Request) -> tuple[str, str]:
    regulator = laws.REGULATOR[law][0]
    if not regulator:
        raise errors.Oops(laws.REGULATOR[law][1])
    deadline = clock.day(clock.now() + laws.NOTICE_DAYS * clock.DAY)
    return 'Re: ' + request['subject'], '\n\n'.join([
        'To the privacy contact at ' + broker['name'] + ',',
        'This concerns my privacy request ' + request['ref'] + ' of ' + clock.day(request['sent_at']) + '. You have declined it again.',
        'I would like to settle this with you directly. Please act on the request, or reply with a way to verify it that I can complete by email, by ' + deadline + '.',
        'If the request is still refused after that date, I will file a complaint about this refusal with ' + regulator + ' and will include this request and your replies.',
        'If you hold no record matching the details I provided, a reply saying so settles this request.',
        profile['name'],
    ])


def form_text(profile: Profile, law: str, ref: str, key: str = '') -> str:
    if profile.get('place') in regions.PLACES:
        return regional_body(profile, law, ref, regions.reviewed(profile['place']).get(key))
    if regions.private_form({}, key):
        return 'Please remove my own matching record and stop sharing it. Reference ' + ref + '.'
    if key == 'more-serasa':
        return ('Sign in and use section 2 of the preferences page. Choose “Quero interromper” to stop '
                'sharing and processing for targeted offers, then confirm. “Quero retomar” restarts it. '
                'This choice leaves your credit records alone.')
    if key == 'more-marknadsinformation-analys-mia-ab':
        return ('Use the section “Registerutdrag och DM-spärr” for marketing suppression. '
                'The operator asks for Swedish identity details. Review its contact options yourself '
                'and keep your personal identity number out of this tool.')
    if key.startswith('tel-'):
        return TEL_FORM + ' Reference ' + ref + '. ' + profile['name']
    return laws.request_text(law) + ' Please locate only records matching me; do not affect people who share my name. Reference ' + ref + '. ' + profile['name']


ID_WALL = 'Your web form will not accept this request without a government identity document, which I do not agree to provide. This letter is my request, made in writing to the address you publish for privacy matters.'


def with_id_wall(body: str, ref: str) -> str:
    """A first letter that goes by email because the broker's form demanded ID says why, just before its reference.
    That is written in English only, so `body` has to be the English letter."""
    return body.replace('\n\nReference ' + ref + '.', '\n\n' + ID_WALL + '\n\nReference ' + ref + '.')
