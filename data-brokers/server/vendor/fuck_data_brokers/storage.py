"""Where the tool keeps your things: one state file and an outbox folder in your home, and the lists shipped with it."""

from __future__ import annotations

import contextlib
import errno
import json
import os
import re
import shutil
import stat
import tempfile
import time
from pathlib import Path
from collections.abc import Iterator
from typing import IO, Any, BinaryIO, NoReturn

from . import addresses, errors, pages
from .shapes import State


# The lists shipped with the tool: brokers.json, more_brokers.json, platforms.json and learned.json.
DATA = Path(__file__).resolve().parent / 'data'


def configured_home(value: str) -> Path:
    """Resolve parent links such as /var on macOS while keeping the chosen data folder itself free of links."""
    requested = Path(value)
    if not requested.is_absolute() or not requested.name or '..' in requested.parts:
        raise errors.Oops('Give FDB_HOME a full path without parent steps (..).')
    parent = os.path.realpath(requested.parent)
    resolved = os.path.realpath(requested)
    if not resolved.startswith(os.path.join(parent, '')) or Path(resolved) != Path(parent) / requested.name:
        raise errors.Oops('Set FDB_HOME to the actual path instead of a link.')
    return Path(resolved)


def private_folder(path: Path, keep_mode: bool = False) -> Path:
    """Never follow a link or Windows junction to a different profile, even to change permissions."""
    try:
        path.mkdir(mode=0o700, parents=True)
    except FileExistsError:
        info = path.lstat()
        if not stat.S_ISDIR(info.st_mode) or (os.name == 'nt' and info.st_reparse_tag == stat.IO_REPARSE_TAG_MOUNT_POINT):
            raise errors.Oops('Use a real folder for your data. Check the folder or link at ' + str(path))
        if os.name == 'posix':
            if info.st_uid != os.geteuid() or (keep_mode and info.st_mode & 0o022):
                raise errors.Oops('Use a folder you own that other accounts cannot write to. Check ' + str(path))
            if not keep_mode and stat.S_IMODE(info.st_mode) != 0o700:
                path.chmod(0o700)
    return path


def home() -> Path:
    chosen = os.environ.get('FDB_HOME')
    if chosen:
        return private_folder(configured_home(chosen), keep_mode=True)
    return private_folder(Path.home() / '.fuck_data_brokers')


def record_file(name: str) -> Path:
    """The state and its lock must belong to this profile. A broken link is not a fresh start."""
    path = home() / name
    try:
        info = path.lstat()
    except FileNotFoundError:
        return path
    if not stat.S_ISREG(info.st_mode) or info.st_nlink > 1:
        raise errors.Oops('Expected a regular file with no links at ' + str(path))
    return path


@contextlib.contextmanager
def private_output(path: Path) -> Iterator[BinaryIO]:
    """Write a new private file beside its destination. Never truncate a file through an old link."""
    fd, temporary = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as output:
            yield output
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def load() -> State:
    """Your state, as the last run left it. A file that is there but cannot be read is never treated as a fresh start:
    that would forget every letter that went out, and write them all again."""
    file = record_file('state.json')
    if not file.exists():
        return {'profile': None, 'brokers': {}, 'requests': {}}
    try:
        state = json.loads(file.read_text(encoding='utf-8'))
    except ValueError:
        state = None
    if not isinstance(state, dict):
        state = damaged(file, file.with_suffix('.bak'))
    for key, empty in (('profile', None), ('brokers', {}), ('requests', {})):
        state.setdefault(key, empty)
    if isinstance(state['profile'], dict):
        from . import person  # pages imports this module, and person with it
        # A detail saved with a control character in it, before those were refused, is read without it by every command.
        state['profile'] = {field: person.shown(detail) if isinstance(detail, str) else detail for field, detail in state['profile'].items()}
    for key, broker in state['brokers'].items() if isinstance(state['brokers'], dict) else ():
        # So is a company added by hand, or by an assistant, before those were left out of its name and website.
        if not isinstance(broker, dict):
            continue
        if key.startswith('me-'):
            broker.update({field: ' '.join(addresses.printable(broker[field]).split()) for field in ('name', 'website') if isinstance(broker.get(field), str)})
        # And so is a name or a page a registry gave, saved as the registry wrote it: read the way a registry is read now.
        for field in ('name', 'website', 'rights_url'):
            saved = broker.get(field)
            if isinstance(saved, str) and not saved.isprintable() and addresses.printable(saved) != saved:
                broker[field] = ' '.join(addresses.printable(saved).split()) if field == 'name' else addresses.printable(saved).strip()
    # And so is a letter still waiting to go, written when a company's name still held them: it goes without them.
    asked = state['requests'] if isinstance(state['requests'], dict) else {}
    waiting = state['mail'] if isinstance(state.get('mail'), list) else ()
    for letter in [r for r in asked.values() if isinstance(r, dict) and r.get('state') in ('draft', 'form')] + [m for m in waiting if isinstance(m, dict)]:
        fresh = {field: addresses.printable(letter[field]) for field in ('subject', 'body') if isinstance(letter.get(field), str) and not letter[field].replace('\n', ' ').isprintable()}
        if any(words != letter[field] for field, words in fresh.items()):
            letter.update(fresh)
            draft_again(state, letter)
    return state


def draft_again(state: State, letter: dict[str, Any]) -> None:
    """The draft file of a letter still waiting to go by email, which load() has just read without those characters:
    written again, so the copy to send by hand matches the letter. `letter` is a request, or one follow-up waiting in
    state['mail']. A form sheet has no draft file of its own: where a letter went by email and the company then asked
    for its form, the file under the request's name is the copy of the letter that went, and it is left as it is."""
    from . import outbound, person  # both import this module
    # The letter is already right. A file that cannot be written, or a state changed by hand, must not stop the run.
    with contextlib.suppress(Exception):
        request = state['requests'][letter['ref']]
        if letter is request and not (request['state'] == 'draft' and request.get('via') != 'form' and request.get('draft')):
            return
        if letter is not request and letter['label'] == 'request':
            return  # the file under that name belongs to the first letter
        broker = state['brokers'][request['broker']]
        if not broker['email']:
            return  # nothing is written to nobody
        path = outbound.write_draft(person.for_broker(state['profile'], broker), broker['email'], letter['subject'], letter['body'], letter['ref'], 'request' if letter is request else letter['label'])
        if letter is request:
            request['draft'] = path


def damaged(file: Path, backup: Path) -> NoReturn:
    """state.json is there and is not a state: cut short, emptied, or overwritten by something else. `backup` is the copy
    of the state as it was one save earlier, if a save has been made since this version was installed (check
    backup.exists()). Return the state to carry on with, or raise errors.Oops with what the person should do."""
    # Stop and tell. The earlier copy is one save behind: carrying on from it unasked could forget a letter that was
    # already sent and send it again. So nothing is changed here, and the person decides.
    said = 'Your record of what was sent cannot be read: ' + str(file) + ' is damaged. Nothing was changed and nothing was sent.\n'
    if backup.exists():
        raise errors.Oops(said + 'A copy from one step earlier is next to it: ' + str(backup) + '. To go back to it, keep the damaged file under another name, '
                          'then copy ' + backup.name + ' to ' + file.name + '. The copy may be missing your last step, so look at "status" before you send anything.')
    raise errors.Oops(said + 'There is no earlier copy. To start again, move that file somewhere else (keep it: it may still be readable by eye) and run "setup".')


def save(state: State) -> None:
    file = record_file('state.json')
    with private_output(file) as fresh:
        fresh.write(json.dumps(state, indent=1, ensure_ascii=False).encode('utf-8'))
        fresh.flush()
        if file.exists():  # keep the state from one save earlier
            with file.open('rb') as previous, private_output(file.with_suffix('.bak')) as backup:
                shutil.copyfileobj(previous, backup)
    pages.refresh_pages(state)


LOCK_WAIT = 10  # seconds a run waits for another to finish before it says so and stops
held = 0


BUSY = {errno.EACCES, errno.EAGAIN, errno.EWOULDBLOCK, errno.EDEADLK}  # what a system says when another run holds the lock


def take(handle: IO[str]) -> bool:
    """True when this run may go ahead, False when another run holds the lock. A system or a folder that has no such
    locks (some network drives) is as it always was: the run goes ahead."""
    try:
        if os.name == 'nt':
            import msvcrt
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except ImportError:
        pass
    except OSError as problem:
        return problem.errno not in BUSY
    return True


@contextlib.contextmanager
def one_at_a_time(wait: float | None = None) -> Iterator[None]:
    """From reading the state to saving it, one run at a time. Two at once (a scheduled "auto" while you "send") would
    each save what it read, and the later save would forget what the earlier one recorded: a letter that went out
    would be a draft again, and would go out twice. The system holds the lock and lets go of it when the run ends,
    however it ends, so a run that crashed never blocks the next."""
    global held
    if held:  # this run already has it
        yield
        return
    try:
        handle = open(record_file('state.lock'), 'a+')
    except OSError:  # a folder that takes no new file: no lock, as before, and the save says what is wrong
        handle = None
    try:
        until = time.monotonic() + (LOCK_WAIT if wait is None else wait)
        while handle and not take(handle):
            if time.monotonic() >= until:
                raise errors.Oops('Another run of this tool is still working (a scheduled "auto", or a window you left open in the middle of something). '
                                  'Nothing was changed. Try again when it has finished.')
            time.sleep(0.2)
        held += 1
        try:
            yield
        finally:
            held -= 1
    finally:
        if handle:
            handle.close()  # closing the file lets go of the lock


def outbox(name: str) -> Path:
    if not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_-]{0,95}\.(?:eml|html)', name):
        raise errors.Oops('A draft or page must have a single filename inside the outbox.')
    return private_folder(home() / 'outbox') / name
