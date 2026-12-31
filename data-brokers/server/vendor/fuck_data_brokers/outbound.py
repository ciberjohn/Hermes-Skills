"""Sending through your own mailbox: drafts on disk, and SMTP with an app password or Bridge password."""

from __future__ import annotations

import email
import email.utils
import re
import smtplib
import ssl
import time
from email.message import EmailMessage
from collections.abc import Callable, Iterable
from typing import Any

from . import addresses, errors, mailsettings, storage
from .shapes import Profile


SMTP_HELP = ('Sending from here uses your own free mailbox. Create an "app password" in your email account\'s security settings '
             '(the provider needs two-step sign-in turned on first), then run "send" and paste it when asked. It is saved only if you choose setup --mail smtp --remember. '
             'For a provider it does not know, "send" asks for the sending server too, with an optional :port (FDB_SMTP_HOST skips that question; add FDB_SMTP_PORT=465 if the server only takes encrypted connections there). No app password? Use the send page instead; it needs nothing.')


def smtp_host(profile: Profile) -> str:
    return mailsettings.endpoint(profile, 'SMTP')['host']


# Your own provider refusing to send more is not a dead broker address (issue 139). Posteo answers a new account's 51st
# email in an hour with "521 Spamschutz: Der Versand ist auf 50 E-Mails pro Stunde begrenzt" at the recipient, the same
# step at which a server says an address does not exist. A temporary refusal (4xx) or one that speaks of a limit stops the
# run with nothing marked; what went out before it is recorded, and the rest go on the next run.
LIMIT_WORDS = r'limit|begrenzt|quota|\brate\b|too many|exceed|try again later|temporar|throttl'


class SendingLimit(smtplib.SMTPResponseException):
    """The provider refused to send this email now; it says nothing about the broker's address."""


def server_words(text: object) -> str:
    return ' '.join((text.decode('utf-8', 'replace') if isinstance(text, bytes) else str(text)).split())[:300]


def mailbox_full(answer: object) -> bool:
    """X.2.2 is a full mailbox at the broker (RFC 3463). Exchange also uses it for your own submission quota."""
    text = server_words(answer[1]) if isinstance(answer, tuple) and len(answer) == 2 else ''
    return bool(re.search(r'\b[45]\.2\.2\b', text)) and not re.search(r'submission|sending|\brate\b', text, re.I)


def sending_limit(answer: object) -> bool:
    if mailbox_full(answer):
        return False
    code, text = answer if isinstance(answer, tuple) and len(answer) == 2 else (0, b'')
    text = text.decode('utf-8', 'replace') if isinstance(text, bytes) else str(text)
    return 400 <= (code or 0) < 500 or bool(re.search(LIMIT_WORDS, text, re.I))


# Some servers say it in words only ("553 Sender address rejected: not owned by user ..."), and some put a policy code on an
# address that does not exist ("550 5.7.1 ...: Recipient address rejected: User unknown").
SENDER_REFUSED = r'\bsender (?:address )?(?:rejected|refused|verif)|\bnot owned by user\b|\brelay(?:ing)? (?:access )?denied\b|\bsend as this sender\b'
NO_SUCH_ADDRESS = r'\buser unknown\b|\bunknown user\b|\bno such (?:user|recipient|mailbox|address)\b|\bmailbox (?:is )?(?:disabled|not found)\b|\bmailbox owner has changed\b|\bdoes not exist\b|\b(?:unknown|invalid) recipient\b|\brecipient (?:is )?(?:unknown|invalid|not found)\b|\bundeliverable address\b|\bmailbox unavailable\b'


def not_the_address(answer: object) -> bool:
    """A refusal that is not about the broker's address: X.7.x is the server's policy, X.1.7 and X.1.8 are the sender (RFC 3463).
    Postfix says these at the recipient too, for example when your account may not send from a per-broker address."""
    text = server_words(answer[1]) if isinstance(answer, tuple) and len(answer) == 2 else ''
    if not text or sending_limit(answer):
        return False
    return bool(re.search(SENDER_REFUSED, text, re.I) or re.match(r'#?5\.1\.[78]\b', text) or re.match(r'#?5\.7\.\d', text) and not re.search(NO_SUCH_ADDRESS, text, re.I))


def limited(problem: BaseException) -> bool:
    """Whether an error from the mail server is the provider's sending limit."""
    if isinstance(problem, smtplib.SMTPRecipientsRefused):
        return bool(problem.recipients) and all(sending_limit(answer) for answer in problem.recipients.values())
    return isinstance(problem, smtplib.SMTPResponseException) and sending_limit((problem.smtp_code, problem.smtp_error))


def check_sign_in(profile: Profile) -> None:
    """Outlook.com, Hotmail and Live take only Microsoft's own sign-in (Modern Auth, OAuth2), never a password or an app
    password: https://support.microsoft.com/office/d088b986-291d-42b8-9564-9c414e2aa040 (issue 52). Say so before
    asking for a password the mailbox refuses whatever it is."""
    if smtp_host(profile) == mailsettings.FREE_MAIL['outlook.com']:
        raise errors.Oops('Outlook.com, Hotmail and Live mailboxes take only Microsoft\'s own sign-in, not a password or app password, '
                   'so use setup --mail graph for Microsoft sign-in or use the send page.')


def make_email(profile: Profile, to: str, subject: str, body: str, cte: str | None = None) -> EmailMessage:
    message = EmailMessage()
    message['From'], message['To'], message['Subject'] = profile['email'], to, subject
    message.set_content(body, cte=cte)
    return message


def write_draft(profile: Profile, to: str, subject: str, body: str, ref: str, label: str) -> str:
    # A draft is written as plain text, with none of the quoted-printable "=" line breaks that some mail programs
    # misread, showing "eras=re" for "erasure" (issue 53). Mail the tool sends itself is still encoded for the wire.
    path = storage.outbox(ref + '-' + label + '.eml')
    with storage.private_output(path) as draft:
        draft.write(bytes(make_email(profile, to, subject, body, '8bit')))
    return str(path)


def ready_message(profile: Profile, item: dict[str, Any], copy: bool = False) -> EmailMessage:
    message = make_email({**profile, 'email': item.get('sender') or profile['email']}, item['to'], item['subject'], item['body'])
    if copy and message['From'] != profile['email']:
        message['Bcc'] = profile['email']  # SMTP does not file a copy in Sent
    message['Date'] = email.utils.formatdate()
    message['Message-ID'] = email.utils.make_msgid(domain=message['From'].rsplit('@', 1)[-1])
    return message


def api_send(client: Any, profile: Profile, items: Iterable[dict[str, Any]], sent: Callable[[dict[str, Any]], object]) -> None:
    for number, item in enumerate(items):
        if number:
            time.sleep(2)
        message = ready_message(profile, item)
        client.send(message)
        sent(dict(item, message_id=message['Message-ID']))


REFUSED_IN_A_ROW = 3  # then it is likely the server refusing you, not one letter


def smtp_send(profile: Profile, items: Iterable[dict[str, Any]], password: str | None = None, sent: Callable[..., object] = lambda item, bounced=False, refused='': None) -> None:
    """Send through your own mailbox. A password is saved only on explicit request in setup.
    The connection is encrypted and the server's identity is checked before the password is given.
    `sent` is called after each email the server accepts, so a failure half way never causes a second copy,
    with bounced=True for one whose address the server says does not exist, and with the server's words in `refused`
    for one it will not take now (spam, a full mailbox, a sender it does not accept); the rest still go."""
    if not smtp_host(profile):
        raise errors.Oops('This tool does not know the sending server for ' + (addresses.email_domain(profile['email']) or 'your address') + '. Your provider\'s help pages list it (search its name and "SMTP server"). '
                   'Type it when "send" asks, or set FDB_SMTP_HOST to it. No server or app password? Use the send page instead; it needs nothing.')
    check_sign_in(profile)
    options = mailsettings.endpoint(profile, 'SMTP')
    host, port = options['host'], options['port']
    context, implicit = mailsettings.context(options), options['implicit']
    password = mailsettings.sendable(password or mailsettings.password(profile, 'SMTP', options))
    with (smtplib.SMTP_SSL(host, port, local_hostname='localhost', timeout=60, context=context) if implicit
          else smtplib.SMTP(host, port, local_hostname='localhost', timeout=60)) as server:  # your computer's name is never given; outlook.com also refuses some names
        if not implicit:
            server.starttls(context=context)
        server.login(options['user'], password)
        in_a_row, said = 0, ''
        for number, item in enumerate(items):
            if number:
                time.sleep(2)  # no need to look like the spammers we are writing to
            message = ready_message(profile, item, copy=True)
            refused, not_now = {}, None
            try:
                refused = server.send_message(message) or {}  # with a Bcc, a dead broker address no longer refuses the whole message
            except smtplib.SMTPRecipientsRefused as problem:
                refused = problem.recipients or {item['to']: None}
            except smtplib.SMTPDataError as problem:  # this letter's content, not the address
                if limited(problem):
                    raise
                not_now = problem.smtp_error
            except smtplib.SMTPServerDisconnected:
                if not in_a_row:
                    raise
                # Some servers close the connection with the refusal; smtplib then says only "please run connect() first".
                raise errors.Oops('Your mail server refused a letter with "' + said + '" and closed the connection. That letter is still queued, '
                                  'and nothing after it was tried. Run "send" again: the others go first.') from None
            if mailbox_full(refused.get(item['to'])) or not_the_address(refused.get(item['to'])):
                not_now = refused[item['to']][1]  # type: ignore
            if not_now is not None:
                said, in_a_row = server_words(not_now) or 'no reason given', in_a_row + 1
                sent(item, refused=said)
                if in_a_row == REFUSED_IN_A_ROW:
                    raise errors.Oops('Your mail server refused ' + str(in_a_row) + ' letters in a row, the last with "' + said + '". They are still queued, and nothing after them was tried.')
                continue
            in_a_row = 0
            if item['to'] in refused:
                if sending_limit(refused[item['to']]):
                    code, text = refused[item['to']]  # type: ignore
                    raise SendingLimit(code, text)
                sent(item, bounced=True)
            else:
                sent(dict(item, message_id=message['Message-ID']))  # a true bounce carries this ID back; see inbound.believed_bounce


def explain(problem: BaseException) -> str:
    if isinstance(problem, ssl.SSLCertVerificationError):
        return mailsettings.CERT_HELP
    if isinstance(problem, smtplib.SMTPAuthenticationError):
        return 'Your email provider refused that password. It wants an app password, not your normal one. ' + SMTP_HELP
    if limited(problem):
        said = problem.smtp_error if isinstance(problem, smtplib.SMTPResponseException) else next(iter(problem.recipients.values()))[1]  # type: ignore
        said = server_words(said)
        return ('Your email provider stopped sending: it limits how many emails you may send, and said "' + said + '". That email did not go out, '
                'and nothing after it was tried. A new account is often held to a few dozen an hour and a few hundred a day for its first week. '
                'Wait an hour, or until tomorrow if it speaks of a day, before sending more.')
    return 'That did not work: ' + str(problem)
