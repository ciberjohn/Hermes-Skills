"""Reading and printing at the console: prompts, arrow keys and Ctrl+Q on Windows and POSIX."""

from __future__ import annotations

import getpass
import json
import os
import sys

from . import errors


def confirm_quit() -> bool:
    try:
        return input('Are you sure you want to quit? [y/N] ').strip().lower() in ('y', 'yes')
    except (KeyboardInterrupt, EOFError):
        return False


def read_windows_prompt(prompt: str, secret: bool) -> str:
    """Let the console edit Unicode text, waking immediately on Ctrl+Q."""
    import ctypes
    import msvcrt
    from ctypes import wintypes

    class ReadControl(ctypes.Structure):
        _fields_ = [(name, wintypes.DWORD) for name in
                    ('length', 'initial_chars', 'wakeup_mask', 'control_state')]

    console = ctypes.WinDLL('kernel32', use_last_error=True)  # type: ignore
    handle = wintypes.HANDLE(msvcrt.get_osfhandle(sys.stdin.fileno()))  # type: ignore
    mode = wintypes.DWORD()
    if not console.GetConsoleMode(handle, ctypes.byref(mode)):
        raise ctypes.WinError(ctypes.get_last_error())  # type: ignore
    # ENABLE_LINE_INPUT preserves editing keys. Disable ENABLE_ECHO_INPUT for passwords.
    read_mode = (mode.value | 2) & ~4 if secret else mode.value | 2 | 4
    answer = ''
    while True:
        print(prompt + ('' if secret else answer), end='', flush=True)
        initial = answer.encode('utf-16-le')
        buffer = ctypes.create_unicode_buffer(len(initial) // 2 + 4096)
        ctypes.memmove(buffer, initial, len(initial))
        control = ReadControl(ctypes.sizeof(ReadControl), len(initial) // 2, 1 << 17, 0)
        count = wintypes.DWORD()
        if not console.SetConsoleMode(handle, read_mode):
            raise ctypes.WinError(ctypes.get_last_error())  # type: ignore
        try:
            chunks = bytearray()
            while True:
                if not console.ReadConsoleW(handle, buffer, len(buffer), ctypes.byref(count), ctypes.byref(control)):
                    raise ctypes.WinError(ctypes.get_last_error())  # type: ignore
                if not count.value:
                    raise EOFError
                chunks.extend(ctypes.string_at(buffer, count.value * 2))
                if count.value < len(buffer) or buffer[count.value - 1] in ('\r', '\n', '\x11'):
                    break
                control.initial_chars = 0
        finally:
            console.SetConsoleMode(handle, mode.value)
        answer = chunks.decode('utf-16-le')
        if answer.startswith('\x1a'):
            raise EOFError
        if '\x11' in answer:
            answer = answer.replace('\x11', '')
            print()
            if confirm_quit():
                raise errors.QuitRequested
        else:
            if secret:
                print()
            return answer.rstrip('\r\n')


def can_ask() -> bool:
    """True when a person can answer at the terminal. A script or a pipe gets the saved answer instead."""
    return sys.stdin.isatty() and sys.stdout.isatty()


def read_prompt(prompt: str, secret: bool = False) -> str:
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        # getpass hides what is typed at a terminal. Piped input shows nothing to hide, and on Windows getpass waits for
        # console keys that never come, so the answer is read like any other.
        return getpass.getpass(prompt) if secret and sys.stdin.isatty() else input(prompt)

    if os.name == 'nt':
        return read_windows_prompt(prompt, secret)

    # Read one key at a time so Ctrl+Q works before Enter, including in a password field.
    from contextlib import contextmanager

    @contextmanager
    def keys():
        import termios
        import tty
        fd = sys.stdin.fileno()
        original = termios.tcgetattr(fd)
        try:
            tty.setcbreak(fd)
            mode = termios.tcgetattr(fd)
            mode[0] &= ~termios.IXON
            termios.tcsetattr(fd, termios.TCSANOW, mode)
            # Byte by byte from the descriptor itself: a text reader would swallow the rest of an arrow key's escape
            # sequence into its own buffer, where select() below cannot see it, and "[D" would land in the answer.
            import codecs
            decode = codecs.getincrementaldecoder(sys.stdin.encoding or 'utf-8')('replace').decode

            def key():
                while True:
                    byte = os.read(fd, 1)
                    text = decode(byte) if byte else ''
                    if text or not byte:  # one whole character, or '' at the end of input
                        return text
            yield key
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, original)

    answer = []
    while True:
        print(prompt + ('' if secret else ''.join(answer)), end='', flush=True)
        with keys() as key:
            while True:
                ch = key()
                if ch in ('\r', '\n'):
                    print()
                    return ''.join(answer)
                if ch == '\x11':
                    print()
                    break
                if ch == '\x03':
                    raise KeyboardInterrupt
                if ch in ('', '\x04', '\x1a'):
                    raise EOFError
                if ch == '\x1b':
                    import select
                    if select.select([sys.stdin], [], [], .03)[0] and key() in ('[', 'O'):
                        while True:
                            tail = key()
                            if not tail or '@' <= tail <= '~':
                                break
                elif ch in ('\b', '\x7f') and answer:
                    answer.pop()
                    if not secret:
                        print('\b \b', end='', flush=True)
                elif ch.isprintable() or ch in ('\u200c', '\u200d', '\u00a0', '\u202f'):
                    answer.append(ch)
                    if not secret:
                        print(ch, end='', flush=True)
        if confirm_quit():
            raise errors.QuitRequested


def ask(prompt: str, default: str = '') -> str:
    answer = read_prompt(prompt + (' [' + default + ']' if default else '') + ': ').strip()
    return answer or default


def show(value: object) -> None:
    print(json.dumps(value, indent=1, ensure_ascii=False))


def menu_number(text: str, maximum: int) -> int | None:
    """Accept decimal digits from any script without converting unbounded input."""
    if not text.isdecimal():
        return None
    number = 0
    for digit in text:
        number = number * 10 + int(digit)
        if number > maximum:
            return None
    return number


def windows_colour() -> bool:
    """A Windows console draws colour and moves the cursor once asked to (Windows 10 and later; VS Code's terminal too)."""
    try:
        import ctypes
        import msvcrt
        console, mode = ctypes.WinDLL('kernel32'), ctypes.c_ulong()  # type: ignore
        handle = msvcrt.get_osfhandle(sys.stdout.fileno())  # type: ignore
        return bool(console.GetConsoleMode(handle, ctypes.byref(mode)) and console.SetConsoleMode(handle, mode.value | 4))  # 4: ENABLE_VIRTUAL_TERMINAL_PROCESSING
    except (ImportError, OSError, ValueError, AttributeError):
        return False
