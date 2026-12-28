"""Settings from a TOML file, secrets from the environment."""

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path


class ConfigError(Exception):
    pass


@dataclass
class GitHubConfig:
    api_url: str = "https://api.github.com"
    ignore_repos: list[str] = field(default_factory=list)
    ignore_users: list[str] = field(default_factory=list)
    ignore_comments: list[str] = field(default_factory=list)  # how automated comments start
    include_read: bool = False

    def __post_init__(self):
        # An empty text would match every comment.
        if not isinstance(self.ignore_comments, list) or not all(self.ignore_comments):
            raise ConfigError("github.ignore_comments must be a list of texts, none of them empty")


@dataclass
class LLMConfig:
    model: str
    base_url: str = "http://localhost:11434/v1"  # any OpenAI-compatible server or proxy
    timeout_seconds: int = 300


@dataclass
class EmailConfig:
    to: str
    sender: str  # "from" in the file
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""  # defaults to the sender address
    send_empty: bool = False
    send_with: str = "smtp"  # or "resend", for its web API
    separate_repos: list[str] = field(default_factory=list)  # each gets its own email

    def __post_init__(self):
        # A wrong name would never match, and you would only notice a missing email.
        if not isinstance(self.separate_repos, list) or any(str(r).count("/") != 1 for r in self.separate_repos):
            raise ConfigError('email.separate_repos must be a list of "owner/repo" or "owner/*"')
        if self.send_with not in ("smtp", "resend"):
            raise ConfigError(f'email.send_with must be "smtp" or "resend", not "{self.send_with}"')
        if self.send_with == "smtp" and not self.smtp_host:
            raise ConfigError("email.smtp_host is missing")


@dataclass
class Config:
    llm: LLMConfig
    email: EmailConfig
    github: GitHubConfig = field(default_factory=GitHubConfig)
    about_me: str = ""
    topics: list[str] = field(default_factory=list)


def load_config(path: Path) -> Config:
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ConfigError(f"{path} not found. Copy config.example.toml to {path} and edit it.") from None
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"{path}: {e}") from None
    email = dict(raw.pop("email", {}))
    if "from" in email:
        email["sender"] = email.pop("from")
    try:
        return Config(
            github=GitHubConfig(**raw.pop("github", {})),
            llm=LLMConfig(**raw.pop("llm", {})),
            email=EmailConfig(**email),
            **raw,
        )
    except TypeError as e:  # a missing setting or a misspelled one
        raise ConfigError(f"{path}: {str(e).split('() ')[-1]}") from None


def load_dotenv(path: Path) -> None:
    """Reads KEY=VALUE lines. Real environment variables win over the file."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        key, eq, value = line.strip().partition("=")
        if eq and not key.startswith("#"):
            os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


def secret(name: str, required: bool = True) -> str:
    value = os.environ.get(name, "").strip()
    if required and not value:
        raise ConfigError(f"{name} is not set. Put it in .env or in the environment.")
    return value
