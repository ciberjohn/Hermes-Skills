"""Company filings and notices for display in a person's own request list (#200).

An ownership disclosure says nothing about who receives each letter or whose
requests a reply settles. Never use these groups to send or match mail.
"""

from __future__ import annotations

from typing import Any

from .shapes import State


DISCLOSURES = (
    ('TransUnion', '2025-12-31', 'https://www.sec.gov/Archives/edgar/data/1552033/000155203326000012/exhibit21subsidiarieslist2.htm', {
        'ca-1316': 'Trans Union LLC',
        'ca-1353': 'TransUnion Risk and Alternative Data Solutions, Inc.',
        'ca-1408': 'TransUnion Digital LLC',
        'ca-1409': 'TransUnion Interactive, Inc.',
        'ca-1410': 'Commerce Signals, Inc.',
        'ca-1411': 'iovation Inc.',
        'ca-1412': 'Drivers History Information Sales, LLC',
        'ca-1494': 'Neustar Information Services, Inc.',
        'ca-1495': 'TRUSTID, Inc.',
        'ca-1496': 'MarketShare Partners, LLC',
        'ca-1497': 'NEUSTAR IP INTELLIGENCE, INC.',
    }),
    ('Equifax', '2025-12-31', 'https://www.sec.gov/Archives/edgar/data/33185/000003318526000010/exhibit211-masterequifaxsu.htm', {
        'ca-1201': 'Austin Consolidated Holdings, Inc.',
        'ca-1379': 'IXI Corporation',
        'ca-1380': 'Knowledge Works, Inc.',
        'ca-1381': 'Equifax Workforce Solutions LLC',
        'ca-1424': 'Equifax Information Services LLC',
        'more-equifax-australia-marketing-services-pty': 'Equifax Australia Marketing Services Pty Limited',
    }),
    # Note U(i), pages 226–227. Note 41 also names AtData, written as "At Data" in the list of subsidiaries.
    ('Experian', '2026-03-31', 'https://www.experianplc.com/content/dam/marketing/global/plc/en/assets/documents/reports/2026/experian-annual-report-2026.pdf#page=226', {
        'ca-1094': 'Experian Information Solutions, Inc',
        'ca-1166': 'Predictive Pop, Inc.',
        'ca-1335': 'Experian Marketing Solutions, LLC',
        'ca-1340': 'Tapad',
        'ca-1351': 'AtData, LLC',
        'or-data-00018': 'EXPERIAN HEALTH INC',
        'more-experian-australia-pty-marketing-services': 'Experian Australia Pty Ltd (marketing services)',
        'more-experian-uk-marketing-services': 'Experian Limited (UK marketing services)',
    }),
    # Investments in affiliated companies. Both are indirect holdings.
    ('Deutsche Börse AG', '2025-12-31', 'https://www.deutsche-boerse.com/resource/blob/4932346/c2a3c01b3456eeea6f8747ca5a9cda2d/data/annual-report-2025_tug_jahresfinanzbericht_en.pdf#page=153', {
        'ca-1343': 'Institutional Shareholder Services Inc.',
        'ca-1349': 'Asset International, Inc.',
    }),
    ('LoopMe Ltd', '2026-12-15', 'https://legal.loopme.com/privacy-center/loopme-privacy-notice', {
        'ca-1436': 'LoopMe Ltd',
        'ca-1505': 'Chartboost, LLC',
    }),
    ('Definitive Healthcare LLC', '2026-08-31', 'https://www.definitivehc.com/privacy-center/populi', {
        'ca-1058': 'Definitive Healthcare LLC',
        'ca-1728': 'Populi LLC',
    }),
)


def for_requests(state: State) -> list[dict[str, Any]]:
    """Show only companies in this file. A reused registration number alone proves nothing."""
    requested = {r['broker'] for r in state['requests'].values()}
    groups = []
    for parent, as_of, source, listed in DISCLOSURES:
        members = {key: name for key, name in listed.items()
                   if key in requested and state['brokers'].get(key, {}).get('name') == name}
        if len(members) > 1:
            groups.append({'parent': parent, 'as_of': as_of, 'source': source, 'members': members})
    return groups
