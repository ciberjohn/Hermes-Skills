"""Shared text for manual opt-outs and reviewed regional requests.

The blank template command never uses a saved profile. Language changes the
words, never the law or recipient list. See docs/regional-opt-outs.md.
"""

from __future__ import annotations

# The first language in each group is the local default. Each pair is a stand-alone
# marketing objection and the optional extra paragraph for a removal request.
REQUESTS = {
    'cn': {
        'zh-Hans': (
            '我明确拒绝贵方使用我的个人信息进行商业营销，或为此向他人提供我的个人信息。就这些用途，我撤回此前可能作出的同意。'
            '请停止向我发送营销信息、拨打营销电话，并关闭针对我的个性化营销推送。'
            '在《中华人民共和国个人信息保护法》适用的范围内，我依据第十五条、第二十四条和第四十四条提出上述请求。',
            '对于贵方从公开渠道取得的我的个人信息，我依据第二十七条明确拒绝贵方为建立商业档案、发布名录或营销而继续处理。'
            '请停止展示、出售或向他人提供相关信息。符合第四十七条规定的删除条件时，请删除相关信息。'
            '如法定保存期限未届满，或从技术上难以删除，请仅予存储并采取必要的安全保护措施。'
            '如拒绝全部或部分请求，请依据第五十条说明理由。'),
        'en': (
            'I object to the use or disclosure of my personal information for marketing and withdraw any consent I gave for those purposes. '
            'Please stop promotional messages, calls and personalised marketing based on automated decisions. '
            'Where the Personal Information Protection Law of the People’s Republic of China applies, I rely on Articles 15, 24 and 44.',
            'Under Article 27, I expressly refuse further use of my publicly available information for commercial profiles, directories or marketing. '
            'Please stop displaying, selling or supplying those details. Please delete them where an Article 47 ground applies. '
            'If a mandatory retention period is still running or deletion is technically difficult, limit processing to storage and necessary safeguards. '
            'Please explain any refusal, including a partial refusal, under Article 50.'),
    },
    'hk': {
        'zh-Hant': (
            '根據香港《個人資料（私隱）條例》（第486章）第35G及35L條，無論我過往是否曾經同意，'
            '現要求貴機構立即停止使用我的個人資料作直接促銷，並停止向其他人提供我的資料作直接促銷。'
            '如曾為此目的提供我的資料，請以書面通知每一位接收者停止使用該等資料作直接促銷。請免費辦理。',
            '另請按貴機構的私隱政策移除載有我個人資料的公開條目，並刪除已無需要保留的促銷及名錄資料。'
            '如須保留拒收紀錄，請只保留避免再次促銷所需的最少資料。這項移除要求與上述拒收直銷訊息的要求分開處理。'),
        'en': (
            'Under sections 35G and 35L of Hong Kong’s Personal Data (Privacy) Ordinance (Cap. 486), regardless of any past consent, '
            'please stop using my personal data for direct marketing immediately and stop providing it to anyone else for direct marketing. '
            'Please notify every past recipient in writing to stop using the data for that purpose. Please do this free of charge.',
            'Separately, under your privacy policy, please remove my public listing and erase marketing or directory data you no longer need. '
            'Keep only the minimum opt-out record needed to avoid future marketing. Please act on the marketing objection independently of this removal request.'),
    },
    'mo': {
        'zh-Hant': (
            '依據澳門第8/2005號法律《個人資料保護法》第十二條第二款，我反對貴機構為直接促銷或其他形式的商業考察而處理我的個人資料。'
            '我亦反對貴機構為直接促銷而將我的個人資料通告第三人，或為第三人的利益作此用途。請免費辦理並停止有關促銷。',
            '如有關資料的處理不符合該法律的規定，尤其是資料不完整或不準確，請依第十一條第一款（四）項按情況刪除、封存或更正。'
            '如曾向第三人通告該等資料，請按同款（五）項的規定，在適用範圍內通知有關第三人。另請移除不再需要的公開名錄資料。'),
        'pt': (
            'Nos termos do n.º 2 do artigo 12.º da Lei n.º 8/2005 de Macau (Lei da Protecção de Dados Pessoais), '
            'oponho-me ao tratamento dos meus dados pessoais para fins de marketing directo ou de qualquer outra forma de prospecção comercial. '
            'Oponho-me também à comunicação dos meus dados a terceiros ou à sua utilização por conta de terceiros para esses fins. '
            'Peço que cessem esses contactos e dêem seguimento à minha oposição sem encargos.',
            'Se o tratamento não respeitar a lei, nomeadamente por os dados estarem incompletos ou inexactos, solicito o seu apagamento, bloqueio ou rectificação, '
            'consoante o caso, ao abrigo da alínea 4) do n.º 1 do artigo 11.º. Peço ainda que notifiquem os terceiros a quem tenham comunicado esses dados, '
            'nos termos e com as ressalvas da alínea 5) do mesmo número. Solicito também que retirem dos directórios públicos os dados que já não sejam necessários.'),
        'en': (
            'Under Article 12(2) of Macao’s Law No. 8/2005 on personal data protection, I object to processing of my personal data for direct marketing '
            'or other commercial prospecting. I also object to disclosure to third parties or use on their behalf for those purposes. '
            'Please stop these contacts and honour my objection free of charge.',
            'If the processing fails to comply with the law, including because the data is incomplete or inaccurate, please erase, block or correct the data '
            'as appropriate under Article 11(1)(4). Please notify prior recipients as required by Article 11(1)(5), subject to its exceptions. '
            'I also ask you to remove any unnecessary public directory listing.'),
    },
    'tw': {
        'zh-Hant': (
            '本人拒絕接受行銷。依臺灣《個人資料保護法》第20條第2項，請貴單位立即停止利用本人的個人資料行銷。'
            '請一併停止為行銷目的將本人的資料提供給其他業者。',
            '另依第3條及第11條，如蒐集資料的特定目的已消失或期限已屆滿，除有法定例外外，請刪除相關資料，或停止處理或利用。'
            '如有違法蒐集、處理或利用的情形，請刪除或停止相關的蒐集、處理或利用。'
            '請依第13條就第11條的請求於受理後30日內作成准駁決定。必要時得延長至多30日，並請以書面通知延長理由。'
            '請立即停止行銷，無須等待上述決定。'),
        'en': (
            'I refuse marketing. Under Article 20(2) of Taiwan’s Personal Data Protection Act, please immediately stop using my personal data for marketing. '
            'I also ask you to stop providing my data to others for marketing.',
            'Under Articles 3 and 11, please erase my data or stop processing or using it if the original purpose has ended or the retention period has expired, '
            'subject to statutory exceptions. For unlawful collection, processing or use, please delete the data or stop the unlawful activity. '
            'Under Article 13, please decide the Article 11 request within 30 days of acceptance. If necessary you may extend this by up to 30 days with written reasons. '
            'Please stop marketing immediately, independently of that decision.'),
    },
    'general': {
        'en': (
            'Please stop using or sharing my personal data for marketing, including personalised advertising. I withdraw any consent I gave for those purposes.',
            'Under your privacy policy, please remove my listing, stop selling or distributing my details and erase the corresponding profile where possible. '
            'Keep only the minimum opt-out record needed to prevent renewed marketing or republication.'),
        'zh-Hans': (
            '请停止使用或向他人提供我的个人信息用于营销，包括个性化广告。我撤回此前为这些用途可能作出的同意。',
            '请按贵方的隐私政策移除我的公开条目，停止出售或传播我的个人信息，并尽可能删除相关档案。若需保留拒收记录，请仅保留避免再次营销或发布所需的最少信息。'),
        'zh-Hant': (
            '請停止使用或向他人提供我的個人資料作推廣用途，包括個人化廣告。我撤回過往就這些用途可能給予的同意。',
            '請按貴機構的私隱政策移除我的公開條目，停止出售或散布我的個人資料，並盡可能刪除相關檔案。如須保留拒收紀錄，請只保留避免再次推廣或發布所需的最少資料。'),
        'pt': (
            'Peço que deixem de utilizar ou partilhar os meus dados pessoais para fins de marketing, incluindo publicidade personalizada. Retiro o consentimento que possa ter dado para esses fins.',
            'Ao abrigo da vossa política de privacidade, peço que retirem o meu registo dos directórios públicos, cessem a venda ou divulgação dos meus dados e apaguem o respectivo perfil sempre que possível. '
            'Conservem apenas o registo mínimo de oposição necessário para evitar novos contactos comerciais ou a republicação dos dados.'),
    },
}

# A professional listing can remain available to paying customers after a public
# page disappears. Ask about both without claiming control over the employer's data.
PROFILE = {
    'zh-Hans': ('请移除我的职业档案并停止提供我的工作联系方式',
                '请根据 [贵方已有的职业档案链接或工作邮箱] 查找我的记录。若信息来自公开渠道，我依据第二十七条明确拒绝将其继续用于商业名录或销售线索。'
                '请移除我的公开职业档案，并从面向客户的联系人搜索、销售线索名单、数据导出和接口查询结果中移除我的信息，'
                '停止出售或补充我的个人联系方式，并采取措施避免重新收录。请仅保留为防止再次收录所必需的最少拒收记录。'
                '请保留我的账号，不要更改雇主或同名者的资料。请分别确认公开页面和客户数据库的处理结果。'),
    'zh-Hant': ('請移除我的職業檔案並停止提供我的工作聯絡資料',
                '請以 [貴機構已有的職業檔案連結或工作電郵地址] 查找我的紀錄。請移除我的公開職業檔案，並從客戶可用的聯絡人搜尋結果、潛在客戶名單、匯出資料及資料介面中移除我的資料，'
                '停止出售或補充我的個人聯絡資料，並只保留避免再次收錄所需的最少拒收紀錄。請保留我的帳戶，勿更改僱主或同名人士的資料。'
                '請分別確認公開頁面及客戶資料庫的處理結果。'),
    'en': ('Remove my professional profile and stop supplying my work contact details',
           'Please locate my record using [your profile link for me or a work email you already hold]. Remove my public profile and exclude my details from customer searches, prospect lists, '
           'exports and API results. Stop selling or enriching my contact details. Keep only the minimum suppression record needed to avoid adding me again. '
           'Keep my account active and leave my employer’s records and those of namesakes alone. Confirm separately what changed on the public page and in the database available to customers.'),
    'pt': ('Retirada do meu perfil profissional e dos meus contactos de trabalho',
           'Para localizar o meu registo, utilizem [ligação para o meu perfil no vosso sítio ou endereço profissional que já tenham]. '
           'Retirem o meu perfil público e excluam os meus dados das pesquisas dos clientes, das listas de potenciais clientes, das exportações e dos resultados da API. '
           'Deixem de vender ou completar os meus contactos e conservem apenas o registo mínimo de oposição necessário para evitar nova inclusão. '
           'Mantenham a minha conta activa e não alterem os dados da minha entidade patronal nem de pessoas com o mesmo nome. '
           'Confirmem separadamente o que mudou na página pública e na base de dados disponibilizada aos clientes.'),
}

TAIWAN_PROFILE = ('請移除我的職業檔案並停止提供我的工作聯絡資料',
                  '請以 [貴單位已有的職業檔案連結或工作電子郵件地址] 查找本人的紀錄。請移除本人的公開職業檔案，並從客戶可查詢的聯絡人搜尋結果、潛在客戶名單、匯出資料及 API 查詢結果中移除本人的資料，'
                  '停止販售或補充本人的聯絡資料，並只保留避免再次收錄所需的最少拒收紀錄。請保留本人的帳號，勿更動雇主或同名者的資料。'
                  '請分別確認公開網頁及客戶可用資料庫的辦理結果。')

# Two narrowly scoped alternatives for a mainland directory or an app. No demand
# to close an account, remove an underlying public record or send back a device ID.
SPECIFIC = {
    'listing': {
        'zh-Hans': (
            '申请移除企业页面上的个人联系方式',
            '页面 [企业名称或公开页面链接] 上显示了我的 [电话或邮箱，仅写能定位该项的部分]。'
            '我仅就本人的联系方式提出申请，请屏蔽或移除该项，并停止将其作为该企业的联系方式对外提供。'
            '如信息来自公开渠道，我依据《中华人民共和国个人信息保护法》第二十七条明确拒绝贵方为商业名录或营销目的继续使用该信息。'
            '如关联有误，请依第四十六条核实并更正。如符合第四十七条规定的条件，请删除相关信息。'
            '本申请不涉及变更企业登记资料。请告知个人可使用的核验方式及处理结果。'),
        'en': (
            'Remove my contact detail from a business listing',
            'The page for [company name or public page URL] displays my [phone or email, masked where possible]. '
            'Please hide or remove my contact detail and stop providing it as a way to reach this company. '
            'If it came from a public source, I expressly refuse its continued use for commercial directories or marketing under Article 27 of China’s Personal Information Protection Law. '
            'Please check and correct a wrong association under Article 46 and delete the detail where Article 47 applies. '
            'I am asking about my own contact detail only. Leave the underlying company registration unchanged. '
            'Please tell me how I can verify this as an individual and confirm the outcome.'),
    },
    'device': {
        'zh-Hans': (
            '申请退出设备画像和个性化营销',
            '我使用的应用是 [应用名称及系统类型]。如贵方通过该应用的 SDK 处理与我的设备有关的个人信息，我撤回对广告画像和个性化营销的同意，并拒绝为此继续处理或共享这些信息。'
            '请告知如何在应用内或通过官方安全页面完成退出。如需由应用运营者处理，请告知具体入口。'
            '请说明退出的范围、已有画像能否删除，以及更换设备或重置标识符后是否需要重新操作。请保留我的账号和正常服务。'),
        'en': (
            'Opt out of device profiling and personalised marketing',
            'I use [app and operating system]. If your SDK processes my personal information through this app, I withdraw consent to advertising profiles and personalised marketing and object to further processing or sharing for those purposes. '
            'Please explain how to opt out in the app or through a secure official page. If the app operator handles this, please identify the right channel. '
            'Please explain what the opt-out covers, whether existing profiles can be erased and whether I need to repeat it after a device or identifier change. Keep my account and service active.'),
    },
}

# Follow-ups are deliberately factual. A reminder does not assert that a deadline
# passed or that the organisation received, refused or completed the first request.
REPLIES = {
    'followup': {
        'zh-Hans': ('请确认个人信息请求的处理进度',
                    '我曾于 [日期或工单号] 提出个人信息请求。请告知是否收到，哪些事项已处理、哪些尚待处理，以及预计何时完成。'
                    '如不能满足某项请求，请说明对应的原因和复核途径。如已停止营销，请另行说明是否删除了相关资料。'),
        'zh-Hant': ('查詢個人資料要求的處理進度',
                    '我早前提出了個人資料要求，相關日期或編號為 [日期或編號]。請確認是否收到，並分別說明已處理及尚待處理的事項和預計完成日期。'
                    '如未能辦理，請說明理由及覆核途徑。如已停止推廣，請另行確認有否刪除相關資料。'),
        'en': ('Please confirm the status of my privacy request',
               'I am following up on my request [date or reference]. Please confirm receipt, what you have completed, what remains open and when you expect to finish. '
               'For any part you cannot fulfil, please explain why and how I can ask for review. If marketing has stopped, please confirm separately whether you deleted any data.'),
        'pt': ('Pedido de informação sobre o estado do meu pedido',
               'Relativamente ao meu pedido [data ou referência], agradeço que confirmem a sua recepção e indiquem as medidas já tomadas, as que faltam e a data prevista para a conclusão. '
               'Se não puderem atender a alguma parte do pedido, indiquem os motivos e a forma de solicitar a reapreciação. Se já cessaram os contactos comerciais, esclareçam separadamente se apagaram algum dado.'),
    },
    'verify': {
        'zh-Hans': ('请提供其他身份核验方式',
                    '关于 [日期或工单号] 的请求，能否通过原账号、已验证的联系方式或贵方已有的记录核验？我不希望通过普通邮件发送身份证件副本。'
                    '如确需补充资料，请说明所需的最少信息、用途、保存期限和安全提交方式。请先处理无需进一步核验即可办理的部分。'),
        'zh-Hant': ('請提供其他身分核實方式',
                    '就 [日期或編號] 的要求，可否透過原有帳戶、已核實的聯絡方式或現有紀錄確認我的身分？我不希望以一般電郵傳送身分證明文件副本。'
                    '如確需補充資料，請說明所需的最少資料、用途、保存期限及安全提交方式。請先處理無須進一步核實即可辦理的部分。'),
        'en': ('Alternative way to verify my request',
               'For my request [date or reference], can you use my signed-in account, an existing verified contact channel or records you already hold? I prefer not to email a copy of an identity document. '
               'If more is essential, please explain the minimum required, why you need it, how long you will keep it and how to submit it securely. Please act on any part that needs no further verification.'),
        'pt': ('Alternativa para confirmar a minha identidade',
               'Quanto ao pedido [data ou referência], podem confirmar a minha identidade através da minha conta, de um contacto já verificado ou dos registos existentes? Prefiro não enviar uma cópia do meu documento de identificação por correio electrónico. '
               'Se forem indispensáveis outros dados, indiquem o mínimo necessário, a finalidade, o prazo de conservação e um meio seguro de envio. Peço que tratem desde já da parte que dispense nova verificação.'),
    },
}

# Keep the region-specific terms for account, contact detail and marketing.
# One existing match is enough to start. Never ask for a new list of identifiers.
CLOSING = {
    'zh-Hans': ('请停止营销', '请停止营销并移除相关个人信息',
                '请仅用 [对方已有的一项联系方式或记录编号] 核对与我有关的记录，避免影响同名者。'
                '请保留我的账号和正常服务。请回复确认处理结果，如未找到匹配记录，也请告知。'),
    'zh-Hant': ('請停止直接促銷', '請停止直接促銷並移除相關個人資料',
                '請僅以 [貴機構已有的一項聯絡資料或紀錄編號] 核對我的資料，避免影響同名人士。'
                '請保留我的帳戶及正常服務，並回覆確認處理結果。如沒有相符紀錄，亦請告知。'),
    'en': ('Stop direct marketing', 'Stop direct marketing and remove my data where applicable',
           'Please use [one contact detail or record reference you already hold] only to find my records. Take care to exclude anyone with the same name. '
           'Keep my account and normal service active. Please confirm what you did or let me know if you found no match.'),
    'pt': ('Oposição ao marketing directo', 'Oposição ao marketing directo e pedido de apagamento, quando aplicável',
           'Utilizem [um contacto ou número de referência que já tenham] apenas para localizar os meus dados. Excluam os dados de outras pessoas com o mesmo nome. '
           'Mantenham a minha conta e os serviços contratados activos. Agradeço que confirmem as medidas tomadas ou informem se não encontraram nenhum registo meu.'),
}

TAIWAN = ('請停止行銷', '請停止行銷並刪除相關個人資料',
          '請僅以 [貴單位已有的一項聯絡資料或案件編號] 核對本人的資料，避免影響同名者。'
          '請保留本人的帳號及正常服務，並回覆辦理結果。如查無相符資料，也請告知。')

TAIWAN_REPLIES = {
    'followup': ('查詢個人資料申請的辦理進度',
                 '本人先前已提出個人資料申請，相關日期或案件編號為 [日期或案件編號]。請確認是否收到，並說明已辦理及待辦事項和預計完成日期。'
                 '如未能辦理，請說明理由及複查方式。如已停止行銷，請另外說明是否已刪除相關資料。'),
    'verify': ('請提供其他身分驗證方式',
               '有關 [日期或案件編號] 的申請，能否透過原有帳號、已驗證的聯絡方式或既有紀錄核對本人的身分？本人不希望以一般電子郵件寄送身分證件影本。'
               '如確需補件，請說明最少需要哪些資料、用途、保存期限及安全的提交方式。請先辦理無須進一步驗證的部分。'),
}


def filled(body: str, value: str) -> str:
    """Fill the one lookup or reference field without interpreting the user's input as a format."""
    before, start, rest = body.partition('[')
    placeholder, end, after = rest.partition(']')
    if not (start and placeholder and end) or '[' in after:
        raise ValueError('Expected one template field.')
    return before + value + after


def template(region: str, language: str | None = None, kind: str = 'marketing') -> tuple[str, str]:
    """Return the subject and body. Do not silently substitute a different language or law."""
    languages = REQUESTS[region]
    language = language or next(iter(languages))
    if language not in languages:
        raise ValueError('Languages for ' + region + ': ' + ', '.join(languages))
    taiwanese_chinese = region == 'tw' and language == 'zh-Hant'
    if kind in REPLIES:
        return TAIWAN_REPLIES[kind] if taiwanese_chinese else REPLIES[kind][language]
    if kind in SPECIFIC and region == 'cn':
        return SPECIFIC[kind][language]
    if kind == 'profile':
        subject, body = TAIWAN_PROFILE if taiwanese_chinese else PROFILE[language]
        if region == 'cn' and language == 'en':
            body = 'Under Article 27, I expressly refuse further use of my publicly available information for business directories or sales leads. ' + body
        return subject, languages[language][0] + '\n\n' + body
    if kind not in ('marketing', 'removal'):
        raise ValueError('Choose marketing, removal, profile, followup or verify. Only cn also offers listing and device.')
    stop, remove = languages[language]
    short, full, closing = TAIWAN if taiwanese_chinese else CLOSING[language]
    if kind == 'marketing':
        return short, stop + '\n\n' + closing
    return full, '\n\n'.join((stop, remove, closing))
