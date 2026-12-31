"""All settings come from the environment. Anything missing closes the door it guards."""
import json
import logging
import os
import re
from dataclasses import dataclass, field, replace


@dataclass(frozen=True)
class Config:
    db_path: str = "/data/databrokers.db"
    # DRY_RUN is on unless the value is exactly "false".
    dry_run: bool = True
    team_domain: str = ""
    aud: str = ""
    allowed_email: str = ""
    public_origin: str = ""
    csrf_key: str = ""
    approval_key: str = ""
    agent_token: str = ""
    smtp_host: str = ""
    smtp_port: int = 465
    smtp_user: str = ""
    smtp_pass: str = field(default="", repr=False)
    smtp_from: str = ""
    # lower-case sender address -> {"host", "port", "user", "pass"}
    smtp_accounts: dict = field(default_factory=dict, repr=False)
    daily_cap: int = 15
    approval_ttl: int = 24 * 3600
    batch_max: int = 25
    pending_max: int = 50

    @property
    def issuer(self) -> str:
        return "https://" + self.team_domain

    @property
    def access_ready(self) -> bool:
        return bool(re.fullmatch(r"[a-z0-9-]+\.cloudflareaccess\.com", self.team_domain)
                    and self.aud and "@" in self.allowed_email and len(self.csrf_key) >= 32
                    and self.public_origin.startswith("https://"))

    def for_sender(self, sender: str):
        """This config with the mail account that may send as `sender`, or None. No account is ever borrowed."""
        a = self.smtp_accounts.get(sender.lower())
        if a:
            made = replace(self, smtp_host=str(a.get("host", "")), smtp_port=int(a.get("port") or 465),
                           smtp_user=str(a.get("user", "")), smtp_pass=str(a.get("pass", "")), smtp_from=sender)
        elif sender.lower() == self.smtp_from.lower():
            made = self
        else:
            return None
        return made if all((made.smtp_host, made.smtp_user, made.smtp_pass)) else None

    @property
    def smtp_ready(self) -> bool:
        return any(self.for_sender(a) for a in [self.smtp_from, *self.smtp_accounts] if a)


def accounts(raw: str) -> dict:
    """SMTP_ACCOUNTS is a JSON object. Unreadable means no accounts, never a guess; the value is not logged."""
    try:
        return {k.strip().lower(): dict(v) for k, v in json.loads(raw or "{}").items()}
    except (ValueError, AttributeError, TypeError):
        logging.getLogger("databrokers").error("SMTP_ACCOUNTS is not a JSON object of objects; ignored")
        return {}


def load() -> Config:
    e = os.environ.get
    return Config(
        db_path=e("DB_PATH", "/data/databrokers.db"),
        dry_run=e("DRY_RUN", "true").strip().lower() != "false",
        team_domain=e("ACCESS_TEAM_DOMAIN", "").strip().lower(),
        aud=e("ACCESS_AUD", "").strip(),
        allowed_email=e("ACCESS_ALLOWED_EMAIL", "").strip().lower(),
        public_origin=e("PUBLIC_ORIGIN", "").strip().rstrip("/"),
        csrf_key=e("CSRF_KEY", ""),
        approval_key=e("APPROVAL_KEY", ""),
        agent_token=e("AGENT_TOKEN", ""),
        smtp_host=e("SMTP_HOST", "").strip(),
        smtp_port=int(e("SMTP_PORT") or 465),
        smtp_user=e("SMTP_USER", "").strip(),
        smtp_pass=e("SMTP_PASS", ""),
        smtp_from=e("SMTP_FROM", "").strip(),
        smtp_accounts=accounts(e("SMTP_ACCOUNTS", "")),
        daily_cap=int(e("DAILY_CAP") or 15),
    )
