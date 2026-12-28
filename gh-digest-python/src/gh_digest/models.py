"""The data that moves between the steps."""

from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class Notification:
    id: str
    reason: str
    updated_at: datetime
    last_read_at: datetime | None
    title: str
    url: str  # empty for discussions
    type: str
    repo: str
    repo_url: str


@dataclass
class Event:
    """One new thing that happened on a thread."""

    author: str
    kind: str
    body: str
    url: str
    at: datetime
    is_bot: bool = False


@dataclass
class Thread:
    """The part of an issue, pull request or discussion the rules look at."""

    title: str
    body: str
    url: str
    author: str
    author_is_bot: bool
    created_at: datetime
    is_open: bool = True
    assignees: list[str] = field(default_factory=list)
    reviewers: list[str] = field(default_factory=list)
    team_review: bool = False
    events: list[Event] = field(default_factory=list)


@dataclass
class Item:
    """A notification that made it into the digest."""

    title: str
    url: str
    repo: str
    type: str
    why: str = ""  # plain reason it is here
    must: bool = False  # the rules say show it; the model cannot drop it
    note: str = ""  # something you should know, e.g. details failed to load
    opened_by: str = ""
    body: str = ""
    is_new: bool = False
    events: list[Event] = field(default_factory=list)

    # From the model
    attention: str = "read"
    summary: str = ""
    next_step: str = ""
