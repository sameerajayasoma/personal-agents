"""How the GitHub client behaves when GitHub says to slow down."""

import time

import httpx
import pytest
from conftest import HOUR, T0, say

RECENT = T0 - HOUR
ISSUE = "/repos/o/r/issues/1"


@pytest.fixture
def slept(monkeypatch):
    waits = []
    monkeypatch.setattr("gh_digest.github.time.sleep", waits.append)
    return waits


def calls(world, path):
    return sum(r.url.path == path for r in world.requests)


def in_an_hour():
    return {"x-ratelimit-remaining": "0", "x-ratelimit-reset": str(int(time.time()) + 3600)}


@pytest.mark.parametrize(
    ("status", "headers", "message", "expected"),
    [
        (429, {"retry-after": "30"}, "slow down", 30),
        (403, {"retry-after": "30", "x-ratelimit-remaining": "0"}, "slow down", 30),
        (403, {"x-ratelimit-remaining": "0", "x-ratelimit-reset": "+90"}, "API rate limit exceeded", 90),
        (403, {}, "You have exceeded a secondary rate limit", 60),
    ],
)
def test_waits_as_long_as_github_asks_then_loads_the_thread(world, slept, status, headers, message, expected):
    if "x-ratelimit-reset" in headers:
        headers = headers | {"x-ratelimit-reset": str(int(time.time()) + 90)}
    world.issue(1, "Thread", "ann", say("ann", "@sameera ping", RECENT), reason="mention")
    world.first[ISSUE] = [httpx.Response(status, headers=headers, json={"message": message})]
    world.run()
    assert slept == [pytest.approx(expected, abs=3)]
    assert "you were mentioned" in world.last_text() and "Couldn't load" not in world.last_text()


def test_graphql_reports_a_rate_limit_inside_a_normal_answer(world, slept):
    world.note(1, "mention", "Discussion", "Idea")
    limited = {"errors": [{"type": "RATE_LIMITED", "message": "API rate limit exceeded"}]}
    world.first["/graphql"] = [httpx.Response(200, headers={"retry-after": "5"}, json=limited)]
    world.routes["discussions"] = {"data": {"repository": {"discussions": {"nodes": []}}}}
    world.run()
    assert slept == [5] and calls(world, "/graphql") == 2


def test_a_missing_permission_is_not_retried(world, slept):
    world.issue(1, "Private", "ann", reason="mention")
    denied = {"message": "Resource protected by organization SAML enforcement"}
    world.first[ISSUE] = [httpx.Response(403, headers={"x-ratelimit-remaining": "4999"}, json=denied)]
    world.run()
    assert not slept and calls(world, ISSUE) == 1
    assert "Couldn't load the thread" in world.last_text()


def test_a_long_limit_stops_calls_but_still_sends_the_digest(world, slept):
    for n in (1, 2):
        world.issue(n, f"Thread {n}", "ann", say("ann", "@sameera ping", RECENT), reason="mention")
    world.first[ISSUE] = [httpx.Response(403, headers=in_an_hour(), json={"message": "API rate limit exceeded"})]
    world.run()
    assert not slept
    assert calls(world, ISSUE) == 1 and calls(world, "/repos/o/r/issues/2") == 0
    assert world.last_text().count("Couldn't load the thread") == 2


def test_total_waiting_in_one_run_is_capped(world, slept):
    for n in range(1, 5):
        world.issue(n, f"Thread {n}", "ann", say("ann", "@sameera ping", RECENT), reason="mention")
        world.first[f"/repos/o/r/issues/{n}"] = [httpx.Response(429, headers={"retry-after": "120"})]
    world.run()
    assert slept == [120, 120]
    assert world.last_text().count("Couldn't load the thread") == 2
