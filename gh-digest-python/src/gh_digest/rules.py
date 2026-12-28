"""The fixed rules that decide what is in the digest."""

import logging
import re
from datetime import datetime

from .config import GitHubConfig
from .github import GitHub, GitHubError
from .models import Event, Item, Notification

log = logging.getLogger("gh_digest")

# Notification types that are never about a conversation.
SKIP_TYPES = {"CheckSuite", "WorkflowRun"}

# GitHub's own reasons that point at you. Only trusted when the thread itself
# could not be loaded: GitHub keeps "mention" on a thread forever after the
# first mention, so the thread's new comments are the better evidence.
DIRECT_REASONS = {
    "assign": "assigned to you",
    "author": "activity on your thread",
    "mention": "you were mentioned",
    "team_mention": "your team was mentioned",
    "review_requested": "your review was requested",
    "approval_requested": "your deployment approval was requested",
    "security_alert": "security alert",
}

TYPE_NAMES = {"PullRequest": "pull request", "Issue": "issue", "Discussion": "discussion"}

TEAM_MENTION = re.compile(r"(^|[^\w@/])@[\w-]+/[\w-]+")


def classify(
    gh: GitHub, cfg: GitHubConfig, n: Notification, since: datetime, was_assigned: bool
) -> tuple[Item | None, bool]:
    """Applies the rules to everything newer than since.

    Returns the item, or None when nothing needs a person's attention, and
    whether the thread is assigned to you.
    """
    if n.type in SKIP_TYPES or n.reason == "ci_activity" or match_repo(cfg.ignore_repos, n.repo):
        return None, False
    if n.last_read_at and not cfg.include_read:
        since = max(since, n.last_read_at)  # you already read up to here on github.com

    item = Item(title=n.title, url=n.repo_url, repo=n.repo, type=n.type)
    if n.type not in TYPE_NAMES:  # releases, commits, security alerts: only the title is used
        item.must = n.reason in DIRECT_REASONS
        item.why = DIRECT_REASONS.get(n.reason, "from a repository you watch")
        if n.type == "RepositoryAdvisory":
            # GitHub sends these with the same reason as any watched activity,
            # and a title is too little for the model to turn one down.
            item.must, item.why, item.url = True, "security advisory", f"{n.repo_url}/security/advisories"
        return item, False
    if n.type == "Discussion":
        item.url = f"{n.repo_url}/discussions"

    try:
        t = gh.thread(n, since)
    except GitHubError as e:
        # Always show it. A lookup problem must not hide something from you, and
        # the model would have only the title to judge by.
        log.warning("details for %r: %s", n.title, e)
        item.must = True
        item.why = DIRECT_REASONS.get(n.reason, "new activity")
        item.note = "Couldn't load the thread, so open it to check."
        return item, False

    me = gh.login.lower()
    mine = t.author.lower() == me
    assigned = _has(t.assignees, me)
    item.title, item.url, item.opened_by, item.body = t.title, t.url, t.author, t.body
    item.is_new = t.created_at > since and not mine
    item.events = sorted((e for e in t.events if _counts(cfg, e, me)), key=lambda e: e.at)
    if item.events:
        item.url = item.events[0].url or item.url  # start reading at the first new thing

    texts = [e.body for e in item.events] + ([t.body] if item.is_new else [])
    team_mentioned = any(TEAM_MENTION.search(s) for s in texts)

    if any(mentions(s, me) for s in texts):
        why = "you were mentioned"
    elif t.is_open and _has(t.reviewers, me):  # repeats with new activity until you review
        why = "your review was requested"
    elif t.is_open and n.reason == "review_requested" and t.team_review:
        why = "your team's review was requested"
    elif n.reason == "team_mention" and team_mentioned:
        why = "your team was mentioned"
    elif mine and item.events:
        why = f"new activity on your {TYPE_NAMES[n.type]}"
    elif t.is_open and assigned and (item.events or not was_assigned):
        why = "assigned to you"
    else:
        why = ""
    if why:
        item.must, item.why = True, why
        return item, assigned

    if not item.events:
        if not item.is_new:
            return None, assigned  # only bots, labels, pushes or your own activity
        if t.author_is_bot or _has(cfg.ignore_users, t.author):
            return None, assigned  # a bot opened it and nobody has replied
    item.why = "from a repository you watch" if n.reason == "subscribed" else "new reply on a thread you're part of"
    return item, assigned


def mentions(text: str, login: str) -> bool:
    """True if text mentions login outside a quoted line."""
    if not login:
        return False
    pattern = re.compile(rf"(^|[^\w@/.-])@{re.escape(login)}($|[^\w/-])", re.IGNORECASE)
    return any(pattern.search(line) for line in text.splitlines() if not line.lstrip().startswith(">"))


def _counts(cfg: GitHubConfig, e: Event, me: str) -> bool:
    if e.author.lower() == me:
        return False
    if e.kind in ("closed", "merged"):
        return True  # worth knowing even when a bot did it
    if e.body.lstrip().startswith(tuple(cfg.ignore_comments)):
        return False  # a tool posting from a person's account
    return not (e.is_bot or e.author.endswith("[bot]") or _has(cfg.ignore_users, e.author))


def _has(logins: list[str], login: str) -> bool:
    return login.lower() in (x.lower() for x in logins)


def match_repo(patterns: list[str], repo: str) -> str | None:
    """The first pattern that covers repo. A pattern is "owner/repo" or "owner/*"."""
    owner = repo.split("/")[0]
    return next((p for p in patterns if _has([repo, f"{owner}/*"], p)), None)
