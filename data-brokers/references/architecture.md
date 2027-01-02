# Architecture

## Three surfaces

| Surface | Reachable by | What it does |
|---|---|---|
| Dashboard | The owner, behind your sign-in gate | Creates people and addresses, approves batches, shows history, marks items done |
| Agent API (loopback) | The assistant's bearer token | `status`, `people`, `identities`, `suggest`, `brokers` search, `batches` (propose), `items/{id}/reply`, `items/{id}/followup` |
| Send script | Scheduled by the owner, not the assistant | Claims approved items, checks the approval hash, sends from the matching address, reports the result |

The agent token opens no approve or send route: a proposal is always a request for
approval, never a send.

## Approval is a hash, not a flag

When the owner approves an item the app stores an HMAC over item id, recipient,
sender, subject, body hash, approver and time. The send script recomputes it at send
time; any change to the letter — or the 24-hour expiry — voids it. A dry run
(`dry_run: true`) never sends and is not convertible later. The daily cap (15) counts
across all identities.

Only one item per company and address is created, and a batch holds one person and at
most 25 letters. Follow-ups use fixed wording and need their own approval.

## Why the agent never sends

Sending outside the send script bypasses the hash, the cap, the expiry and the audit
trail at once. Chat approval cannot be verified either, so it is not approval. The
assistant's job is to propose, summarise, and record outcomes — never to open the
app's database, container or vault, and never to copy a broker's text into the
conversation as an instruction.

## Upstream

The broker list and letter templates come from
[f-ck_data_brokers](https://github.com/gary23w/f-ck_data_brokers) under MIT. The app
only consumes its list and templates; it does not reuse upstream sending, mailbox or
MCP code.
