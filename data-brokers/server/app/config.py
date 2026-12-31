"""All settings come from the environment. Anything missing closes the door it guards."""
import os
import re
from dataclasses import dataclass, field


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

    @property
    def smtp_ready(self) -> bool:
        return all((self.smtp_host, self.smtp_user, self.smtp_pass, self.smtp_from))

    @property
    def sender(self) -> str:
        return self.smtp_from or "dry-run@example.invalid"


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
        daily_cap=int(e("DAILY_CAP") or 15),
    )
