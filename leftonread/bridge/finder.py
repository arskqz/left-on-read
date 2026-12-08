"""Finder's set builder: search text ∩ status ∩ tag filter, actions on the set, and replace."""

from __future__ import annotations

import dataclasses
import html
import json
import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from PySide6.QtCore import Property, QObject, Signal, Slot

from ..core.model import ARCHIVE, KEEP, ROLES, STATUSES, UNREVIEWED
from ..core.project import SEARCH_LIMIT
from ..core.search import (
    DEFAULT_ROLES,
    Replacer,
    SearchError,
    SearchOptions,
    compile_replacement,
    compile_search,
    find_all,
)
from ..core.tags import TagFilterError, parse_tag_filter
from .models import PreviewModel, PreviewRow, ResultRow, SearchResultModel, conversation_preview

if TYPE_CHECKING:
    from .backend import Backend

_STATUS_LABELS = {KEEP: "kept", ARCHIVE: "archived", UNREVIEWED: "unreviewed"}


@dataclass(frozen=True)
class _Query:
    text: str = ""
    case_sensitive: bool = False
    whole_word: bool = False
    regex: bool = False
    roles: frozenset[str] = field(default=DEFAULT_ROLES)
    status: str = "all"
    tag_expr: str = ""


class Finder(QObject):
    changed = Signal()  # counts, error, flags, current row
    previewChanged = Signal()
    notice = Signal(str)  # what a set action did, for a toast

    def __init__(self, backend: Backend):
        super().__init__(backend)
        self._backend = backend
        self._query = _Query()
        self._results = SearchResultModel(self)
        self._preview = PreviewModel(self)
        self._pattern: re.Pattern[str] | None = None
        self._set: list[int] = []  # ids of the conversations in the set, in order
        self._match_count = 0
        self._truncated = False
        self._error = ""
        self._tag_valid = False
        self._current_row = -1
        self._preview_id = -1
        self._preview_focus = -1
        self._colors = ("#01FFFF", "#000000")
        self._active = False
        self._dirty = False
        # Replace (Ctrl+H): the replacement, and the matches the user unchecked
        # (keys: conversation id, message index, start, end).
        self._replace_active = False
        self._replace_text = ""
        self._replacer: Replacer | None = None
        self._unchecked: set[tuple[int, int, int, int]] = set()
        backend.stateChanged.connect(self._on_state_changed)
        backend.projectChanged.connect(self._on_project_changed)

    # -- properties ----------------------------------------------------------

    def _get_active(self) -> bool:
        return self._active

    def _set_active(self, active: bool) -> None:
        if active == self._active:
            return
        self._active = active
        if active and self._dirty:
            self.rerun()

    results = Property(QObject, lambda self: self._results, constant=True)
    preview = Property(QObject, lambda self: self._preview, constant=True)
    matchCount = Property(int, lambda self: self._match_count, notify=changed)
    conversationCount = Property(int, lambda self: len(self._set), notify=changed)
    truncated = Property(bool, lambda self: self._truncated, notify=changed)
    error = Property(str, lambda self: self._error, notify=changed)
    searchActive = Property(bool, lambda self: self._query.text != "", notify=changed)
    canBulkStatus = Property(bool, lambda self: self._can_bulk_status(), notify=changed)
    currentRow = Property(int, lambda self: self._current_row, notify=changed)
    previewId = Property(int, lambda self: self._preview_id, notify=previewChanged)
    previewFocus = Property(int, lambda self: self._preview_focus, notify=previewChanged)
    limit = Property(int, lambda self: SEARCH_LIMIT, constant=True)
    replaceActive = Property(bool, lambda self: self._replace_active, notify=changed)
    # Matches Apply would replace: every match, minus the unchecked ones.
    replaceCount = Property(int, lambda self: self._replace_count(), notify=changed)
    canReplace = Property(bool, lambda self: self._can_replace(), notify=changed)
    # True while Finder is on screen: data changes then re-run the search at once,
    # otherwise they only mark it stale (Review's keep/archive loop stays cheap).
    active = Property(bool, _get_active, _set_active, notify=changed)

    def _replace_count(self) -> int:
        return max(0, self._match_count - len(self._unchecked)) if self._replace_active else 0

    def _can_replace(self) -> bool:
        return (self._replace_active and self._replacer is not None and not self._error
                and self._query.text != "" and self._replace_count() > 0)

    def _can_bulk_status(self) -> bool:
        q = self._query
        return not self._error and q.text == "" and q.tag_expr != "" and self._tag_valid and bool(self._set)

    # -- slots ---------------------------------------------------------------

    @Slot(str, bool, bool, bool, list, str, str)
    def search(
        self, text: str, caseSensitive: bool, wholeWord: bool, regex: bool, roles: list, status: str, tagExpr: str
    ) -> None:
        self._query = _Query(
            text=text,
            case_sensitive=caseSensitive,
            whole_word=wholeWord,
            regex=regex,
            roles=frozenset(r for r in roles if r in ROLES),
            status=status if status in STATUSES else "all",
            tag_expr=tagExpr.strip(),
        )
        self.rerun()

    @Slot()
    def rerun(self) -> None:
        """Re-apply the last query (after data changed)."""
        self._dirty = False
        keep = self._results.row(self._current_row)
        rows, error = self._compute()
        self._error = error
        self._results.reset(rows)
        self._current_row = self._find_row(rows, keep)
        self.changed.emit()
        self._load_preview()

    @Slot(bool, str)
    def setReplace(self, active: bool, text: str) -> None:
        """Show replace (``active``) with replacement ``text``; results then carry
        what each match would become, and a checkbox."""
        if (active, text) == (self._replace_active, self._replace_text):
            return
        self._replace_active = active
        self._replace_text = text
        self.rerun()

    @Slot(int, bool)
    def setChecked(self, row: int, checked: bool) -> None:
        """Include (or leave out) one match when replacing."""
        r = self._results.row(row)
        if r is None or r.message_index < 0 or r.checked == checked:
            return
        if checked:
            self._unchecked.discard(r.key)
        else:
            self._unchecked.add(r.key)
        self._results.set_row(row, dataclasses.replace(r, checked=checked))
        self.changed.emit()
        if row == self._current_row:
            self._load_preview()

    @Slot(bool)
    def setAllChecked(self, checked: bool) -> None:
        """Check or uncheck every shown match."""
        rows = self._results.rows()
        self._unchecked = set() if checked else {r.key for r in rows if r.message_index >= 0}
        for i, r in enumerate(rows):
            self._results.set_row(i, dataclasses.replace(r, checked=checked))
        self.changed.emit()
        self._load_preview()

    @Slot()
    def applyReplace(self) -> None:
        """Replace every checked match in the set: one Finder undo step. Matches
        past the shown limit are replaced too (they can't be unchecked)."""
        project = self._backend.project
        if project is None or not self._can_replace():
            return
        try:
            changed, count = project.replace(
                self._pattern, self._replacer, self._query.roles, self._set, self._unchecked
            )
        except SearchError as e:
            self._error = str(e)
            self.changed.emit()
            return
        self._unchecked = set()
        self._backend.refreshIds(changed)
        if count:
            self.notice.emit(f"Replaced {_matches(count)} in {_conversations(len(changed))}")
        else:
            self.notice.emit("Nothing changed")

    @Slot(int)
    def select(self, row: int) -> None:
        if row == self._current_row or not -1 <= row < self._results.rowCount():
            return
        self._current_row = row
        self.changed.emit()
        self._load_preview()

    @Slot(str, str)
    def setColors(self, highlight: str, text_on_highlight: str) -> None:
        """Colours that mark matches in the preview."""
        if (highlight, text_on_highlight) != self._colors:
            self._colors = (highlight, text_on_highlight)
            self._load_preview()

    @Slot()
    def reviewSet(self) -> None:
        """Make the set the review queue ("Review these")."""
        if self._set:
            self._backend.reviewIds(list(self._set), self._label())

    @Slot(str)
    def tagSet(self, tag: str) -> None:
        """Tag every conversation in the set: one Finder undo step."""
        project = self._backend.project
        if project is None or not tag.strip() or not self._set:
            return
        total = len(self._set)
        changed = project.tag_many(self._set, tag)
        name = project.tag_spelling(tag)
        self._backend.refreshIds(changed)
        if not changed:
            self.notice.emit(f"All {_conversations(total)} already have “{name}”")
        elif len(changed) < total:
            self.notice.emit(f"Tagged {_conversations(len(changed))} “{name}” ({total - len(changed)} already had it)")
        else:
            self.notice.emit(f"Tagged {_conversations(len(changed))} “{name}”")

    @Slot(str, str)
    def setSetStatus(self, status: str, reason: str) -> None:
        """Keep / archive the whole set: one Finder undo step. Only for a pure
        tag set (no search text), so a set is named by a tag before it is acted on."""
        project = self._backend.project
        if project is None or status not in (KEEP, ARCHIVE, UNREVIEWED) or not self._can_bulk_status():
            return
        changed = project.set_status_many(self._set, status, reason or None)
        self._backend.refreshIds(changed)
        verb = {KEEP: "Kept", ARCHIVE: "Archived", UNREVIEWED: "Reset"}[status]
        self.notice.emit(f"{verb} {_conversations(len(changed))}" if changed else "Nothing changed")

    # -- internals -----------------------------------------------------------

    def _on_state_changed(self) -> None:
        if self._active:
            self.rerun()
        else:
            self._dirty = True

    def _on_project_changed(self) -> None:
        self._current_row = -1
        self.rerun()

    def _compute(self) -> tuple[list[ResultRow], str]:
        """Rows for the current query, and the error message ("" if none)."""
        project = self._backend.project
        q = self._query
        self._pattern = None
        self._replacer = None
        self._set = []
        self._match_count = 0
        self._truncated = False
        self._tag_valid = False
        if project is None:
            return [], ""
        tag_filter = None
        if q.tag_expr:
            try:
                tag_filter = parse_tag_filter(q.tag_expr)
            except TagFilterError as e:
                return [], f"Tag filter: {e}"
            self._tag_valid = True
        ids = project.ids(None if q.status == "all" else q.status, tag_filter)

        if q.text == "":
            self._set = ids
            wanted = set(ids[:SEARCH_LIMIT])
            self._truncated = len(ids) > SEARCH_LIMIT
            rows = [
                ResultRow(c.id, -1, "", conversation_preview(c), "", "", c.status, tuple(sorted(c.tags, key=str.casefold)))
                for c in project.conversations(None if q.status == "all" else q.status)
                if c.id in wanted
            ]
            return rows, ""

        try:
            self._pattern = compile_search(
                SearchOptions(q.text, q.case_sensitive, q.whole_word, q.regex, q.roles)
            )
        except SearchError as e:
            return [], str(e)
        result = project.search(self._pattern, q.roles, ids)
        self._set = result.conversation_ids
        self._match_count = result.total_matches
        self._truncated = result.truncated
        statuses = project.statuses(result.conversation_ids)
        tags = project.tags_of(result.conversation_ids)
        rows = [
            ResultRow(
                m.conversation_id, m.message_index, m.role, *snip,
                statuses.get(m.conversation_id, ""), tuple(sorted(tags.get(m.conversation_id, ()), key=str.casefold)),
                m.start, m.end,
            )
            for m, snip in zip(result.matches, result.snippets)
        ]
        if not self._replace_active:
            return rows, ""
        # Only shown matches can be unchecked; forget keys that are gone.
        self._unchecked &= {r.key for r in rows}
        try:
            replacer = compile_replacement(
                SearchOptions(q.text, q.case_sensitive, q.whole_word, q.regex, q.roles), self._replace_text
            )
            rows = self._with_replacements(project, rows, replacer)
        except SearchError as e:
            return rows, str(e)
        self._replacer = replacer
        return rows, ""

    def _with_replacements(self, project, rows: list[ResultRow], replacer: Replacer) -> list[ResultRow]:
        """``rows`` with what each match becomes, and whether it is checked."""
        conversations = {}
        found: dict[tuple[int, int], dict[tuple[int, int], re.Match[str]]] = {}
        out = []
        for r in rows:
            where = (r.conversation_id, r.message_index)
            if where not in found:
                if r.conversation_id not in conversations:
                    conversations[r.conversation_id] = project.get(r.conversation_id)
                content = conversations[r.conversation_id].messages[r.message_index].content
                found[where] = {(m.start(), m.end()): m for m in self._pattern.finditer(content)}
            match = found[where].get((r.start, r.end))
            replacement = replacer(match) if match is not None else ""
            out.append(dataclasses.replace(r, replacement=replacement, checked=r.key not in self._unchecked))
        return out

    @staticmethod
    def _find_row(rows: list[ResultRow], old: ResultRow | None) -> int:
        """Where the previously selected result is now: the same match, else the
        same conversation, else nothing."""
        if old is None:
            return -1
        key = (old.conversation_id, old.message_index, old.before, old.hit)
        for i, r in enumerate(rows):
            if (r.conversation_id, r.message_index, r.before, r.hit) == key:
                return i
        return next((i for i, r in enumerate(rows) if r.conversation_id == old.conversation_id), -1)

    def _load_preview(self) -> None:
        row = self._results.row(self._current_row)
        project = self._backend.project
        if row is None or project is None:
            self._preview.reset([])
            self._preview_id = self._preview_focus = -1
            self.previewChanged.emit()
            return
        try:
            conv = project.get(row.conversation_id)
        except KeyError:
            self._preview.reset([])
            self._preview_id = self._preview_focus = -1
            self.previewChanged.emit()
            return
        rows = []
        for index, msg in enumerate(conv.messages):
            if isinstance(msg.content, str):
                searched = self._pattern is not None and msg.role in self._query.roles
                spans = self._spans(conv.id, index, msg.content) if searched else []
                rows.append(PreviewRow(str(msg.role), self._mark(msg.content, spans), bool(spans)))
            else:
                text = json.dumps(msg.content, ensure_ascii=False, indent=2)
                rows.append(PreviewRow(str(msg.role), _escape(text), False))
        self._preview.reset(rows)
        self._preview_id = conv.id
        self._preview_focus = max(row.message_index, 0)
        self.previewChanged.emit()

    def _spans(self, cid: int, index: int, text: str) -> list[tuple[int, int, str | None]]:
        """Match spans in one message, each with its replacement (None when not
        replacing or the match is unchecked)."""
        if self._replacer is None:
            return [(s, e, None) for s, e in find_all(self._pattern, text)]
        spans = []
        for m in self._pattern.finditer(text):
            if m.end() == m.start():
                continue
            replacing = (cid, index, m.start(), m.end()) not in self._unchecked
            try:
                spans.append((m.start(), m.end(), self._replacer(m) if replacing else None))
            except SearchError:
                spans.append((m.start(), m.end(), None))
        return spans

    def _mark(self, text: str, spans: list[tuple[int, int, str | None]]) -> str:
        bg, fg = self._colors
        out, pos = [], 0
        for start, end, replacement in spans:
            out.append(_escape(text[pos:start]))
            old = _escape(text[start:end])
            if replacement is None:
                out.append(f'<span style="background-color:{bg}; color:{fg}">{old}</span>')
            else:  # old struck through, then the new text
                out.append(f'<span style="background-color:{bg}; color:{fg}"><s>{old}</s></span>'
                           f'<span style="color:{bg}"><b>{_escape(replacement)}</b></span>')
            pos = end
        out.append(_escape(text[pos:]))
        return "".join(out)

    def _label(self) -> str:
        q = self._query
        parts = []
        if q.text:
            parts.append(f"Search: {q.text}")
        if q.tag_expr:
            parts.append(f"Tags: {q.tag_expr}")
        if q.status != "all":
            parts.append(_STATUS_LABELS[q.status].capitalize())
        return " · ".join(parts) or "Finder: all"


def _conversations(n: int) -> str:
    return f"{n} conversation{'s' if n != 1 else ''}"


def _matches(n: int) -> str:
    return f"{n} match{'es' if n != 1 else ''}"


def _escape(text: str) -> str:
    return html.escape(text).replace("\n", "<br>")
