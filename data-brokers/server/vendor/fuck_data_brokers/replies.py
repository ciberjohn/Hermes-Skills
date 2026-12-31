"""Reading what a broker wrote back: what the excuse means, and what to answer."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Sequence
from typing import Any

from . import addresses, clock, errors, formcheck, inbound, laws, outbound, person, records, regions, registry, storage, telecom, templates, tracker
from .shapes import Broker, Profile, Request, State


# A listing can disappear while the broker still keeps the data (issue 157).
SUPPRESSION = (r'\b(?:your (?:personal )?(?:data|information|listing|record|profile) (?:has been|was|is now) blocked from (?:future |further )?sharing'
               r'|(?:has|have) (?:now |since |already )?been (?:successfully )?(?:suppressed|opted[- ]out)'
               r'|(?:was|were|is now|are now) (?:suppressed|opted[- ]out)'
               r"|we(?: have|['’]ve)? (?:now |already )?(?:suppressed|opted you out)"
               r'|(?:opt[- ]?out|do[- ]not[- ](?:sell|share)) request (?:has been|was) (?:processed|completed)'
               r'|we (?:have )?(?:processed|completed) your do[- ]not[- ](?:sell|share) request'
               r'|request types? (?:that )?we (?:have )?(?:processed|completed|fulfilled): (?:1[.)] )?do not (?:sell|share) my personal information(?= *(?:[.!;]|$))'
               # Issue 279: "Your Do Not Sell or Share Request at [company] was Resolved. [Company] resolved your Do Not Sell or Share
               # My Personal Information request." The sentence ends there: "resolved as denied" settles nothing.
               r'|do[- ]not[- ](?:sell|share)(?: or (?:sell|share))?(?: my personal information)? request(?: (?:at|with|to|for) [\w.&-]{1,40}(?: [\w.&-]{1,40}){0,3}?)? (?:was|has been|is) resolved(?= *(?:[.!;]|$))'
               r'|\bresolved your do[- ]not[- ](?:sell|share)(?: or (?:sell|share))?(?: my personal information)? request(?= *(?:[.!;]|$))'
               r'|(?:has|have) (?:now |already )?been placed on (?:our|the|its|their) (?:internal |global |permanent )?(?:suppression|opt[- ]?out) list'
               r'|successfully opted[- ]out|(?:^|(?<=[.!;] ))(?:your )?opt[- ]?out (?:is |was )?(?:successful|completed?|success)(?=[.!;]|$)'
               # On their suppression list, said as done: "it has been added to our suppression list", "we've added this email
               # address to our suppression list", "is suppressed in our datasets". "Will be added" and "if you are added" have
               # not happened.
               r'|(?:has|have) (?:now |already )?been added to (?:our|the|its|their) (?:internal |global |permanent )?(?:suppression|opt[- ]?out) list'
               r"|(?:we(?: have|['’]ve)?|and(?: have)?) (?:now |also )?added (?:you|your|this|the|them|their)\b[^.!?;]{0,60}? to (?:our|the|its) (?:internal |global |permanent )?(?:suppression|opt[- ]?out) list"
               r'|(?:is|are) suppressed (?:in|from) (?:our|its|their|all)\b'
               # Issue 199: "We have processed your request to opt out of the sale of your personal information", "You've opted out of
               # the sale/sharing of personal data at [company]" and "We have, however, stopped selling or sharing the personal
               # information in our records that matches this email address". Only yours: "we stopped selling personal data in 2023"
               # is about the company, and "if you have opted out" has not happened.
               r'|we (?:have )?(?:processed|completed|honou?red) your request to opt[- ]?out of (?:the )?(?:sale|sharing)\b'
               r"|(?<!\bif )(?<!\bonce )(?<!\bwhen )(?<!\bafter )(?<!\buntil )(?<!\bunless )(?<!\bthat )(?<!\bwhether )you(?: have|['’]ve) (?:now |successfully )?opted[- ]?out of (?:the )?(?:sale|sharing)\b"
               r"|we(?: have|['’]ve)?,?(?: (?:however|also|now|already|since),?)? stopped (?:selling|sharing)(?: (?:or|and) (?:selling|sharing))? "
               r'(?:your (?:personal )?(?:information|data)|the personal (?:information|data) (?:in our records )?(?:that matches|matching|associated with|about) (?:you|your|this|the)))\b')

EXTRA_DETAILS = r'(?:additional|more|further) (?:information|details|identifiers)\b'
# More ways a broker asks for details, beside the rule below that reads "we need" and "please provide": a demand it
# misses is left for you to read, and "without additional information we are unable to locate your records" was read
# as nothing held, which closes the request.
MORE = r'(?:additional|more|further) (?:information|details|identifiers)'
GIVE = r'(?:provid(?:e|ing)|send(?:ing)?|suppl(?:y|ying)|submit(?:ting)?|giv(?:e|ing)|shar(?:e|ing)|forward(?:ing)?|furnish(?:ing)?|reply|respond|let us (?:have|know)|tell us|specify)'
# The words between who asks and what is asked for. "We need more time, and more information will follow" asks for nothing.
THEN = r'(?:(?!\b(?:time|days|weeks|hours)\b)[^.!?;,]){0,60}?'
ASKS_FOR_MORE = (
    # "Please supply further details", "could you let us have more details".
    r'\b(?:please|kindly|(?:could|can|would|will) you)\b[^.!?;]{0,40}?\b' + GIVE + r'\b[^.!?;]{0,60}?\b' + MORE + r'\b'
    # "You will need to provide more details", "once you send additional information".
    r'|\byou (?:(?:can|could|may|must|should|will|would|have to|need to|will need to|are (?:asked|required) to) )*' + GIVE + r'\b[^.!?;]{0,60}?\b' + MORE + r'\b'
    # Who asks comes first: "we still need some", "we must ask you for", "our team requires". "You may request more
    # information" asks the other way, so "request" and "ask" count only after "we".
    r'|\b(?:we|i)(?: (?:will|would|may|might|must|do|did|still|also|now|first|just|kindly|respectfully|are|were|have|had))*'
    r' (?:need(?:ed)?|requir(?:e|ed|ing)|request(?:ed|ing)?|ask(?:ed|ing)?)\b' + THEN + r'\b' + MORE + r'\b'
    r'|\b(?:needs|requires)\b' + THEN + r'\b' + MORE + r'\b'
    # In the passive: "further identifiers, such as a device ID, are required", "more information needed:".
    r'|\b' + MORE + r'\b[^.!?;]{0,60}?\b(?:(?:is|are|was|were|will be|would be|may be|remains?) (?:still |also |now )?(?:required|needed|necessary|requested)\b'
    r'|(?:required|needed|requested)(?= *(?:[.!?;:]|$)))'
    # "The additional information we requested", "more details from you", "without further information we cannot".
    r'|\b' + MORE + r' (?:(?:that )?we (?:have |had )?(?:requested|asked for|need|require)|from you)\b'
    r'|\bwithout (?:any |the |this |that |such )?' + MORE + r'\b'
    # "See the attached form for further details and reply with your date of birth" points to a page and then asks.
    r'|\b' + MORE + r'\b[^.!?;]{0,40}?\b(?:and|then) (?:please )?(?:reply|respond|send|provide|return)\b'
    # "Our request for additional information", but not yours.
    r'|(?<!\byour )\brequest for ' + MORE + r'\b')

# An acknowledgement can include instructions for filing the request elsewhere (#199, #224).
# Keep the action and its purpose together. A status page or an optional portal leaves a receipt alone.
FORM_REDIRECT = (
    r'\b(?<!not )only accepts? (?:privacy )?requests? submitted (?:via|through|using) (?:our|the|its) privacy (?:request )?form\b'
    r'|\b(?:this|the) (?:e-?mail address|mailbox|inbox) is not one of (?:our|the) (?:approved|designated) '
    r'(?:methods|channels) for (?:submitting )?(?:privacy|deletion|removal) requests\b'
    r'|\b(?:your (?:privacy )?request|(?:privacy|deletion|removal) requests?|requests? for (?:deletion|erasure|removal)) '
    r'(?:must|can only) (?:be (?:submitted|filed)|originate) (?:separately )?(?:through|via|using) (?:our|the) '
    r'(?:(?:self[- ]service |privacy )?(?:portal|request form)|self[- ]service options? on (?:our|the) website)\b'
    r'|\b(?:fastest|quickest|easiest) way to have your (?:privacy )?request processed is (?:through|via) '
    r'(?:our|the) (?:self[- ]service |privacy )?portal\b'
    r'|(?:^|(?<=[.!?] ))to be removed from our commercial dataset,? please visit\b'
    r'|^(?:please )?visit our privacy choices portal[.!]?$'
)
# Issue 199: "[Company] has now erased this data from its systems" says the deletion with the company as its subject, which
# read as unclear, and then as "use our form" when an opt-out page for device data followed. Only data, and only said as
# done: "you have removed", "may have deleted", "will have erased" and "has removed your request" say no deletion happened.
ERASED_BY_NAME = (r'(?<!\byou )(?<!\bmay )(?<!\bmight )(?<!\bcould )(?<!\bshould )(?<!\bwould )(?<!\bwill )(?<!\bmust )'
                  r'\b(?:has|have) (?:now |since |already )?(?:deleted|removed|erased) (?:all (?:of )?)?(?:this|that|these|those|the|your|such)'
                  r'(?: personal)? (?:data|information|records?|details)\b')
# Having data at all, not keeping or using it: see the rule for issue 199 below.
OWNS = r'(?:owns?|controls?|(?:has|have) access to|possess(?:es)?)'

# The local part of a mailbox meant for privacy requests, when a reply lists one per team.
PRIVACY_INBOX = r'(?:privacy|dpo|gdpr|ccpa|dsar|dsr|data[._-]?(?:protection|privacy|requests?)|opt-?out|removals?)[\w.+-]*@'
# What a company does with data it has: "no personal data ... is stored, processed or used".
KEPT = r'(?:stored|held|processed|used|kept|retained|maintained)'
# Issue 199: "We have marked this request as completed", "We have taken action per your request". The words name no deletion
# and say only that a ticket is closed, so a refusal, a form or any other demand anywhere in the reply wins (see classify).
A_REQUEST = r'(?:this |your |the )?(?:(?:privacy|deletion|removal|erasure|data) )?request'
MARKED_COMPLETE = (r'\b(?:(?:we have|we\'ve) (?:now |since |already )?(?:marked ' + A_REQUEST + r' (?:as )?(?:complete|completed|processed)'
                   r'|taken (?:the |appropriate |necessary |required |requested )?action (?:as )?per ' + A_REQUEST + r')'
                   r'|(?:this|your|the) (?:(?:privacy|deletion|removal|erasure|data) )?request (?:has been|was) (?:now |since |already )?marked (?:as )?(?:complete|completed|processed)'
                   # Issue 199: "Delete Request: We have searched our records and resolved this request."
                   r'|we have searched our records and resolved ' + A_REQUEST + r')'
                   r'(?= *(?:[.!?;]|$))')
# What a broker's reply usually means. Checked in this order; the first match wins.
# A German reply that nothing about you was found: "konnten wir keinen aktiven, auf die u. g. Person eindeutig zuordenbaren
# Datensatz in unseren aktuell verarbeiteten Beständen feststellen". No other rule here reads German, so nothing else would
# catch a demand beside it: the whole reply is passed over, and stays unclear, when it asks for details or a form, is still
# looking, takes something back ("jedoch"), or when its search waits on something ("da Sie keine Anschrift angegeben haben").
# The sentence is spelled out word by word: "keine falschen Daten", "keine weiteren Daten", "keine Verstöße ... Ihrer Daten
# festgestellt", "außer Ihrem Namen haben wir keine Daten" and one list only all say that something is held.
# A point after one letter ("u. g.", "z. B.") does not end the sentence. "keine" is looked for first, so that a reply in
# another language costs one look.
GERMAN = r'(?:[^.!?;]|(?<=\b[a-zäöü])\.)'
GERMAN_YOU = r'(?:(?:zu|über|von) (?:ihrer person|ihnen|sie) )'
GERMAN_WHERE = r'(?:(?:in|unter) unse?re[mn] (?:aktuell )?(?:verarbeiteten )?(?:systeme?n?|beständen|datenbeständen|datenbestand|datenbank(?:en)?) )'
NOTHING_IN_GERMAN = (
    r'^(?=.*\bkeine)'
    r'(?!.*\b(?:bitten?|benötigen|brauchen|erforderlich|(?:können|könnten|senden|schicken|teilen|nennen|geben|füllen|reichen|übermitteln|bestätigen|klicken|nutzen) sie)\b'
    + GERMAN + r'{0,160}?(?:anschrift|adresse|geburtsdatum|ausweis|formular|identität|nachweis|angaben|informationen|nummer|link|reisepass|vollmacht|wohnort)\w*)'
    r'(?!.*\b(?:da|weil|ohne|wenn|falls|sofern|solange|bevor)\b' + GERMAN + r'{0,160}?\b(?:(?:konnten|können|haben) wir|wir (?:konnten|können|haben))\b)'
    r'(?!.*\b(?:noch nicht|wir prüfen|prüfen wir|jedoch|allerdings|aber)\b)'
    r'(?:.*?(?:[.!?;:]|\b(?:herr|frau|damen und herren|guten tag|hallo)\b[^.!?;:,]{0,60},) )??'
    r'(?=' + GERMAN + r'{0,300}?\b(?:person|ihnen|über sie)\b)'
    r'(?:(?:auf (?:grundlage|basis)|anhand) der (?:von ihnen )?(?:vorliegenden|angegebenen|genannten|übermittelten) [a-zäöüß-]{1,40},? )?' + GERMAN_YOU + r'?'
    r'(?:konnten wir|wir konnten|haben wir|wir haben|(?:es )?(?:sind|wurden)) (?:' + GERMAN_YOU + '|' + GERMAN_WHERE + r'){0,2}keine[nr]? '
    r'(?:(?:aktiven?|personenbezogenen?|persönlichen?|passenden?|entsprechenden?|übereinstimmenden?),? |auf (?:die|ihre) (?:[uo]\. ?g\. |(?:oben |unten )?genannte )?person (?:eindeutig )?(?:zuordenbaren|bezogenen) ){0,3}'
    r'(?:datens(?:atz|ätze)|daten|eintr(?:ag|äge)|informationen) (?:' + GERMAN_YOU + '|' + GERMAN_WHERE + r'){0,2}'
    r'(?:feststellen|finden|ermitteln|festgestellt|gefunden|ermittelt|gespeichert)(?= *(?:[.!;]|$))')
# Issue 199 has two more German answers: Adresskontor's "Zu Ihren übermittelten Daten haben wir keine Übereinstimmung
# gefunden" (nothing matched) and Deutsche Post Direkt's "bestätigen wir den Eingang Ihres Anliegens" (a receipt). No other
# rule reads the German around them, so a list of words to look out for always misses a demand or a refusal in other words.
# These two are read only when every sentence of the reply is known: a greeting, a thank-you, the answer, closing words and
# a signature in which nobody says anything more. Anything else in it, and the person reads the reply.
GERMAN_LETTER = r'(?:e-?mail|mail|anfrage|nachricht|schreiben|anschreiben|antrag|anliegen|löschanfrage|löschantrag|löschungsantrag|datenschutzanfrage|mitteilung)'
GERMAN_START = (
    r'^(?:(?:re|aw|antw|antwort|wg) ?: ?){0,3}(?:(?:\[?req-[0-9a-f]{8}\]?|[\])]) ?)?(?:ihre? ' + GERMAN_LETTER + r' )?'
    r'(?:(?:sehr geehrte[rs]?|guten (?:tag|morgen|abend)|hallo|liebe[rs]?)\b(?:(?!\b(?:ihre?[nmrs]?|sie|wir|uns|daten|nicht)\b)(?:[^.!?;:,]|(?<=\bdr)\.|(?<=\bprof)\.)){0,80}[,!] ?)?'
    r'(?:(?:vielen|herzlichen|besten) dank für ihre?n? ' + GERMAN_LETTER + r'(?: vom \d{1,2}\. ?(?:\d{1,2}\.|[a-zä]{3,9}) ?(?:\d{2,4})?)?[.!,] )?')
GERMAN_CLOSE = (
    r'(?: ?(?:eine (?:löschung|auskunft)(?: ihrer daten)? (?:ist|war) (?:daher |somit |deshalb |also |demnach |damit )?nicht (?:erforderlich|notwendig|nötig|möglich)'
    r'|(?:bei|für) (?:weiteren? )?(?:rück)?fragen stehen wir ihnen (?:gerne? |jederzeit ){0,2}zur verfügung'
    r'|(?:falls|sollten|wenn) sie (?:noch )?(?:weitere )?(?:rück)?fragen haben,? (?:melden sie sich|wenden sie sich an uns|kontaktieren sie uns|stehen wir ihnen)(?: (?:gerne?|jederzeit|bei uns|zur verfügung)){0,3}'
    r'|vielen dank(?: für (?:ihr verständnis|ihre (?:anfrage|nachricht|geduld)))?)[.!]){0,6}')
GERMAN_WAIT = (
    r'(?: ?(?:wir (?:melden|kümmern) uns (?:(?:so bald wie möglich|schnellstmöglich|umgehend|zeitnah|in kürze|innerhalb (?:von )?(?:eines monats|einem monat|der gesetzlichen frist|\d{1,2} (?:tagen|wochen))) )?(?:bei ihnen|darum)'
    r'(?: (?:so bald wie möglich|schnellstmöglich|umgehend|zeitnah|in kürze))?|bitte (?:haben|hätten) sie (?:etwas |noch |ein wenig )*(?:geduld|verständnis)'
    r'|wir (?:werden|bearbeiten) ihre?n? ' + GERMAN_LETTER + r'(?: (?:so bald wie möglich|schnellstmöglich|umgehend|zeitnah|in kürze))?(?: (?:bearbeiten|prüfen|beantworten))?)[.!]){0,4}')
GERMAN_SIGNATURE = (
    r'(?: ?(?:(?:mit )?(?:freundlichen?|besten?|vielen?|herzlichen?|schönen?) gr(?:ü|ue)(?:ß|ss)en?|mfg|vg)\b(?:(?!\?|https?://|\b(?:ihr(?:e[nmrs]?)?(?! (?:service|kunden|datenschutz|support)?-?team\b)|sie|ihnen|wir|uns|unser\w*'
    r'|ist|sind|war|waren|wurden?|w[ie]rd|werden|bleib\w*|hat|haben|gibt|gab|erfolg\w*|liegt|liegen|muss|müssen|kann|können|soll\w*|bitte|ps|p\.s|nachtrag|hinweis|daten|anschrift|kein\w*|nicht|noch|we|you|your|our|please|is|are|was|were|has|have|will|not|no)\b).){0,1000})? ?$')
NOTHING_MATCHED_IN_GERMAN = (
    GERMAN_START + r'(?:zu|mit) (?:ihren|den) (?:von ihnen )?(?:(?:übermittelten|angegebenen|genannten|vorliegenden|mitgeteilten) )?(?:daten|angaben) (?:haben wir|konnten wir|wurden?|gibt es|liegt) (?:bei uns |' + GERMAN_WHERE + r')?'
    r'keine übereinstimmung(?:en)?(?: (?:gefunden|festgestellt|ermittelt|finden|feststellen|ermitteln|vor)(?: werden)?)?(?:[.!]|$)' + GERMAN_CLOSE + GERMAN_SIGNATURE)
RECEIPT_IN_GERMAN = (
    GERMAN_START + r'(?:(?:hiermit|in (?:vor|oben)bezeichneter angelegenheit|gern(?:e)?) )?(?:best(?:ä|ae)tigen wir|wir best(?:ä|ae)tigen)(?: ihnen)?(?: hiermit| gerne?)? den (?:eingang|erhalt) (?:ihres|ihrer) '
    r'(?:anliegens?|antrags?|anschreibens?|schreibens?|anfrage|nachricht|e-?mail|lösch(?:ungs)?antrags|löschanfrage|datenschutzanfrage)(?: vom \d{1,2}\. ?(?:\d{1,2}\.|[a-zä]{3,9}) ?(?:\d{2,4})?)?(?:[.!]|$)' + GERMAN_WAIT + GERMAN_CLOSE + GERMAN_SIGNATURE)
# The letter for Türkiye goes out in Turkish (KVKK), so the answer often is Turkish too: "Kişisel verileriniz sistemlerimizden
# silinmiştir" (deleted), "Tarafınıza ait herhangi bir kişisel veri bulunmamaktadır" (nothing held). As with German, no other
# rule catches a demand beside it, so the whole reply is passed over, and stays unclear, when anything in TURKISH_OPEN is in it:
# a question, an instruction, an ID or a document, a request that was not found, a condition, "ancak" (however), something kept or only a part, or another verb
# that is negated ("doğrulanamamıştır"), still going on ("tutulmaktadır") or yet to come ("silinecektir").
# Each sentence is spelled out word by word and its verb ends it: "silinmemiştir" (was not deleted), "silinecektir" (will be)
# and "pazarlama listemizden silinmiştir" (from a marketing list) close nothing. lower() turns "İ" into "i" and a dot (\u0307).
# TURKISH_LOOSE lets TURKISH_OPEN also see words in capitals or typed without Turkish letters ("GÖNDERİNİZ", "lutfen").
TURKISH_LOOSE = str.maketrans({'ı': '(?:ı|i\u0307?)', 'i': '(?:ı|i\u0307?)', 'ü': '(?:ü|u\u0308?)', 'ö': '(?:ö|o\u0308?)', 'ş': '(?:ş|s\u0327?)',
                               'ç': '(?:ç|c\u0327?)', 'ğ': '(?:ğ|g\u0306?)', 'â': '(?:â|a\u0302?)'})
TURKISH_OPEN = (
    r'lütfen|gerek(?:ir|li|en)|zorunlu|ihtiya|eksik|kimli(?:k|ğ)|belge|evrak|fotokopi|imza|noter|vekalet|doğum|numaran|telefonun|adresin|bağlantı|link(?!edin)|tıkla|teyit'
    r'|form(?:u|unu|una|umuz\w*|lar\w*)?\b|(?:ilet|gönder|paylaş|doldur|sun|tamamla|doğrula|onayla|bildir|ulaştır|belirt|yaz|kullan)(?:me|ma|(?:ı|i|u|ü)n)'
    r'|edin(?:iz)?\b|(?!(?:sayın|hüseyin)\b)\w+y(?:ı|i|u|ü)n(?:(?:ı|i|u|ü)z)?\b|doğrula|başvurma|başvurabilir|başvuru (?:no|numara|kayd)|(?:başvuru|taleb)\w*(?: (?!veri|kay)\w+){0,4} (?:bulun|rastlan)|referans'
    r'|(?:halinde|durumunda|takdirde|şartıyla|koşuluyla|olmadan)\b|(?:ancak|fakat|ama|lakin|sadece|hariç|halen|hâlâ|var|vardır)\b|yalnız|dışında|haricinde|istisna'
    r'|rağmen|karşın|bununla (?:birlikte|beraber)|kısm(?:ı|en)|bazı|diğer|henüz|pazarlama|reklam|bülten|ticari|devam e(?:d|t)|sakla|muhafaza|arşiv|yönlendir|mevcuttur|redd|olumsuz'
    r'|(?!bulunmama)\w+(?:makta|mekte)|(?!bulunmuyor)\w+(?:ı|i|u|ü)yor|\w+(?:acak|ecek|acağ|eceğ)|(?:\w+(?:amaz|emez|mayız|meyiz)|(?:ol|edil|yapıl|silin)(?:maz|mez))\b'
    r'|(?!bulun|rastlan|edil)\w+(?:ma|me)(?:mış|miş|dı|di)').translate(TURKISH_LOOSE)
TURKISH_START = (
    r'^(?=.*\b(?:veri|kay[ıd]))(?!.*\?)'
    r'(?!.*\b(?:(?<!bilgilerinizi )(?<!bilgilerinize )(?<!bilginizi )(?<!bilginize )ri\u0307?ca ed|(?<!tespit )edil(?:e)?me(?:mi|di)|(?<!mevcut )de[ğg]i\u0307?l|' + TURKISH_OPEN + r'))'
    r'(?:.*?(?:[.!?;:]|\b(?:sayın|merhaba|i\u0307?yi günler)\b[^.!?;:,]{0,60},) )??'
    r'(?:(?:başvurunuz|talebiniz) (?:üzerine|kapsamında|doğrultusunda|uyarınca|gereğince),? )?'
    r'(?:(?:yapılan|yaptığımız) (?:inceleme|araştırma|kontrol|sorgulama)(?:ler|lar)? (?:sonucunda|neticesinde),? )?')
TURKISH_YOURS = r'(?:(?:tarafınıza|size|şahsınıza) ait|hakkınızda|sizinle ilgili)'
TURKISH_US = r'(?:şirketimiz|firmamız|kurumumuz)'
TURKISH_IN = (r'(?:(?:' + TURKISH_US + r' )?(?:sistem(?:ler)?imizde|sistemlerinde|kayıtlarımızda|kayıtlarında|veri ?taban(?:ımızda|ında|larımızda))'
              r'|' + TURKISH_US + r' (?:nezdinde|bünyesinde|tarafından)|nezdimizde|bünyemizde|tarafımızca)')
NOTHING_IN_TURKISH = (
    TURKISH_START + r'(?=[^.!?;]*\b(?:' + TURKISH_YOURS + r'\b|veri(?:leri)?niz|kaydınız))'
    r'(?:(?:' + TURKISH_YOURS + '|' + TURKISH_IN + r'|herhangi bir|hiçbir|bir|kayıtlı|işlenen|tutulan) ){0,6}'
    r'(?:(?:(?:kişisel )?veri(?:niz|leriniz| kaydı)?|kayıt|kaydınız) (?:' + TURKISH_IN + r' )?'
    r'(?:bulunma(?:maktadır|mıştır|dı|dığı tespit edilmiştir)|bulunmuyor|bulunama(?:mıştır|dı)|tespit edil(?:e)?me(?:miştir|di)|mevcut değil(?:dir)?|yoktur)'
    r'|(?:(?:kişisel )?veri(?:ye|nize|lerinize| kaydına)|kayda|kaydınıza) (?:' + TURKISH_IN + r' )?rastlan(?:ıl)?ma(?:mıştır|dı))(?= *(?:[.!;]|$))')
TURKISH_FROM = (r'(?:(?:(?:' + TURKISH_US + r' )?(?:sistem(?:ler)?imizden|sistemlerinden|kayıtlarımızdan|kayıtlarından|veri ?taban(?:ımızdan|ından|larımızdan))'
                r'|' + TURKISH_US + r' tarafından|tarafımızca|kalıcı olarak|tamamen|\d{1,2}[./]\d{1,2}[./]\d{4} tarihinde) ){0,4}')
DELETED_IN_TURKISH = (
    TURKISH_START + r'(?:(?:tüm |bütün )?(?:kişisel )?veri(?:leri)?niz|(?:tarafınıza|size|şahsınıza) ait (?:tüm |bütün )?(?:kişisel )?veriler)'
    r'(?: ' + TURKISH_FROM + r'(?:silindi|(?:silinmiş ve )?(?:silinmiştir|yok edilmiştir|imha edilmiştir))|i ' + TURKISH_FROM + r'sildik)(?= *(?:[.!;]|$))')
# Issue 199: "I cannot locate a matching record", "We received your request, but do not have these details in our system" and "we
# have not been able to locate or verify any personally identifiable information associated with you in our records". Each
# ends its sentence. A search that lacks something ("without your address we cannot locate a record") found nothing out, and
# a reply that also asks a question or asks you to send something is left to the other rules.
LACKING = r'(?![^.!?;]{0,300}\b(?:without|unless|until|because|since|as|if|so|therefore|only|based|yet|still)\b)'
NOTHING_LOCATED = (
    r'^(?!.*\?)(?!.*\b(?:please|kindly|you (?:must|need to|will need to|have to)) (?:\w+ )?(?:provide|send|supply|share|give|reply|respond|confirm|verify|submit|complete|resubmit)\b)'
    r'(?:.*?[.!?;] )??' + LACKING + r'[^.!?;]{0,160}?'
    r'(?:\b(?:we|i) (?:cannot|can ?not|can[\'’]?t) (?:locate|find) (?:a|any) (?:matching )?(?:personal )?(?:records?|data|information|match)'
    r'|\b(?:we|i|but|and) do not have (?:these|those|your) (?:personal )?(?:details|data|information|records?) (?:in|on|within) our (?:systems?|records|databases?|files)'
    r'|\b(?:we|i) have not been able to (?:locate|find|identify)(?: or (?:locate|find|identify|verify))? any personal(?:ly identifiable)? (?:information|data) (?:associated with|relating to|about|on) you)'
    r'(?: (?:in|on|within) (?:our|its|their) (?:systems?|records|databases?|files))?(?= *(?:[.!;]|$))')
# Issue 199: "Because [company] acts solely as a service provider with respect to this information, we are not able to act on
# your request directly, and we have forwarded your request to the relevant organizations". It read as done, but nothing was
# deleted. Only said outright of your request: "where we act as a service provider, we cannot act on your request" stands under
# many receipts and deletions and is about other data, so a sentence with a condition or a part of the data in it does not
# count, nor a reply that says your data was deleted or that you were opted out. No colon either, so each sentence is read once.
ONLY_A_PROVIDER = (r'^(?!.*\b(?:we|i) (?:have |[\'’]ve )?(?:(?!not\b|never\b)[\w-]+,? ){0,4}?(?:deleted|erased|removed)\b)'
                   r'(?!.*\b(?:has|have|was|were|are) (?:(?!not\b|never\b)[\w-]+ ){0,3}?(?:deleted|erased|removed|suppressed|opted out)\b)(?:.*?[.!?;:] )??'
                   r'(?![^.!?;:]*\b(?:where|when|whenever|whether|if|unless|to the extent|in cases?|insofar|for (?:any |the |those |some |our |other )?(?:data|information|customers?|clients?)|some|certain|also|not acting|not act)\b)'
                   r'[^.!?;:]*?\b(?:acts?|acting|operates?|operating) (?:solely|only|purely|exclusively|merely|simply) as (?:a |an |the |your |our )?(?:data |third[- ]party )?(?:service provider|processor)\b'
                   r'[^.!?;:]{0,200}?\b(?:(?:are|is|am) (?:not able|unable) to|cannot|can ?not|can[\'’]?t) (?:directly )?'
                   r'(?:act (?:up)?on|process|fulfil+|honou?r|complete|respond to|action) (?:your|this|the) (?:[\w-]+ ){0,2}?requests?\b')
NOT_AFTER = ''.join(r'(?<!\b' + word + ' )' for word in ('that', 'said', 'told you', 'believe', 'think', 'sure', 'unless', 'if', 'once', 'when', 'after', 'until', 'before', 'whether', 'because', 'as'))
# How a reply may end after an answer that closes the request: thanks or a greeting, and a signature that says nothing more.
SIGNED_OFF = (r'(?: (?:(?:kind |best |warm )?regards|sincerely|thank you|thanks)\b(?:(?!\?|https?://|\b(?:we|you|your|our|please|is|are|was|were|has|have|had|will|can|cannot|not|no|holds?|contains?|ps|p\.s)\b).){0,1000})? ?$')
# Issue 199: "Your privacy-related request (Request ID: ...) has been completed. To view your completed request in the privacy
# portal, click the following link." The link only opens a request that is finished. Only when that is the whole notice: a
# greeting, these words, the link's address and one short sign-off. Whatever else such a notice says, before or after, may be
# the real outcome ("status: denied", "we could not verify your identity", "then press Confirm"), and the link stays to be opened.
VIEW_COMPLETED = (r'^ ?(?:(?:subject|re): [^.!?:]{1,120} )?(?:(?:dear|hi|hello) [^.!?:]{1,80}?[,!.]? )?(?:thank you for (?:contacting us|your (?:privacy )?request)[.!] )?'
                  r'your (?:privacy(?:-related)? |deletion |removal |erasure |data (?:deletion|privacy|erasure|removal) )?request (?:\((?:request )?id:? [\w-]{1,60}\) )?has been completed\. '
                  r'to (?:view|see|access) your completed (?:privacy )?request(?: (?:in|on|through|via) (?:the|our|your) (?:privacy )?portal)?,? '
                  r'(?:please )?(?:click|follow|open|use) (?:on )?(?:the|this) (?:following )?(?:link|button)(?: below)?[.:]?(?: <?https?://\S{1,500}>?)?(?: (?:view|open) (?:your |the )?request)?[.]?'
                  r'(?: (?:(?:kind |best |warm )?regards|sincerely|thank you|thanks)(?:,? (?:(?:the|your|our) )?(?:[\w&-]+ ){0,4}(?:privacy|support|compliance|data protection)? ?(?:team|office|department))?[.!]?){0,2} ?$')
REPLY_RULES = [
    ('bounced', r'\b(?:undeliverable|delivery (?:status notification|has failed|failed|incomplete)|could ?n[o\']t be delivered|undelivered mail returned|failed permanently|host or domain name not found|address (?:not found|couldn\'?t be found)|mailbox (?:unavailable|not found|is full)|user unknown|no such (?:user|recipient|address)|recipient address rejected|mailer-daemon)\b'),
    # A deletion they state. "Processed" and "completed" say less and are read further down, after the demands.
    ('done', r'\b(?:has|have) (?:now |since |already )?been (?:deleted|removed|erased)\b|\b(?:we have|we\'ve) (?:now |since |already )?(?:deleted|removed|erased)\b|\bwe (?:deleted|removed|erased)\b|\b(?:was|were) (?:deleted|removed|erased)\b|\bsuccessfully (?:deleted|removed)\b|\byour (?:personal )?(?:information|data|records?) (?:has|have) been (?:successfully )?expunged\b|' + ERASED_BY_NAME),
    ('use_form', r'\bto submit (?:a |your )?(?:data )?(?:deletion|privacy|removal) request,? (?:please )?click (?:on )?the following link\b'),
    ('click_link', r'\b(?:click|follow|open|use) (?:on )?(?:the|this) (?:following )?(?:link|button)\b|\bverification (?:link|code)\b|\b(?:verify|confirm) your e-?mail\b|\b(?:verify|confirm)\b[^.!?]{0,60}\b(?:link|button)\b'),
    ('wants_id', r'\b(?:government[- ]issued|photo id|driver\'?s licen[cs]e|passport|identity document|proof of identity|copy of (?:your )?id|notari[sz]ed|power of attorney)\b'),
    ('wants_details', r'\b(?:(?:would you mind|could you|please|kindly)(?: please)? (?:provid(?:e|ing)(?: us with)?|send(?:ing)?(?: us)?|confirm(?:ing)?) (?:the |your )?|we (?:will )?(?:need|require) your )[^.!?;]{0,70}\b(?:post ?code|postal address)\b'),
    # The direction matters: "we need" and "you provide" ask for details. "You need" and "we provide" offer them.
    ('wants_details', r'(?:\b(?:we|i)(?: will|[\'’]ll)? (?:need|require|request)|\bwe are (?:requesting|asking for)'
                      r'|(?:^|(?<=[.!?;:,] )|\b(?:please|kindly|you(?: must| need to| have to)?) )(?:provide|send|give|share|submit|reply with|respond with))'
                      r' (?:us (?:with )?)?(?:a few |some |any |the following )?' + EXTRA_DETAILS
                      + r'|\b' + EXTRA_DETAILS + r' (?:is|are) (?:needed|required|necessary)\b'
                      + r'|\b(?:previous|prior|earlier) request for ' + EXTRA_DETAILS + r'[^.!?;]{0,60}\b(?:not|never) answered\b'
                      + r'|' + ASKS_FOR_MORE),
    # "Your request has not been processed due to lack of accurate postal information" waits for the details; it read as a
    # refusal, so the answer argued instead of giving them.
    ('wants_details', r'\b(?:insufficient|not (?:have )?(?:sufficient|enough)|(?:do|does) not have (?:sufficient|enough)) information\b'
                      r'|\b(?:due to|because of|owing to) (?:a |the )?lack of (?:accurate |sufficient |complete |valid |correct )?(?:postal |address |contact |identifying |personal )?(?:information|details)\b'
                      r'|\b(?:please (?:provide|reply with|send)|and reply with your)\b[^.!?]{0,80}\b(?:date of birth|address|phone|full name)\b'
                      r'|\bwe(?: will|[\'’]ll)? (?:need|require) (?:your|the|you to provide)\b[^.!?]{0,40}?\b(?:date of birth|address|phone|full name)\b'
                      r'|\bwe(?: will|[\'’]ll)? (?:need|require) an? (?:(?:full|complete|current|valid|physical) ){0,2}(?:(?:mailing|postal|street|home|e-?mail) address|phone number|date of birth)\b'
                      r'|\bthe (?:(?:one|single|only) )?(?:(?:further|additional|more|other) )?detail (?:that )?we (?:(?:will|still|also|just) )?(?:need|require) (?:is|would be)\b[^.!?]{0,60}\b(?:address|postcode|postal code|date of birth|phone|full name|e-?mail)\b'
                      r'|\b(?:need|have) to (?:gather|collect|obtain) (?:a few |some )?(?:extra|additional|more|further) details\b|\bplease (?:respond|reply) with the (?:following )?(?:information|details)\b'
                      # Issue 199: a listing's own address is the detail Whitepages asks for, and Vistar asks for a device ID.
                      r'|\bwe(?: will|[\'’]ll)? (?:need|require) (?:the|a|your) (?:link|url) (?:to|of|for) (?:your|the) (?:[\w-]+ ){0,2}?(?:profile|listing)\b'
                      r'|\bplease (?:reply|respond)(?: to this e-?mail)? with (?:the following\b[^.!?;]{0,80}?\b(?:profile |listing )(?:url|link)\b|your (?:mobile )?(?:device|advertising) (?:id|identifier)\b)'
                      # Issue 199: "please provide the information below that applies to your relationship with [company]".
                      r'|\bplease (?:provide|send|give)(?: us)? the (?:following (?:information|details)|(?:information|details) below)\b'
                      # Issue 199: Analyze Corporation asks for a name, street address and previous addresses by email.
                      # Only as what the request itself needs: "to appeal" or "if you have questions, please reply with your
                      # name and case number" comes with an answer that is already given.
                      r'|(?:^|[.!?;:] )(?:(?:in order )?(?:for us )?to (?:complete|process|continue|proceed|verify|fulfil+|honou?r|locate|identify|find|finish)\b[^.!?;:]{0,100}?,? )?please reply(?: to this e-?mail)? with\b(?![^.!?;]{0,140}?\b(?:reasons?|appeal|case number|if)\b)'
                      r'[^.!?;]{0,140}?\byour (?:full )?(?:(?:first and last )?name|street address|postal address|home address|date of birth|phone number)\b'),
    # Issue 199: Addressvitt asks for the contact point or campaign reference in Italian. The question is the whole sentence
    # and names the detail: "se desidera, può indicarci un altro indirizzo" offers one, and "potete indicarci se avete ricevuto
    # la nostra e-mail?" asks something else. No other rule reads Italian, so a deletion, a refusal or nothing held in the same
    # reply, in either language, leaves it for the person.
    ('wants_details', r'^(?!.*(?:cancellat|eliminat|rimoss|rifiutat|respint|negat[aoie]\b|non abbiamo|non risult|non possiamo (?:accogliere|cancellare|soddisfare|eliminare)|\b(?:denied|refused|rejected|declined|deleted|removed|completed|received|no records?|unable|cannot|ufficio|responsabile)\b))'
                      r'(?:.*?[.!?;:] )??(?:pu(?:ò|o)|potrebbe|potete) (?:cortesemente |gentilmente )?indicarci (?:il |la |l[’\'] ?)(?:suo |sua |vostro |vostra )?'
                      r'(?:recapito|indirizzo|e-?mail|numero di telefono|data di nascita|riferimento)\b[^.!?;]{0,200}\?'),
    # A deadline followed by the confirmation URL, even without the word "link" (#199, #251).
    # A URL elsewhere in the sentence may just point to a privacy policy.
    ('click_link', r'\bplease (?:confirm|verify)(?: your request)? within (?:the next )?\d{1,3} (?:minutes?|hours?|days?) *: *<?https?://'),
    # A scoped search or one still in progress cannot settle the whole request.
    ('no_record', r'\b(?:we )?do not hold (?:you|your personal data) on our database(?= *(?:[.!?;]|$))'
                  r'|\b(?:do|does) not (?:have|hold) any (?:matching (?:records?|data|information)|personal (?:records?|data|information) (?:about|on|for|relating to) you)(?= *(?:[.!?;]|$))'
                  r'|\b(?:am|was|been) unable to (?:locate|find) any (?:matching )?(?:personal )?(?:records?|data|information)\b(?: to erase| (?:matching|relating to) (?:your details|the details provided))?(?= *(?:[.!?;]|$))'
                  # Issue 279. "No data stored in cookies" and "no data stored yet" go on, and are not read here.
                  r'|\bthere is no (?:personal )?(?:data|information) (?:stored|held)(?: (?:about|on|for|relating to) you)?(?= *(?:[.!;]|$))'
                  r'|\bno evidence of (?:pii|personal data) (?:data )?processing based on the information supplied\b'),
    # "Based on the information you provided, we were unable to accurately locate a matching record in our databases."
    ('no_record', r'\bwe (?:were|are|have been) unable to (?:accurately|positively|successfully) (?:locate|find) (?:a|any) matching (?:personal )?(?:records?|data|information)'
                  r'(?: (?:in|on|within) (?:our|its|their) (?:systems?|records|databases?|files))?(?= *(?:[.!?;]|$))'),
    ('no_record', NOTHING_LOCATED),
    ('no_record', NOTHING_IN_GERMAN),
    ('done', DELETED_IN_TURKISH),
    ('no_record', NOTHING_IN_TURKISH),
    ('done', r'\b(?:this|your request) (?:was|has been) actioned(?: on \d[\d/.-]*)?(?= *(?:[.!?;]|$))'),
    # Nothing held is about you, not about your request: "no record of the consumer request you sent", "no information
    # about your request yet" and "did not identify any records yet" leave the request open.
    # The search is theirs: "your email did not identify any personal data we could match" is a refusal.
    ('no_record', r'\b(?:found no|did not (?:locate|find)|(?:were|are|was|is|am) unable to (?:locate|find)|could not (?:find|locate)|no records? (?:matching|found|were found|was found))\b[^.!?]{0,120}\b(?:records?|information|data|match)|\b(?:have|has|hold|holds) no (?:personal )?(?:records?|data|information)\b|\b(?:provided|returned|produced) no (?:results|matches)\b|\bnot (?:found|located) (?:in|on|within) our (?:systems?|records|databases?|files|platforms?|(?:web)?sites?|services?)\b|\bnothing (?:matched|was found)\b|\b(?:(?:do|does) not|don[\'’]?t|doesn[\'’]?t) (?:have|hold) (?:any )?(?:of your )?(?:records?|data|(?:personal )?information)\b[^.!?]{0,60}\b(?:about|on|for|matching|associated)\b(?!\s+(?:your|the|this|that) (?:request|enquiry|inquiry|ticket)\b)(?![^.!?]*\byet\b)'
                  # "... any personal data relating to you (in its database)", or "matching the identifiers you provided (email
                  # address)", and the sentence ends: not "for longer than needed", "other than ..." or "in our marketing database".
                  r'|\b(?:do|does) not (?:currently )?(?:have|hold|store|possess) any (?:personal )?(?:data|information|records?) (?:matching|associated with|relating to|concerning|about) (?:you|the (?:identifiers|details|information|name|e-?mail address(?:es)?) you (?:provided|gave|sent|supplied))'
                  r'(?: (?:in|on|within) (?:our|its|their) (?:systems?|records|databases?|files)| under (?:these|those|the (?:provided|given)) (?:identifiers|details))?(?: \([^().!?]{1,40}\))?(?= *(?:[.!?;]|$))'
                  # Issue 199: DecisionLinks' "we do not hold any personal data associated with this individual". Said of a third
                  # person, so who holds nothing has to be them: "your letter does not have any information about the individual".
                  r'|(?<!\bwhen )(?<!\bonce )(?<!\buntil )\b(?:we|our (?:systems?|records|databases?|files)) (?:do|does) not (?:currently )?(?:have|hold|store|possess) any (?:personal )?(?:data|information|records?) (?:matching|associated with|relating to|concerning|about) (?:this|the) (?:individual|person|consumer|data subject)'
                  r'(?: (?:in|on|within) (?:our|its|their) (?:systems?|records|databases?|files))?(?= *(?:[.!?;]|$))'
                  # "We do not hold any of your data", and "the information mentioned in your message cannot be found in our database".
                  # What cannot be found is what you gave them, and the sentence ends there: "information about your request cannot be
                  # found" is about the letter, and "... in our database, so we cannot verify you" goes on to say something else.
                  r'|\bwe do not (?:have|hold|store) any of your (?:personal )?(?:data|information|records?)(?: (?:in|on|within) our (?:systems?|records|databases?|files))?(?= *(?:[.!;]|$))'
                  r'|\b(?:your e-?mail address(?:es)?|the (?:information|data|details|identifiers?) (?:that )?'
                  r'(?:you (?:have )?(?:provided|gave|given|sent|supplied|mentioned)|(?:mentioned|provided|given|contained|included|listed) in your (?:message|e-?mail|letter|request)))'
                  r' (?:can ?not|can[\'’]?t|could not|couldn[\'’]?t) be (?:found|located) (?:in|on|within) our (?:systems?|records|databases?|files)(?= *(?:[.!;]|$))'
                  r'|\b(?:do|does) not (?:have|hold|store) any (?:personal )?data(?: records?)? in this (?:regard|respect)\b(?![^.!?]*\byet\b)'
                  r'|\b(?:do|does) not (?:have|hold) (?:a|any) record of (?:the |this )?(?:consumer|individual|person|data subject)\b(?![\'’]|\s+requests?\b)'
                  r'|\b(?:we|i|our [\w-]+) did not identify any (?:personal )?(?:data|information|records?)\b(?!\s+yet\b)'
                  r'|\b(?:do|does|did) not contain (?:any )?(?:personal )?(?:data|information|records?) (?:attached to|matching|associated with|linked to|connected to)\b'
                  # Only your address, name or data "does not exist": a reference number or a mailbox that does not exist says nothing
                  # about what they hold. "We don't see any account" is left out: a listing needs no account, and "no account, so we
                  # cannot verify you" is a refusal. "If you don't see any records about you" asks you to look; it says nothing is held.
                  r'|\b(?:e-?mail(?: address)?|address|name|data|information|details|records?|profile)\b[^.!?]{0,60}?\b(?:does|do) not exist in our (?:systems?|records|databases?|files)\b'
                  r'|(?<!\bif you )(?<!\bif we )\b(?:do not|don[\'’]?t|did not|didn[\'’]?t) (?:see|find|locate) any (?:records?|data|information|profiles?)\b'),
    # Issue 199: "No data found based on the identifiers you provided", with the noun first. Only a finished search that
    # names what was searched for: "no data was found yet" is set aside above, and bare "no data" may be about the letter.
    ('no_record', r'\bno (?:personal )?(?:data|information|records?) (?:was |were )?(?:found|located|identified)(?: (?:in|on|within) (?:our|its|their) (?:systems?|records|databases?|files))? (?:based on|for|matching|associated with) (?:the |your )?(?:identifiers|details|information|name|e-?mail address(?:es)?|data) (?:you )?(?:provided|gave|supplied|sent)\b'),
    # "No personal data associated with the details you provided is currently stored, processed, or used by the Company":
    # the noun first again, and the search named by what you gave them. "is not yet stored" is set aside above. Only where
    # the sentence ends there or goes on to a new clause: "is stored longer than necessary", "is stored outside the EU" and
    # "is held by third parties" say something is held.
    ('no_record', r'\bno (?:personal )?(?:data|information|records?) (?:associated with|relating to|related to|matching|linked to) (?:the |your )?(?:identifiers|details|information|name|e-?mail address(?:es)?|data)'
                  r'(?: (?:that )?(?:you (?:have )?)?(?:provided|gave|supplied|sent))? (?:is|are|was|were) (?:currently |presently )?' + KEPT + r'(?:(?:, (?:(?:or|and) )?| (?:or|and) )' + KEPT + r')*'
                  r'(?: by (?:us|(?:the|our) (?:company|organi[sz]ation)(?: (?!(?:for|after|before|beyond|but|except|in|longer|only|other|outside|than|unless|with|without)\b)[\w&\'’-]+){0,5}))?'
                  r'(?: (?:in|on|within) (?:our|its|their) (?:systems?|records|databases?|files))?(?= *(?:[.!?;]|$)|,? and (?:no|we|your|there)\b)'),
    # Issue 199: "[Company] does not maintain any report related to you or that includes your personal information", and
    # "we do not have a name-based consumer record that can be located, deleted, or placed on a permanent suppression list
    # using the personal identifiers provided in your request". A report or record about you, to the end of the sentence, or
    # one that cannot be found with what you gave them: "we do not maintain any records of your request" is about the
    # letter, "any report related to you for longer than 30 days" still keeps one, and a search "yet" or "so far" goes on.
    ('no_record', r'\b(?:do|does) not (?:currently )?(?:maintain|keep|have|hold) any (?:consumer )?(?:reports?|records?|files?|profiles?) (?:related to|relating to|about|on|concerning) you'
                  r'(?: or (?:that )?(?:includes?|contains?) (?:any of )?your (?:personal )?(?:data|information))?(?= *(?:[.!?;]|$))'
                  r'|\b(?:do|does) not (?![^.!?;]{0,300}?\b(?:yet|so far|still)\b)(?:have|hold|maintain) (?:a|any) (?:[\w-]+ ){0,2}?records? that (?:can|could) be (?:located|found|identified|matched)\b'
                  r'[^.!?;]{0,120}?\b(?:using|with|from|based on) (?:the|your) (?:personal )?(?:identifiers|details|information) (?:you )?(?:provided|gave|supplied|sent)\b'),
    # "Your information is not in our system", "there is no data stored in [company] with the email address provided" and
    # "the details you provided do not correspond to any records in our system" read as receipts, so the tool chased a
    # broker that had answered. Each names where they looked or what they looked with, and the sentence ends there: "not in
    # our system yet", "if your information is not in our system, ..." and "do not match any records in our system, so we
    # cannot verify you" say something else.
    ('no_record', r'(?<!\bif )\byour (?:personal )?(?:information|data|details|records?) (?:is|are) not (?:held |stored )?(?:in|on|within) our (?:systems?|records|databases?|files)(?= *(?:[.!?;]|$))'
                  r'|\bno (?:personal )?(?:data|information|records?) (?:is |are )?(?:stored|held|kept) (?:in|on|within|by) [^.!?;]{1,60}? (?:with|for|under|matching|associated with) (?:the|your) '
                  r'(?:e-?mail address(?:es)?|identifiers|details|information|name)(?: (?:you )?(?:provided|gave|supplied|sent))?(?= *(?:[.!?;]|$))'
                  r'|\b(?:do|does|did) not (?:correspond|match) (?:to |with )?any (?:of our )?(?:records?|data|entries|profiles?) (?:in|on|within) our (?:systems?|records|databases?|files)(?= *(?:[.!?;]|$))'),
    # Issue 199: "Your request has been honored" says it is done. Read here, after the demands and what says nothing is held,
    # and only where the sentence ends: "honored to the extent we hold data", "honored in part" and "honored, and it will be
    # deleted within 30 days" say less.
    ('done', r'\b(?:(?:this|your|the) (?:(?:privacy|deletion|removal|erasure|data) )?request (?:was|has (?:now )?been) (?:fully |successfully )?honou?red'
             r'|we(?: have|[\'’]ve) (?:now )?(?:fully |successfully )?honou?red (?:this|your|the) (?:(?:privacy|deletion|removal|erasure|data) )?request)'
             r'(?= *(?:[.!?;]|$))'),
    # "Your request has been processed" is done too, but it names no deletion, and a reply that goes on to ask for an ID, a
    # click or more details is not finished: "processed. We require a copy of your ID" closed the request before the demand
    # was read. Read here for the same reason as "honored", so a demand or a reply that nothing is held comes first.
    ('done', r'\b(?:has|have) (?:now |since |already )?been (?:processed|completed)\b'
             r'|\b(?:we have|we\'ve) (?:now |since |already )?(?:completed|processed)\b'
             # Issue 199: "We completed your deletion request." Not what somebody says ("you state that we completed"), nor
             # what is still to come ("once we completed"), nor with something kept, refused or still to come after it.
             r'|' + NOT_AFTER + r'\bwe completed your (?:data |privacy )?(?:deletion|removal|erasure) request(?= *(?:[.!]|$))(?!.{0,600}?\b(?:remains?|retain\w*|kept|keep|stays?|still|denied|declined|rejected|refused|exempt\w*|except|however|unfortunately|form|(?:could|did|do|does|was|were|is|are) ?n[o\'’]t|unable|can(?:not|[\'’]t| not)(?! act on information we hold only)|closed|will|up to|online)\b)'
             r'|\bsuccessfully processed\b|\brequest (?:is|has been) complete'),
    ('done', MARKED_COMPLETE),
    # Issue 173: "you have reached the incorrect email address ... removal requests should be directed to privacy.compliance@...".
    # Only requests "should be directed to" it: "questions should be directed to support@" closes many receipts and moves nothing.
    # Issue 245: a mailbox kept for legal process answers that removal requests "are not processed through this inbox" and
    # lists the addresses they go to, with no word for sending them there. Only requests not handled by this very mailbox,
    # and only toward a privacy mailbox: "not processed through this inbox. Please use our form. Questions: support@..." is a
    # form redirect, and a receipt with a help desk or legal@ in its footer moves nothing.
    ('moved', r'\b(?:instead|no longer (?:monitored|used|in use|active)|not monitored|new (?:e-?mail )?address|(?:send|direct|forward|submit|resubmit) (?:your|this|the|all|any|such)\b[^.!?]{0,60}\bto'
              r'|(?:reached|contacted|written to|emailed|sent (?:this|your request) to) (?:an? |the )?(?:incorrect|wrong) (?:e-?mail )?(?:address|inbox|mailbox)'
              r'|requests?\b[^.!?]{0,40}?\b(?:should|must) be (?:directed|sent|forwarded|submitted|addressed|emailed) to)\b[^!?]{0,260}?[\w.+-]+@[\w-]+\.\w'
              r'|\brequests(?: for [^.!?]{1,60}?)? are not (?:processed|handled|accepted|actioned) (?:through|via|at|in|from) (?:this|the|our) (?:e-?mail )?(?:inbox|mailbox|address|account)\b'
              r'[^!?]{0,260}?(?<![\w.+-])' + PRIVACY_INBOX + r'[\w-]+\.\w'),
    # Issue 199: "Effective [date], [company] no longer owns, controls, or has access to the prior databases ... unable to process
    # your request". It has nothing left to delete, so it holds nothing on you, and the "unable to process" after it refuses
    # nothing. Only owning, controlling or having access to its databases: "we will no longer own" has not happened, and "no
    # longer holds your data after 30 days" or "no longer uses the records for marketing" may still keep them. After the move
    # above, so a reply that names a new address for the requests still shows it to you.
    ('no_record', r'(?<!\bwill )(?<![\'’]ll )\bno longer ' + OWNS + r'(?:,? (?:or |and )?' + OWNS + r')*,? (?:the|its|our|any|these|those) '
                  r'(?:(?:prior|former|previous|legacy|old|consumer|marketing|mailing) ){0,2}(?:databases?|data ?bases|data ?sets?|data assets|(?:mailing|marketing|consumer|data) lists)\b'),
    # Issue 239: "[Company] has ceased operating as a data broker and no longer possesses personal information collected or
    # maintained in connection with its former data broker activities." It stopped trading data and kept nothing from it, so
    # it holds nothing on you. Stopping is not deleting: "ceased ... Your information will be deleted within 30 days" and
    # "ceased ..., but we still hold records" keep data, "we will cease" has not happened, and "ceased selling" is an opt-out.
    # Here, after the demands and the move, so a click, an ID or a new address beside it still comes first. Both halves in
    # one sentence, each within a short reach, so a long reply is read once.
    ('no_record', r'(?<!\bnot )(?<![\'’]t )\b(?:ceased|stopped|discontinued)\b[^.!?;]{0,60}?\bdata brok(?:er|ers|ing|erage)\b[^.!?;]{0,120}?'
                  r'(?<!\bwill )(?<![\'’]ll )\bno longer (?:possess(?:es)?|holds?|ha(?:s|ve)|maintains?|retains?|keeps?|owns?) (?:any )?'
                  r'(?:personal (?:data|information)|(?:consumer |individual )?(?:data|records|information) (?:about|on|relating to|from|associated with|collected))\b'),
    # "Complete the Data Subject Rights Request Form here" opens a sentence or a step and tells you to; "we will complete the
    # removal from our portal" is a receipt, so words between "complete the" and "form" count only at the start.
    ('use_form', r'\b(?:web ?form|online form|our form|privacy (?:portal|center|request page)|opt[- ]?out (?:form|page|portal)|submit (?:your|the|a) request (?:through|via|using|at|on)|complete (?:the|our) (?:form|portal)|(?:^|(?<=[.!?:;)] ))complete (?:the|our) (?:[\w-]+ ){1,5}?(?:form|portal)|(?:do|does) not (?:accept|process)[^.!?]{0,60}(?:by|via|through|over) e-?mail|(?:sent|submitted|received) (?:by|via|through) e-?mail (?:are|is) not (?:processed|accepted)|not intended for privacy[- ]related requests|not an? (?:approved|accepted|valid|designated) (?:method|channel|way|address) (?:for|of|to) submit(?:ting)?|not monitored)\b|\b(?:this|the|our) (?:e-?mail address|address|inbox|mailbox)\b[^.!?]{0,40}\b(?:does not|cannot|will not) (?:accept|process|take)\b|\b(?:please|you (?:must|need to|will need to|have to))\b[^.!?]{0,80}\b(?:use|complete|submit|fill (?:in|out))\b[^.!?]{0,60}\b(?<!contact )(?:form|portal|privacy (?:choices|cent(?:er|re)))\b|\b(?:to|can|may) (?:opt[- ]?out|submit (?:a|your) request|exercise your (?:privacy )?rights)\b[^.!?]{0,80}\b(?:visit|go to|use|using)\b|\bplease visit\b[^.!?]{0,80}\b(?:opt[- ]?out|privacy|request)'),
    ('use_form', FORM_REDIRECT),
    # Issue 199: Cuebiq's "please resubmit your request with the Mobile Advertising ID of your device via the privacy request form".
    ('use_form', r'\bplease (?:re-?)?submit your (?:privacy |deletion )?request\b[^.!?;]{0,80}?\b(?:via|through|using|on) (?:the|our) (?:privacy |online |web ?)?(?:request )?form\b'),
    # Issue 199: Zeta Global's "please click here <form> to fill out a request form ... These requests cannot be made through
    # privacy@...". The link stands between the two halves, and its dots end no sentence.
    ('use_form', r'\bplease click here\b[^!?]{0,400}?\bto (?:fill (?:out|in)|complete|submit) (?:a|the|our) (?:[\w-]+ ){0,3}?(?:request|privacy|deletion|removal|erasure|opt[- ]?out) form\b'
                 r'|\brequests? (?:cannot|can ?not|can[\'’]?t) be (?:made|submitted) (?:through|via|by|at) (?:e-?mail\b|this (?:e-?mail|address|mailbox|inbox)\b|[\w.+-]{1,64}@)'),
    ('refused', ONLY_A_PROVIDER),
    ('refused', r'\b(?:unable to (?:process|verify|honou?r|complete|fulfil)|cannot (?:process|verify|honou?r|complete|fulfil)|can\'?t (?:process|verify)|(?:is|has been|are) (?:denied|declined|rejected)|we (?:deny|decline)|we (?:reject|refuse) (?:your|the|this|that|such|any|all)(?: [\w\'-]+){0,3}? (?:requests?|submissions?|inquir(?:y|ies)|enquir(?:y|ies)|applications?|demands?)\b|we(?: are|[\'’]re) (?:denying|declining|rejecting|refusing)(?: (?:your|the|this|that|such|any|all))?(?: [\w\'-]+){0,3}? (?:requests?|submissions?|inquir(?:y|ies)|enquir(?:y|ies)|applications?|demands?)\b|not (?:subject to|covered by|applicable)|does not apply|exempt|(?:only|solely) (?:to|for) residents|will not be (?:taking action|acting) on|(?:have|has|had|was|were) (?:now )?(?:been )?(?:closed|cancell?ed)\b[^.!?;]{0,40}?\bwithout (?:taking|having taken) (?:any )?action)\b|\b(?:have|has) not (?:been )?(?:deleted|removed|erased|processed)\b|\bcannot be (?:deleted|removed|erased|processed|completed|honou?red)\b'
                # A refusal said outright read as a receipt or as unclear: "your request has been refused", "we have declined
                # your request", "Example declines your request", "our formal refusal of your deletion request". Only the broker
                # refusing the request: "we have not declined", "a list of processing refusals so your objection is respected",
                # "our refusal to sell" and "your reply declines" (words a reply may quote back) refuse nothing.
                r'|\b(?:requests?|submissions?|applications?)\b[^.!?;]{0,40}?\b(?:is|are|was|were|has been|have been|had been) (?:hereby )?(?:refused|denied|declined|rejected)\b'
                r'|\bwe(?: (?:have|had|must|hereby|therefore|respectfully|regretfully|unfortunately))+ (?:refused?|declined?|rejected|denied) (?:your|the|this|that|such|any|all)'
                r'(?: [\w\'-]+){0,3}? (?:requests?|submissions?|inquir(?:y|ies)|enquir(?:y|ies)|applications?|demands?)\b'
                r'|\b(?!(?:you|reply|response|answer|letter|e-?mail|message)\b)[a-z][\w&.-]* declines (?:to (?:process|act on|honou?r|comply with|fulfil+|action|delete|remove|erase)\b'
                r'|(?:your|the|this|that|such|any|all)(?: [\w\'-]+){0,3}? (?:requests?|submissions?|inquir(?:y|ies)|enquir(?:y|ies)|applications?|demands?)\b)'
                r'|\bour (?:formal |final )?refusal\b(?! to (?:sell|share|rent|trade|disclose))'
                r'|\brefusal of (?:your|the|this) (?:[\w-]+ ){0,2}?(?:requests?|submissions?|applications?)\b'),
    ('suppressed', SUPPRESSION),
    # The person has a step left, unlike "we will verify your identity using the form you sent".
    ('use_form', r'\b(?:please|you (?:can|must|need to|have to)) (?:verify|confirm) your identity '
                 r'(?:by (?:filling (?:out|in)|completing|submitting)|at|through|via|using) (?:a |the |our |this )?(?:privacy |verification )?(?:form|portal)\b'),
    # Issue 199: Blueprint Audiences' "audience data contains no names, email addresses, or other contact details" and
    # "no means of verifying that any audience record relates to the individual(s) identified in your request". Data
    # with nothing that points to a person is no record they can find. Both have to be there: "we have no means of
    # verifying that a record relates to you" alone says they hold records. What else such a company holds can be said in
    # many ways, so these two sentences have to be all there is, with a greeting, a thank-you and a signature.
    ('no_record', r'^(?:re: ?){0,3}(?:(?:\[?req-[0-9a-f]{8}\]?|[\])]) ?)?(?:(?:dear|hello|hi)\b[^.!?;:,]{0,80}[,!] ?)?(?:thank you for (?:your (?:request|e-?mail|message|inquiry)|contacting (?:us|[\w\'’& -]{2,60}))[.!] )?'
                  r'(?:(?!we\b|has\b|have\b|holds?\b|your\b|not\b)[\w\'’&-]+ ){1,6}?audience data contains no names,? e-?mail addresses?,? (?:or )?(?:any )?other contact details(?:,? and (?:nothing in a request is|requests are not|your request is not) matched against it)?[.!] '
                  r'(?:for (?:that|this) reason, )?(?:(?!not\b|if\b|unless\b|until\b)[\w\'’&-]+ ){1,6}?(?:has|have) no means of (?:verifying|identifying|confirming) that any (?:[\w-]+ ){0,2}?record relates to (?:you|the individual(?:\(s\)|s)?(?: identified in your request)?)'
                  r'(?:,? and cannot (?:give access to|access|delete|correct)(?:(?:, |,? or )(?:give access to|access|delete|correct)){0,3},? (?:your|their|the) (?:audience )?data)?(?:[.!]|$)'
                  + SIGNED_OFF),
    ('no_record', NOTHING_MATCHED_IN_GERMAN),
    ('received', r'^(?:just )?confirming that we got your (?:privacy |deletion )?request\b'
                 r'|\byour (?:privacy |deletion )?requests? will be reviewed and processed separately\b'),
    ('received', RECEIPT_IN_GERMAN),
    ('received', r'\b(?:received|receipt of|acknowledge|thank you for (?:contacting|your)|ticket|case (?:number|id)|(?:will|\'ll) (?:respond|review|process|get back|delete|remove|erase)|will be (?:deleted|removed|erased|suppressed|processed|completed)|(?:aim|try|strive) to (?:respond|reply|get back)|request has been (?:successfully )?(?:submitted|logged|created))\b'
                 r'|\b(?:not (?:been )?(?:completed|processed|finished) yet|(?:stays?|remains?) open|on file|in progress|pending|under review|being (?:processed|reviewed)|will (?:email|contact|notify|update|reach out to) you|will be in touch)\b'),
    # Issue 199: a help desk's agent wrote "Thank you for submitting! We will begin this process and let you know as soon as
    # it has been completed", which read as unclear: no receipt word above is in it. A receipt is read only when nothing
    # above matched, so a demand, a refusal or a deletion beside these words still decides the reply. "We will begin the
    # process once you verify your identity" waits for the person, not for them, so it is no receipt.
    ('received', r'(?:^|[.!?;])(?![^.!?;]*\b(?:once|after|when|until|unless|if|upon|as soon as) (?:you|your|we (?:have )?(?:receive|hear|get|verif|confirm)))'
                 r'[^.!?;]*\bwe (?:will|\'ll) (?:begin|start) (?:this|the|your) (?:\w+ )?(?:process|request)\b'),
    # Checked last, so each reads only a reply nothing above could: a receipt, a demand or a refusal beside it still wins.
    # Issue 136: a list of the request types they processed that names the deletion. A list naming only "do not sell" is
    # set aside for "done" (SALE_ONLY), so it does not reach this.
    ('done', r'\brequest types? (?:that )?(?:we|you) (?:have )?(?:processed|completed|fulfilled)\b[^!?;]{0,200}?\b(?:delete|deletion|erase|erasure)\b'),
    # Issue 137: "we have not found any records" and "we were not able to locate any information" say nothing is held, as
    # "we did not find" does; so does "we did not identify any personal data" (issue 138), read here and not as a taught
    # phrase, which is checked first and would close a reply that refuses or asks for details beside it. What was looked for must follow the verb ("we have not found your request" is about the
    # letter), and a sentence that says the search goes on ("yet", "so far", "the search continues") closes nothing. The
    # look ahead stops after 200 characters, so a long reply with no full stops costs no more than it did.
    ('no_record', r'\b(?:(?:have|has) not (?:found|located|identified|been able to (?:find|locate|identify))|(?:were|was|are|is) not able to (?:find|locate|identify)|(?:did|could) not identify)'
                  r' (?:any |a |your )?(?:personal |matching )?(?:records?|information|data|details|match(?:es)?|profiles?|listings?|entries)\b'
                  r'(?![^.!?;]{0,200}\b(?:yet|so far|still|continu\w*|ongoing|further|more time|remain\w*|at this (?:stage|time|point))\b)'),
]

# Your phone company was asked for the opt-out and to keep your account, so an opt-out answers it in full.
TEL_OPTED_OUT = 'They report a successful opt-out. That is what your phone company was asked for: your account and service stay, so the request is settled.'
MEANING = {
    'suppressed': 'They report a successful opt-out or suppression. They may still hold your data. Deletion is unconfirmed.',
    'done': 'They say it is done. A broker saying so is a claim, not proof, but it is the answer you wanted.',
    'no_record': 'They say they hold nothing on you. Fine. One down.',
    'click_link': 'They want you to click a link to confirm. This tool never clicks links for you. Look at where the link goes: if it is on the broker\'s own website, click it yourself. If it goes anywhere else, ignore it. Decide soon: these links expire, some within the hour, and a request nobody confirms is usually cancelled.',
    'wants_id': 'They want your ID. A company that sells personal data wants more personal data. No.',
    'use_form': 'They want you to use a form or portal. Check what it asks for before you share anything else.',
    'wants_details': 'They want more details about you before they will delete the details they have about you.',
    'refused': 'They refused. Answer once; if they refuse again, send the final notice.',
    'received': 'An automatic "we got it". Means nothing yet. The clock keeps running.',
    'bounced': 'Your letter bounced: that address is dead and nothing reached them. Look on their own website for a privacy address or a form.',
    'moved': 'They want the request sent to a different address. I only believe an address on the broker\'s own domain; check any other one on their website before you use it.',
    'unclear': 'I cannot tell what this means. Read it yourself; if they ask for a link click or an ID, do not.',
}


# Words that mention something without saying it happened or is wanted. Each runs to the next comma or the end of the
# sentence, and is removed before the rules named for it are checked.
# "You do not need to fill in the opt-out form" is not a demand to use the form (checked for every rule).
NOT_NEEDED = r'\b(?:(?:do|does|did) not|don\'?t|doesn\'?t|no) need to\b[^.!?;]*'
# "We have not asked for any additional information" and "we do not require government identification" deny a demand;
# read as the demand, they got an answer about an ID or details nobody asked for. Set aside to the next comma or "but",
# so "we do not require ID, but please send your date of birth" is still a demand for details.
NOT_ASKED = (r'\b(?:(?:do|does|did|have|has|had) not|don[\'’]?t|doesn[\'’]?t|didn[\'’]?t|haven[\'’]?t|hasn[\'’]?t|never)'
             r' (?:ask(?:ed)?|request(?:ed)?|require[ds]?|need(?:ed)?|demand(?:ed)?)\b(?:(?!\bbut\b| - |[–—])[^.!?;,:])*'
             # "Your message states that we required an identity document" quotes our letter back to deny it
             r'|\b(?:states?|claims?|says|said|suggests?) that (?:we|[\w.\'’ -]{1,40}) (?:required|asked|demanded|requested)\b(?:(?! - |[–—])[^.!?;,:])*')
# "You are not required to provide additional information", "no further information is required from you" and "we are not
# asking you to provide any" deny it too. "... other than a copy of your passport" and "... unless" end the denial.
NOT_ASKED += (r'|\b(?:(?:is|are|am) not (?:asking (?:you )?(?:for|to)|(?:requesting|requiring|seeking) (?:any |from you )?)|you are not (?:required|obliged|obligated) to (?:provide|send|submit|give|supply)'
              r'|(?:(?:need|require) )?no (?:additional|further|more|other) (?:information|details|identification|verification|documents?)(?: (?:or|and) [\w-]+)? (?:(?:is|are) (?:required|needed|necessary|requested)|from you)'
              r'|providing (?:additional|further|more) (?:information|details) is not (?:required|needed|necessary))\b'
              r'(?:(?!\b(?:but|other than|except|apart from|besides|beyond|unless|until)\b| - |[–—])[^.!?;,:])*')
# A colon or a dash ends the denial as a comma does: "we do not require a notarized letter - please send a copy of your ID"
# still asks for the ID.
# "We will write once all actions have been completed" is not done; "after review, it has been deleted" still is.
NOT_YET = r'\b(?:once|when|after|until|as soon as|if)\b[^,.!?;]*'
# "We will be in touch if we need any additional information" is not a request for more details,
# and nor is "if you require further details ... please visit our privacy policy": that offers details and points to a page.
# "If you have any additional information to add, feel free to reply" invites more; it does not demand it.
# "If additional information is needed, we will contact you" says it in the passive (issue 97).
# Look ahead to the policy link. Only set aside the offer itself, so a request for details before the link still counts.
IF_WE_NEED = r'\bif (?:[^,.!?;]{0,60}?\bor )?(?:we|they|our team) (?:reasonably )?(?:need|require)s?\b[^,.!?;]*|\bif (?:any )?(?:additional|more|further|other) (?:information|details|identifiers) (?:is|are) (?:needed|required|necessary)\b[^,.!?;]*|\bif you have (?:any )?(?:additional|more|further|other) (?:information|details|context)\b[^.!?;]{0,300}?\b(?:feel free|you (?:may|can)|(?:are|be) welcome)\b[^.!?;]*|\b(?:if you (?:need|require|want|would like|wish to (?:have|receive|obtain|know))|for) (?:any )?(?:additional|more|further) (?:information|details)\b(?=[^.!?;]{0,500}?\b(?:see|visit|refer|consult|click|go to|please (?:review|view|read))\b)'
# ("Please review our policy" points to a page; "please provide your address so we can review your request" does not.)
# ... and the same pointer the other way round: "please see our privacy policy for more information". Only where it ends
# the sentence: "please see the attached form for further details and reply with your date of birth" still asks.
IF_WE_NEED += (r'|\b(?:see|visit|refer to|consult|review|view|read) (?:our|the)\b[^.!?;]{0,80}?\bfor (?:any )?(?:additional|more|further) '
               r'(?:information|details)\b(?: (?:about|on|regarding|concerning)\b[^,.!?;:]*)?(?= *(?:[.!?;]|$))')
# "We have processed your request and were unable to find any data" is not a deletion: nothing was held.
NOTHING_FOUND = r'\b(?:processed|completed?)\b(?:(?!delet|remov|eras|suppress)[^!?]){0,80}?\b(?:(?:unable to|did not|could not|cannot) (?:find|locate)|found no)\b'
# "It has not been processed yet" and "we need an additional 45 days" are not refusals: a sentence that says the
# request is still open is set aside, and so is "if we are unable to verify it, we will write".
# Issue 199: in "the state does not, yet, have privacy regulations" the "yet" is about a law, not the request, so a
# "yet" with a law close behind it does not count; "not deleted, yet, because it is in the queue" still says it is open.
STILL_OPEN_WORDS = r'\b(?:yet(?![^.!?;]{0,40}\b(?:laws?|regulations?|legislation|statutes?)\b)|pending|in progress|under review|being (?:processed|reviewed)|additional (?:time|\d+ (?:calendar |business )?days))\b'
STILL_OPEN = r'[^.!?;]*' + STILL_OPEN_WORDS + r'[^.!?;]*'
# "Your request has been processed and your record will be removed within 30 days" is a promise, not a deletion:
# nothing is gone yet, so the request stays open and is chased like any other.
PROMISED = r'\b(?:processed|completed?|actioned)\b(?:(?!delet|remov|eras|suppress)[^!?]){0,120}?\b(?:if (?:present|found|it exists)|will be (?:deleted|removed|erased|suppressed)|(?:will|[\'’]ll|shall) (?:delete|remove|erase|suppress)|within \d+ (?:business |calendar |working )?days)\b'
# "Your request has been processed to the extent we hold data about you" and "... completed, if we have any records" say
# only what would have happened. Set aside from the claim to the condition, in the same sentence; "processed to the extent
# required by law" holds nothing back and stays done.
ONLY_IF_HELD = (r'\b(?:processed|completed?)\b[^.!?;]{0,80}?\b(?:if|to the extent(?: that)?) (?:any|there (?:is|are|was|were)|(?:we|they|it|our [\w-]+) '
                r'(?:holds?|held|have|has|had|maintain\w*|stores?|stored|possess\w*|keeps?|kept|retain\w*))\b')
# Issue 111: a deletion they cannot vouch for, that only may have happened, or that depends on whether they held anything
# says nothing happened. "We cannot confirm that your data has been deleted", "it may have been removed" and "if we hold
# any records, they have been deleted" are set aside to the end of their sentence; "we can confirm it has been deleted" stays.
NOT_SAID = (r'\b(?:cannot|can ?not|can[\'’]?t|could ?n[o\'’]?t|unable to|not able to)\b (?:confirm|verify|guarantee|say|tell|state|determine)\b[^.!?;]*'
            r'|\b(?:may|might|could|should) (?:already |now )?have been\b[^.!?;]*'
            r'|\bif (?:any|there (?:is|are|was|were)|you (?:were|are|appear\w*) (?:in|on|listed)|(?:we|they|it|our (?:company|systems?|records|databases?)) (?:holds?|held|have|has|had|maintain\w*|stores?|stored|possess\w*|keeps?|kept|retain\w*|finds?|found|locate[sd]?))\b[^.!?;]*'
            # An auto-responder that "does not constitute confirmation that your request has been processed" says it has
            # not been (issue 138).
            r'|\b(?:does|do|did|is|are) not (?:constitute|represent|amount to|serve as|mean|indicate|imply|confirm)\b[^.!?;]*'
            r'|\b(?:is|are) not (?:a|an|your) (?:confirmation|notice|notification)\b[^.!?;]*')
# Issue 136: the letter asks for deletion and for an end to the sale of your data. "Your Do Not Sell request has been
# processed" confirms only the second, so a sentence that names a sale opt-out and no deletion is set aside for "done".
# A list of processed request types is one sentence: "1." numbers an item and ends nothing.
# Issue 199: "will be redacted from our website within 5 days. You can confirm that your information has been removed after
# 5 days" says when to look, not that it is gone.
CHECK_LATER = r'\byou (?:can|may|will be able to) (?:confirm|verify|check|see) (?:that|whether|if) [^.!?;]{0,120}?\b(?:has|have) been (?:deleted|removed|erased) (?:after|in|within) \d+ (?:business |calendar |working )?(?:hours|days|weeks)\b'
SALE_ONLY = r'\b(?:do[- ]not[- ](?:sell|share)|opt(?:ed)?[- ]?out of (?:the )?(?:sale|sharing))\b'
DELETION_WORDS = r'\b(?:delet|eras|remov)'
# "You have been removed from our mailing list" stops their mail and says nothing of the data they hold and sell. "Removed
# from our databases and mailing lists" and "from our mailing lists and all other systems" go past the list, and stay done.
OFF_A_LIST = (r'\b(?:deleted|removed|erased)\b(?:(?!\b(?:from|deleted|removed|erased)\b)[^.!?;,]){0,80}? from '
              r'(?:(?:our|the|its|their|this|that|any|all|of|company|internal|e-?mail|sms|text|phone|postal|direct|weekly|monthly) ){0,5}?'
              r'(?:(?:mail(?:ing)?|marketing|e-?mail|contact|distribution|subscri(?:ber|ption)|newsletter|call(?:ing)?|phone|sms|text)(?: e-?mail| mailing)? lists?'
              r'|newsletters?|marketing (?:e-?mails?|communications?|messages?|materials?|mailings?))\b'
              r'(?!(?:,| and| or| as well as)[^.!?;]{0,60}?\b(?:systems?|data ?bases?|records|files|servers|crm)\b)')
# "Removed you from our mailing list and deleted your data" says both, whichever comes first.
DELETED_TOO = (r'\b(?:and|then|also) (?:we )?(?:have )?(?:also |then |permanently ){0,2}(?:deleted|erased) (?:all )?(?:of )?your (?:personal )?(?:data|information|details|records?|account|profile)\b'
               r'|\byour (?:personal )?(?:data|information|details|records?|account|profile) (?:(?:has|have) (?:also |now )?been|was|were) (?:also |permanently ){0,2}(?:deleted|erased)\b'
               r'|\band your (?:personal )?(?:data|information|details|records?|account|profile) (?:permanently )?(?:deleted|erased)\b')
LIST_SENTENCE = r'(?<!\d)[.!?;]'
# "No data was deleted", "it has not been removed": said anywhere in the reply, the deletion did not happen, whatever else it
# says was "processed". Checked over the whole reply, unlike what is set aside, which takes words out of one sentence.
DENIED = (r'\b(?:have|has|had|was|were|is|are) not (?:yet )?(?:been )?(?:deleted|removed|erased|suppressed)\b'
          r'|\b(?:no|none of (?:your|the|our)) (?:personal )?(?:data|information|records?|details)\b[^.!?;]{0,30}?\b(?:was|were|has been|have been|is being|will be) (?:deleted|removed|erased|suppressed)\b'
          r'|\bnothing (?:was|has been|will be) (?:deleted|removed|erased|suppressed)\b')
# "We cannot confirm whether we hold information under another email": a search they say may have missed you closes nothing.
HEDGED = r'\b(?:cannot|can ?not|can[\'’]?t|could ?n[o\'’]?t|unable to|not able to)\b (?:confirm|say|tell|determine|rule out|guarantee)\b (?:whether|if)\b'
# An empty result from one system is provisional if a search continues anywhere in the reply.
SEARCH_CONTINUES = (r'\b(?:we(?: are|[\'’]re)|our team is) (?:still )?(?:checking|searching|investigating|reviewing)\b'
                    # An offer such as "send us more details and we will check further" is conditional.
                    r'|(?:^|(?<=[.!?;] ))we(?: will|[\'’]ll| continue to) (?:also |then |continue to )?(?:check|search|investigate|review)\b'
                    # "If you believe this decision is in error, you may appeal ... We will review your concerns and respond in
                    # writing" offers to hear an appeal (issue 199); it is not a search that goes on.
                    r'(?! (?:your|the|any|this|that) (?:concerns?|appeals?|objections?|complaints?|disputes?)\b)'
                    r'|\b(?:search|investigation|review) (?:continues|is (?:still )?(?:ongoing|in progress|underway))\b'
                    r'|\b(?:request|case) (?:remains|is still) open\b')
# "If you received an SMS on an Italian number, reply with that number. We will check which campaign it belongs to": a check
# that waits for something you may send is an offer, not a search going on. It counts as an offer only when the sentence
# just before asks you to send something to check (a number, an ID, details) and the check opens the next sentence. "If you
# have questions, reply to this email. We will review the remaining systems" asks for nothing to check, so that search is
# still going on, and so is "the details cannot be found. We will check our archives".
# The thing to send must be what is sent: "send us your phone number", "reply to this email with that number". "Reply using
# the link below" and "reply for more information" ask for nothing to check.
# Keep the condition itself when setting the offer aside: it can say the case is still open. A direct demand,
# or a check of other records that does not refer back to what the person might send, still counts.
OFFER_TO_CHECK = (r'((?:^|(?<=[.!?;] ))if you\b[^.!?;]{0,200}?\b(?:send|reply|respond|share|provide|forward|give)'
                  r'(?: (?:us|it|them|back)){0,2}(?: to (?:this|our|the) (?:e-?mail|address|message|team|mailbox))?(?: with)? '
                  r'(?:your|the|that|this|those|these|its|their|any|a|an)(?: [\w\'’-]+){0,3}? '
                  r'(?:(?:phone |mobile |telephone )?numbers?|identifiers?|ids?|handles?|details|information|screenshots?|urls?|links?|copy|(?:e-?mail|postal|street|home|mailing) address(?:es)?)\b'
                  r'[^.!?;]{0,200}[.!?;] *)we(?: will|[\'’]ll) (?:also |then )?(?:check|search|investigate|review) '
                  r'(?:(?:it|this|that|them|these|those)(?= *[.!?;]|$)|which campaign it belongs to\b'
                  r'|our systems(?: and process your request for any matching records)?(?= *[.!;]|$))')
# "We have no record of receiving your request" is about the letter, not the person; "if no records are found, there is
# nothing to delete" says what would happen. Neither says they hold nothing on you.
NO_RECORD_OF_US = r'\bno (?:records?|trace) of (?:(?:your|the|a|an|any|this|our) )?(?:receiv|request|e-?mail|letter|message|correspondence|previous|prior|earlier)\w*\b[^.!?;]*|\bif\b[^,.!?;]*'
# "We did not find your request in our records" is about the letter too (issue 137). "Your email" is the letter
# only when it is looked for in an inbox; "we could not find your email address" is about the person.
NO_RECORD_OF_US += (r'|\b(?:did|do|have|has|could) not (?:find|found|locate|located) (?:your|the|this|that|our|a|an|any) '
                    r'(?:request|e-?mail(?=s? (?:in|to|into) (?:our|the|this|that) (?:inbox|mailbox))|letter|message|correspondence|ticket|submission)\w*\b[^.!?;,]*')
NO_RECORD_OF_US += r'|\bunable to (?:find|locate) (?:your|the|this|that|our|a|an|any) (?:request|e-?mail(?! address)|letter|message|correspondence|ticket|submission)\b[^.!?;,]*'
# "Your data has been deleted. For any future request, please use our online form" says how to ask next time; the
# deletion is the answer (PR 105).
NEXT_TIME = r'\b(?:for|in|with) (?:any |all )?(?:future|further|other|new|subsequent|additional) (?:requests?|enquir\w*|inquir\w*|questions?|privacy matters)\b[^.!?;]*'
# "We will send you an email confirming that your record has been opted out" tells what a later email will say (issue 97).
# Set aside from the promise to the end of its sentence; "we can confirm it has been deleted" and "it has been deleted,
# and you will receive a confirmation" still say it happened.
WILL_TELL = r'\b(?:will|[\'’]ll|shall) (?:send|e-?mail|notify|write|confirm|let you know|receive)\b[^.!?;]*'
# An out-of-office note says "unable to respond" or "cannot process email" about the sender's week, not about the request.
AUTOMATIC = r'(?:(?:re|fwd?|aw|tr) ?: ?)*(?:auto(?:matic)?[- ]?(?:reply|response)|out of (?:the )?office) ?:'
# Separate thanks and optional offers from a new request for a postal identifier.
IF_WE_NEED += (r'|\bthank(?:s| you) for (?:[\w-]+ ){0,4}?(?:additional|more|further) (?:information|details)\b'
               r'|\bif you (?:would like us to investigate (?:this matter )?further|believe (?:that )?we hold other information),? please (?:could|can) you provide (?:some )?(?:additional|further) information\b'
               r'|\bif you have not already done so, please provide [^.!?;]{1,90} as this may help us\b')
# "Further information on your rights is available at ..." opens a sentence and points to a page, and "our previous request
# for additional information was intended to help" explains an old demand. Neither asks for anything now.
IF_WE_NEED += (r'|(?:^|(?<=[.!?;:] ))(?:additional|more|further) (?:information|details) (?:on|about|regarding|concerning)\b[^.!?;]{0,200}?\b(?:(?:is|are) available|(?:can|may) be (?:found|obtained))\b'
               r'|\bour (?:previous|earlier|prior|initial) request for (?:additional|more|further) (?:information|details) was (?:only )?(?:intended|meant)\b')
NEXT_TIME += r'|\bif you have (?:more than one|another|additional) e-?mail address\b[^.!?;]{0,200}?\b(?:web ?form|online form)\b'
# "For more information, contact us" and "visit our site for more information about your rights" point somewhere; only
# after a word that asks ("we must ask you for more information", "our request for more details") is it a demand. And
# "if you have any questions or require additional information, contact us" offers it to you.
ASKED_FOR = ''.join(r'(?<!\b' + word + ' )' for word in ('ask', 'asks', 'asked', 'asking', 'ask you', 'asks you', 'asked you', 'asking you',
                                                          'request', 'requests', 'requested', 'requesting', 'wait', 'waiting', 'need'))
IF_WE_NEED += (r'|(?:^|(?<=[.!?;:] ))for (?:any |some )?' + MORE + r'\b'
               r'|\b(?=for )' + ASKED_FOR + r'for (?:any |some )?' + MORE + r'\b(?:(?= *(?:[.!?;,]|$))| (?:about|on|regarding|concerning|as to)\b[^,.!?;:]*)'
               # The wish must be yours and for the information itself: "if you want us to delete it we need additional
               # information" still asks.
               r'|\b(?:if|should) you (?:have (?:any )?(?:further |additional |other |more )?(?:questions|concerns|queries|comments),? (?:or|and) )?'
               r'(?:need|require|want|would like|wish(?: to (?:have|receive|obtain|know))?) (?:any |some )?' + MORE + r'\b')
# A demand that waits on a condition of yours asks for nothing now (ASKS_FOR_MORE reads the demand alone). "Should you
# nevertheless have reason to believe that we hold personal data relating to you, we would ask you to provide further
# details" follows "we do not hold any personal data relating to you"; "if you believe this determination was made in
# error, please respond with detailed information" invites an appeal; "if you have made a request to disclose
# information, we require additional information" is about a request you did not make; "in some cases, we may require
# additional information" says it might happen. Each is set aside to the end of its sentence; the first only where what it
# asks for is more information in general: "if you believe we hold other information, please provide your postal address"
# names the one detail they search on, and that is a demand. "If you want us to delete
# it, we need additional information" still asks: wanting the deletion is the request itself.
# To the end of the sentence, or to a new clause that may ask on its own: "..., and we need your phone number".
NEW_CLAUSE = r',? (?:and|but|however) (?:we|you|please|our|kindly)\b'
TO_THE_END = r'(?:(?!' + NEW_CLAUSE + r')[^.!?;])*'
# The look ahead goes to the first giving word and then to what is asked: what follows a later giving word follows the
# first one too, so it finds the same replies. Each part stops within a few hundred letters, so a sentence is read once
# for each "if you believe" in it, not once for every giving word as well: "if you believe send" said a thousand times
# with no full stop took two minutes.
TO_GIVE = r'(?:(?!' + NEW_CLAUSE + r'|\b' + GIVE + r'\b)[^.!?;]){0,300}\b' + GIVE + r'\b'
IF_WE_NEED += (r'|\b(?:if|should) you (?:nevertheless |still |do )?(?:have (?:any |good )?reason to (?:believe|think|suspect)|believe|think|suspect|feel)\b'
               + r'(?=' + TO_GIVE + r'(?:(?!' + NEW_CLAUSE + r')[^.!?;]){0,300}?\b(?:further|additional|more|other|detailed|supporting) (?:details|information|evidence)\b)' + TO_THE_END
               + r'|\bif you (?:have |had )?(?:made|submitted|sent|are making) (?:a |an )?requests? (?:to (?:disclose|know|access|receive|obtain)|for (?:access|disclosure|a copy))\b' + TO_THE_END
               + r'|\b(?:in (?:some|certain|rare|limited) (?:cases|circumstances|instances)|where (?:necessary|needed|appropriate|required)|if (?:necessary|needed)|when (?:necessary|needed)|occasionally|sometimes),? '
               r'(?:[\w-]+ ){0,2}?(?:may|might|could) (?:also )?(?:need|require|request|ask(?: you)? for)\b' + TO_THE_END)
# An optional marketing unsubscribe link is separate from the privacy request. Leave any actual confirmation intact.
UNSUBSCRIBE_OPTION = (r'\bif you (?:only )?(?:wish|want) to unsubscribe from (?:our )?marketing e-?mails?,? '
                      r'you (?:may|can) (?:also )?use (?:this|the) (?:following )?link\b')
# PR #267: "No records matching your request exist in our database. If you wish to provide a work email, respond to this
# email or use the link below" offers a second search; the first one is answered. Only an offer to give another address is
# set aside: a link to verify, confirm, complete or continue the request still has to be opened, whatever else the reply says.
# Issue 199: PeopleFinders takes no requests by email and lists the steps of its opt-out page, "1. Navigate to [page] 2. Enter your
# name and email, and submit 3. Click the link that was sent to your email". That link comes only after you fill in the form,
# so the reply is a form redirect. Only a link named as one of the steps after going to a page is set aside.
LINK_AFTER_FORM = (r'\b1[.)] *(?:navigate|go) to <?(?:https?://|www\.)\S{1,200}[^!?]{0,200}?\b[2-9][.)] *(?:click|follow|open|use) (?:on )?'
                   r'(?:the|this) (?:verification |confirmation )?link(?: that (?:was|is|will be))? sent to your e-?mail\b')
STILL_TO_DO = r'(?:verif(?:y|ied|ication)|confirm(?:ed|ation)?|validat(?:e|ion)|authenticat(?:e|ion)|complet(?:e|ed|ion)|continue|proceed|finish|finali[sz]e|process)'
OTHER_EMAIL_OPTION = (r'\bif you (?:wish|want|would like|prefer) to (?:provide|give|send|submit|share|add)(?: us)?(?: with)? '
                      r'(?:a|an|another|any other|other|additional|alternat(?:e|ive)) (?:[\w-]+ ){0,2}?e-?mail(?: address(?:es)?)?\b'
                      r'(?:(?!\b' + STILL_TO_DO + r'\b)[^.!?;]){0,100}?\b(?:click|follow|open|use) (?:on )?(?:the|this) (?:following )?(?:link|button)\b'
                      r'(?![^.!?;]{0,200}\b' + STILL_TO_DO + r'\b)')
# "We cannot confirm that no personal data is stored" and "send your date of birth so we can verify that no data is held"
# leave the search open. "We hereby confirm that no personal data is stored" still answers it.
# A denial about people outside a region ("on individuals outside the US") says nothing about what is held on someone in it.
# Only one about other people: "nothing about you, and we do not transfer data outside the EU" still answers.
OUTSIDE_REGION = (r'\b(?:do|does) not (?:have|hold|maintain|store|possess|process)\b(?:(?!\b(?:you|your)\b)[^.!?;,]){0,80}?'
                  r'\b(?:individuals?|people|persons?|residents?|consumers?|citizens?|anyone|anybody|those|customers?|data subjects?)(?: (?:who|that|are|is|live|living|reside|residing|located|based)){0,3}'
                  r' outside(?: of)? (?:the )?(?:u\.?s\.?|united states|eu|eea|uk|united kingdom|canada|california|australia)\b[^.!?;]*')
NO_RECORD_OF_US += (r'|\b(?:cannot|can ?not|can[\'’]?t|could ?n[o\'’]?t|unable to|not able to|so (?:that )?we can|before we can|in order to)\b (?:[\w-]+ ){0,2}?'
                    r'(?:confirm|verify|guarantee|say|state|determine|establish|ensure) that no (?:personal )?(?:data|information|records?)\b[^.!?;]*'
                    r'|' + OUTSIDE_REGION)
# "Your personal data is not subject to any processing activities" says nothing is done with the data. "Not subject to" is
# a refusal when it is about the company or the request ("we are not subject to disclosure obligations", "your request is
# not subject to further processing"), or when a law or a reason follows, so only this statement about your data is set aside.
DATA_NOT_USED = (r'\byour (?:personal )?(?:data|information|details) (?:is|are) (?:currently |therefore )?not subject to (?:(?:any|further|such|our|automated) ){0,3}'
                 r'(?:processing|direct marketing|marketing|disclosure|sale|sharing|profiling|transfers?)\b'
                 r'(?![^.!?;]{0,120}\b(?:requests?|requirements?|obligations?|restrictions?|laws?|acts?|statutes?|regulations?|rights?|opt[- ]?outs?|gdpr|ccpa|cpra|because|since|under|pursuant)\b)')
# "For additional information about our privacy practices and your privacy rights, please visit our privacy notice" tells you
# where to read more, not where to ask. "... about how to submit a request, please see our privacy policy" and "please visit
# our privacy policy to opt out" do send you there, and still count.
POLICY_POINTER = (r'\bfor (?:any )?(?:additional|more|further) (?:information|details)(?: (?:about|on|regarding|concerning)\b'
                  r'(?:(?!\b(?:submit\w*|opt(?:ing)?[- ]?out|exercis\w*|requests?|requesting|delet\w*|eras\w*|remov\w*|choices)\b)[^.!?;:]){0,200}?)?,? '
                  r'please (?:visit|see|review|read|refer to|consult) our privacy (?:notice|policy|statement)\b'
                  r'(?!(?: ?[:(<]* ?https?://\S+)?,? (?:to|and|or|where|which|for)\b)')
# "If you wish to provide additional contact information for removal, please submit via the following form" offers a second
# request; the first one is answered.
MORE_DETAILS_OPTION = (r'\bif you (?:wish|want|would like|prefer) to (?:provide|give|send|submit|share|add)(?: us)?(?: with)? (?:additional|more|further|other) '
                       r'(?:contact |personal )?(?:information|details|addresses)(?: for (?:removal|deletion|suppression))?,? please (?:submit|use|send|do so)\b[^.!?;]{0,60}?\bform\b'
                       r'(?![^.!?;]{0,200}\b' + STILL_TO_DO + r'\b)')
# "If there are any additional questions, please visit our Privacy Center" points to the page for questions.
# "Questions about how to submit a request ... visit our Privacy Center" and "visit our Privacy Center to submit a
# request" still send you there to ask, and count.
QUESTION_POINTER = (
    r'\b(?:if|for|should) (?:you have |there are |you (?:still )?have )?(?:any )?(?:additional |further |more )?(?:questions|queries|concerns)\b'
    r'(?:(?!\b(?:submit\w*|opt(?:ing)?[- ]?out|exercis\w*|requests?|requesting|delet\w*|eras\w*|remov\w*|choices|complet\w*|form\b|fill\b)\b)[^.!?;:]){0,120}?'
    r',? (?:please |kindly )?(?:visit|see|review|read|refer to|consult) (?:our|the) privacy (?:cent(?:er|re)|policy|notice|statement|choices|portal)\b'
    r'(?![^.!?;]{0,120}?\b(?:submit\w*|opt(?:ing)?[- ]?out|exercis\w*|requests?|requesting|delet\w*|eras\w*|remov\w*|choices|complet\w*|form\b|fill\b)\b)')
# Issue 199: EXL asks for a signed letter of authorization or a power of attorney only from someone who writes for another person.
# "Whether you write for yourself or on behalf of someone else, send your passport" asks you too, and stays.
FOR_ANOTHER = r'\b(?:on behalf of|for (?:someone|somebody|anyone) else|for another (?:person|individual)|(?:as )?an? authori[sz]ed agent)\b'
AGENT_ONLY = (r'\b(?:if|when|where) (?:you|the request|this request|a request|submitting|acting)\b(?![^.!?;]{0,300}\b(?:yourself|your own|or (?:as|on|for|an?)\b))[^.!?;]{0,80}?' + FOR_ANOTHER + TO_THE_END
              + r'|\b(?:letter of authori[sz]ation|power of attorney)\b[^.!?;,]{0,80}?\b(?:if|when) (?:you|the request|this request|submitting|acting)\b(?![^.!?;]{0,300}\b(?:yourself|your own|or (?:as|on|for|an?)\b))[^.!?;]{0,80}?' + FOR_ANOTHER)
# "There is no data available for deletion" beside "to ensure your data remains deleted" says nothing was there to delete.
NOTHING_TO_DELETE = r'\bthere is no (?:personal )?(?:data|information) available (?:for deletion|to delete)\b'
SET_ASIDE = {'wants_id': AGENT_ONLY, 'done': NOT_SAID + '|' + NOT_YET + '|' + NOTHING_FOUND + '|' + PROMISED + '|' + ONLY_IF_HELD + '|' + WILL_TELL + '|' + CHECK_LATER, 'wants_details': IF_WE_NEED, 'refused': NOT_YET + '|' + STILL_OPEN,
             'no_record': NO_RECORD_OF_US, 'use_form': NEXT_TIME + '|' + POLICY_POINTER + '|' + QUESTION_POINTER + '|' + MORE_DETAILS_OPTION, 'click_link': UNSUBSCRIBE_OPTION + '|' + OTHER_EMAIL_OPTION + '|' + LINK_AFTER_FORM + '|' + VIEW_COMPLETED}
SET_ASIDE['suppressed'] = SET_ASIDE['done'] + r'|\bwhether\b[^.!?;]*'
# What rules a reading out wherever it is said in the reply. Both close a request, and a wrong close costs far more than a
# reply left for you to read, so either one gives way to a denial or a hedge anywhere in it.
# Issue 199: AcreMaps honours "requests ... received from residents of these states". "Received" is not a receipt there. Whether
# it refuses depends on where the person lives, so the person reads it.
ONLY_RESIDENTS = r'\brequests?\b[^.!?;]{0,120}?\b(?:received |submitted |made )?(?:from|by) (?:[\w-]+ )?residents of (?:these|those|the (?:following|above|listed)|certain) states\b'
# Issue 199: "Please complete our privacy request form using the link below and provide your full street address". The form is
# where the address goes, so the reply asks for the form and not for an answer with the address in it.
FORM_ASKS = (r'(?:^|(?<=[.!?;:] ))please (?:complete|fill (?:in|out)|submit) (?:our|the) (?:[\w-]+ ){0,3}?(?:request|opt[- ]?out|deletion|removal) form '
             r'(?:using|via|through|at) (?:the|this) (?:following )?(?:link|page)(?: below)? and (?:provide|include|enter|give) your\b')
NOT_IF = {'received': ONLY_RESIDENTS, 'wants_details': FORM_ASKS, 'done': DENIED + '|' + HEDGED + '|' + NOTHING_TO_DELETE + '|' + ONLY_A_PROVIDER, 'no_record': HEDGED + '|' + SEARCH_CONTINUES,
          'suppressed': DENIED + '|' + HEDGED + r'|' + STILL_OPEN_WORDS
                        + r'|\b(?:unsuccessful|failed|not (?:yet )?(?:been )?(?:blocked|opted out|successful))\b'
                        + r'|' + SUPPRESSION + r'(?: of [^.!?;]{0,120}?)? *(?:\?|(?:only )?(?:if|once|when|after|unless)\b)'}
# "Please reply within 15 days. If you do not, we will be unable to complete the request" warns of a refusal that has not
# happened. NOT_YET stops at the comma, so the warning after it is set aside too, to the end of its sentence.
# Only a missing answer from you or to them: "if you do not reside in California, we cannot" is a refusal and stays.
# "Without your reply" warns only where it opens the sentence: "it was closed without a response and cannot be completed"
# says it has already happened, and that is a refusal.
IF_NO_ANSWER = (r'\bif (?:you|we) (?:do not|don\'?t|does not|doesn\'?t|did not|didn\'?t)(?:,| (?:reply|respond|verify|confirm|answer|complete|provide|hear|receive)\w*\b)'
                r'|\bif we (?:receive|hear) no\b|(?:^|(?<=[.!?;:])) *without (?:a|your) (?:reply|response)\b')
IF_NO_ANSWER = '(?:' + IF_NO_ANSWER + r')[^.!?;]{0,200}'
# "No part of the request is declined", "nothing in this request was refused" and "none of your requests were rejected"
# deny a refusal; "state the specific reason any part of the request is declined" asks about one (words a reply may quote
# back). Each is taken out to the end of its sentence before a refusal is looked for. The denial stops at a comma or a new
# clause: "none of it was kept, and your request has been declined" still refuses.
REFUSED_WORD = r'(?:is|are|was|were|has been|have been|had been|will be) (?:refused|denied|declined|rejected)\b'
NONE_REFUSED = (r'\b(?:no (?:part|portion|aspect|element)|nothing|none|not (?:one|any part))\b'
                r'(?:(?!\b(?:and|but|however|so|because|although)\b)[^.!?;,]){0,80}?\b' + REFUSED_WORD
                + r'|\b(?:state|explain|give|tell|provide|set out|specify|let (?:me|us) know)(?: (?:me|us))? (?:the |a |any )?(?:specific |exact )?reasons? (?:why |that )?'
                r'(?:it|this|that|any part of [^.!?;,]{0,60}?|(?:the|your|this|my) (?:[\w-]+ ){0,2}?requests?) ' + REFUSED_WORD)
NONE_REFUSED = '(?:' + NONE_REFUSED + r')[^.!?;]{0,200}'


def set_aside(kind: str, flat: str) -> str:
    """The reply without the words set aside for a rule. For "refused" it gives exactly what
    re.sub(SET_ASIDE['refused'], ' ', flat) gives, in time that grows with the length of the reply and not with its
    square: that pattern looks ahead to the end of the sentence from every letter, so a long reply with no full stops
    (a table, a footer, a pasted log) held up everything behind it. Here each sentence is asked once where its last
    still-open word is; before that word the pattern always matches where it stands, and after it only a "once ..."
    clause can. A warning about a missing answer (IF_NO_ANSWER), a refusal denied or asked about (NONE_REFUSED) and data
    that nothing is done with (DATA_NOT_USED) are taken out first; each starts at a fixed phrase and stops within its
    sentence, so they add no square time."""
    if kind == 'done':  # a sale opt-out alone leaves the deletion open (issue 136)
        flat = ''.join(piece for piece in re.split('(' + LIST_SENTENCE + ')', flat)
                       if not (re.search(SALE_ONLY, piece) and not re.search(DELETION_WORDS, piece)))
        if re.search(SUPPRESSION, flat) and not re.search(r'\b(?:deleted|removed|erased)\b', flat):
            return ''  # "request completed" alongside a suppression is still only a suppression
        kept = re.sub(OFF_A_LIST, ' ', flat)
        if kept != flat and not re.search(DELETION_WORDS, kept):
            return ''  # and "request completed" alongside a mailing list removal is only that
        if not re.search(DELETED_TOO, kept):
            flat = kept
    if kind != 'refused':
        return re.sub(SET_ASIDE[kind], ' ', flat)
    flat = re.sub(DATA_NOT_USED, ' ', re.sub(NONE_REFUSED, ' ', re.sub(IF_NO_ANSWER, ' ', flat)))
    either, not_yet, out = re.compile(SET_ASIDE['refused']), re.compile(NOT_YET), []
    for piece in re.split(r'([.!?;])', flat):
        last, at = max((found.start() for found in re.finditer(STILL_OPEN_WORDS, piece)), default=-1), 0
        while True:
            found = (either if at <= last else not_yet).search(piece, at)
            if not found:
                break
            out += [piece[at:found.start()], ' ']
            at = found.end()
        out.append(piece[at:])
    return ''.join(out)


# The tool rewrites its own rules. A reply it cannot read costs you one line: a few words from it and what they meant.
# From then on it reads that reply by itself. learned.json holds the rules people sent in, so everyone's copy gets smarter.
# Replies that still want something from the person, or say the letter did not arrive: a taught rule never closes one.
HOLDS_OPEN = ('bounced', 'click_link', 'wants_id', 'wants_details', 'moved', 'use_form', 'refused')
# Words found in nearly every reply, receipts and refusals alike. A rule that closes a request needs at least one other word.
EVERYDAY_WORDS = set('''a an the and or but of to in on at for from by with as is are was were be been being has have had do does did will would can could
    shall should may might must this that these those it its we us our ours you your yours i me my they them their he she his her
    not no yes please thank thanks kindly regards dear hello hi team support privacy customer service department
    request requests requested email e-mail mail message letter inquiry enquiry ticket case reference response reply
    data information personal details record records account file your's received receive receipt contact contacted contacting
    about regarding concerning further additional any all some more other time now today soon here there so if when which
    who what process processed processing review reviewed handle handled'''.split())
LEARNED: list[list[str]] = json.loads((storage.DATA / 'learned.json').read_text(encoding='utf-8')) if (storage.DATA / 'learned.json').exists() else []


def not_a_rule(kind: str, phrase: str) -> str:
    """Why these words cannot be taught as a rule for this meaning, or nothing where they can."""
    if kind not in MEANING or kind == 'unclear':
        return 'What it meant must be one of: ' + ', '.join(k for k in MEANING if k != 'unclear') + '.'
    if not 2 <= len(phrase.split()) <= 12:
        return 'Give 2 to 12 words from the reply; that was ' + str(len(phrase.split())) + '. A short piece that carries the meaning is enough.'
    if re.search(r'[\d@/]', phrase):
        return 'Leave out numbers, addresses and links: a rule is meant to be shared, so it carries nothing about anyone.'
    if (kind in SETTLED or kind == 'suppressed') and set(re.findall(r"[\w'’]+", phrase)) <= EVERYDAY_WORDS:
        # "your request" taught as done would close every request whose next reply says "we received your request".
        return ('"' + phrase + '" is in almost every reply, so as a rule that closes a request it would close requests that are still open. '
                'Give the words that say it is ' + {'done': 'deleted', 'suppressed': 'suppressed', 'no_record': 'not held'}[kind] + '.')
    return ''


def teach(state: State, kind: str, phrase: str) -> dict[str, Any]:
    phrase = ' '.join(addresses.printable(phrase).lower().split())  # a rule is printed and passed on, so it is kept as words safe to show
    if not_a_rule(kind, phrase):
        raise errors.Oops(not_a_rule(kind, phrase))
    state['learned'] = [rule for rule in state.get('learned', []) if rule[1] != phrase] + [[kind, phrase]]
    return {'rules_you_taught': len(state['learned']), 'share': share(state)}


def as_taught(kind: str, phrase: str) -> str:
    """A rule saved before its words were kept without those characters, as teach() keeps it now. Where little is left of
    it without them (nothing, one word, or words in almost every reply), teach() would refuse it: it stays as it was
    saved, and reads no reply, because one read without them would close or move requests it was never taught for."""
    words = ' '.join(addresses.printable(phrase).split())
    return phrase if words != phrase and not_a_rule(kind, words) else words


def share(state: State) -> list[str]:  # what you taught it, with nothing about you in it; post it as an issue and every copy learns it
    # A rule taught before its words were kept that way is shown without what they held; as_taught() says how it is read.
    return [' '.join(addresses.printable(kind + ': ' + phrase).split()) for kind, phrase in state.get('learned', [])]


# What is read of one reply from a mailbox or a paste. A broker's answer is a page or two; a rule that looks ahead through
# a sentence costs more the longer the reply, so one made very long on purpose could hold a run, and every run behind it.
READ_LIMIT = 100000


def short_answer(text: str, letter: str, company: str) -> str | None:
    """Two brief replies from issue 199. A question, condition or promise alongside them leaves the request open."""
    if not (letter or company):
        return
    # The inbox includes the subject. After without_our_words takes out our subject, its closing bracket remains.
    statement = re.sub(r'^(?:re: )?(?:(?:\[?req-[0-9a-f]{8}\]?|\]) )?(?:thank you for contacting us[.!] )?', '', text)
    if statement.endswith(('.', '!')):
        statement = statement[:-1]
    # "No one has processed ..." and a different company's reply cannot settle this request.
    sender, processed, rest = statement.partition(' has processed your data deletion request')
    if processed and not rest and company:
        name = inbound.core_name(company)
        if sender == company.lower().replace('’', "'") or (len(name) >= 5 and sender == name):
            return 'done'
    # Read the exact name we sent, even if the profile has changed since. A ticket, an account or somebody
    # else missing from their database says nothing about you. No name goes into a taught or shared rule.
    if letter and statement.startswith('we do not have '):
        listed = re.search(r'(?m)^  Full legal name: (.+)$', letter)
        if listed:
            full_name = listed[1].lower().replace('’', "'")
            if statement in (f'we do not have {article} {full_name} in our database' for article in ('a', 'an')):
                return 'no_record'


def classify(text: str, learned: Sequence[Sequence[str]] = (), automatic: bool = False, *, letter: str = '', company: str = '') -> str:
    # A reply is read as it is shown, without a control character or a mark that turns letters around: a rule is taught
    # from the words on the screen, and it has to find them here.
    flat = re.sub(NOT_ASKED, ' ', re.sub(NOT_NEEDED, ' ', ' '.join(addresses.printable(text).lower().split())))
    said = {}

    def words_for(kind):  # the reply as a rule for this meaning reads it, or None where something in it rules the meaning out
        if kind not in said:
            checked = re.sub(OFFER_TO_CHECK, r'\1', flat) if kind == 'no_record' and 'if you' in flat else flat
            said[kind] = None if kind in NOT_IF and re.search(NOT_IF[kind], checked) else set_aside(kind, flat) if kind in SET_ASIDE else flat
        return said[kind]
    def built_in():
        fallback = 'unclear'
        for kind, pattern in REPLY_RULES:
            if kind == 'received' and words_for(kind) is None and re.search(pattern, flat):
                break  # not a receipt after all, and still a reply that settles nothing: the rules after this one count on that
            if words_for(kind) is not None and re.search(pattern, words_for(kind)):
                if pattern is MARKED_COMPLETE and any(other in HOLDS_OPEN and words_for(other) is not None and re.search(asks, words_for(other)) for other, asks in REPLY_RULES):
                    continue
                if kind == 'received':
                    fallback = kind
                    break
                # An automatic reply refuses nothing: an out-of-office note by its subject, or a mail an autoresponder
                # sent by its headers. What the mail says still counts (a demand, a move, a deletion, a receipt).
                return 'received' if kind == 'refused' and (re.match(AUTOMATIC, flat) or automatic) else kind
        outcome = short_answer(flat, letter, company)
        return outcome if outcome and words_for(outcome) == flat else fallback
    # A rule someone taught is checked first, against the same words as the built-in rule for its meaning: a taught
    # "has been deleted" must not bring back what the safeguards above took out (issue 111). A taught rule that closes
    # the request gives way when the built-in rules find a demand, a refusal or a bounce in the same reply: one taught
    # phrase applies to every broker, and a reply that asks for an ID must never close a request because it also
    # carries the taught words.
    # The first taught rule that matches decides. A person's own rules come before the shared ones, newest first: teach()
    # moves a re-taught phrase to the end, so a later correction is read before an older, broader rule (issue 199, PR
    # #248). The shared list keeps learned.json's order. In each list a taught receipt is tried last: "replies to this
    # automated message are not reviewed" must not hide "please use our online privacy request form" in the same reply,
    # whichever was added first (sorted() keeps every other rule where it was).
    def receipts_last(rules):
        return sorted(rules, key=lambda rule: rule[0] == 'received')
    for kind, phrase in [*receipts_last(reversed(learned)), *receipts_last(LEARNED)]:
        if isinstance(phrase, str) and not phrase.isprintable():
            phrase = as_taught(kind, phrase)  # a rule taught before its words were kept without those characters
        if kind in MEANING and phrase in (words_for(kind) or ''):
            if (kind in SETTLED or kind == 'suppressed') and built_in() in HOLDS_OPEN:
                return built_in()
            # A taught receipt gives way to a new address or a bounce (issue 173): "does not constitute confirmation" closed
            # AmeriList's "you have reached the incorrect email address", so the letter never went to the address it named.
            # Only these two: a receipt taught over a misread refusal or "use our form" must keep fixing that misread.
            if kind == 'received' and built_in() in ('moved', 'bounced'):
                return built_in()
            return kind
    return built_in()


# The broker's own number for the request (issue 115): "Ticket #48213", "Case Number: 00123456", "your request ID is
# DSR-10447", "Your request (12345) has been received", "[#REQ-237981]". Quoting it in a follow-up or a complaint shows the request entered their system. A
# number has a digit and at least four characters; ours (req-...) and dates are not theirs. Not "confirmation" or
# "code": those are what a broker sends to verify you, not a number for the request.
# Each run of spaces is taken by one \s* only: "\s*[:#]?\s*\(?#?\s*" let three of them share one run, so "ticket"
# followed by a few thousand spaces took minutes, and a reply made that way held up every run behind it. The text it
# finds is the same: spaces, then a ":" or "#" with spaces after it, then "(" or "#" with spaces after them.
THEIR_LABEL = r'\b(?:ticket|case|request|reference|ref|incident|inquiry|enquiry|submission|dsar|dsr)(?:\s*(?:number|no\.?|num|id))?(?:\s+is)?\s*(?:[:#]\s*)?(?:\(#?\s*|#\s*)?([A-Za-z0-9][\w-]{3,40})'
THEIR_STAMP = r'#([A-Za-z]{2,8}-\d{3,})\b|\b((?:DSAR|DSR|REQ|CASE|TKT|INC)-\d{4,})\b'


def their_ref(text: str, ours: str = '') -> str:
    """The first number a broker's reply gives its request, in its own spelling; '' if none. `ours` is the reply as the
    rules read it, with every sentence of our own letters taken out: a number only in what we wrote is not theirs."""
    for match in re.finditer(THEIR_LABEL + '|' + THEIR_STAMP, str(text), re.I):
        number = next(part for part in match.groups() if part).rstrip('-_')
        if (re.search(r'\d', number) and len(number) >= 4 and not re.fullmatch(r'req-[0-9a-f]{8}', number, re.I)
                and not re.fullmatch(r'\d{1,4}[-_]\d{1,2}[-_]\d{1,4}', number) and (not ours or number.lower() in ours)):
            return number
    return ''


def find_ref(state: State, text: str) -> str:
    """Replies quote the subject line, and the subject line carries the reference."""
    for ref in re.findall(r'req-[0-9a-f]{8}', str(text).lower()):
        if ref in state['requests']:
            return ref
    return ''


def maybe_refs(state: State, text: str, most: int = 9) -> list[str]:
    """Requests a reply with no reference could answer (issue 115). Brokers rewrite subject lines, and the reference goes
    with them; what stays is the broker: its mail domain on a pasted From line or in a signature, or its name in the letter
    it quotes. A mail provider's domain says nothing, and a name counts only as whole words, without its legal form.
    Nothing is recorded from this: the person picks. A name is the weaker sign, since footers and dates carry names too
    ("Follow us on LinkedIn", "Wednesday"), and some brokers are called that."""
    flat = ' '.join(str(text).lower().split())
    def sign(broker):
        """2 when the reply carries the broker's own mail domain, 1 when only its name, 0 when neither."""
        domain = addresses.email_domain(broker.get('email'))
        if domain and domain not in inbound.SHARED_MAIL and re.search(r'(?<![\w-])' + re.escape(domain) + r'(?![\w-])', flat):
            return 2
        words = registry.name_key(broker.get('name', '')).split()
        return int(len(''.join(words)) >= 4 and bool(re.search(r'(?<!\w)' + r'\W+'.join(map(re.escape, words)) + r'(?!\w)', flat)))
    found = [(sign(state['brokers'].get(request['broker']) or {}), request) for request in state['requests'].values()]
    found = [(how, request) for how, request in found if how]
    # The person types the first number in a hurry, so the likeliest comes first: the company's own mail domain, then a
    # name alone; a request still open, then a closed one (a broker can confirm a deletion after an earlier receipt);
    # the latest letter, then older ones, then letters never marked sent (issue 96). A name alone still counts when a
    # domain matched too: a broker can answer from a privacy service's domain, not the one the letter went to.
    found.sort(key=lambda pair: (-pair[0], pair[1]['state'] in inbound.CLOSED, -(pair[1].get('sent_at') or 0)))
    return [request['ref'] for _, request in found[:most]]


def about(state: State, ref: str) -> str:
    """One line that tells requests apart: the reference, the company, when the letter went, where it stands."""
    request = state['requests'][ref]
    company = (state['brokers'].get(request['broker']) or {}).get('name', request['broker'])
    went = 'sent ' + clock.day(request['sent_at']) if request.get('sent_at') else ''
    theirs = 'their number ' + request['their_ref'] if request.get('their_ref') else ''
    return '  '.join(part for part in (ref, company, went, tracker.request_states(state)[ref], theirs) if part)


# Replies quote the letter they answer, and our letters name the very outcomes the rules look for: "the specific reason
# any part of this request is declined", "if you hold no record matching the details", "you have asked for an identity
# document". Read as the broker's words, a quoted reminder closes a request that is still open and a quoted answer counts
# as a second refusal. So every sentence the tool writes on a request is taken out of the reply before it is read.
def our_letters(state: State, request: Request) -> list[str]:
    """Everything this tool writes on a request, in its current words, the way a broker would quote it back."""
    profile, broker, law, ref = person.for_broker(state['profile'], state['brokers'][request['broker']]), state['brokers'][request['broker']], request['law'], request['ref']
    letters = [request['subject'], request['body'], templates.form_text(profile, law, ref, request['broker']), templates.ID_WALL]
    letters += [templates.first_letter(profile, broker, law, ref, everything)[1] for everything in (None, True, False)]
    if request.get('sent_at'):
        letters += [templates.reminder_letter(profile, broker, law, request)[1]] + [templates.answer_letter(profile, broker, law, request, kind)[1] for kind in templates.ANSWERS]
        letters += [templates.final_notice(profile, broker, law, request)[1]] if laws.REGULATOR[law][0] else []
        if request.get('partial_body'):
            letters.append(request['partial_body'])
    return letters


def without_our_words(text: str, letters: Iterable[str]) -> str:
    """The reply with our sentences taken out, wherever they are quoted and however they are marked (>) or rewrapped.
    A sentence is matched word for word, whatever stands between the words: a helpdesk that re-spaces a quote ("above ,
    say so") or swaps its quote marks still quoted us, and what is left would read as the broker's own words (issue 111)."""
    def flat(words):
        return ' '.join(str(words).lower().replace('’', "'").split())
    reply = flat(re.sub(r'(?m)^[ \t]*(?:>[ \t]?)+', ' ', str(text)))
    for letter in letters:
        for sentence in {flat(part) for line in str(letter).splitlines() for part in re.split(r'(?<=[.!?])\s+', line)}:
            words = re.findall(r'\w+', sentence)
            if len(sentence.split()) >= 3 and words:  # whole sentences only, never a stray word that could be part of theirs
                reply = re.sub(r'(?<!\w)' + r'\W+'.join(map(re.escape, words)) + r'(?!\w)', ' ', reply)
    return reply


SETTLED = {'done': 'it is deleted', 'no_record': 'they hold nothing on you'}  # what closes a request for good


# A confirmation can name one of the addresses a broker was given and say nothing of the rest: "your request for
# a****n@example.com is confirmed". The others may still be held, so they get one follow-up naming only them.
ALL_ADDRESSES = r'\b(?:the |all |each of the |every )?(?:other )?(?:e-?mail )?addresses (?:you (?:named|listed|gave|provided|sent)|in your (?:message|request|letter|email))|\ball (?:of )?(?:your|the) (?:e-?mail )?addresses\b|\beach (?:e-?mail )?address\b'

# A quoted letter starts with who sent it: "On 5 Dec, <you@example.com> wrote:", "From: you@example.com Sent: ...", and Outlook
# adds "You don't often get email from you@example.com". Their mail program wrote that line, not the broker, so the address in
# it is no answer about that address. A help desk writes "Original request from you@example.com:" (issue 199).
AN_ADDRESS = r'(?<![\w.+-])[\w.+-]{1,64}@[\w-]{1,63}(?:\.[\w-]{1,63})+'
QUOTED_SENDER = (r'\b(?:from|von|de|da|van|fra|från) ?: *(?:mailto:|[^:]){0,160}?' + AN_ADDRESS + r'(?:mailto:|[^:]){0,160}?'
                 r'\b(?:sent|date|to|gesendet|datum|envoyé|enviado|fecha|inviato|data|verzonden|sendt|skickat) ?:'
                 r'|' + AN_ADDRESS + r'[>\])]* *(?:wrote|a écrit|ha scritto|escribió|schreef|skrev) ?:'
                 r'|\b(?:schrieb|skrev|schreef) (?:mailto:|[^:]){0,120}?' + AN_ADDRESS + r'[>\])]* ?:'
                 r'|\boriginal (?:request|message|e-?mail|letter|enquiry|inquiry) (?:sent )?(?:from|by) [<\[(]?' + AN_ADDRESS + r'[>\])]* ?:'
                 r'|\bdon[\'’]?t often get e-?mail from ' + AN_ADDRESS)
# A mailing program's footer says where the mail went: "This email was sent to you@example.com". That is the address the
# reply was delivered to, not one the broker says it covered (issue 199).
SENT_TO = r'\bthis (?:e-?mail|message) (?:was|is|has been) (?:sent|intended|delivered) (?:only )?(?:to|for) ?[<\[(]?' + AN_ADDRESS


def names_address(text: str, address: str) -> bool:
    """Whether the reply names this address, written out or masked the way confirmation pages do (a****n@example.com)."""
    local, _, domain = address.lower().partition('@')
    if not local or not domain:
        return False
    flat = str(text).lower()
    if re.search(r'(?<![\w.+-])' + re.escape(address.lower()) + r'(?![\w-]|\.[\w-])', flat):
        return True
    masked = re.escape(local[0]) + r'[*•x.]{2,}' + (re.escape(local[-1]) if len(local) > 1 else '') + '@' + re.escape(domain) + r'(?![\w-]|\.[\w-])'
    return bool(re.search(r'(?<![\w.+-])' + masked, flat))


def left_out(profile: Profile, theirs: str, original: str) -> list[str]:
    """The addresses a confirmation leaves out: those it does not name, when it names some of them and not all.
    A reply naming none of them, or saying it covers every address given, leaves none out."""
    given, theirs = person.lookup_emails(profile), re.sub(QUOTED_SENDER + '|' + SENT_TO, ' ', ' '.join(str(theirs).split()), flags=re.I)
    # Only names still on the profile and already in the sent letter may go back out.
    listed = {line.split(': ', 1)[1].lower() for line in original.splitlines()
              if line.strip().startswith(('Email address: ', 'Other email address: '))}
    given = [a for a in given if a.lower() in listed]
    named = [a for a in given if names_address(theirs, a)]
    if len(given) < 2 or not named or len(named) == len(given) or re.search(ALL_ADDRESSES, str(theirs), re.I):
        return []
    return [a for a in given if a not in named]


# Issue 258: "we found no data associated with your email address" answers for one address. The letter also gave a full name
# and maybe other addresses, and an address used only for privacy requests is in nobody's records, so a search by it finds
# nothing whatever they hold. Read a sentence at a time: "contact us using the email address below" is not about a search.
ONE_EMAIL = (r'\b(?:(?:associated|linked|connected|tied|related|relating|registered) (?:with|to)|match(?:es|ing)?|under|for|with|using|by|via|against) '
             r'(?:only )?(?:your|this|that|the) (?:provided |given |supplied )?e-?mail(?: address\b|\b(?! address))')
A_SEARCH = r'\b(?:no|not|nothing|none|unable|search(?:ed)?|checked|looked)\b|n[\'’]t\b'
TO_REACH_THEM = r'\b(?:contact|reply|respond|write|reach|questions?|thank(?:s| you))\b'
# A reply that speaks of a name, or of everything the letter gave, looked further than one address.
LOOKED_FURTHER = (r'\bnames?\b|\bidentifiers?\b|\b(?:details|information|data) (?:that )?(?:you(?:[\'’]ve| have)? )?(?:provided|gave|supplied|submitted|shared|included)\b'
                  r'|\b(?:details|information) (?:in|from) your (?:request|letter|e-?mail|message)\b')


def one_email_only(profile: Profile, theirs: str, original: str) -> list[str]:
    """The addresses to ask about again when "nothing held" rests on a search by one email address and the letter gave
    others. Empty when they looked further, or when the only address they were given is the one they searched."""
    listed = {line.split(': ', 1)[1].lower() for line in original.splitlines()
              if line.strip().startswith(('Email address: ', 'Other email address: '))}
    given = [a for a in person.lookup_emails(profile) if a.lower() in listed]
    if not given or (len(given) < 2 and not profile.get('reply_only')):
        return []
    flat = re.sub(QUOTED_SENDER + '|' + SENT_TO, ' ', ' '.join(str(theirs).split()), flags=re.I).lower()
    if any(names_address(flat, a) for a in given) or re.search(LOOKED_FURTHER, flat) or re.search(ALL_ADDRESSES, flat):
        return []
    # The address the letter came from, written out, says the same as "your email address".
    flat = re.sub(r'(?:(?:your|this|that|the) e-?mail(?: address)?:? )?[<\[("]?(?<![\w.+-])' + re.escape(profile['email'].lower()) + r'(?![\w-]|\.[\w-])[>\])"]?', 'your email address', flat)
    searched = any(re.search(ONE_EMAIL, piece) and re.search(A_SEARCH, piece) and not re.search(TO_REACH_THEM, piece)
                   for piece in re.split(r'[.!?;]', flat))
    return given if searched else []


UNREAD_FOR = 5 * 60  # seconds after your answer went out in which nobody has read it yet


def answers_nothing(request: Request, broker: Broker, kind: str, automatic: bool, arrived: float) -> bool:
    """Whether a demand or refusal you answered, said again, is no reply to that answer (issue 199): an autoresponder sent it,
    or it came before your newest answer went out or within minutes of it. Counted as a second refusal, it would set off the
    final notice. The time is known only for an answer the tool sent itself. A form of theirs still goes on your forms page."""
    if kind not in templates.ANSWERS or kind not in request['answers'] or kind == 'use_form' and addresses.form_url(broker):
        return False
    return automatic or bool(arrived and arrived < request.get('answered_at', 0) + UNREAD_FOR)


def read_reply(state: State, ref: str | None, text: str, automatic: bool = False, sender: str = '', arrived: float = 0) -> dict[str, Any]:
    """Record a broker's reply and say what to do. Returns the answer to send, if there is one. `sender` is the address it
    came from, given only when your mail provider vouched for it: the number in the reply then counts from that address later.
    `arrived` is when the mail came in, where that is known."""
    profile = person.need_profile(state)
    if not str(text).strip():
        raise errors.Oops('That reply is empty. Paste what the broker wrote.')
    given = str(ref or '').strip()
    ref = given or find_ref(state, text)
    if not ref:
        maybe = maybe_refs(state, text)
        raise errors.Oops('I cannot tell which request this reply is about. Give the reference: it is in the subject line and looks like req-1a2b3c4d. '
                          + ('The reply names a company you wrote to, so it may answer: ' + '; '.join(about(state, key) for key in maybe) + '.' if maybe else
                             'Looking the company up by name shows the references of your letters to it.'))
    request = state['requests'].get(ref)
    if not request:
        raise errors.Oops('No request with reference ' + ref + '.')
    text = str(text)[:READ_LIMIT]  # the reference was looked for in all of it; the rules read the first pages
    # Issue 113: a reference given by hand, for a reply that names only another broker's requests, is a mix-up of files
    # that would close the wrong request. One of the same broker's other requests is its own business.
    company = lambda key: (state['brokers'].get(state['requests'][key]['broker']) or {}).get('name', state['requests'][key]['broker'])
    named = [key for key in dict.fromkeys(re.findall(r'req-[0-9a-f]{8}', str(text).lower())) if key in state['requests']]
    if given and named and given not in named and all(state['requests'][key]['broker'] != request['broker'] for key in named):
        raise errors.Oops('This reply names ' + ', '.join(key + ' (' + company(key) + ')' for key in named) + ', not ' + given + ' (' + company(given) + '). '
                          'Nothing was recorded. Check that it is the right reply; if it does answer ' + given + ', take the other reference out of it and paste it again.')
    noted = ''
    broker = state['brokers'][request['broker']]
    if request['state'] == 'draft' and not broker.get('left_out') and regions.allowed(state, request):
        # Issue 96: the letter went from the send page and nobody told the tool, or it went once and was redrafted to a
        # new address the broker gave (sent_at is set then). A reply naming the request says it reached them, so it is
        # recorded as sent (an earlier sent_at is kept; the deadline counts from today) and read like any other reply.
        tracker.mark_sent(state, [ref])
        noted = ' (It was still down as not sent. Their reply says it reached them, so it is recorded as sent now.)'
    theirs = without_our_words(text, our_letters(state, request))
    kind = classify(theirs, state.get('learned', ()), automatic, letter=request['body'], company=broker['name'])
    result = {'ref': ref, 'broker': broker['name'], 'kind': kind, 'meaning': MEANING[kind] + noted, 'answer': None}
    settled = SETTLED.get(request['state'])
    if request['state'] == 'suppressed' and tracker.opt_out_settles(request):
        settled = 'the opt-out was successful'
    if request['law'] in laws.ROUTE_WITH_REFUSAL and kind in templates.ANSWERS and not settled:
        result['meaning'] += ' ' + laws.REGULATOR[request['law']][1]
    records.log(request, 'Reply: ' + kind + '.')
    if kind == 'bounced':
        request['bounced_to'] = broker.get('email')
    if kind == 'click_link' and not settled:
        if re.search(r'\b(?:verification|confirmation) link (?:has expired|is (?:invalid|expired)|no longer works)\b', theirs, re.I):
            result['meaning'] = 'The broker says the link no longer works.' + noted
        result['meaning'] += ' If the link fails, run "formproblem ' + ref + ' broken".'
    number = their_ref(text, theirs)
    if number and number != request.get('their_ref'):  # the first one stays theirs; a later one is kept in the log
        records.log(request, 'Their reference: ' + number + '.')
        request.setdefault('their_ref', number)
        result['their_ref'] = request['their_ref']
    if number and sender:
        inbound.accept_number(request, broker, number, sender, text)
    if broker.get('left_out') or not regions.allowed(state, request):
        # Keep receipts for old requests without reopening a form, following a redirect or drafting an answer.
        if kind in ('done', 'no_record', 'suppressed', 'bounced') and not settled:
            request['state'] = kind
        result['meaning'] += ' This broker is off the list. No follow-up will be written.'
        return result
    if broker.get('regional') and kind == 'moved':
        result['meaning'] = 'The suggested address is outside the regional review. No letter was redirected.'
        return result
    if kind == 'unclear':
        result['meaning'] += ' Then teach me, so I read the next one myself: teach KIND "a few words from it". KIND is one of: ' + ', '.join(k for k in MEANING if k != 'unclear') + '.'
    # A mail domain anyone can sign up at says nothing about who holds an address there: for a broker at gmail.com, any
    # gmail.com address in a reply would pass for theirs, and the letter would go to a stranger. Such a new address is
    # left for the person to check.
    broker_domain = addresses.email_domain(broker.get('email'))
    broker_domain = '' if broker_domain in inbound.SHARED_MAIL else broker_domain
    named = [a for a in re.findall(r'(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+', str(text).lower()) if kind == 'moved' and a != broker.get('email', '').lower() and broker_domain and addresses.plain_domain(a) == broker_domain]
    # "Contact the right team: sales@..., billing@..., privacy@..." names many; the privacy one is ours, not the first.
    moved = next((a for a in named if re.match(PRIVACY_INBOX, a)), named[0] if named else '')
    # Their newer word makes what waits to go to them out of date (issues 49 and 50): a new excuse gets its own answer, and
    # "done", "nothing held", a bounce or a new address leaves nothing to send. "Received", a link to click or a reply
    # nobody can read changes nothing, so the mail waiting for them stays.
    unread = answers_nothing(request, broker, kind, automatic, arrived)
    out_of_date = bool(moved) or kind in ('done', 'no_record', 'bounced') or kind in templates.ANSWERS and not unread
    if out_of_date:  # what they say now replaces it; it is set aside, never counted as sent
        records.clear_mail(state, lambda item: item['ref'] == ref, sent=False)
    if moved:  # only an address on the broker's own domain is believed; anything else could be anyone
        # Each run reads the list again (roster.take): what it gave is kept, so its old address does not come back over this one.
        broker.setdefault('moved_from', broker.get('email', ''))
        broker['email'] = broker['moved_to'] = moved
        mine = person.for_broker(profile, broker)
        if request.get('via') == 'form':
            request.pop('via', None)
            subject, body = tracker.write_letter(mine, broker, request['broker'], request['law'], ref, False, templates.APP_ALL in request['body'])
            request.update(subject=subject, body=body)
        request.update(state='draft', draft=outbound.write_draft(mine, moved, request['subject'], request['body'], ref, 'request'))
        result['meaning'] += ' The letter now goes to ' + moved + '. It is on your send page.'
    elif kind in templates.ANSWERS and settled:
        # They already reported an outcome. A demand or "use our form" after that is most often
        # their autoreply again; reopening would answer it, then send the final notice and list them for a complaint
        # about a request they closed. It is logged and changes nothing.
        result['meaning'] = ('They already said ' + settled + ', so this changes nothing and nothing is sent. '
                             'It is most likely their automatic reply again. If they really want more from you, answer them yourself.')
        records.log(request, 'Kept as ' + request['state'] + ': a later reply read as ' + kind + ' changes nothing.')
    elif unread:
        result['meaning'] = ('They said this before, and you answered. ' + ('This one was sent by an automatic responder' if automatic else 'This one came before anyone there could have read your answer')
                             + ', so it is no second refusal. Nothing changes and nothing is sent; the clock keeps running.')
        records.log(request, 'Not counted as a second ' + kind + ': ' + ('an automatic responder sent it.' if automatic else 'it came before anyone could have read your answer.'))
    elif kind == 'use_form' and request['state'] != 'form' and any(re.search(r'\bform submitted\b', line, re.I) for line in request['log']):
        # Their form already went in, so a second "use our form" reply changes nothing. Such a reply is often a new copy
        # of their autoreply, and a move back to the forms page asks for the form twice and restarts the clock.
        result['meaning'] = 'They point to their web form again, but it was already submitted, so nothing changes.'
    elif kind in ('use_form', 'bounced') and addresses.form_url(broker):
        # You are right here, so filling their form beats arguing about it by email: the form they named, not just their home page.
        if kind == 'use_form' and request.get('via') != 'form':
            request['email_body'] = request['body']
        request.update(state='form', via='form', body=templates.form_text(profile, request['law'], ref, request['broker']))
        link = formcheck.form_link(text, broker, person.for_broker(profile, broker), ref) if kind == 'use_form' and not broker.get('regional') else ''  # a link carrying your per-broker address is yours alone too
        if link:
            if link != request.get('form_url'):
                request.pop('form_check', None)
            request['form_url'] = link
        result['form'] = formcheck.request_form(state, request)
        result['meaning'] += (' It is on your forms page now: run "forms". If it asks for ID, you can decline with "noid '
                              + ref + '". If it fails, run "formproblem ' + ref + ' broken".')
        set_aside = formcheck.strangers_forms(text, broker) if kind == 'use_form' else []
        if set_aside:
            result['meaning'] += (' Their reply also links a Google Form (' + ', '.join(set_aside) + '). Anyone can make one and it is not the form their record names, '
                                  'so I left it off your forms page. If you know it is theirs, run "checkform ' + ref + ' ' + set_aside[0] + '" to see what it asks first.')
    elif kind in ('done', 'no_record', 'bounced'):
        # A receipt often repeats just the sender. Only an actual outcome can be partial.
        mine = person.for_broker(profile, broker)
        by_email = one_email_only(mine, theirs, request['body']) if kind == 'no_record' else []
        missing = (left_out(mine, theirs, request['body']) or by_email
                   if kind in SETTLED and request['state'] not in SETTLED and request.get('sent_at')
                   and broker.get('email') and request.get('via') != 'form'
                   and not (broker.get('regional') and broker.get('category') in ('device', 'number'))
                   and 'partial' not in request['answers'] else [])
        if missing:
            subject, body = (templates.search_again_letter(mine, broker, request, missing) if by_email else
                             templates.partial_letter(profile, broker, request, kind, missing))
            request['answers'].append('partial')
            request.update(state='answered', partial_body=body)
            result['meaning'] = ('They looked for you by one email address only, so this does not say they hold nothing on you. '
                                 'One follow-up asks them to search your name and the addresses in your letter.' + noted if by_email else
                                 result['meaning'] + ' They named only some of the addresses. One follow-up asks about the rest.')
            draft = records.queue(state, profile, broker, ref, 'answer-partial', subject, body)
            result['answer'] = {'to': broker['email'], 'subject': subject, 'body': body, 'draft': draft, 'kind': 'partial'}
            records.log(request, 'Asked them to search by name and every address.' if by_email else 'Asked about the remaining email addresses.')
        else:
            request['state'] = kind
    elif kind == 'suppressed' and request['state'] not in SETTLED:
        if tracker.opt_out_settles(request):  # a reminder not sent yet is not needed now
            records.clear_mail(state, lambda item: item['ref'] == ref, sent=False)
            request['state'] = 'suppressed'
            if telecom.is_tel(request['broker']):
                result['meaning'] = result['meaning'].replace(MEANING['suppressed'], TEL_OPTED_OUT, 1)
        elif request['state'] in ('sent', 'acknowledged', 'suppressed') or (request['state'] == 'answered' and any(k.startswith('form_') for k in request['answers'])):
            request['state'] = 'suppressed'
            result['meaning'] += ' The email request stays open for a deletion reply.'
    elif kind == 'received':
        request['state'] = 'acknowledged' if request['state'] == 'sent' else request['state']
    elif kind in templates.ANSWERS:
        if kind in request['answers'] or 'final_notice' in request['answers']:
            # They said it twice. One final notice, then the regulator.
            request['state'] = 'refused'
            if 'final_notice' in request['answers']:
                result['meaning'] += ' You already sent the final notice. See "chase" for where to complain.'
            elif laws.REGULATOR[request['law']][0]:
                subject, body = templates.final_notice(profile, broker, request['law'], request)
                request['answers'].append('final_notice')
                request['notice_due'] = clock.now() + laws.NOTICE_DAYS * clock.DAY
                draft = records.queue(state, profile, broker, ref, 'final-notice', subject, body) if broker.get('email') else ''
                result['answer'] = {'to': broker.get('email', ''), 'subject': subject, 'body': body, 'draft': draft, 'kind': 'final_notice'}
                records.log(request, 'Final notice written. They have ' + str(laws.NOTICE_DAYS) + ' days.')
            else:
                result['meaning'] += ' ' + laws.REGULATOR[request['law']][1]
        else:
            subject, body = templates.answer_letter(profile, broker, request['law'], request, kind)
            request['answers'].append(kind)
            request['state'] = 'answered'
            draft = records.queue(state, profile, broker, ref, 'answer-' + kind, subject, body) if broker.get('email') else ''
            result['answer'] = {'to': broker.get('email', ''), 'subject': subject, 'body': body, 'draft': draft, 'kind': kind}
            records.log(request, 'Answer written (' + kind + ').')
    return result
