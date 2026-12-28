"""One email for each main repository, and one for everything else."""

import pytest
from conftest import HOUR, T0, say

from gh_digest import mailer
from gh_digest.mailer import MailError

RECENT = T0 - HOUR
SKIP = {"attention": "skip", "summary": "", "next_step": ""}


@pytest.fixture
def split(world):
    world.cfg.email.separate_repos = ["acme/main", "acme/spec"]
    return world


def mention(world, n, title, repo, at=RECENT):
    world.issue(n, title, "ann", say("ann", "@sameera ping", at), reason="mention", at=at, repo=repo)


def chatter(world, n, title, repo):
    world.issue(n, title, "ann", say("ann", "hello", RECENT), reason="subscribed", repo=repo)


def subjects(world):
    return [m["Subject"] for m in world.mails]


def texts(world):
    return [m.get_body(("plain",)).get_content() for m in world.mails]


def test_each_main_repository_gets_its_own_email(split):
    mention(split, 1, "In other", "o/r")
    mention(split, 2, "In spec", "acme/spec")
    mention(split, 3, "In main", "Acme/Main")  # GitHub names ignore case
    mention(split, 4, "In other too", "acme/tools")
    split.run()
    assert subjects(split) == [
        "GitHub main: 1 to reply, 0 to read",
        "GitHub spec: 1 to reply, 0 to read",
        "GitHub other repositories: 2 to reply, 0 to read",
    ]
    main, spec, other = texts(split)
    assert "In main" in main and "In spec" not in main and "In other" not in main
    assert "In spec" in spec and "In main" not in spec and "In other" not in spec
    assert "In other" in other and "In other too" in other and "In main" not in other and "In spec" not in other


def test_a_whole_owner_can_share_one_email(split):
    split.cfg.email.separate_repos = ["acme/*"]
    mention(split, 1, "In main", "acme/main")
    mention(split, 2, "In spec", "acme/spec")
    split.run()
    assert subjects(split) == ["GitHub acme: 2 to reply, 0 to read"]


def test_a_quiet_repository_gets_no_email_but_its_left_out_titles_are_listed(split):
    split.answer = SKIP
    chatter(split, 1, "Skipped in main", "acme/main")
    mention(split, 2, "In other", "o/r")
    split.run()
    assert subjects(split) == ["GitHub other repositories: 0 to reply, 1 to read"]
    assert "Skipped in main (acme/main)" in texts(split)[0].partition("LEFT OUT BY THE MODEL")[2]


def test_a_failed_email_does_not_repeat_the_ones_already_sent(split, monkeypatch):
    mention(split, 1, "In main", "acme/main")
    mention(split, 2, "In spec", "acme/spec")
    mention(split, 3, "In other", "o/r")
    real, broken = mailer.send, True

    def send(cfg, subject, *rest):
        if broken and "spec" in subject:
            raise MailError("down")
        real(cfg, subject, *rest)

    monkeypatch.setattr(mailer, "send", send)
    with pytest.raises(MailError):
        split.run()
    assert len(split.mails) == 1
    broken, split.now = False, T0 + HOUR
    split.run()
    assert [s.split(":")[0] for s in subjects(split)] == ["GitHub main", "GitHub spec", "GitHub other repositories"]
    split.now = T0 + 2 * HOUR
    split.run()
    assert len(split.mails) == 3


def test_a_failure_after_an_earlier_run_still_covers_the_same_period(split, monkeypatch):
    split.run()  # nothing new, so this only sets the time of the last run
    mention(split, 1, "In main", "acme/main", at=T0 + HOUR)
    mention(split, 2, "In spec", "acme/spec", at=T0 + HOUR)
    real, broken = mailer.send, True

    def send(cfg, subject, *rest):
        if broken and "spec" in subject:
            raise MailError("down")
        real(cfg, subject, *rest)

    monkeypatch.setattr(mailer, "send", send)
    split.now = T0 + 2 * HOUR
    with pytest.raises(MailError):
        split.run()
    broken, split.now = False, T0 + 50 * HOUR  # long after the usual 24 hours
    split.run()
    assert [s.split(":")[0] for s in subjects(split)] == ["GitHub main", "GitHub spec"]


def test_send_empty_sends_one_email_only_when_nothing_else_went_out(split):
    split.cfg.email.send_empty = True
    split.run()
    assert subjects(split) == ["GitHub: nothing needs you"]
    mention(split, 1, "In main", "acme/main", at=T0 + HOUR)
    split.now = T0 + 2 * HOUR
    split.run()
    assert subjects(split)[1:] == ["GitHub main: 1 to reply, 0 to read"]
