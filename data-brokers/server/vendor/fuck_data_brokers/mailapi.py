"""Bounded HTTPS calls to mail providers. Never forward credentials on redirects."""

from __future__ import annotations

import http.client
import json
import re
import ssl
from urllib.parse import quote
from collections.abc import Callable, Iterator
from typing import Any, Literal, Protocol, TypeVar, overload

from . import errors
from .shapes import MailItem


class MailClient(Protocol):
    host: str


Client = TypeVar('Client', bound=MailClient)


def message_id(value: object) -> str:
    if not isinstance(value, str) or not value or value in ('.', '..'):
        raise errors.Oops('The provider returned an invalid message ID. Stopped reading mail.')
    return quote(value, safe='')


def message_list(read: Callable[[Client, float], Iterator[MailItem]]) -> Callable[[Client, float], Iterator[MailItem]]:
    """Turn incomplete provider metadata into a brief error without exposing mail or sign-in data."""
    def checked(client: Client, since: float) -> Iterator[MailItem]:
        try:
            for sender, subject, ident, arrived, thread, download in read(client, since):
                if not all(value is None or isinstance(value, str) for value in (sender, subject, ident, thread)):
                    raise ValueError()
                yield sender, subject, ident, arrived, thread, download
        except (ValueError, KeyError, TypeError, OverflowError, AttributeError):
            raise errors.Oops('Unexpected message details from ' + client.host + '. Stopped reading mail.') from None
    return checked


# The names Google gives a usage limit when it answers 403 (Gmail API guide, "Resolve errors"). Waiting clears them.
USAGE_LIMITS = ('dailyLimitExceeded', 'rateLimitExceeded', 'userRateLimitExceeded')


class Rejected(errors.Oops):
    def __init__(self, service: str, status: int, body: bytes) -> None:
        self.status = status
        self.code = ''
        try:
            value = json.loads(body)
            problem = value.get('error') if isinstance(value, dict) else None
            if isinstance(problem, str):  # a sign-in answer names its error in one word
                self.code = problem
            elif isinstance(problem, dict) and isinstance(problem.get('errors'), list):  # Google lists its reasons
                named = [item.get('reason') for item in problem['errors'] if isinstance(item, dict)]
                self.code = next((name for name in named if isinstance(name, str) and re.fullmatch(r'[A-Za-z][A-Za-z0-9_.-]{0,39}', name)), '')
        except (ValueError, RecursionError):
            pass
        # The answer only picks which of these two sentences is shown. Nothing from it is ever put in one.
        if status == 429 or self.code in USAGE_LIMITS:
            super().__init__(service + ' says you have made too many requests for now (HTTP ' + str(status) + '). Wait a while, then run this again.')
        else:
            super().__init__(service + ' refused the request (HTTP ' + str(status) + '). Check your settings and permissions.')


@overload
def request(host: str, path: str, headers: dict[str, str], body: bytes | None = None, expect: tuple[int, ...] = ..., raw: Literal[False] = ..., limit: int = ...) -> dict[str, Any]: ...
@overload
def request(host: str, path: str, headers: dict[str, str], body: bytes | None = None, expect: tuple[int, ...] = ..., *, raw: Literal[True], limit: int = ...) -> bytes: ...
def request(host: str, path: str, headers: dict[str, str], body: bytes | None = None, expect: tuple[int, ...] = (200,), raw: bool = False, limit: int = 1024 * 1024) -> bytes | dict[str, Any]:
    # Only the host and the status appear in errors. A response or URL can contain mail or a credential.
    connection = http.client.HTTPSConnection(host, timeout=45, context=ssl.create_default_context())
    try:
        connection.request('GET' if body is None else 'POST', path, body, headers)
        response = connection.getresponse()
        data = response.read(limit + 1)
        if response.status not in expect:
            raise Rejected(host, response.status, data[:8192])
        if len(data) > limit:
            raise errors.Oops('Response from ' + host + ' was too large.')
        if raw:
            return data
        value = json.loads(data)
        if isinstance(value, dict):
            return value
    except (http.client.HTTPException, OSError, ValueError, RecursionError):
        raise errors.Oops('Could not complete the request to ' + host + '. Check your connection and any sent mail before retrying.') from None
    finally:
        connection.close()
    raise errors.Oops('Unexpected response from ' + host + '.')
