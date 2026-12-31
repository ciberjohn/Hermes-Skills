# data-brokers

A **Hermes Agent** skill and a small self-hosted app for asking data brokers to delete your data, where the agent
can prepare requests but **only you can approve them**.

## What It Does

- The agent reads status and proposes letters. It chooses the person, their addresses and the companies; the recipient
  and text come from a pinned broker list and its templates.
- You read each letter on a web dashboard, behind Cloudflare Access, and approve it.
- The app holds the mail password and sends only approved items. Approval is bound to the exact sender, recipient,
  subject and body, expires after 24 hours, and is recorded in an append-only, hash-chained audit log.
- By default only companies with documented coverage of your country are proposed. Others must be named.
- It starts in **dry run**: nothing is sent until you set `DRY_RUN=false`.
- It handles several people and several addresses. A batch is for one person; each letter carries that person's name
  and country, is sent from one of their addresses and asks about that address only.
- For anyone but yourself, approving requires ticking a statement that the person agreed. It is signed into the
  approval and written to the audit log. **It is your word only: the app cannot verify it.** Get their agreement first.
- Chat only notifies. There is no "reply yes to send".

Letter text and the broker list come from [gary23w/f-ck_data_brokers](https://github.com/gary23w/f-ck_data_brokers)
(MIT), vendored in `server/vendor/` with its `LICENSE`, at the commit in `server/vendor/UPSTREAM_COMMIT`. Only the
list and templates are used, not its sending, mailbox or MCP code. The list is a snapshot and is not updated from
the network.

## Read this first: what the gate does not stop

- **An agent with a shell, `sudo` or `docker` on the same host can get round it.** It can read `.env` (mail password
  and approval key), change the database, or send mail itself. The gate stops API misuse and mistakes, not a hostile
  process with that access. **Run the app on a separate host, or under an account the agent cannot reach.**
- If your agent already has access to your mailbox, it can write to a company without this app. Only the skill's
  instructions stop that.
- Use a **dedicated mailbox or alias** for the requests, one no agent reads. A mail password opens the whole mailbox.
- Whoever controls your Cloudflare account or your sign-in account controls approval.
- A send interrupted half-way stays `sending`; it is never retried and needs a manual look.
- Broker addresses can be stale or wrong. Read the recipient before approving.
- Consent for another person is only your attestation.
- The data volume holds names, addresses and letters unencrypted, and nothing here backs it up.
- Nothing here is legal advice, and a sent letter is not a deletion.

## People and addresses

On the dashboard you add **people** (name, city, region, country, place), marking the one that is you, and
**addresses**, each assigned to one person. An address with no person cannot be used. The agent can list people (id,
first name, whether it is you, their address ids) and addresses (masked), propose for one person, and suggest an
address; it cannot add, edit, confirm, assign or remove. Editing a person, or moving an address, voids their unsent
letters. You can also confirm addresses in bulk from the console, one per line on standard input
(`docker compose exec -T databrokers python -m app.seed`); they still need assigning on the dashboard.

Writing from an address tells the company that address, which it may not have had. Use the ones that need it.

## Portugal

Portugal (pt-PT) is **not yet a place** of its own. Until it is, choose "European Union" and type `Portugal` under
Country. Progress is tracked upstream in
[#340](https://github.com/gary23w/f-ck_data_brokers/issues/340) (Portugal as a place) and
[#341](https://github.com/gary23w/f-ck_data_brokers/issues/341) (European Portuguese wiki section).
`server/app/places/` is a plug-in point for adding a place.

## Quick Install

Copy and paste this to your Hermes agent. Read the warnings above first.

```text
Install the data-brokers skill. Clone https://github.com/ciberjohn/Hermes-Skills and read data-brokers/README.md.
Ask me, one at a time: which Hermes profile to install into; what to call me and my pronouns; which host should run
the app (prefer one you cannot administer) and which folder; the dashboard's public hostname; the two loopback
ports (default 8931 and 8932); where to send notifications (a cron --deliver target) and my timezone.
Then: copy data-brokers/SKILL.md to <profile home>/skills/productivity/data-brokers/SKILL.md and replace every
{{...}} placeholder with my answers; copy data-brokers/references/ next to it; copy data-brokers/scripts/dbr.py and
databrokers_notify.py to <profile home>/scripts/. Copy data-brokers/server/ to the chosen folder and follow
"Manual install" in the README. Do not overwrite existing files without asking. Never print secrets. Leave DRY_RUN
on. Do not change anything in Cloudflare: give me the steps from references/cloudflare.md and wait.
```

If the app runs on another account or host, you do the server steps yourself and give the agent only `AGENT_TOKEN`
and an encrypted route to the agent port, such as an SSH port forward. The port is plain HTTP: never expose it.

Use the prompt above rather than `hermes skills install`: the Hermes scanner rates this folder **caution** (it ships
an app that reads environment variables, names loopback addresses and a tunnel, and has many vendored files), which
blocks a hub install unless you pass `--force`. Review the code before you do.

## Manual install

Needs Docker with Compose, `openssl`, and a Cloudflare account with a domain.

1. **App**, on the host that will run it:
   ```bash
   cp -r data-brokers/server {{DEPLOY_DIR}}
   cd {{DEPLOY_DIR}}
   ./setup-env.sh              # creates .env (mode 600) with random keys
   docker compose up -d --build
   ```
2. **Dashboard access:** follow [references/cloudflare.md](references/cloudflare.md), then fill `ACCESS_*` and
   `PUBLIC_ORIGIN` in `.env` and run `docker compose up -d`.
3. **Skill**, on the agent's side:
   ```bash
   P={{HERMES_PROFILE_HOME}}
   mkdir -p "$P/skills/productivity/data-brokers" "$P/scripts" "$P/data"
   cp -r data-brokers/SKILL.md data-brokers/references "$P/skills/productivity/data-brokers/"
   cp data-brokers/scripts/dbr.py data-brokers/scripts/databrokers_notify.py "$P/scripts/"
   ```
   Edit the copied `SKILL.md` and replace the placeholders.
4. **Settings**: create `$P/data/databrokers.env`, mode 600:
   ```
   AGENT_TOKEN=<the AGENT_TOKEN value from the app's .env>
   API_URL=http://127.0.0.1:8932
   DASHBOARD_URL=https://databrokers.example.com
   HOST_LABEL=the app host
   ```
   On the same host, this copies the token without showing it:
   `(umask 077; grep '^AGENT_TOKEN=' {{DEPLOY_DIR}}/.env > "$P/data/databrokers.env")`, then add the other lines.
5. **Notifications** (add `-p <profile>` after `hermes` for a named profile):
   ```bash
   hermes cron create "0 8-20 * * *" --name "Data brokers notice" --script databrokers_notify.py \
     --no-agent --deliver {{NOTIFY_TARGET}} --timezone {{TIMEZONE}} --no-wrap-response
   ```
   `{{NOTIFY_TARGET}}` is for example `discord:<your DM channel id>`. The job stays silent until the dashboard is
   configured.
6. Open the dashboard, add yourself (and anyone else who agreed) under **People**, add addresses and assign them,
   ask your agent to propose, then read and approve in dry run.

## Going live

Each address is only ever sent from a mail account configured for it. For one address set `SMTP_HOST`, `SMTP_PORT`,
`SMTP_USER`, `SMTP_PASS` and `SMTP_FROM`. For several, set `SMTP_ACCOUNTS` (see `server/.env.example`), one entry per
address. The login must be allowed to send as that address: check any alias first, because some providers silently
replace the sender. Only password SMTP is supported, not OAuth, so providers that require OAuth cannot be used for
live sending. A mail password opens the whole mailbox.

Then set `DRY_RUN=false`, run `docker compose up -d`, and propose again. Dry-run items are never sent later.

## What's included

```
data-brokers/
├── SKILL.md                  # Skill instructions
├── README.md                 # This file
├── .gitignore
├── references/cloudflare.md  # Access and tunnel steps
├── scripts/
│   ├── dbr.py                # status, search, propose
│   └── databrokers_notify.py # no-agent cron notifier
└── server/                   # The app: self-contained, copy it anywhere
    ├── app/                  # dashboard, agent API, approval gate, sender
    ├── tests/                # adversarial tests of the gate
    ├── vendor/               # pinned upstream list and templates, MIT
    ├── Dockerfile, docker-compose.yml, .env.example, setup-env.sh
    └── requirements.txt, requirements.lock
```

## Tests

From `data-brokers/server/`, with the folder's `scripts/` sibling present:

```bash
python3 -m venv /tmp/dbv && /tmp/dbv/bin/pip install -r requirements.lock pytest httpx
PYTHONPATH=.:vendor /tmp/dbv/bin/pytest -q tests
```

Delivery is faked. Sign-in with a real Cloudflare token and sending through a real mail server are not covered:
check both yourself in dry run and with one letter you send to your own address.

## Licence

MIT, see [LICENSE](../LICENSE). Vendored files: MIT, see [server/vendor/LICENSE](server/vendor/LICENSE).
