"""Delegated mail APIs for a person's own mailbox, using their own app registration."""

from __future__ import annotations

import base64
import datetime
import email.policy
import os
import re
import time
from urllib.parse import quote, urlencode, urlsplit
from collections.abc import Iterator
from typing import TYPE_CHECKING, Any

from . import errors, gmail, mailapi, mailsettings, prompts, vault
from .shapes import MailItem, MailSettings, Profile


if TYPE_CHECKING:
    from email.message import EmailMessage


def form(host: str, path: str, fields: dict[str, str]) -> dict[str, Any]:
    return mailapi.request(host, path, {'Content-Type': 'application/x-www-form-urlencoded'}, urlencode(fields).encode())


def microsoft(settings: MailSettings, refresh: str | None = None) -> dict[str, Any]:
    tenant = settings['tenant']
    if not re.fullmatch('[a-zA-Z0-9-]+(?:[.][a-zA-Z0-9-]+)*', tenant):
        raise errors.Oops('Enter a Microsoft tenant ID or domain.')
    host, path = 'login.microsoftonline.com', '/' + tenant + '/oauth2/v2.0/'
    fields = {'client_id': settings['client_id']}
    if refresh:
        return form(host, path + 'token', dict(fields, grant_type='refresh_token', refresh_token=refresh))
    scope = 'User.Read Mail.Send Mail.Read' + (' offline_access' if settings.get('remember') else '')
    grant = form(host, path + 'devicecode', dict(fields, scope=scope))
    try:
        code, device = grant['user_code'], grant['device_code']
        if not re.fullmatch(r'[A-Za-z0-9-]{4,24}', code) or not device:
            raise ValueError()
        delay = max(1, int(grant.get('interval', 5)))
        end = time.monotonic() + min(int(grant['expires_in']), 900)
    except (KeyError, ValueError, TypeError):
        raise errors.Oops('Microsoft did not return a usable sign-in code.') from None
    print('Open https://microsoft.com/devicelogin and enter ' + code + ' for this request. Keep the code private.')
    fields.update(grant_type='urn:ietf:params:oauth:grant-type:device_code', device_code=device)
    while time.monotonic() + delay < end:
        time.sleep(delay)
        try:
            return form(host, path + 'token', fields)
        except mailapi.Rejected as problem:
            if problem.code == 'slow_down':
                delay += 5
            elif problem.code != 'authorization_pending':
                raise errors.Oops('Microsoft sign-in stopped. Check the app permissions and try again.') from None
    raise errors.Oops('The Microsoft sign-in code expired. Try again.')


class Graph:
    host = 'graph.microsoft.com'
    inbox = '/v1.0/me/mailFolders/inbox/messages'
    # Brokers' replies land in junk email too, as the IMAP reader already allows for with the junk folder.
    junk = '/v1.0/me/mailFolders/junkemail/messages'
    folders = (inbox, junk)

    def __init__(self, token: str) -> None:
        self.headers = {'Authorization': 'Bearer ' + token}
        me = mailapi.request(self.host, '/v1.0/me?$select=mail,userPrincipalName', self.headers)
        self.address: str | None = me.get('mail') or me.get('userPrincipalName')

    def send(self, message: EmailMessage) -> None:
        data = base64.b64encode(message.as_bytes(policy=email.policy.SMTP))
        mailapi.request(self.host, '/v1.0/me/sendMail', {**self.headers, 'Content-Type': 'text/plain'},
                        data, expect=(202,), raw=True)

    @mailapi.message_list
    def messages(self, since: float) -> Iterator[MailItem]:
        date = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(max(0, since)))
        # The list is asked for the same few fields as before. Every header of a hundred messages a page is a far larger
        # answer, and Microsoft documents asking for them on one message only; a reply found here by its sender or its
        # subject is still checked for the letter's ID once it is downloaded.
        query = urlencode({'$select': 'id,subject,from,internetMessageId,receivedDateTime',
                           '$filter': 'receivedDateTime ge ' + date, '$top': 100}, quote_via=quote)
        for folder in self.folders:
            path = folder + '?' + query
            visited = set()
            while path:
                if path in visited:
                    raise errors.Oops('Microsoft Graph repeated a page of mail.')
                visited.add(path)
                try:
                    page = mailapi.request(self.host, path, self.headers)
                except mailapi.Rejected as problem:
                    if folder == self.junk and problem.status == 404:  # a mailbox without one still has its inbox read, as over IMAP
                        break
                    raise
                if not isinstance(page.get('value'), list):
                    raise errors.Oops('Microsoft Graph returned no message list.')
                for item in page['value']:
                    sender = ((item.get('from') or {}).get('emailAddress') or {}).get('address', '')
                    stamp = re.sub(r'\.\d+(?=Z|[+-])', '', item['receivedDateTime'])
                    date = datetime.datetime.fromisoformat(stamp.replace('Z', '+00:00'))
                    if date.tzinfo is None:
                        raise ValueError()
                    arrived = date.timestamp()
                    url = '/v1.0/me/messages/' + mailapi.message_id(item['id']) + '/$value'
                    yield (sender, item.get('subject'), item.get('internetMessageId'), arrived, '',
                           lambda url=url: mailapi.request(self.host, url, self.headers, raw=True, limit=16 * 1024 * 1024))
                link = page.get('@odata.nextLink')
                if not link:
                    break
                next_page = urlsplit(link)
                if next_page.scheme != 'https' or next_page.netloc != self.host or next_page.path.lower() != folder.lower():
                    raise errors.Oops('Unexpected Microsoft Graph page link. Stopped reading mail.')
                path = next_page.path + '?' + next_page.query


PROVIDERS = {'graph': (microsoft, Graph), 'gmail': (gmail.google, gmail.Gmail)}


def verify_mailbox(actual: object, expected: str) -> None:
    if not isinstance(actual, str) or actual.lower() != expected.lower():
        raise errors.Oops('The signed-in mailbox does not match your first email in setup. Sign in with the correct account.')


def configure(profile: Profile, provider: str, remember: bool) -> None:
    settings = {'transport': provider, 'email': profile['email'], 'client_id': prompts.ask('OAuth application client ID')}
    if not settings['client_id']:
        raise errors.Oops('Enter the client ID from your own app registration.')
    if provider == 'graph':
        settings['tenant'] = prompts.ask('Microsoft tenant ID or domain', 'common')
    refresh = None
    if remember:
        settings['remember'] = True
        _, refresh = sign_in(settings)
        if not refresh:
            raise errors.Oops('No refresh token was issued. Check the app permissions and sign in again.')
    mailsettings.save(settings, refresh)
    print('Saved the mail settings for ' + provider + '. Use setup --mail clear to remove them.')


def sign_in(settings: MailSettings, refresh: str | None = None, access: str | None = None) -> tuple[gmail.Gmail | Graph, str | None]:
    authorize, client = PROVIDERS[settings['transport']]
    tokens = {'access_token': access} if access else authorize(settings, refresh)
    token = tokens.get('access_token')
    if not isinstance(token, str) or not token:
        raise errors.Oops('Sign-in did not provide an access token. Check the app permissions.')
    mailbox = client(token)
    verify_mailbox(mailbox.address, settings['email'])
    renewed = tokens.get('refresh_token')
    if renewed is not None and not isinstance(renewed, str):
        raise errors.Oops('Sign-in returned an invalid refresh token.')
    return mailbox, renewed


def connect(settings: MailSettings, interactive: bool = False) -> gmail.Gmail | Graph:
    key = 'FDB_' + settings['transport'].upper() + '_ACCESS_TOKEN'
    access = os.environ.get(key)
    if access:
        return sign_in(settings, access=access)[0]
    if settings.get('remember'):
        saved = vault.access(settings)
        if not saved:
            raise errors.Oops('No saved sign-in. Run setup --mail again.')
        client, renewed = sign_in(settings, saved)
        if renewed and renewed != saved:
            vault.access(settings, 'save', renewed)
        return client
    if interactive:
        return sign_in(settings)[0]
    raise errors.Oops('For unattended mail, run setup --mail ' + settings['transport'] + ' --remember or set ' + key + '.')
