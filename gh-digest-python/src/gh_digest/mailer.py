"""Sends the email to the one address in the config."""

import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

import certifi
import httpx

from .config import EmailConfig, secret

TLS_PORTS = {465, 2465}  # encrypted from the first byte; other ports switch with STARTTLS
RESEND_URL = "https://api.resend.com/emails"


class MailError(Exception):
    pass


def send(cfg: EmailConfig, subject: str, text: str, html: str = "") -> None:
    if cfg.send_with == "resend":
        _send_resend(cfg, subject, text, html)
    else:
        _send_smtp(cfg, subject, text, html)


def _send_resend(cfg: EmailConfig, subject: str, text: str, html: str) -> None:
    """Resend's web API. Works on networks that block mail ports."""
    message = {"from": f"gh-digest <{cfg.sender}>", "to": [cfg.to], "subject": subject, "text": text}
    if html:
        message["html"] = html
    headers = {"Authorization": f"Bearer {secret('GH_DIGEST_SMTP_PASSWORD')}", "User-Agent": "gh-digest"}
    try:
        r = httpx.post(RESEND_URL, json=message, headers=headers, timeout=60)
    except httpx.HTTPError as e:
        raise MailError(f"could not reach Resend: {e!r}") from e
    if not r.is_success:
        raise MailError(f"Resend answered {r.status_code}: {r.text[:300]}")


def _send_smtp(cfg: EmailConfig, subject: str, text: str, html: str) -> None:
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = f"gh-digest <{cfg.sender}>", cfg.to, subject
    msg["Date"], msg["Message-ID"] = formatdate(localtime=True), make_msgid(domain="gh-digest")
    msg.set_content(text)
    if html:
        msg.add_alternative(html, subtype="html")

    local = cfg.smtp_host in ("localhost", "127.0.0.1")
    password = "" if local else secret("GH_DIGEST_SMTP_PASSWORD")
    if cfg.smtp_host == "smtp.gmail.com":
        password = password.replace(" ", "")  # Google shows app passwords in groups of four
    tls = ssl.create_default_context(cafile=certifi.where())
    step = "connecting"
    try:
        if cfg.smtp_port in TLS_PORTS:
            smtp = smtplib.SMTP_SSL(cfg.smtp_host, cfg.smtp_port, timeout=60, context=tls)
        else:
            smtp = smtplib.SMTP(cfg.smtp_host, cfg.smtp_port, timeout=60)
        with smtp:
            if not local:
                if cfg.smtp_port not in TLS_PORTS:
                    step = "switching to encryption"
                    smtp.starttls(context=tls)  # raises if refused, so the password is never sent in the clear
                step = "signing in"
                smtp.login(cfg.smtp_username or cfg.sender, password)
            step = "sending the message"
            smtp.send_message(msg)
    except (OSError, smtplib.SMTPException) as e:
        raise MailError(f"{cfg.smtp_host}:{cfg.smtp_port} failed while {step}: {e}") from e
