"""A small read-only GitHub client."""

import logging
import time
from datetime import datetime, timezone

import httpx

from .models import Event, Notification, Thread


log = logging.getLogger("gh_digest")


class GitHubError(Exception):
    pass


def parse_time(s: str | None) -> datetime | None:
    return datetime.fromisoformat(s) if s else None


def format_time(t: datetime) -> str:
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


LIST_DISCUSSIONS = """query($o:String!,$r:String!){repository(owner:$o,name:$r){
discussions(first:100,orderBy:{field:UPDATED_AT,direction:DESC}){nodes{number title}}}}"""

GET_DISCUSSION = """query($o:String!,$r:String!,$n:Int!){repository(owner:$o,name:$r){discussion(number:$n){
title body url createdAt author{__typename login}
comments(last:100){nodes{author{__typename login} body url createdAt
replies(last:50){nodes{author{__typename login} body url createdAt}}}}}}}"""


class GitHub:
    retry_wait = 2.0
    limit_wait_left = 300.0  # seconds one run may spend waiting for GitHub's rate limit

    def __init__(self, api_url: str, token: str, transport: httpx.BaseTransport | None = None):
        self.api = api_url.rstrip("/")
        self.login = ""
        self._limited_until = 0.0  # no calls before this time
        self._discussions: dict[str, list[dict]] = {}  # per repo, for one run
        # Redirects are followed because renamed repositories answer with one.
        # httpx drops the token if a redirect leaves the GitHub host.
        self._http = httpx.Client(
            timeout=30,
            follow_redirects=True,
            transport=transport,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "gh-digest",
            },
        )

    def _request(self, method: str, url: str, **kwargs) -> httpx.Response:
        if not url.startswith(self.api + "/"):
            raise GitHubError(f"refusing to call {url}: not the GitHub API")
        path = url.removeprefix(self.api)
        if time.time() < self._limited_until:
            raise GitHubError(f"skipped {path}: still over GitHub's rate limit")
        for attempt in range(3):
            wait = self.retry_wait * 2**attempt
            try:
                r = self._http.request(method, url, **kwargs)
                limit = _rate_limit_wait(r, attempt)
                if r.status_code == 200 and limit is None:
                    return r
                error = GitHubError(f"GitHub {r.status_code} for {path}: {r.text[:300]}")
                if limit is not None:
                    wait = self._spend(limit, last=attempt == 2, error=error)
                elif r.status_code < 500:
                    raise error
            except httpx.HTTPError as e:
                error = GitHubError(f"GitHub request failed for {path}: {e!r}")
            if attempt < 2:
                time.sleep(wait)
        raise error

    def _spend(self, wait: float, last: bool, error: GitHubError) -> float:
        """Takes a rate limit wait out of this run's allowance. When that is not
        possible, stops all calls until the limit ends, because GitHub may ban
        clients that keep calling."""
        if last or wait > self.limit_wait_left:
            self._limited_until = time.time() + wait
            log.warning("still over GitHub's rate limit, making no calls for the next %.0fs", wait)
            raise error
        self.limit_wait_left -= wait
        log.info("GitHub's rate limit reached, waiting %.0fs", wait)
        return wait

    def _get(self, url: str, **params) -> dict:
        return self._request("GET", url, params=params or None).json()

    def _get_all(self, url: str, **params) -> list[dict]:
        r = self._request("GET", url, params=params)
        rows = r.json()
        while "next" in r.links:
            r = self._request("GET", r.links["next"]["url"])
            rows += r.json()
        return rows

    def _graphql(self, query: str, **variables) -> dict:
        r = self._request("POST", f"{self.api}/graphql", json={"query": query, "variables": variables}).json()
        if r.get("errors"):
            raise GitHubError(f"GitHub GraphQL: {r['errors'][0].get('message')}")
        return r["data"]

    def sign_in(self) -> str:
        self.login = self._get(f"{self.api}/user")["login"]
        return self.login

    def notifications(self, since: datetime, include_read: bool) -> list[Notification]:
        params = {"since": format_time(since), "per_page": 50}
        if include_read:
            params["all"] = "true"
        return [
            Notification(
                id=n["id"],
                reason=n["reason"],
                updated_at=parse_time(n["updated_at"]),
                last_read_at=parse_time(n.get("last_read_at")),
                title=n["subject"]["title"],
                url=n["subject"].get("url") or "",
                type=n["subject"]["type"],
                repo=n["repository"]["full_name"],
                repo_url=n["repository"]["html_url"],
            )
            for n in self._get_all(f"{self.api}/notifications", **params)
        ]

    def thread(self, n: Notification, since: datetime) -> Thread:
        """Loads a thread with everything on it newer than since."""
        try:
            if n.type == "Discussion":
                return self._discussion(n, since)
            return self._issue_or_pr(n, since)
        except (KeyError, TypeError, ValueError) as e:
            raise GitHubError(f"unexpected answer from GitHub for {n.title!r}: {e!r}") from e

    def _issue_or_pr(self, n: Notification, since: datetime) -> Thread:
        t = self._get(n.url)
        repo, number = f"{self.api}/repos/{n.repo}", t["number"]
        recent = {"per_page": 100, "since": format_time(since)}
        events = [_comment(c, "comment") for c in self._get_all(f"{repo}/issues/{number}/comments", **recent)]
        if n.type == "PullRequest":
            events += [_comment(c, "code comment") for c in self._get_all(f"{repo}/pulls/{number}/comments", **recent)]
            for r in self._get_all(f"{repo}/pulls/{number}/reviews", per_page=100):
                if not r.get("submitted_at") or (r["state"] == "COMMENTED" and not r.get("body")):
                    continue  # a draft, or a wrapper around code comments already listed
                state = r["state"].lower().replace("_", " ")
                events.append(_comment(r | {"created_at": r["submitted_at"]}, f"review: {state}"))
        if t.get("closed_at"):
            merged = t.get("merged")
            by = t.get("merged_by" if merged else "closed_by") or {}
            events.append(
                Event(by.get("login", "someone"), "merged" if merged else "closed", "", t["html_url"], parse_time(t["closed_at"]))
            )
        author = t.get("user") or {}
        return Thread(
            title=t["title"],
            body=t.get("body") or "",
            url=t["html_url"],
            author=author.get("login", "ghost"),
            author_is_bot=author.get("type") == "Bot",
            created_at=parse_time(t["created_at"]),
            is_open=t["state"] != "closed",
            assignees=[u["login"] for u in t.get("assignees") or []],
            reviewers=[u["login"] for u in t.get("requested_reviewers") or []],
            team_review=bool(t.get("requested_teams")),
            events=[e for e in events if e.at > since],
        )

    def _discussion(self, n: Notification, since: datetime) -> Thread:
        """Finds a discussion by title, because GitHub's notification for one
        carries no link or number."""
        owner, name = n.repo.split("/", 1)
        if n.repo not in self._discussions:
            data = self._graphql(LIST_DISCUSSIONS, o=owner, r=name)
            self._discussions[n.repo] = data["repository"]["discussions"]["nodes"]
        number = next((d["number"] for d in self._discussions[n.repo] if d["title"].strip() == n.title.strip()), None)
        if number is None:
            raise GitHubError(f"no recent discussion titled {n.title!r}")
        d = self._graphql(GET_DISCUSSION, o=owner, r=name, n=number)["repository"]["discussion"]
        events = []
        for c in d["comments"]["nodes"]:
            events.append(_discussion_comment(c, "comment"))
            events += [_discussion_comment(r, "reply") for r in c["replies"]["nodes"]]
        author = d.get("author") or {}
        return Thread(
            title=d["title"],
            body=d.get("body") or "",
            url=d["url"],
            author=author.get("login", "ghost"),
            author_is_bot=author.get("__typename") == "Bot",
            created_at=parse_time(d["createdAt"]),
            events=[e for e in events if e.at > since],
        )


def _rate_limit_wait(r: httpx.Response, attempt: int) -> float | None:
    """How many seconds GitHub wants us to wait, or None if this is not a rate
    limit. A 403 can also mean a missing permission, which waiting won't fix."""
    used_up = r.headers.get("x-ratelimit-remaining") == "0"
    retry_after = r.headers.get("retry-after", "")
    if r.status_code == 200:  # GraphQL reports it inside a normal answer
        if not r.request.url.path.endswith("/graphql"):
            return None
        limited = "rate limit" in str(r.json().get("errors")).lower().replace("_", " ")
    elif r.status_code == 403:
        limited = used_up or bool(retry_after) or "rate limit" in r.text.lower()
    else:
        limited = r.status_code == 429
    if not limited:
        return None
    if retry_after.isdigit():
        return float(retry_after)
    reset = r.headers.get("x-ratelimit-reset", "")
    if used_up and reset.isdigit():
        return max(int(reset) - time.time(), 0) + 1
    return 60.0 * 2**attempt  # GitHub's advice when it gives no time


def _comment(c: dict, kind: str) -> Event:
    user = c.get("user") or {}  # empty when the account was deleted
    return Event(
        user.get("login", "ghost"), kind, c.get("body") or "", c["html_url"], parse_time(c["created_at"]), user.get("type") == "Bot"
    )


def _discussion_comment(c: dict, kind: str) -> Event:
    author = c.get("author") or {}
    return Event(
        author.get("login", "ghost"), kind, c.get("body") or "", c["url"], parse_time(c["createdAt"]), author.get("__typename") == "Bot"
    )
