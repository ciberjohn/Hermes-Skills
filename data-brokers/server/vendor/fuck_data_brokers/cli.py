"""The command line: every command, its options, and the entry point."""

from __future__ import annotations

import argparse
import sys
from contextlib import contextmanager, suppress
from collections.abc import Iterator, Sequence
from typing import Any

from . import commands, errors, kinds, mcp_server, menu, prompts, regions, registry, replies, roster, simplelogin, storage, tracker
from .shapes import State


def whole_number(text: str) -> int:
    """A --limit: 0 or more. A negative one did nothing and said there was nothing left to do."""
    number = int(text)
    if number < 0:
        raise argparse.ArgumentTypeError('use 0 or a higher number')
    return number


# Every command: its name, what it does, and what it takes.
COMMANDS: list[tuple[str, str, list[tuple[str, dict[str, Any]]]]] = [
    ('optout', 'print a blank opt-out to copy and edit, without a profile or any sending', [
        ('region', dict(choices=['cn', 'hk', 'mo', 'tw', 'general'], help='mainland China, Hong Kong, Macao, Taiwan, or general if unsure which law applies')),
        ('--lang', dict(choices=['zh-Hans', 'zh-Hant', 'en', 'pt'], help='defaults to Simplified Chinese for cn, Traditional Chinese for hk/mo/tw, English for general. Portuguese for mo/general')),
        ('--kind', dict(choices=['marketing', 'removal', 'profile', 'followup', 'verify', 'listing', 'device'], default='marketing', help='marketing by default. Use removal for deletion or profile for a work contact listing. Listing and device are for cn only'))]),
    ('setup', 'tell it who you are or configure mail', [
        ('--mail', dict(choices=['smtp', 'bridge', 'graph', 'gmail', 'clear'], help='configure SMTP and IMAP, Proton Mail Bridge or OAuth, or clear saved settings')),
        ('--simplelogin', dict(metavar='auto|ID|off', help='send through a new SimpleLogin alias per broker, a specific alias ID, or switch off')),
        ('--language', dict(choices=['en', 'de'], help='write first letters to German-speaking brokers in German (EEA and Austria), or everything in English again')),
        ('--remember', dict(action='store_true', help='save mail credentials in the system password manager'))]), ('brokers', 'download the public list of data brokers', []),
    ('add', 'add one broker by hand', [('name', {}), ('email', {}), ('website', dict(nargs='?', default=''))]),
    ('letters', 'write deletion letters as drafts', [('--limit', dict(type=whole_number, default=20)), ('--type', dict(dest='kind', default='', metavar='TYPE', help='only one type of company, for example people-search; run "types" to see them')), ('--match', dict(default='', help='only brokers whose name contains this text')), ('--registered', dict(action='store_true', help='only brokers on a government registry, for this run')), ('--my-number', dict(action='store_true', help='prompt for your own phone number for HKJunkCall or Whoscall only')), ('--everything', dict(action='store_true', help='for a platform you name with --match: ask for all of it, your account included'))]),
    ('apps', 'social media, shops and big tech (app-*): view their pages, or turn app-* emails off/on', [('text', dict(nargs='?', default='', help='part of a platform name, or "off" / "on" to toggle avoiding new app-* letters and forms')), ('--off', dict(action='store_true', help='avoid all app-* platforms: never draft new letters or forms for any app-* entry')), ('--on', dict(action='store_true', help='allow app-* platforms when named with --match'))]),
    ('telecom', 'your phone company in the US or Canada: stop it selling, sharing and marketing with your data', [('text', dict(nargs='?', default='', help='your carrier or brand, such as Bell or Visible; leave out to see them all')),
                                                                                                  ('--phone', dict(default=None, help='the phone number you have with it')), ('--drop', dict(action='store_true', help='it is not yours: write nothing new to it'))]),
    ('optout-all', 'review brokers with documented coverage where you live and send or save together', [
        ('--preview', dict(action='store_true', help='show destinations and remaining steps without saving or sending')),
        ('--everyone', dict(action='store_true', help='also include sellers of work contacts, for this batch only'))]),
    ('control', 'open a reviewed browser control or call instructions for your location', [('name', {})]),
    ('find', 'look through the broker list by name, by type or by how a company takes an opt-out', [('text', dict(nargs='?', default='')), ('--registered', dict(action='store_true', help='only brokers on a government registry, for this run')),
        ('--type', dict(dest='kind', default='', metavar='TYPE', help='only one type of company, for example people-search; run "types" to see them')),
        ('--optout', dict(dest='way', default='', choices=list(kinds.OPTOUTS), help='only companies that take an opt-out this way'))]),
    ('types', 'the types of company on your list, and the ways they take an opt-out', []),
    ('list', 'every request on one line, with the broker\'s own number for it', [('text', dict(nargs='?', default='', help='only companies whose name contains this text')), ('--page', dict(type=int, default=1)),
                                                                              ('--hide', dict(action='store_true', help='leave out the companies and their numbers, to share the list')),
                                                                              ('--html', dict(action='store_true', help='write every request to status.html in the outbox, to read in a browser')),
                                                                              ('--theirs', dict(nargs=2, metavar=('REF', 'NUMBER'), help='note the broker\'s own number for a request by hand'))]),
    ('skip', 'never write to brokers whose name contains this text; with a req-... reference, leave out the broker of an unsent first letter, or set aside what waits to go for that request (REF:LABEL for one of several)', [('text', {}), ('--undo', dict(action='store_true', help='stop skipping them'))]),
    ('fix', 'correct a broker\'s privacy email address or request page when the list has it wrong; reading the list again never undoes it', [
        ('text', dict(help='words from the broker\'s name that match only that broker')), ('--email', dict(default=None, help='the address it takes privacy requests at')),
        ('--page', dict(default=None, help='the page where it takes privacy requests')), ('--undo', dict(action='store_true', help='drop your correction; the list\'s own value comes back the next time the list is read'))]),
    ('business', 'companies that sell work contacts: off unless you turn it on', [('switch', dict(nargs='?', default='', choices=['', 'on', 'off']))]),
    ('registered', 'write only to brokers on a government registry: off unless you turn it on; for one run, add --registered to find, letters or forms', [('switch', dict(nargs='?', default='', choices=['', 'on', 'off'], help='on: registered brokers only, from now on. off: all of them. Leave it out to see which it is'))]),
    ('noid', 'a form demanded your ID: carry the request on without it', [('ref', {})]),
    ('formproblem', 'draft a follow-up for a broken form or verification link, decline extra details, or resume a form on hold',
     [('ref', {}), ('reason', dict(choices=['broken', 'details', 'retry']))]),
    ('checkform', 'read the fields a page marks as required, without testing submission', [('ref', {}), ('url', dict(nargs='?', default='', help='another page of their form, if the one on record is wrong'))]),
    ('send', 'send the drafts from your own mailbox', [('--limit', dict(type=whole_number, default=20))]),
    ('forms', 'brokers with no email: their form and your details, ready to paste', [('--limit', dict(type=whole_number, default=10)), ('--type', dict(dest='kind', default='', metavar='TYPE', help='only one type of company, for example people-search; run "types" to see them')), ('--match', dict(default='', help='only brokers whose name contains this text')), ('--registered', dict(action='store_true', help='only brokers on a government registry, for this run'))]),
    ('update-list', '(maintainers) write the bundled brokers.json', [('file', dict(nargs='?', default=str(registry.BUNDLED_LIST))), ('--from', dict(dest='files', action='append', default=[], metavar='KEY=FILE', help='a registry file downloaded by hand, for example or=oregon.csv'))]),
    ('sent', 'record that you sent drafts yourself', [('refs', dict(nargs='+', help='references, or "all"; REF:LABEL when several emails wait for one request'))]),
    ('reply', 'read a broker reply and get your answer', [('ref', dict(nargs='?', help='the req-... reference; leave out if the reply contains it')), ('file', dict(nargs='?', help='file with the reply text; otherwise paste it'))]),
    ('chase', 'reminders and complaint routes', []), ('share', 'print what you taught it, with nothing about you in it, to post as an issue', []),
    ('teach', 'it misread a reply: tell it what a few words meant, and it reads the next one itself', [('kind', {}), ('phrase', {})]),
    ('auto', 'the whole routine in one command; put it on a schedule', [('--limit', dict(type=whole_number, default=20, help='how many new letters each run (default 20)')), ('--send', dict(action='store_true', help='also send using configured mail credentials')), ('--inbox', dict(action='store_true', help='also read replies from your mailbox'))]),
    ('inbox', 'read the brokers\' replies straight from your own mailbox; it only looks', []),
    ('update', 'which version this is, and how to get a newer one; it changes nothing itself', []),
    ('password', 'is a password of yours in a known leak? only 5 characters of its fingerprint leave your computer', []),
    ('status', 'where things stand', []), ('more', 'free privacy steps and links for brokers that use browser or device IDs', []), ('mcp', 'run as an MCP server for your AI', []),
]


# What `COMMAND --help` adds below the options. Issue 174: a mail rule can file replies away from INBOX.
EPILOGS = {'optout': 'Replace the brackets in your own copy. Contact only a verified recipient. For a professional profile, see '
                     'https://www.arounddeal.com/remove-profile or https://www.lusha.com/privacy-center/request-removal/ . Review the verification requirements before sharing details.',
           'inbox': 'Over IMAP it reads INBOX and the folder your server marks as junk (spam). To read other folders instead, set FDB_IMAP_FOLDERS to their names, comma separated, '
                    'for example INBOX,Brokers. A name your mailbox does not have is reported. Microsoft Graph and Gmail sign-in read the Inbox only.'}


def main(argv: Sequence[str] | None = None) -> int | None:
    try:
        return run_cli(argv)
    except errors.QuitRequested:
        return 0


def run_cli(argv: Sequence[str] | None = None) -> int | None:
    parser = argparse.ArgumentParser(prog='fuck_data_brokers', description='Make data brokers delete you. Run with no command for the menu.',
                                     epilog='Set FDB_HOME to choose the folder for your records, drafts and pages. The default is ~/.fuck_data_brokers.')
    parser.add_argument('--version', action='version', version=commands.version_line())
    sub = parser.add_subparsers(dest='command')
    for name, text, takes in COMMANDS:
        command = sub.add_parser(name, help=text, description=text, epilog=EPILOGS.get(name))
        for flag, options in takes:
            command.add_argument(flag, **options)
    args = parser.parse_args(argv)
    if args.command == 'optout':
        from . import optouts
        try:
            subject, body = optouts.template(args.region, args.lang, args.kind)
        except ValueError as problem:
            parser.error(str(problem))
        # A Windows pipe can use a legacy code page. Keep redirected copies in
        # UTF-8 without changing the encoding of the user's console or later runs.
        message = subject + '\n\n' + body + '\n'
        if hasattr(sys.stdout, 'buffer') and not sys.stdout.isatty():
            sys.stdout.buffer.write(message.encode('utf-8'))
        else:
            sys.stdout.write(message)
        return 0
    for stream in (sys.stdout, sys.stderr):  # a console that cannot print a broker's fancy apostrophe must not crash the tool
        reconfigure = getattr(stream, 'reconfigure', None)
        if reconfigure is None:  # redirected streams such as StringIO
            continue
        # Some wrappers have fixed settings. Keep their encoding and leave MCP output clean.
        with suppress(ValueError):
            reconfigure(errors='replace')
    if args.command in (None, 'mcp', 'update-list'):
        return menu.menu() if not args.command else mcp_server.mcp_serve() if args.command == 'mcp' else commands.do_update_list(args)
    if args.command in ('update', 'password'):  # touch no state
        return commands.attempt(commands.do_update if args.command == 'update' else commands.do_password)
    try:
        with storage.one_at_a_time():
            return run_command(args)
    except errors.Oops as problem:  # another run is at work, or the state file cannot be read
        print(problem)
        return 1


@contextmanager
def regional_output(state: State, force: bool = False) -> Iterator[None]:
    """Keep Chinese names intact when a Windows pipe uses a legacy encoding."""
    output = sys.stdout
    encoding = getattr(output, 'encoding', None)
    if ((force or regions.region(state.get('profile'))) and encoding and not output.isatty()
            and hasattr(output, 'reconfigure') and encoding.lower() not in ('utf-8', 'utf8')):
        with suppress(ValueError):
            output.reconfigure(encoding='utf-8')  # type: ignore
        try:
            yield
        finally:
            with suppress(ValueError):
                output.reconfigure(encoding=encoding)  # type: ignore
    else:
        yield


def run_command(args: argparse.Namespace) -> int:
    state = storage.load()
    if args.command == 'optout-all':
        with regional_output(state, force=True):
            return commands.attempt(lambda: commands.do_optout_all(state, args.preview, args.everyone))
    if args.command not in ('brokers', 'auto'):  # these two bring the list up to date themselves, and say what came new
        roster.keep_current(state)
    if args.command == 'setup' and args.simplelogin is not None:
        if args.mail or args.remember or args.language:
            raise errors.Oops('Configure your mailbox, SimpleLogin and language in separate setup commands.')
        simplelogin.configure(state, args.simplelogin)
        storage.save(state)
        return 0
    if args.command == 'setup' and args.language:
        if args.mail or args.remember:
            raise errors.Oops('Choose the language and configure your mailbox in separate setup commands.')
        commands.do_language(state, args.language)
        storage.save(state)
        return 0
    run = {
        'setup': lambda: commands.do_setup(state, args.mail, args.remember), 'brokers': lambda: commands.do_import(state), 'chase': lambda: commands.do_chase(state), 'status': lambda: prompts.show(tracker.status(state)), 'more': lambda: commands.do_more(state),
        'add': lambda: print('Added ' + roster.add_broker(state, args.name, args.email, args.website)),
        'control': lambda: commands.do_control(state, args.name),
        'letters': lambda: commands.do_letters(state, args.limit, args.match, args.everything, args.my_number, args.registered, args.kind), 'apps': lambda: commands.do_apps(state, args.text, args.off, args.on), 'telecom': lambda: commands.do_telecom(state, args.text, args.phone, args.drop), 'find': lambda: commands.do_find(state, args.text, args.registered, args.kind, args.way), 'types': lambda: commands.do_types(state), 'list': lambda: commands.do_list(state, args.text, args.page, args.hide, args.theirs, args.html), 'skip': lambda: commands.do_skip(state, args.text, args.undo),
        'fix': lambda: commands.do_fix(state, args.text, args.email, args.page, args.undo),
        'business': lambda: commands.do_business(state, args.switch), 'registered': lambda: commands.do_registered(state, args.switch), 'noid': lambda: commands.do_noid(state, args.ref), 'checkform': lambda: commands.do_checkform(state, args.ref, args.url), 'send': lambda: commands.do_send(state, args.limit), 'forms': lambda: commands.do_forms(state, args.limit, args.match, args.registered, args.kind),
        'formproblem': lambda: commands.do_form_problem(state, args.ref, args.reason),
        'sent': lambda: print('Marked as sent: ' + (', '.join(tracker.record_sent(state, args.refs)) or 'nothing')), 'reply': lambda: commands.do_reply(state, args.ref, args.file), 'auto': lambda: commands.do_auto(state, args.limit, args.send, args.inbox), 'inbox': lambda: commands.do_inbox(state),
        'teach': lambda: print('Learned. Rules you taught it: ' + str(replies.teach(state, args.kind, args.phrase)['rules_you_taught']) + '. Run "share" to give them to everyone.'),
        'share': lambda: print('\n'.join(replies.share(state)) or 'Nothing taught yet.'),
    }
    with regional_output(state):
        return (commands.attempt(run[args.command]), storage.save(state))[0]
