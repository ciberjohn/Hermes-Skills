"""Mail settings belong to a single profile. Only the person at the CLI can configure them."""

from __future__ import annotations

import ipaddress
import json
import os
import re
import ssl
from collections.abc import Mapping
from typing import Any, cast

from . import addresses, errors, prompts, storage, vault
from .shapes import MailSettings, Profile


FREE_MAIL = {'gmail.com': 'smtp.gmail.com', 'googlemail.com': 'smtp.gmail.com', 'outlook.com': 'smtp-mail.outlook.com',
             'hotmail.com': 'smtp-mail.outlook.com', 'live.com': 'smtp-mail.outlook.com', 'yahoo.com': 'smtp.mail.yahoo.com',
             'icloud.com': 'smtp.mail.me.com', 'me.com': 'smtp.mail.me.com'}
CERT_HELP = ('Could not verify the mail server certificate. Check the server name and certificate. For Proton Mail Bridge, '
             'export its TLS certificate and set FDB_MAIL_CA_FILE to the certificate file, or choose it in setup --mail bridge. '
             'Keep the private key private.')


def load(profile: Profile | None = None) -> MailSettings:
    path = storage.record_file('mail.json')
    if not path.exists():
        return {}
    try:
        saved = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(saved, dict) or not isinstance(saved.get('email'), str) or not saved['email']:
            raise ValueError()
        transport = saved.get('transport')
        if transport not in ('smtp', 'graph', 'gmail') or not isinstance(saved.get('remember', False), bool):
            raise ValueError()
        if transport == 'smtp':
            for protocol in ('SMTP', 'IMAP'):
                config = saved.get(protocol, {})
                if not isinstance(config, dict) or not all(isinstance(value, str) for value in config.values()):
                    raise ValueError()
            if not isinstance(saved.get('ca', ''), str):
                raise ValueError()
        else:
            for key in (('client_id', 'tenant') if transport == 'graph' else ('client_id',)):
                if not isinstance(saved.get(key), str) or not saved[key]:
                    raise ValueError()
    except (ValueError, RecursionError):
        raise errors.Oops('The saved mail settings are unreadable. Check mail.json before continuing.') from None
    if profile and saved['email'].lower() != profile['email'].lower():
        raise errors.Oops('The saved mail settings belong to another address. Run setup --mail clear or configure this mailbox.')
    return saved


def save(settings: MailSettings, credential: str | None = None) -> None:
    old = load()
    path = storage.record_file('mail.json')
    if not settings:
        if old.get('remember'):
            vault.access(old, 'clear')  # keep the entry's lookup details until the keychain confirms removal
        path.unlink(missing_ok=True)
        return
    if credential:
        settings = dict(settings, remember=True)
    with storage.private_output(path) as out:
        out.write(json.dumps(settings, indent=2).encode())
        if credential:
            vault.access(settings, 'save', credential)
        if old.get('remember') and old != settings:
            try:
                vault.access(old, 'clear')
            except errors.Oops:
                if credential:
                    vault.access(settings, 'clear')
                raise


def server(value: str, protocol: str) -> tuple[str, str]:
    """Accept a DNS name or IP address, optionally with a port. Brackets disambiguate IPv6."""
    value = value.strip()
    if not value:
        return '', ''
    if value.startswith('['):
        found = re.fullmatch(r'\[([0-9a-fA-F:.]+)\](?::([0-9]+))?', value)
        if found:
            try:
                return str(ipaddress.IPv6Address(found[1])), found[2] or ''
            except ValueError:
                pass
    host, sep, port = value.partition(':')
    if not re.fullmatch(r'[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)*', host) or (sep and not port):
        raise errors.Oops('Enter the ' + protocol + ' server name or host:port, with no URL, username or password.')
    return host.lower(), port


def reading_server(sending: str) -> str:
    # Only replace a first label of smtp. mail.smtp2go.com must never become mail.imap2go.com.
    return re.sub(r'^smtp(?=[.-])', 'imap', sending, flags=re.IGNORECASE)


def endpoint(profile: Profile, protocol: str, settings: MailSettings | None = None, env: Mapping[str, str] | None = None) -> dict[str, Any]:
    saved = load(profile) if settings is None else settings
    env = os.environ if env is None else env
    prefix = 'FDB_' + protocol + '_'
    config = saved.get(protocol, {})
    raw = env.get(prefix + 'HOST') or config.get('server')
    if not raw and protocol == 'IMAP':
        host, inline = reading_server(endpoint(profile, 'SMTP', saved, env)['host']), ''
    else:
        host, inline = server(raw or FREE_MAIL.get(addresses.email_domain(profile['email']), ''), protocol)
    mode = (env.get(prefix + 'SECURITY') or config.get('security') or '').lower()
    if env.get(prefix + 'SSL') == '1':
        mode = 'ssl'
    if mode not in ('', 'ssl', 'starttls'):
        raise errors.Oops(prefix + 'SECURITY must be ssl or starttls. Unencrypted mail is not supported.')
    default = ('465' if mode == 'ssl' else '587') if protocol == 'SMTP' else ('143' if mode == 'starttls' else '993')
    port = env.get(prefix + 'PORT') or inline or default
    if not re.fullmatch(r'[0-9]{1,5}', port) or not 1 <= int(port) <= 65535:
        raise errors.Oops(prefix + 'PORT must be a port number between 1 and 65535.')
    user = env.get(prefix + 'USER') or config.get('user') or env.get('FDB_SMTP_USER') or profile['email']
    return {'host': host, 'port': int(port), 'user': user, 'ca': env.get('FDB_MAIL_CA_FILE') or saved.get('ca'),
            'implicit': mode == 'ssl' if mode else protocol == 'IMAP' or int(port) == 465}


def context(options: dict[str, Any]) -> ssl.SSLContext:
    tls = ssl.create_default_context()
    if options.get('ca'):
        try:
            tls.load_verify_locations(cafile=options['ca'])
        except (OSError, ValueError):
            raise errors.Oops(CERT_HELP) from None
    return tls


def password(profile: Profile, protocol: str, options: dict[str, Any] | None = None) -> str:
    configured = os.environ.get('FDB_' + protocol + '_PASS') or os.environ.get('FDB_SMTP_PASS')
    if configured:
        return configured
    saved = load(profile)
    if not saved.get('remember'):
        return ''
    if (options or endpoint(profile, protocol, saved)) != endpoint(profile, protocol, saved, {}):
        raise errors.Oops('Mail settings changed. Supply a password for this connection or run setup --mail again.')
    try:
        value = json.loads(cast('str', vault.access(saved)))[protocol]
        if not isinstance(value, str) or not value:
            raise ValueError()
        return value
    except (ValueError, TypeError, KeyError, RecursionError):
        raise errors.Oops('The saved mail password is missing or unreadable. Run setup --mail again.') from None


def sendable(password: str) -> str:
    """The password, if a mail server can be given it. Python's mail sign-in takes only plain characters, and its own
    error for any other names that character, which an assistant or a log would then hold."""
    if not password.isascii():
        raise errors.Oops('That mail password has a character this tool cannot sign in with, such as an accented letter or a special space. '
                          'It was not sent. Copy the app password again, or make a new one.')
    return password


def configure(profile: Profile, transport: str, remember: bool) -> None:
    if transport == 'clear':
        save({})
        print('Cleared the saved mail settings.')
        return
    bridge = transport == 'bridge'
    if bridge:
        print('Use the servers, ports, username and password shown by Proton Mail Bridge.')
    settings = {'email': profile['email'], 'transport': 'smtp'}
    smtp = '127.0.0.1:1025' if bridge else FREE_MAIL.get(addresses.email_domain(profile['email']), '')
    for protocol in ('SMTP', 'IMAP'):
        if protocol == 'SMTP':
            default = smtp
        else:
            paired = reading_server(server(settings['SMTP']['server'], 'SMTP')[0])
            default = '127.0.0.1:1143' if bridge else '[' + paired + ']' if ':' in paired else paired
        host = prompts.ask(protocol + ' server (host:port)', default)
        if not host:
            raise errors.Oops('Enter a server for ' + protocol + '.')
        mode = 'starttls' if (protocol == 'SMTP' and not host.endswith(':465')) or (bridge and protocol == 'IMAP') else 'ssl'
        security = prompts.ask(protocol + ' security (starttls or ssl)', mode).lower()
        user = prompts.ask(protocol + ' username', settings.get('SMTP', {}).get('user', profile['email']))
        settings[protocol] = {'server': host, 'security': security, 'user': user}
        endpoint(profile, protocol, settings, {})
    ca = prompts.ask('Optional trusted TLS certificate file (PEM, Enter for system trust)')
    if ca:
        # Only accept a regular certificate file chosen here by the local operator.
        # Reject network shares before Windows attempts to authenticate to them.
        path = os.path.abspath(os.path.expanduser(ca))
        home = os.path.realpath(os.path.expanduser('~'))
        help_text = ('Choose a local PEM file inside your home directory or leave the field empty for system trust. '
                     'To use a certificate elsewhere, set FDB_MAIL_CA_FILE.')
        if path.startswith(('\\\\', '//')):
            raise errors.Oops(help_text)
        path = os.path.realpath(path)
        if not path.startswith(home + os.sep) or not os.path.isfile(path):
            raise errors.Oops(help_text)
        settings['ca'] = path
        context(settings)
    value = None
    if remember:
        print('These passwords will be saved in your system password manager for this mailbox.')
        smtp_password = prompts.read_prompt('SMTP app or Bridge password: ', secret=True)
        if not smtp_password:
            raise errors.Oops('No password entered. Mail settings unchanged.')
        imap_password = prompts.read_prompt('IMAP password (Enter for the same password): ', secret=True)
        value = json.dumps({'SMTP': smtp_password, 'IMAP': imap_password or smtp_password})
    save(settings, value)
    print('Saved the mail settings. Run setup --mail clear to remove them.')
