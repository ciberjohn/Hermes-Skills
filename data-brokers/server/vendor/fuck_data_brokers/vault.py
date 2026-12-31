"""Optional storage in the signed-in user's password manager. No plaintext fallback."""

from __future__ import annotations

import ctypes
import hashlib
import json
import subprocess
import sys

from . import errors, storage
from .shapes import MailSettings


def account(settings: MailSettings) -> str:
    # A different profile, login, server, TLS setting or OAuth registration gets a different entry.
    identity = json.dumps([str(storage.home()), settings], sort_keys=True)
    return 'fuck-data-brokers/' + hashlib.sha256(identity.encode()).hexdigest()


def access(settings: MailSettings, action: str = 'read', value: str = '') -> str | None:
    key = account(settings)
    try:
        if sys.platform == 'win32':
            return windows(key, action, value)
        if sys.platform == 'darwin':
            return mac(key, action, value)
        # libsecret reads the secret from stdin. Never put it on a command line.
        args = {'read': ['lookup'], 'save': ['store', '--label=Data broker mail'], 'clear': ['clear']}[action]
        result = subprocess.run(['/usr/bin/secret-tool', *args, 'service', key], input=value.encode(),
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30, check=True)
        return result.stdout.decode()
    except (OSError, subprocess.SubprocessError, UnicodeError) as problem:
        raise errors.Oops('Could not ' + action + ' the saved mail credential. Check your system password manager '
                          '(on Linux, secret-tool and a running Secret Service). You can also use environment variables.') from problem


def windows(key: str, action: str, value: str) -> str | None:
    from ctypes import wintypes as win

    class Credential(ctypes.Structure):
        _fields_ = [('Flags', win.DWORD), ('Type', win.DWORD), ('TargetName', win.LPWSTR), ('Comment', win.LPWSTR),
                    ('LastWritten', win.FILETIME), ('CredentialBlobSize', win.DWORD), ('CredentialBlob', ctypes.c_void_p),
                    ('Persist', win.DWORD), ('AttributeCount', win.DWORD), ('Attributes', ctypes.c_void_p),
                    ('TargetAlias', win.LPWSTR), ('UserName', win.LPWSTR)]

    api = ctypes.WinDLL('advapi32', use_last_error=True)  # type: ignore
    generic, local_machine = 1, 2
    if action == 'save':
        data = value.encode()
        buffer = ctypes.create_string_buffer(data)
        entry = Credential(Type=generic, TargetName=key, UserName='Mail', Persist=local_machine,
                           CredentialBlobSize=len(data), CredentialBlob=ctypes.addressof(buffer))
        ok = api.CredWriteW(ctypes.byref(entry), 0)
    elif action == 'clear':
        ok = api.CredDeleteW(key, generic, 0)
        if not ok and ctypes.get_last_error() == 1168:  # type: ignore  # already removed
            return
    else:
        result = ctypes.POINTER(Credential)()
        ok = api.CredReadW(key, generic, 0, ctypes.byref(result))
        if ok:
            try:
                return ctypes.string_at(result.contents.CredentialBlob, result.contents.CredentialBlobSize).decode()
            finally:
                api.CredFree(result)
    if not ok:
        raise ctypes.WinError(ctypes.get_last_error())  # type: ignore


def mac(key: str, action: str, value: str) -> str | None:
    # The Keychain Services C API avoids passing a password to the security command as an argument.
    api = ctypes.CDLL('/System/Library/Frameworks/Security.framework/Security')
    core = ctypes.CDLL('/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation')
    service, user, secret = b'fuck-data-brokers', key.encode(), value.encode()
    name = (None, len(service), service, len(user), user)
    size, data, item = ctypes.c_uint32(), ctypes.c_void_p(), ctypes.c_void_p()
    found = api.SecKeychainFindGenericPassword(*name, ctypes.byref(size), ctypes.byref(data), ctypes.byref(item))
    if found == -25300:  # errSecItemNotFound
        if action == 'clear':
            return
        if action == 'save' and not api.SecKeychainAddGenericPassword(*name, len(secret), secret, None):
            return
    if found:
        raise OSError('Keychain lookup failed')
    try:
        if action == 'read':
            return ctypes.string_at(data, size.value).decode()
        if (api.SecKeychainItemDelete(item) if action == 'clear' else
                api.SecKeychainItemModifyContent(item, None, len(secret), secret)):
            raise OSError('Keychain update failed')
    finally:
        api.SecKeychainItemFreeContent(None, data)
        core.CFRelease(item)
