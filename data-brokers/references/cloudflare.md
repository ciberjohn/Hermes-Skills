# Publishing the dashboard behind Cloudflare Access

The app accepts a request only with a valid `Cf-Access-Jwt-Assertion` header, so it must be published through a
Cloudflare Tunnel with an Access application in front. Menu names in Cloudflare change; check them against the
current documentation at https://developers.cloudflare.com/cloudflare-one/ .

Replace `{{DASHBOARD_HOST}}` (for example `databrokers.example.com`), `{{DASH_PORT}}` (default 8931) and
`{{DEPLOY_DIR}}`.

## The tunnel

`cloudflared` must be able to reach `127.0.0.1:{{DASH_PORT}}` on the machine running the app: run it as a host
service, or as a container with `network_mode: host`. A bridge-network container cannot reach a loopback port.

**Publish only the dashboard port. Never publish the agent API port (default 8932).**

## Order matters: Access first, hostname second

1. Zero Trust > Settings > Authentication > Login methods: add your identity provider (for example Google).
2. Zero Trust > Access > Applications > Add > **Self-hosted**.
   - Domain `{{DASHBOARD_HOST}}`, no path, so everything is covered.
   - Only your identity provider. Session 24h or less.
   - Policy: **Allow**, include **Emails** = your one address. No Bypass, no Service Auth, no other rule.
3. Copy the application's **Audience (AUD) tag**.
4. Note your team domain, `<team>.cloudflareaccess.com`.
5. Zero Trust > Networks > Tunnels > (your tunnel) > Public hostnames > Add:
   `{{DASHBOARD_HOST}}` -> `HTTP` `127.0.0.1:{{DASH_PORT}}`. Turn on **Protect with Access** if offered.

## Values for `{{DEPLOY_DIR}}/.env`

    ACCESS_TEAM_DOMAIN=<team>.cloudflareaccess.com     (no https://)
    ACCESS_AUD=<the AUD tag>
    ACCESS_ALLOWED_EMAIL=<the address in the policy>
    PUBLIC_ORIGIN=https://{{DASHBOARD_HOST}}

Then `docker compose up -d` in that folder.

## Email addresses showing as "email protected"

Cloudflare's Email Address Obfuscation rewrites addresses in pages, and the dashboard's content policy blocks the
script that would decode them. The app marks its pages so they are left alone. If addresses are still hidden, turn
the feature off for `{{DASHBOARD_HOST}}` (Scrape Shield settings or a configuration rule).

## Check

- A private window at `https://{{DASHBOARD_HOST}}` shows the sign-in; another account is refused.
- On the host, `curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:{{DASH_PORT}}/` prints 403.
