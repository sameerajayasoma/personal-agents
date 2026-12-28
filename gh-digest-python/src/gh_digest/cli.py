"""Command line entry point and the run itself."""

import argparse
import logging
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import mailer
from .config import Config, ConfigError, load_config, load_dotenv, secret
from .digest import Digest
from .github import GitHub
from .models import Event, Item
from .rules import classify, match_repo
from .state import Seen, State
from .triage import ModelError, Triage

log = logging.getLogger("gh_digest")

# Covers the short delay between a comment and its notification, so nothing
# slips between two runs. The state file removes the repeats.
OVERLAP = timedelta(minutes=15)


def run(
    cfg: Config,
    gh: GitHub,
    triage: Triage,
    state_path: Path,
    now: datetime,
    lookback: timedelta | None = None,
    dry_run: bool = False,
) -> list[Digest]:
    """Does one pass and returns its emails, with everything else last."""
    state = State.load(state_path)
    since = now - lookback if lookback else state.last_run or now - timedelta(hours=24)
    separate = {repo: Digest(_short_name(repo)) for repo in cfg.email.separate_repos}
    rest = Digest("other repositories" if separate else "")

    for n in gh.notifications(since - OVERLAP, cfg.github.include_read):
        prev = None if lookback else state.seen.get(n.id)
        if prev and n.updated_at <= prev.updated_at:
            continue  # already handled by an earlier run
        start = prev.updated_at if prev else since - OVERLAP
        item, assigned = classify(gh, cfg.github, n, start, was_assigned=bool(prev and prev.assigned))
        digest = separate.get(match_repo(cfg.email.separate_repos, n.repo), rest)
        digest.handled[n.id] = Seen(n.updated_at, assigned)
        if item:
            digest.items.append(item)
        else:
            digest.dropped += 1

    for digest in (*separate.values(), rest):
        for item in digest.items:
            try:
                triage.apply(item)
            except ModelError as e:
                digest.model_errors += 1
                log.warning("model failed on %r: %s", item.title, e)
        log.info(
            "%s: %d new notifications: %d need a reply, %d to read, %d left out, %d dropped by rules",
            digest.name or "all repositories", len(digest.handled), len(digest.reply), len(digest.read),
            len(digest.left_out), digest.dropped,
        )  # fmt: skip

    digests = [d for d in separate.values() if not d.is_empty]
    for d in separate.values():
        if d.is_empty:  # no email of its own, so what the model left out is listed with the rest
            rest.absorb(d)
    if rest.is_empty and not digests:
        rest.name = ""  # it now speaks for every repository
    digests.append(rest)
    if dry_run:
        return digests

    for d in digests:
        if not d.is_empty or (cfg.email.send_empty and len(digests) == 1):
            mailer.send(cfg.email, d.subject, d.text(), d.html())
        # Saved after each email, so if a later one fails, the next run retries
        # that one without repeating this one.
        state.seen |= d.handled
        state.save(state_path)
    # Moved only when every email is out, so a retry covers the same period.
    state.last_run = max(now, state.last_run or now)
    state.save(state_path)
    return digests


def _short_name(repo: str) -> str:
    owner, name = repo.split("/")
    return owner if name == "*" else name


def check(cfg: Config) -> bool:
    """Tests each outside connection on its own."""
    login = "you"

    def github() -> str:
        nonlocal login
        gh = GitHub(cfg.github.api_url, secret("GH_DIGEST_GITHUB_TOKEN"))
        login = gh.sign_in()
        gh.notifications(datetime.now(timezone.utc) - timedelta(hours=1), False)
        return f"signed in as {login}"

    def model() -> str:
        now = datetime.now(timezone.utc)
        question = Event("octocat", "comment", f"@{login} can you review the API change by Friday?", "", now)
        item = Item("Test", "", "example/repo", "Issue", why="you were mentioned", must=True, events=[question])
        start = time.monotonic()
        Triage(cfg, login).apply(item)
        return f"{cfg.llm.model} answered in {time.monotonic() - start:.1f}s: {item.summary}"

    def email() -> str:
        mailer.send(cfg.email, "gh-digest test", "If you can read this, email works.")
        return f"test message sent to {cfg.email.to}"

    ok = True
    for name, test in (("github", github), ("model", model), ("email", email)):
        try:
            print(f"ok    {name:<7} {test()}")
        except Exception as e:
            ok = False
            print(f"FAIL  {name:<7} {e or repr(e)}")
    return ok


def parse_duration(s: str) -> timedelta:
    m = re.fullmatch(r"(\d+)([hd])", s)
    if not m:
        raise argparse.ArgumentTypeError("use hours or days, such as 72h or 3d")
    return timedelta(**{"hours" if m[2] == "h" else "days": int(m[1])})


def main() -> None:
    p = argparse.ArgumentParser(prog="gh-digest", description="Email yourself the GitHub notifications that matter.")
    p.add_argument("--config", type=Path, default=Path("config.toml"))
    p.add_argument("--state", type=Path, default=Path("state.json"))
    p.add_argument("--dry-run", action="store_true", help="print the digest; send nothing and save nothing")
    p.add_argument("--since", type=parse_duration, metavar="72h", help="look back this far instead of since the last run")
    p.add_argument("--check", action="store_true", help="test GitHub, the model and email, then exit")
    args = p.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    load_dotenv(Path(".env"))
    try:
        cfg = load_config(args.config)
    except ConfigError as e:
        sys.exit(str(e))
    if args.check:
        sys.exit(0 if check(cfg) else 1)

    try:
        gh = GitHub(cfg.github.api_url, secret("GH_DIGEST_GITHUB_TOKEN"))
        gh.sign_in()
        triage = Triage(cfg, gh.login)
        digests = run(cfg, gh, triage, args.state, datetime.now(timezone.utc), args.since, args.dry_run)
        if args.dry_run:
            print(f"\n{'=' * 70}\n\n".join(f"Subject: {d.subject}\n\n{d.text()}" for d in digests))
    except Exception as e:
        log.error("run failed: %s", e, exc_info=not isinstance(e, ConfigError))
        if not args.dry_run:
            _report_failure(cfg, e)
        sys.exit(1)


def _report_failure(cfg: Config, error: Exception) -> None:
    # Silence should mean "nothing needs you", never "it broke".
    body = (
        "The digest run failed, so you may be missing notifications.\n\n"
        f"{type(error).__name__}: {error}\n\nThe next run will cover the same period."
    )
    try:
        mailer.send(cfg.email, "gh-digest failed", body)
    except Exception as e:
        log.error("could not email the failure either: %s", e)
