"""List models for QML views."""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass

from PySide6.QtCore import (
    Property,
    QAbstractListModel,
    QByteArray,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    Qt,
    Signal,
)

from ..core.model import SYSTEM, USER, Conversation, Issue
from ..core.project import Project

PREVIEW_LENGTH = 200


@dataclass(frozen=True)
class _Row:
    conversation_id: int
    preview: str
    turns: int
    status: str
    tags: tuple[str, ...]


def _row(conv: Conversation) -> _Row:
    first_user = next((m.content for m in conv.messages if m.role == USER and isinstance(m.content, str)), "")
    preview = " ".join(first_user.split())
    if len(preview) > PREVIEW_LENGTH:
        preview = preview[: PREVIEW_LENGTH - 1] + "…"
    turns = sum(1 for m in conv.messages if m.role != SYSTEM)
    return _Row(conv.id, preview, turns, conv.status, tuple(sorted(conv.tags)))


class ConversationListModel(QAbstractListModel):
    """One row per conversation, in source order."""

    IdRole = Qt.ItemDataRole.UserRole + 1
    PreviewRole = Qt.ItemDataRole.UserRole + 2
    TurnsRole = Qt.ItemDataRole.UserRole + 3
    StatusRole = Qt.ItemDataRole.UserRole + 4
    TagsRole = Qt.ItemDataRole.UserRole + 5

    _ROLE_NAMES = {
        IdRole: QByteArray(b"conversationId"),
        PreviewRole: QByteArray(b"preview"),
        TurnsRole: QByteArray(b"turns"),
        StatusRole: QByteArray(b"status"),
        TagsRole: QByteArray(b"tags"),
    }

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._rows: list[_Row] = []
        self._row_of: dict[int, int] = {}

    def reset(
        self, project: Project | None, statuses: Iterable[str] | None = None, ids: Iterable[int] | None = None
    ) -> None:
        """Load the conversations with the given statuses (all if None), or only
        those in ``ids`` (a custom queue), in source order.

        The filter applies only here: a conversation whose status changes
        later stays in the list until the next reset, so a review pass does
        not shift rows under the user."""
        self.beginResetModel()
        wanted = set(ids) if ids is not None else None
        self._rows = [
            _row(c) for c in project.conversations(statuses) if wanted is None or c.id in wanted
        ] if project is not None else []
        self._row_of = {r.conversation_id: i for i, r in enumerate(self._rows)}
        self.endResetModel()

    def refresh(self, project: Project, ids: Iterable[int]) -> None:
        """Re-read the given conversations after they changed. Rows whose
        conversation no longer exists (an undone "new conversation") are removed."""
        for cid in ids:
            row = self._row_of.get(cid)
            if row is None:
                continue
            try:
                conv = project.get(cid)
            except KeyError:
                self.beginRemoveRows(QModelIndex(), row, row)
                del self._rows[row]
                self._row_of = {r.conversation_id: i for i, r in enumerate(self._rows)}
                self.endRemoveRows()
                continue
            self._rows[row] = _row(conv)
            index = self.index(row)
            self.dataChanged.emit(index, index)

    def append(self, project: Project, conversation_id: int) -> int:
        """Add a new conversation as the last row, whatever the queue filter. Returns the row."""
        row = len(self._rows)
        self.beginInsertRows(QModelIndex(), row, row)
        self._rows.append(_row(project.get(conversation_id)))
        self._row_of[conversation_id] = row
        self.endInsertRows()
        return row

    def row_of(self, conversation_id: int) -> int:
        return self._row_of.get(conversation_id, -1)

    def id_at(self, row: int) -> int | None:
        return self._rows[row].conversation_id if 0 <= row < len(self._rows) else None

    def status_at(self, row: int) -> str | None:
        return self._rows[row].status if 0 <= row < len(self._rows) else None

    def rowCount(self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._rows)

    def data(self, index: QModelIndex | QPersistentModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self._rows):
            return None
        row = self._rows[index.row()]
        if role in (self.PreviewRole, Qt.ItemDataRole.DisplayRole):
            return row.preview
        if role == self.IdRole:
            return row.conversation_id
        if role == self.TurnsRole:
            return row.turns
        if role == self.StatusRole:
            return row.status
        if role == self.TagsRole:
            return list(row.tags)
        return None

    def roleNames(self) -> dict[int, QByteArray]:
        return self._ROLE_NAMES


class _SimpleListModel(QAbstractListModel):
    """Read-only rows of plain dataclasses; subclasses list (role id, name, field)."""

    _FIELDS: tuple[tuple[int, bytes, str], ...] = ()

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._rows: list = []

    def reset(self, rows: list) -> None:
        self.beginResetModel()
        self._rows = list(rows)
        self.endResetModel()

    def row(self, index: int):
        return self._rows[index] if 0 <= index < len(self._rows) else None

    def set_row(self, index: int, row) -> None:
        if 0 <= index < len(self._rows) and self._rows[index] != row:
            self._rows[index] = row
            model_index = self.index(index)
            self.dataChanged.emit(model_index, model_index)

    def rows(self) -> list:
        return list(self._rows)

    def rowCount(self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._rows)

    def data(self, index: QModelIndex | QPersistentModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self._rows):
            return None
        for role_id, _, name in self._FIELDS:
            if role_id == role:
                return getattr(self._rows[index.row()], name)
        return None

    def roleNames(self) -> dict[int, QByteArray]:
        return {role_id: QByteArray(name) for role_id, name, _ in self._FIELDS}


@dataclass(frozen=True)
class ResultRow:
    """A Finder result: one match, or one conversation when there is no search text
    (``message_index`` -1, the preview text in ``before``)."""

    conversation_id: int
    message_index: int
    role: str
    before: str
    hit: str
    after: str
    status: str
    tags: tuple[str, ...] = ()
    start: int = -1  # match span in the message (-1 for a conversation row)
    end: int = -1
    replacement: str = ""  # what replace would put in place of ``hit``
    checked: bool = True  # included when replacing

    @property
    def tag_list(self) -> list[str]:
        return list(self.tags)

    @property
    def key(self) -> tuple[int, int, int, int]:
        return (self.conversation_id, self.message_index, self.start, self.end)


class SearchResultModel(_SimpleListModel):
    _U = Qt.ItemDataRole.UserRole
    _FIELDS = (
        (_U + 1, b"conversationId", "conversation_id"),
        (_U + 2, b"messageIndex", "message_index"),
        (_U + 3, b"role", "role"),
        (_U + 4, b"before", "before"),
        (_U + 5, b"hit", "hit"),
        (_U + 6, b"after", "after"),
        (_U + 7, b"status", "status"),
        (_U + 8, b"tags", "tag_list"),
        (_U + 9, b"replacement", "replacement"),
        (_U + 10, b"included", "checked"),
    )


@dataclass(frozen=True)
class PreviewRow:
    role: str
    html: str  # escaped message text with the matches marked
    has_match: bool


class PreviewModel(_SimpleListModel):
    _U = Qt.ItemDataRole.UserRole
    _FIELDS = (
        (_U + 1, b"role", "role"),
        (_U + 2, b"html", "html"),
        (_U + 3, b"hasMatch", "has_match"),
    )


def conversation_preview(conv: Conversation) -> str:
    """The list preview of a conversation: its first user message, on one line."""
    return _row(conv).preview


@dataclass(frozen=True)
class _MessageRow:
    role: str
    content: str
    editable: bool
    issue: str


def _message_rows(conversation: Conversation | None, issues: Iterable[Issue]) -> list[_MessageRow]:
    if conversation is None:
        return []
    by_index: dict[int, list[str]] = {}
    for issue in issues:
        if issue.index is not None:
            by_index.setdefault(issue.index, []).append(issue.message)
    rows = []
    for i, msg in enumerate(conversation.messages):
        editable = isinstance(msg.content, str)
        text = msg.content if editable else json.dumps(msg.content, ensure_ascii=False, indent=2)
        rows.append(_MessageRow(msg.role, text, editable, "; ".join(by_index.get(i, []))))
    return rows


class MessageListModel(QAbstractListModel):
    """The messages of the selected conversation."""

    firstRoleChanged = Signal()

    RoleRole = Qt.ItemDataRole.UserRole + 1
    ContentRole = Qt.ItemDataRole.UserRole + 2
    EditableRole = Qt.ItemDataRole.UserRole + 3
    IssueRole = Qt.ItemDataRole.UserRole + 4

    _ROLE_NAMES = {
        RoleRole: QByteArray(b"role"),
        ContentRole: QByteArray(b"content"),
        EditableRole: QByteArray(b"editable"),
        IssueRole: QByteArray(b"issue"),
    }

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._rows: list[_MessageRow] = []

    def reset(self, conversation: Conversation | None, issues: Iterable[Issue] = ()) -> None:
        self.beginResetModel()
        self._rows = _message_rows(conversation, issues)
        self.endResetModel()
        self.firstRoleChanged.emit()

    # Role of the first turn ("" when there is none): edit mode offers "+ system" only without one.
    firstRole = Property(str, lambda self: self._rows[0].role if self._rows else "", notify=firstRoleChanged)

    def update(self, conversation: Conversation, issues: Iterable[Issue] = ()) -> None:
        """Refresh after an edit. Keeps delegates alive when the shape is unchanged,
        so a text field the user is moving into is not destroyed."""
        rows = _message_rows(conversation, issues)
        if len(rows) != len(self._rows):
            self.reset(conversation, issues)
            return
        changed = [i for i, (old, new) in enumerate(zip(self._rows, rows)) if old != new]
        self._rows = rows
        for i in changed:
            index = self.index(i)
            self.dataChanged.emit(index, index)
        if 0 in changed:
            self.firstRoleChanged.emit()

    def rowCount(self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._rows)

    def data(self, index: QModelIndex | QPersistentModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self._rows):
            return None
        row = self._rows[index.row()]
        if role in (self.ContentRole, Qt.ItemDataRole.DisplayRole):
            return row.content
        if role == self.RoleRole:
            return row.role
        if role == self.EditableRole:
            return row.editable
        if role == self.IssueRole:
            return row.issue
        return None

    def roleNames(self) -> dict[int, QByteArray]:
        return self._ROLE_NAMES
