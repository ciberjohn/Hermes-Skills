# data-brokers

An approval-gated workflow for data-broker removal letters. The assistant proposes
batches of removal requests and reads back outcomes; the owner approves every letter on
a dashboard, and only the dashboard's send script may send it. Approval is tied to a
hash of the letter, expires after 24 hours, and is capped at 15 letters a day.

The broker list and letter templates come from
[f-ck_data_brokers](https://github.com/gary23w/f-ck_data_brokers) (MIT). This skill is
the assistant-side client and the operating rules; it works against any dashboard that
implements the same small agent API (see `references/architecture.md`).

## Prerequisites

- Python 3.9+ (standard library only for `scripts/dbr.py`).
- A running data-brokers dashboard with its agent API on loopback and an API token.
- For reply handling: the assistant's mail sign-in has access to the mailbox that
  receives broker replies.

## Installation

```bash
git clone https://github.com/ciberjohn/Hermes-Skills.git /tmp/hermes-skills
mkdir -p ~/.hermes/skills/productivity/data-brokers/scripts
mkdir -p ~/.hermes/skills/productivity/data-brokers/references
cp /tmp/hermes-skills/data-brokers/SKILL.md \
   ~/.hermes/skills/productivity/data-brokers/
cp /tmp/hermes-skills/data-brokers/scripts/dbr.py \
   ~/.hermes/skills/productivity/data-brokers/scripts/
cp /tmp/hermes-skills/data-brokers/references/architecture.md \
   ~/.hermes/skills/productivity/data-brokers/references/
chmod +x ~/.hermes/skills/productivity/data-brokers/scripts/dbr.py
```

### Install with your agent instead

> "Install the data-brokers skill from github.com/ciberjohn/Hermes-Skills into
> ~/.hermes/skills/productivity/data-brokers/: copy SKILL.md, scripts/dbr.py and
> references/architecture.md, creating the subdirectories if they don't exist. Then ask
> me one at a time: (1) the agent API base URL `DATA_BROKERS_API_URL`, (2) whether I want
> to set the token now — if yes, tell me to write it to a 0600 file and never print it
> back to you `DATA_BROKERS_TOKEN_FILE`, or (3) where to keep a config file
> `DATA_BROKERS_CONFIG`. Write a 0600 config file with my answers, then run
> `scripts/dbr.py status` to confirm the API is reachable and show me the counts only."

## Variables Reference

Set them as environment variables, or in a `KEY=VALUE` file at `$DATA_BROKERS_CONFIG`
(mode `0600`), otherwise the first existing file of
`$XDG_CONFIG_HOME/databrokers/config.env`, `~/.config/databrokers/config.env` or
`config.env` inside this skill's directory. Real environment variables win over the file.

| Variable | Required | Purpose | Example |
|---|---|---|---|
| `DATA_BROKERS_API_URL` | Yes | Base URL of the agent API (loopback) | `http://127.0.0.1:8932` |
| `DATA_BROKERS_TOKEN_FILE` | One credential source | File with a `TOKEN=...` line (mode `0600`) | `~/.config/databrokers/token.env` |
| `DATA_BROKERS_TOKEN` | One credential source | Bearer token directly (one-off runs) | — |
| `DATA_BROKERS_CONFIG` | No | Path to the config file | `~/.config/databrokers/config.env` |
| `DATA_BROKERS_DASHBOARD_URL` | No | Dashboard URL to quote in reports | `https://databrokers.example.com` |

Never commit the token or the config file. `chmod 600` both.

## Expected Directory Structure

```
data-brokers/
├── SKILL.md
├── README.md
├── .gitignore
├── scripts/
│   └── dbr.py
└── references/
    └── architecture.md
```

## How to Use

```bash
DBR=~/.hermes/skills/productivity/data-brokers/scripts/dbr.py
python3 "$DBR" status
python3 "$DBR" people
python3 "$DBR" identities
python3 "$DBR" search "Example Bank" --person 1
python3 "$DBR" propose --person 1 --identity 2 --limit 20
```

`propose` creates a batch **pending** the owner's approval on the dashboard; it sends
nothing. `status` prints counts, what is waiting and what replies need the owner, with no
personal data. The agent never approves, sends or edits a profile, and never opens the
dashboard's database, container or vault.

## Output Files

None. All state lives in the dashboard app; this skill only reads and writes through the
agent API.

## Customising

- Keep the dashboard URL in `DATA_BROKERS_DASHBOARD_URL` so reports always link to it.
- Adjust the "Reporting" section of `SKILL.md` to match your house style for notifications.
- If you run a different mail account for replies, change the mailbox note in "Replies and
  chasing".

## License

MIT — see the repository `LICENSE`.
