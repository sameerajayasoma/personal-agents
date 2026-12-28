import json
import smtplib

import httpx
import pytest

from gh_digest import mailer
from gh_digest.config import ConfigError, EmailConfig
from gh_digest.mailer import MailError


@pytest.fixture
def calls(monkeypatch):
    calls = []

    class FakeSMTP:
        kind = "plain"

        def __init__(self, *args, **kwargs):
            calls.append(self.kind)

        def __enter__(self):
            return self

        def __exit__(self, *args): ...

        def starttls(self, context):
            calls.append("starttls")

        def login(self, user, password):
            calls.append(("login", user, password))

        def send_message(self, msg):
            calls.append("sent")

    class FakeSMTPSSL(FakeSMTP):
        kind = "tls"

    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(smtplib, "SMTP_SSL", FakeSMTPSSL)
    monkeypatch.setenv("GH_DIGEST_SMTP_PASSWORD", "ab cd")
    return calls


@pytest.mark.parametrize(
    ("host", "port", "username", "expected"),
    [
        ("smtp.gmail.com", 587, "", ["plain", "starttls", ("login", "me@example.com", "abcd"), "sent"]),
        ("smtp.resend.com", 587, "resend", ["plain", "starttls", ("login", "resend", "ab cd"), "sent"]),
        ("smtp.resend.com", 465, "resend", ["tls", ("login", "resend", "ab cd"), "sent"]),
        ("localhost", 1025, "", ["plain", "sent"]),
    ],
)
def test_signs_in_only_after_encryption(calls, host, port, username, expected):
    mailer.send(EmailConfig("you@example.com", "me@example.com", host, port, username), "s", "t")
    assert calls == expected


def test_an_smtp_failure_names_the_step(calls, monkeypatch):
    def drop(self, context):
        raise smtplib.SMTPServerDisconnected("Connection unexpectedly closed")

    monkeypatch.setattr(smtplib.SMTP, "starttls", drop)
    with pytest.raises(MailError, match="mail.example.com:587 failed while switching to encryption"):
        mailer.send(EmailConfig("a@example.com", "b@example.com", "mail.example.com"), "s", "t")


def test_resend_web_api(calls, monkeypatch):
    requests, answer = [], httpx.Response(200, json={"id": "1"})
    real_client = httpx.Client

    def handler(request):
        requests.append(request)
        return answer

    monkeypatch.setattr(httpx, "post", lambda url, timeout, **kw: real_client(transport=httpx.MockTransport(handler)).post(url, **kw))
    cfg = EmailConfig("you@example.com", "onboarding@resend.dev", send_with="resend")
    mailer.send(cfg, "Subject", "text", "<p>html</p>")
    assert str(requests[0].url) == "https://api.resend.com/emails"
    assert requests[0].headers["authorization"] == "Bearer ab cd"
    assert json.loads(requests[0].content) == {
        "from": "gh-digest <onboarding@resend.dev>", "to": ["you@example.com"],
        "subject": "Subject", "text": "text", "html": "<p>html</p>",
    }  # fmt: skip
    assert calls == []  # no SMTP

    answer = httpx.Response(403, json={"message": "You can only send testing emails to your own email address"})
    with pytest.raises(MailError, match="403.*your own email address"):
        mailer.send(cfg, "s", "t")


def test_email_settings_are_checked():
    with pytest.raises(ConfigError, match="smtp_host"):
        EmailConfig("a@example.com", "b@example.com")
    with pytest.raises(ConfigError, match="send_with"):
        EmailConfig("a@example.com", "b@example.com", send_with="resnd")
    for repos in (["openriti"], "acme/main"):  # no owner, or not a list
        with pytest.raises(ConfigError, match="separate_repos"):
            EmailConfig("a@example.com", "b@example.com", send_with="resend", separate_repos=repos)
