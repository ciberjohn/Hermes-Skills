"""Names for the records the tool passes around. They are plain dicts at run time: these names are for type checkers."""

from typing import Any, Callable, Dict, Optional, Tuple

State = Dict[str, Any]          # everything in state.json
Profile = Dict[str, Any]        # your details, state['profile']
Broker = Dict[str, Any]         # one company, from state['brokers'] or a list
Request = Dict[str, Any]        # one request to a company, state['requests'][ref]
MailSettings = Dict[str, Any]   # how your mailbox is reached, from mail.json

# One message from a mail provider's list: sender, subject, message ID, when it arrived, the IDs it answers, and
# the function that downloads it.
MailItem = Tuple[Optional[str], Optional[str], Optional[str], float, str, Callable[[], bytes]]
