"""Turns the sorted items into an email."""

from dataclasses import dataclass, field
from html import escape

from .models import Item
from .state import Seen


@dataclass
class Digest:
    """One email. A run makes one for each of your separate_repos, and one for
    everything else."""

    name: str = ""  # which repositories it covers, for the subject
    items: list[Item] = field(default_factory=list)
    dropped: int = 0  # removed by the rules
    model_errors: int = 0
    handled: dict[str, Seen] = field(default_factory=dict)  # what to remember once it is sent

    def absorb(self, other: "Digest") -> None:
        self.items += other.items
        self.dropped += other.dropped
        self.model_errors += other.model_errors
        self.handled |= other.handled

    def _section(self, attention: str) -> list[Item]:
        # Direct ones first in each section.
        return sorted((i for i in self.items if i.attention == attention), key=lambda i: not i.must)

    @property
    def reply(self) -> list[Item]:
        return self._section("reply")

    @property
    def read(self) -> list[Item]:
        return self._section("read")

    @property
    def left_out(self) -> list[Item]:
        return self._section("skip")

    @property
    def is_empty(self) -> bool:
        return not (self.reply or self.read)

    @property
    def subject(self) -> str:
        label = f"GitHub {self.name}" if self.name else "GitHub"
        if self.is_empty:
            return f"{label}: nothing needs you"
        return f"{label}: {len(self.reply)} to reply, {len(self.read)} to read"

    @property
    def warning(self) -> str:
        if not self.model_errors:
            return ""
        return (
            f"The local model failed on {self.model_errors} item(s). "
            "Those show an excerpt and are listed under Worth reading."
        )

    @property
    def footer(self) -> str:
        return f"{self.dropped} more had only bot, CI, label or your own activity."

    def text(self) -> str:
        out = [self.warning, ""] if self.warning else []
        for name, items in (("NEEDS A REPLY", self.reply), ("WORTH READING", self.read)):
            if items:
                out += [name, ""]
            for i in items:
                out += [f"* {i.title}", f"  {i.repo}, {i.why}"]
                out += [f"  {s}" for s in (i.summary, i.note) if s]
                if i.next_step:
                    out.append(f"  Next: {i.next_step}")
                out += [f"  {i.url}", ""]
        if self.is_empty:
            out += ["Nothing needs your attention.", ""]
        if self.left_out:
            out += ["LEFT OUT BY THE MODEL", ""]
            for i in self.left_out:
                out += [f"* {i.title} ({i.repo})", f"  {i.url}"]
            out.append("")
        return "\n".join(out + [self.footer, ""])

    def html(self) -> str:
        """Every value is escaped, so nothing written in a GitHub comment or by
        the model can add markup or links to the email."""
        out = []
        if self.warning:
            out.append(f"<p><b>{escape(self.warning)}</b></p>")
        for name, items in (("Needs a reply", self.reply), ("Worth reading", self.read)):
            if items:
                out.append(f'<h2 style="font-size:18px">{name}</h2>')
            out += [_item_html(i) for i in items]
        if self.is_empty:
            out.append("<p>Nothing needs your attention.</p>")
        if self.left_out:
            rows = "".join(f"<li>{_link(i)} ({escape(i.repo)})</li>" for i in self.left_out)
            out.append(
                '<h2 style="font-size:15px">Left out by the model</h2>'
                f'<ul style="font-size:13px;padding-left:18px">{rows}</ul>'
            )
        out.append(f'<p style="font-size:13px;opacity:.7">{escape(self.footer)}</p>')
        style = "font:15px/1.5 -apple-system,Segoe UI,sans-serif;max-width:640px;margin:0 auto;padding:16px"
        return f'<!doctype html><html><body style="{style}">\n' + "\n".join(out) + "\n</body></html>"


def _link(i: Item, style: str = "") -> str:
    url = i.url if i.url.startswith("https://") else "https://github.com/notifications"
    return f'<a href="{escape(url)}" style="{style}">{escape(i.title)}</a>'


def _item_html(i: Item) -> str:
    row = '<div style="margin-top:4px">'
    out = [
        '<div style="margin:0 0 20px">',
        _link(i, "font-weight:600;font-size:16px"),
        f'<div style="font-size:13px;opacity:.7">{escape(i.repo)} · {escape(i.why)}</div>',
    ]
    if i.summary:
        out.append(f"{row}{escape(i.summary)}</div>")
    if i.note:
        out.append(f"{row}<em>{escape(i.note)}</em></div>")
    if i.next_step:
        out.append(f"{row}<b>Next:</b> {escape(i.next_step)}</div>")
    return "".join(out) + "</div>"
