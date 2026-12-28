"""A fake GitHub, model server and mail server, so tests need no network."""

import json
import socketserver
import threading
from datetime import datetime, timedelta, timezone
from email import message_from_bytes, policy

import httpx
import pytest

from gh_digest.cli import run
from gh_digest.config import Config, EmailConfig, LLMConfig
from gh_digest.github import GitHub
from gh_digest.triage import Triage

T0 = datetime(2026, 12, 27, 15, 0, tzinfo=timezone.utc)  # first run
HOUR = timedelta(hours=1)
API = "https://api.github.com"
TOKEN = "ghp_test_secret"
WEB = "https://github.com/o/r"


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def say(by, body, at, kind="User"):
    return {"user": {"login": by, "type": kind}, "body": body, "html_url": f"{WEB}/c/{by}", "created_at": iso(at)}


class SMTPHandler(socketserver.StreamRequestHandler):
    def handle(self):
        self.wfile.write(b"220 hi\r\n")
        for line in self.rfile:
            command = line[:4].upper()
            if command == b"QUIT":
                self.wfile.write(b"221 bye\r\n")
                return
            if command == b"DATA":
                if self.server.broken:
                    self.wfile.write(b"554 no\r\n")
                    continue
                self.wfile.write(b"354 go\r\n")
                body = b""
                while (chunk := self.rfile.readline()) != b".\r\n":
                    body += chunk.removeprefix(b".")
                self.server.mails.append(message_from_bytes(body, policy=policy.default))
            self.wfile.write(b"250 ok\r\n")


class World:
    def __init__(self, tmp_path, smtp):
        self.smtp, self.mails = smtp, smtp.mails
        self.state = tmp_path / "data" / "state.json"
        self.now = T0
        self.notes = []
        self.routes = {}  # GitHub path -> JSON
        self.redirects = {}  # GitHub path -> URL
        self.first = {}  # GitHub path -> responses to give before the normal one
        self.requests = []  # everything sent to GitHub
        self.prompts = []  # everything sent to the model
        self.answer = {"attention": "reply", "summary": "S", "next_step": "N"}  # dict, text or status code
        self.cfg = Config(
            llm=LLMConfig(model="m", base_url="http://model/v1"),
            email=EmailConfig(to="me@example.com", sender="bot@example.com", smtp_host="127.0.0.1", smtp_port=smtp.server_address[1]),
            topics=["Agents as a first-class concept"],
        )

    def github(self, request):
        self.requests.append(request)
        path = request.url.path
        if self.first.get(path):
            return self.first[path].pop(0)
        if path in self.redirects:
            return httpx.Response(301, headers={"Location": self.redirects[path]})
        if request.headers.get("Authorization") != f"Bearer {TOKEN}":
            return httpx.Response(401)
        if path == "/user":
            return httpx.Response(200, json={"login": "sameera"})
        if path == "/notifications":  # one per page, to exercise paging
            since = request.url.params["since"]
            live = [n for n in self.notes if n["updated_at"] > since]
            page = int(request.url.params.get("page", 0))
            more = f'<{API}/notifications?since={since}&page={page + 1}>; rel="next"'
            return httpx.Response(200, json=live[page : page + 1], headers={"Link": more} if page + 1 < len(live) else {})
        if path == "/graphql":
            path = "discussion" if "discussion(number" in json.loads(request.content)["query"] else "discussions"
        if path in self.routes:
            return httpx.Response(200, json=self.routes[path])
        return httpx.Response(200, json=[]) if path.endswith(("/comments", "/reviews")) else httpx.Response(404)

    def model(self, request):
        self.prompts.append(request)
        if isinstance(self.answer, int):
            return httpx.Response(self.answer, text="model down")
        content = self.answer if isinstance(self.answer, str) else json.dumps(self.answer)
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    def prompt_text(self):
        return "\n".join(json.loads(p.content)["messages"][1]["content"] for p in self.prompts)

    def note(self, id, reason, type, title, path="", at=T0 - HOUR, repo="o/r"):
        self.notes.append(
            {
                "id": str(id), "reason": reason, "updated_at": iso(at), "last_read_at": None,
                "subject": {"title": title, "url": f"{API}/repos/{repo}/{path}" if path else None, "type": type},
                "repository": {"full_name": repo, "html_url": f"https://github.com/{repo}"},
            }
        )  # fmt: skip

    def issue(self, n, title, by, *comments, reason=None, at=T0 - HOUR, repo="o/r", **extra):
        """Adds an issue, and a notification for it when a reason is given."""
        if reason:
            self.note(n, reason, "Issue", title, f"issues/{n}", at, repo)
        self.routes[f"/repos/{repo}/issues/{n}"] = {
            "number": n, "title": title, "html_url": f"{WEB}/issues/{n}", "state": "open", "body": "original",
            "user": {"login": by, "type": "User"}, "created_at": iso(T0 - 900 * HOUR), **extra,
        }  # fmt: skip
        self.routes[f"/repos/{repo}/issues/{n}/comments"] = list(comments)

    def run(self, **kwargs):
        gh = GitHub(API, TOKEN, httpx.MockTransport(self.github))
        gh.retry_wait = 0
        triage = Triage(self.cfg, gh.sign_in(), httpx.MockTransport(self.model))
        return run(self.cfg, gh, triage, self.state, self.now, **kwargs)

    def last_text(self):
        return self.mails[-1].get_body(("plain",)).get_content()

    def last_html(self):
        return self.mails[-1].get_body(("html",)).get_content()


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.delenv("GH_DIGEST_LLM_API_KEY", raising=False)  # the developer's own key
    with socketserver.ThreadingTCPServer(("127.0.0.1", 0), SMTPHandler) as server:
        server.daemon_threads, server.mails, server.broken = True, [], False
        threading.Thread(target=server.serve_forever, daemon=True).start()
        yield World(tmp_path, server)
        server.shutdown()
