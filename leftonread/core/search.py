"""Text search over conversation messages (Finder).

Plain text is matched as a case-insensitive substring by default; options turn
on case sensitivity, whole-word matching and regular expressions. The scan
itself lives in ``Project.search``; this module builds the pattern and the
result snippets.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

from .model import ASSISTANT, USER

DEFAULT_ROLES = frozenset({USER, ASSISTANT})
SNIPPET_WIDTH = 60


class SearchError(ValueError):
    """The search can't be compiled (a bad regex). ``position`` is a 0-based
    character offset, or None when unknown."""

    def __init__(self, message: str, position: int | None = None):
        where = f" (at character {position + 1})" if position is not None else ""
        super().__init__(f"{message}{where}")
        self.position = position


@dataclass(frozen=True)
class SearchOptions:
    text: str
    case_sensitive: bool = False
    whole_word: bool = False
    regex: bool = False
    roles: frozenset[str] = field(default=DEFAULT_ROLES)


def compile_search(options: SearchOptions) -> re.Pattern[str]:
    """The pattern for ``options``. Raises SearchError for an empty search or a bad regex."""
    if options.text == "":
        raise SearchError("Nothing to search for")
    if options.regex:
        try:
            re.compile(options.text)
        except re.error as e:
            raise SearchError(f"Invalid regex: {e.msg}", e.pos) from None
        body = options.text
    else:
        body = re.escape(options.text)
    if options.whole_word:
        # Lookarounds instead of \b, so "C++" or "#tag" still work as whole words.
        body = rf"(?<!\w)(?:{body})(?!\w)"
    flags = 0 if options.case_sensitive else re.IGNORECASE
    return re.compile(body, flags)


@dataclass(frozen=True)
class Match:
    conversation_id: int
    message_index: int
    role: str
    start: int
    end: int


@dataclass(frozen=True)
class SearchResult:
    matches: list[Match]  # at most ``limit``, in conversation order
    total_matches: int  # all matches, even past the limit
    conversation_ids: list[int]  # every conversation with a match, in order
    snippets: list[tuple[str, str, str]] = field(default_factory=list)  # (before, hit, after) per match

    @property
    def truncated(self) -> bool:
        return self.total_matches > len(self.matches)


def find_all(pattern: re.Pattern[str], text: str) -> list[tuple[int, int]]:
    """Non-empty match spans of ``pattern`` in ``text``."""
    return [(m.start(), m.end()) for m in pattern.finditer(text) if m.end() > m.start()]


Replacer = Callable[["re.Match[str]"], str]


def compile_replacement(options: SearchOptions, template: str) -> Replacer:
    """The function that turns a match into its replacement text.

    Plain searches insert ``template`` literally (backslashes included); regex
    searches expand it like ``re.sub`` (``\\1``, ``\\g<name>``). An invalid
    template raises SearchError when it is first used on a match."""
    if not options.regex:
        return lambda _match: template

    def expand(match: re.Match[str]) -> str:
        try:
            return match.expand(template)
        except (re.error, IndexError) as e:
            raise SearchError(f"Invalid replacement: {e}") from None

    return expand


def replace_spans(
    text: str, pattern: re.Pattern[str], replacer: Replacer, skip: Iterable[tuple[int, int]] = ()
) -> tuple[str, int]:
    """``text`` with every non-empty match replaced, except the spans in ``skip``.
    Returns the new text and the number of replacements made."""
    skip = set(skip)
    out, pos, count = [], 0, 0
    for m in pattern.finditer(text):
        if m.end() == m.start() or (m.start(), m.end()) in skip:
            continue
        out.append(text[pos:m.start()])
        out.append(replacer(m))
        pos = m.end()
        count += 1
    if count == 0:
        return text, 0
    out.append(text[pos:])
    return "".join(out), count


def snippet(content: str, start: int, end: int, width: int = SNIPPET_WIDTH) -> tuple[str, str, str]:
    """Text around a match as (before, hit, after), whitespace collapsed to
    single spaces, cut to about ``width`` characters on each side with "…"."""

    raw_before = content[max(0, start - width * 2):start]
    raw_after = content[end:end + width * 2]
    before = " ".join(raw_before.split())
    after = " ".join(raw_after.split())
    if before and raw_before[-1].isspace():
        before += " "
    if after and raw_after[0].isspace():
        after = " " + after
    if start - width * 2 > 0 or len(before) > width:
        before = "…" + before[-width:]
    if end + width * 2 < len(content) or len(after) > width:
        after = after[:width] + "…"
    return before, re.sub(r"\s+", " ", content[start:end]), after
