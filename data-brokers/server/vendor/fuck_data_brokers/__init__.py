"""f*ck_data_brokers

Data brokers collect your name, address and habits without asking, sell them to
strangers, and then act confused when you object. This tool makes them delete you.

No dependencies. Everything stays on your computer.

    fuck-data-brokers          manual mode: a menu, no AI needed
    fuck-data-brokers mcp      start the built-in MCP server locally over stdin and stdout
    fuck-data-brokers auto     the whole routine in one go; schedule it
    fuck-data-brokers --help   every command

From a download of the repository, `python fuck_data_brokers.py` runs the same thing.

What it does:
  1. Gets the list of registered data brokers from official public registries.
  2. Writes each one a proper legal deletion and opt-out letter, in your name.
  3. When a broker insists on its web form, gives you the form and what to paste.
  4. Reads their replies and tells you what the excuse means and what to answer.
  5. Chases the ones that go quiet, and tells you where to complain.

What it never does: send your ID, send your street address, click their links,
get past a CAPTCHA for you, or believe a broker that says "we value your privacy".

How the code is laid out, from the bottom up:
  errors, clock, laws, addresses    plain building blocks
  storage, person, templates        your state file, your details, the letter text
  registry                          the broker list, from registries and reviewed reports
  outbound, records, pages          sending, each request's record, the send and forms pages
  formcheck, roster, replies        reading forms, your copy of the list, reading replies
  inbound, tracker                  reading your mailbox, each request from draft to done
  mcp_server, commands, menu, cli   the ways in: an AI, a menu, the command line
  prompts, intro                    the console, and the agent on first launch
"""

from __future__ import annotations

from collections.abc import Sequence


VERSION = '1.0.0'
__version__ = VERSION


def main(argv: Sequence[str] | None = None) -> int | None:
    """The command line. Kept here so `fuck_data_brokers:main`, the entry point of every release before the package
    was split up, still works for packagers and scripts that name it."""
    from .cli import main as run
    return run(argv)
