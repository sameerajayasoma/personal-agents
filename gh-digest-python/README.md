# gh-digest

Reads your GitHub notifications, sorts them with fixed rules and a local model, and emails you what needs attention. Each run does one pass and exits, so any scheduler can start it.

## Run it locally

You need [uv](https://docs.astral.sh/uv/), which also installs Python for you (`brew install uv`), and a local model server that speaks the OpenAI chat API, such as Ollama, LM Studio or llama.cpp. A proxy such as LiteLLM works too.

Run every command from this folder.

1. **Install.**

   ```
   uv sync
   ```

2. **Create your two settings files.**

   ```
   cp config.example.toml config.toml
   cp .env.example .env
   chmod 600 .env
   ```

3. **Edit `config.toml`.** Set your model, your email addresses and your topics.

4. **Fill in `.env`.**

   - `GH_DIGEST_GITHUB_TOKEN`: a **classic** GitHub token, because the notifications API rejects the other kinds. The `notifications` scope is enough for public repositories. Private ones also need `repo`, which allows writing too. If an organization uses SAML sign-in, authorize the token for it.
   - `GH_DIGEST_LLM_API_KEY`: only if your model server needs a key. For LiteLLM, use a virtual key, and set `base_url` to `http://localhost:4000/v1` and `model` to its `model_name` in LiteLLM.
   - `GH_DIGEST_SMTP_PASSWORD`: your mail password. For Gmail, use an app password, not your account password. To avoid Gmail, see "Other ways to send" below.

5. **Check the connections.** This tests GitHub, the model and email one by one, and sends you a test email.

   ```
   uv run gh-digest --check
   ```

6. **Preview a digest.** This prints the last three days. It sends nothing and saves nothing.

   ```
   uv run gh-digest --dry-run --since 72h
   ```

7. **Run it for real.** The first run covers the last 24 hours. Later runs start where the last one stopped.

   ```
   uv run gh-digest
   ```

Without uv, use Python 3.11 or later: `python3 -m venv .venv`, then `.venv/bin/pip install -e .`, then `.venv/bin/gh-digest --check`.

## Other ways to send

**A mail service.** Its key can be limited to sending, so it gives no access to your inbox. For [Resend](https://resend.com), put an API key with sending access in `GH_DIGEST_SMTP_PASSWORD` and use:

```toml
[email]
to = "you@example.com"           # the address you signed up to Resend with
from = "onboarding@resend.dev"   # or an address on your own verified domain
send_with = "resend"
```

This uses Resend's web API, so it also works on networks that block mail ports. To use SMTP instead, set `send_with = "smtp"`, `smtp_host = "smtp.resend.com"` and `smtp_username = "resend"`.

**A local test inbox.** [Mailpit](https://mailpit.axllent.org) catches the email on your Mac and shows it at http://localhost:8025. Nothing is delivered, and no password is needed.

```
brew install mailpit
mailpit
```

```toml
[email]
to = "me@example.com"
from = "gh-digest@example.com"
smtp_host = "localhost"
smtp_port = 1025
```

## What gets in

| Section | What it holds |
| --- | --- |
| Always shown | Mentions of you, replies on your issues, pull requests and discussions, your threads being closed, assignments, review requests, security advisories, and any thread that couldn't be loaded |
| Shown if the model finds it relevant | Other threads you follow and repositories you watch |
| Left out by the model | Titles only, at the bottom of the email, so you can see what it skipped |
| Dropped by rules | Threads with only bot, CI, label or push activity, or only your own comments |

The model never decides whether a direct item is shown. It only writes the summary and picks "Needs a reply" or "Worth reading".

## One email per repository

By default everything arrives in one email. To give your main repositories their own, list them in `config.toml`:

```toml
[email]
separate_repos = ["owner/repo", "another-owner/*"]   # "*" puts all of an owner's repositories in one email
```

Every other repository shares one more email. A listed repository with nothing for you gets no email that run, and any titles the model left out there are listed in the shared one. Use a repository's current name: after a rename, update it here, or its items go to the shared email.

## Tuning

Some review tools post from a person's account, so they don't look like bots. List how their comments start in `ignore_comments`, under `[github]`. Those comments then count as bot activity, even if they mention you, and the person's own comments still come through.

To tune what gets in, change `about_me` and `topics` in `config.toml`, then repeat the preview.

## Good to know

- **No email means nothing needs you.** If a run fails, you get a failure email, and the next run covers the same period without repeating emails that were already sent. If the mail server itself is down, only the log shows it.
- **If the model is down**, the digest still arrives with excerpts instead of summaries.
- **If GitHub limits your requests**, the run waits, up to 5 minutes in total. Threads it still can't load are listed with a note.
- **`state.json` is its memory.** It records what earlier runs handled. If you delete it, the next run covers the last 24 hours again.
- **Notifications you already opened on GitHub** are not included. Set `include_read = true` to change that.
- **Thread text goes to your model server and nowhere else.** Only the finished digest leaves, through your mail server. If that server is a proxy such as LiteLLM, the text goes wherever the proxy sends that model, which can be a cloud provider.
- **Comments are written by strangers.** The model has no tools, sees one thread at a time, and its output is escaped in the email. Links come from GitHub, not from the model.
- **A review request repeats** when the pull request has new activity, until you review it.
- **Long discussions:** it reads the last 100 comments, and the last 50 replies on each. A new reply further back is missed.

## The code

| File | Job |
| --- | --- |
| `cli.py` | Command line and the run itself |
| `config.py` | Settings from `config.toml`, secrets from the environment |
| `github.py` | Reads notifications, threads and discussions |
| `rules.py` | Decides what is always shown, dropped or left to the model |
| `triage.py` | The prompt and the model call |
| `digest.py`, `mailer.py` | Builds and sends the email |
| `state.py` | Remembers what was handled |

Run the tests with `uv run pytest`. They need no network, token or model.
