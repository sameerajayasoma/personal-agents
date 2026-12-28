# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

gh-digest reads GitHub notifications, sorts them with fixed rules and a local model, and emails what needs attention. Each run does one pass and exits. See `README.md` for setup, mail options and what gets into the digest.

## Commands

```
uv sync                                                # install
uv run pytest                                          # all tests; no network, token or model needed
uv run pytest tests/test_digest.py::test_mentions      # one test
uv run gh-digest --dry-run --since 24h                 # preview with real data; sends and saves nothing
```

- `uv run gh-digest` sends real email and updates `state.json`. `uv run gh-digest --check` also sends a real test email. Use `--dry-run` to try a change.
- A dry run calls the local model once per thread, so it can take several minutes. A shorter `--since` is faster.
- `config.toml`, `.env` and `state.json` are the user's live files and are not in version control. Don't print `.env`.
- No linter or formatter is configured. `# fmt: skip` marks hand-laid-out blocks to leave alone.

## Architecture

`run()` in `cli.py` is the whole pipeline: fetch notifications, `classify()` each one (`rules.py`), `Triage.apply()` on what is left (`triage.py`), build one `Digest` per email, send, save state. The dataclasses in `models.py` are what passes between steps: `Notification` → `Thread` with `Event`s → `Item`.

This is a fixed workflow, not an agent, on purpose. The model gets one bounded question per thread and never chooses a step.

### Rules to keep

**Rules decide, the model advises.** `Item.must` is set only in `rules.py`. For those items `skip` is left out of the model's schema, and `Triage.apply()` overrides it if it comes back anyway.

**Failures show more, never less.** A thread that can't be loaded gets `must = True` and a note. A model failure leaves an excerpt under "Worth reading". A failed run sends a failure email, because no email has to mean nothing needs attention.

**State is saved only after sending.** `state.seen` is saved after each email, so a retry doesn't repeat the ones already sent. `state.last_run` moves only once every email is out, so a retry covers the same period.

**GitHub text is untrusted.** One thread per model call, no tools, and every value in the HTML email is escaped. Links come from GitHub, never from the model. The token goes only to the GitHub API, and the model client uses `trust_env=False` so thread text never passes through a proxy.

### Things that are easy to get wrong

- **GitHub's `reason` is sticky:** a thread keeps `mention` after the first mention. `classify()` looks at the new events instead, and uses `DIRECT_REASONS` only when there is no thread to inspect.
- **Runs overlap by 15 minutes** (`OVERLAP`) to catch late notifications. `state.seen`, keyed by notification id, removes the repeats. `--since` ignores `seen`.
- **`RepositoryAdvisory` arrives as plain `subscribed` activity with no URL,** so `classify()` marks it `must` by type. Only its title is available.
- **Automated comments can come from a person's account.** `ignore_comments` matches how a comment starts. `ignore_users` would hide that person's real comments and mentions too.
- **Discussion notifications carry no number or link.** They are found by title among the repository's 100 most recently updated discussions, through GraphQL.
- **Every GitHub call goes through `GitHub._request()`,** which handles rate limits: up to 300 seconds of waiting per run, then no calls until the limit ends. GraphQL can report a rate limit inside a `200`. A plain 403 is a permission problem and is not retried.
- **One email per repository:** each `email.separate_repos` entry gets its own `Digest`, and `rest` covers everything else. A listed repository with nothing to show is folded into `rest`, which is always last and the only one that can be empty.
- **Config tables are passed straight to the dataclasses in `config.py`.** A new setting is a new field there, plus a line in `config.example.toml`, which a test loads. Unknown keys raise `ConfigError`.
- **`GH_DIGEST_LLM_API_KEY` is optional.** `Triage` sends it as a bearer token when it is set, for proxies such as LiteLLM. A plain local server needs none.
- **`GH_DIGEST_SMTP_PASSWORD` also holds the Resend API key** when `send_with = "resend"`.

## Tests

Most tests run the whole pipeline through the `world` fixture in `tests/conftest.py`, which fakes GitHub, the model and the mail server:

- `world.issue(...)` and `world.note(...)` add threads and notifications.
- `world.answer` sets the model's reply: a dict, raw text or an HTTP status code.
- `world.first[path]` queues responses to give before the normal one.
- `world.run()` does one pass. Then check `world.mails` or `world.last_text()`.

To test a rule, set `world.answer` to `skip`: whatever still shows up was protected by the rules, not by the model.
