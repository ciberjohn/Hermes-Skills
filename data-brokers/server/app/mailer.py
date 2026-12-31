"""The one place mail leaves from. Only service.send_approved calls it, and never in dry run."""
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formatdate


def build(cfg, item, message_id: str) -> EmailMessage:
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = item["sender"], item["recipient"], item["subject"]
    m["Date"], m["Message-ID"] = formatdate(), message_id
    m.set_content(item["body"])
    return m


def deliver(cfg, message: EmailMessage) -> None:
    context = ssl.create_default_context()
    if cfg.smtp_port == 465:
        server = smtplib.SMTP_SSL(cfg.smtp_host, cfg.smtp_port, local_hostname="localhost", timeout=60, context=context)
    else:
        server = smtplib.SMTP(cfg.smtp_host, cfg.smtp_port, local_hostname="localhost", timeout=60)
    with server:
        if cfg.smtp_port != 465:
            server.starttls(context=context)
        server.login(cfg.smtp_user, cfg.smtp_pass)
        server.send_message(message)
