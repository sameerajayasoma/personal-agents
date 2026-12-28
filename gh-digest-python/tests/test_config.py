import os
from pathlib import Path

import pytest

from gh_digest.config import ConfigError, GitHubConfig, load_config, load_dotenv

EXAMPLE = Path(__file__).parent.parent / "config.example.toml"


def test_example_config_loads():
    cfg = load_config(EXAMPLE)
    assert cfg.llm.model and cfg.email.sender and cfg.topics


@pytest.mark.parametrize(("old", "new", "word"), [("model =", "modle =", "modle"), ("to =", "# to =", "to")])
def test_mistakes_are_named(tmp_path, old, new, word):
    path = tmp_path / "config.toml"
    path.write_text(EXAMPLE.read_text().replace(f"\n{old}", f"\n{new}"))
    with pytest.raises(ConfigError, match=word):
        load_config(path)


@pytest.mark.parametrize("starts", [[""], "🤖"])  # either one would drop comments nobody meant to drop
def test_ignore_comments_is_checked(starts):
    with pytest.raises(ConfigError, match="ignore_comments"):
        GitHubConfig(ignore_comments=starts)


def test_dotenv(tmp_path, monkeypatch):
    monkeypatch.setattr(os, "environ", {"KEPT": "from env"})
    (tmp_path / ".env").write_text('# note\nKEPT=file\nPLAIN=ab=c\nQUOTED="a b"\n\n')
    load_dotenv(tmp_path / ".env")
    assert os.environ == {"KEPT": "from env", "PLAIN": "ab=c", "QUOTED": "a b"}
