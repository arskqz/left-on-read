"""App-level backend object exposed to QML as ``backend``."""

from __future__ import annotations

import copy
import json
from pathlib import Path

from PySide6.QtCore import Property, QObject, QUrl, Signal, Slot

from ..core.io import DatasetLoadError
from ..core.model import (
    ARCHIVE,
    ARCHIVE_REASONS,
    KEEP,
    ROLES,
    SYSTEM,
    UNREVIEWED,
    USER,
    Conversation,
    Message,
    validate,
)
from ..core.project import BULK_PREFIX, PROJECT_SUFFIX, Project, ProjectError, SourceState
from ..core.schema import SchemaDetectionError, SchemaSpec
from ..core.stats import conversation_stats
from ..core.tags import TagFilterError, parse_tag_filter, quote_tag
from .finder import Finder
from .models import ConversationListModel, MessageListModel
from .project_settings import ProjectSettings
from .settings import AppSettings

_EXPORT_STATUSES = {"all": None, "keep": KEEP, "archive": ARCHIVE}
CUSTOM = "custom"

# Review queues: which conversations the list shows, and which status
# keep / archive / skip look for when moving on.
_QUEUES = {
    "all": (None, UNREVIEWED),
    UNREVIEWED: ([UNREVIEWED], UNREVIEWED),
    KEEP: ([KEEP], KEEP),
    ARCHIVE: ([ARCHIVE], ARCHIVE),
    CUSTOM: (None, UNREVIEWED),  # a snapshot of ids from Finder ("Review these")
}

# How undo hints and notes name a bulk operation (history action -> words).
_BULK_LABELS = {
    "bulk.tag": "tagging",
    "bulk.untag": "untagging",
    "bulk.rename_tag": "tag rename",
    "bulk.delete_tag": "tag delete",
    "bulk.keep": "keep",
    "bulk.archive": "archive",
    "bulk.unreviewed": "reset to unreviewed",
    "bulk.replace": "replace",
    "bulk.system_prompt": "system prompt apply",
}


def _bulk_label(last: list[tuple[int, str]]) -> str | None:
    """Describe a history group if it is a bulk operation, else None."""
    actions = [a for _, a in last if a.startswith(BULK_PREFIX)]
    if not actions:
        return None
    n = len({cid for cid, _ in last})
    what = _BULK_LABELS.get(actions[0], "bulk change")
    return f"{what} in {n} conversation{'s' if n != 1 else ''}"


class Backend(QObject):
    projectChanged = Signal()
    stateChanged = Signal()  # counts, current conversation, undo availability
    message = Signal(str)  # something the user should read (errors, notes)
    schemaChoiceNeeded = Signal(list)  # labels; answer with importWithSchema(index)
    archived = Signal(int)  # conversation id; QML offers the archive reason quick pick
    undoNote = Signal(str)  # an undo that changed something easy to miss, or why one was held back

    def __init__(self, parent: QObject | None = None, settings: AppSettings | None = None):
        super().__init__(parent)
        self._settings = settings
        self._project: Project | None = None
        self._model = ConversationListModel(self)
        self._messages = MessageListModel(self)
        self._pending: tuple[Path, Path, list[SchemaSpec]] | None = None
        self._current_row = -1
        self._current: Conversation | None = None
        self._queue = "all"
        self._custom: tuple[str, list[int]] | None = None  # label, ids of the custom queue
        self._finder = Finder(self)
        self._project_settings = ProjectSettings(self)

    # -- properties ----------------------------------------------------------

    def _conversations(self) -> QObject:
        return self._model

    def _message_model(self) -> QObject:
        return self._messages

    def _has_project(self) -> bool:
        return self._project is not None

    def _title(self) -> str:
        return self._project.path.stem if self._project else ""

    def _summary(self) -> str:
        p = self._project
        if p is None:
            return ""
        counts = p.counts()
        total = sum(counts.values())
        return (
            f"{total} conversations · {counts[KEEP]} kept · {counts[ARCHIVE]} archived"
            f" · {p.schema.label} · source: {p.source_path.name}"
        )

    def _counts(self) -> dict:
        if self._project is None:
            return {"total": 0, KEEP: 0, ARCHIVE: 0, UNREVIEWED: 0}
        counts = self._project.counts()
        return {"total": sum(counts.values()), **counts}

    def _schema_label(self) -> str:
        return self._project.schema.label if self._project else ""

    def _source_name(self) -> str:
        return self._project.source_path.name if self._project else ""

    def _reviewed_count(self) -> int:
        c = self._counts()
        return c[KEEP] + c[ARCHIVE]

    def _total_count(self) -> int:
        return self._counts()["total"]

    def _get_current_row(self) -> int:
        return self._current_row

    def _current_stats(self) -> dict:
        conv = self._current
        if conv is None:
            return {}
        stats = conversation_stats(conv)
        return {
            "id": conv.id,
            "status": conv.status,
            "archiveReason": conv.archive_reason or "",
            "tags": sorted(conv.tags),
            "turns": stats["turns"],
            "messages": stats["messages"],
            "words": stats["words"],
            "chars": stats["chars"],
            "roles": [{"role": role, **counts} for role, counts in stats["roles"].items() if counts["messages"]],
            "issues": self._issues(conv),
        }

    def _issues(self, conv: Conversation) -> list[str]:
        """Validation warnings, plus "No tags" once the project uses tags at all
        (a project that never tags shouldn't warn on every conversation)."""
        issues = [i.message for i in validate(conv)]
        if not conv.tags and self._project is not None and self._project.has_tags():
            issues.append("No tags")
        return issues

    def _can_undo(self) -> bool:
        return self._project is not None and self._project.can_undo

    conversations = Property(QObject, _conversations, constant=True)
    messages = Property(QObject, _message_model, constant=True)
    hasProject = Property(bool, _has_project, notify=projectChanged)
    title = Property(str, _title, notify=projectChanged)
    schemaLabel = Property(str, _schema_label, notify=projectChanged)
    sourceName = Property(str, _source_name, notify=projectChanged)
    summary = Property(str, _summary, notify=stateChanged)
    counts = Property("QVariantMap", _counts, notify=stateChanged)
    reviewedCount = Property(int, _reviewed_count, notify=stateChanged)
    totalCount = Property(int, _total_count, notify=stateChanged)
    currentRow = Property(int, _get_current_row, notify=stateChanged)
    currentStats = Property("QVariantMap", _current_stats, notify=stateChanged)
    canUndo = Property(bool, _can_undo, notify=stateChanged)

    def _get_queue(self) -> str:
        return self._queue

    def _archive_reasons(self) -> list[str]:
        return list(ARCHIVE_REASONS)

    def _all_tags(self) -> list[dict]:
        if self._project is None:
            return []
        return [{"name": name, "count": count} for name, count in self._project.tag_counts()]

    def _custom_queue(self) -> dict:
        if self._custom is None:
            return {}
        return {"label": self._custom[0], "count": len(self._custom[1])}

    queue = Property(str, _get_queue, notify=projectChanged)
    allTags = Property("QVariantList", _all_tags, notify=stateChanged)
    customQueue = Property("QVariantMap", _custom_queue, notify=projectChanged)
    finder = Property(QObject, lambda self: self._finder, constant=True)
    projectSettings = Property(QObject, lambda self: self._project_settings, constant=True)
    searchIndexSize = Property(
        int, lambda self: self._project.message_count() if self._project else 0, notify=stateChanged
    )
    archiveReasons = Property("QVariantList", _archive_reasons, constant=True)

    # -- project slots -------------------------------------------------------

    @Slot(QUrl, result=QUrl)
    def suggestProjectUrl(self, source_url: QUrl) -> QUrl:
        return QUrl.fromLocalFile(str(Path(source_url.toLocalFile()).with_suffix(PROJECT_SUFFIX)))

    @Slot(QUrl, QUrl)
    def newProject(self, source_url: QUrl, project_url: QUrl) -> None:
        target = Path(project_url.toLocalFile())
        if target.suffix != PROJECT_SUFFIX:
            target = target.with_name(target.name + PROJECT_SUFFIX)
        self._create(Path(source_url.toLocalFile()), target, None)

    @Slot(int)
    def importWithSchema(self, index: int) -> None:
        if self._pending is None:
            return
        source, target, candidates = self._pending
        self._pending = None
        if 0 <= index < len(candidates):
            self._create(source, target, candidates[index])

    @Slot(QUrl)
    def openProject(self, url: QUrl) -> None:
        path = Path(url.toLocalFile())
        try:
            project = Project.open(path)
        except ProjectError as e:
            self.message.emit(str(e))
            return
        self._set_project(project)
        state = project.check_source()
        if state is SourceState.CHANGED:
            self.message.emit(f"The source file {project.source_path.name} has changed since it was imported.")
        elif state is SourceState.MISSING:
            self.message.emit(f"The source file was not found at {project.source_path}.")

    @Slot(QUrl, str, str)
    def exportTo(self, url: QUrl, which: str, tagExpr: str) -> None:
        """Export the conversations with status ``which`` (all / keep / archive)
        that match tag filter ``tagExpr`` (everything if empty)."""
        if self._project is None or which not in _EXPORT_STATUSES:
            return
        path = Path(url.toLocalFile())
        try:
            tag_filter = parse_tag_filter(tagExpr) if tagExpr.strip() else None
            count = self._project.export(path, _EXPORT_STATUSES[which], tag_filter)
        except TagFilterError as e:
            self.message.emit(f"Export failed: invalid tag filter: {e}")
            return
        except (ProjectError, OSError) as e:
            self.message.emit(f"Export failed: {e}")
            return
        self.message.emit(f"Exported {count} conversations to {path.name}.")

    @Slot(str, str, result=int)
    def exportCount(self, which: str, tagExpr: str) -> int:
        """How many conversations Export would write; -1 if the tag filter is invalid."""
        if self._project is None or which not in _EXPORT_STATUSES:
            return 0
        try:
            tag_filter = parse_tag_filter(tagExpr) if tagExpr.strip() else None
        except TagFilterError:
            return -1
        return len(self._project.ids(_EXPORT_STATUSES[which], tag_filter))

    @Slot()
    def close(self) -> None:
        self._set_project(None)

    # -- review slots --------------------------------------------------------

    @Slot(int)
    def setCurrentRow(self, row: int) -> None:
        if self._project is None or not 0 <= row < self._model.rowCount():
            return
        if row != self._current_row:
            self._select(row)

    @Slot()
    def keep(self) -> None:
        self._decide(KEEP)

    @Slot()
    def archive(self) -> None:
        self._decide(ARCHIVE)

    @Slot()
    def skip(self) -> None:
        if self._current_row >= 0:
            self._select(self._next_row())

    @Slot()
    def newConversation(self) -> None:
        """Add a blank conversation (one empty user turn) at the end and select it.
        While the project system prompt is on, it starts with that prompt."""
        if self._project is None:
            return
        messages = [Message(USER, "")]
        prompt = self._project.system_prompt()
        if self._project.system_prompt_enabled() and prompt:
            messages.insert(0, Message(SYSTEM, prompt))
        cid = self._project.add_conversation(Conversation(messages=messages))
        self._select(self._model.append(self._project, cid))

    @Slot(str)
    def setQueue(self, queue: str) -> None:
        """Show a review queue: all / unreviewed / keep / archive. Picking the
        current queue again reloads it (drops rows that no longer match)."""
        if self._project is None or queue not in _QUEUES or (queue == CUSTOM and self._custom is None):
            return
        current = self._current.id if self._current else None
        self._queue = queue
        self._project.set_ui_state("queue", queue)
        self._reset_model()
        self._current_row = -1
        row = self._model.row_of(current) if current is not None else -1
        self._select(row if row >= 0 else self._first_row())
        self.projectChanged.emit()

    # -- tags ----------------------------------------------------------------

    @Slot(str)
    def addTag(self, tag: str) -> None:
        """Tag the current conversation (review scope undo)."""
        conv = self._current
        if self._project is None or conv is None or not tag.strip():
            return
        self._project.add_tag(conv.id, tag)
        self._changed([conv.id])

    @Slot(str)
    def removeTag(self, tag: str) -> None:
        conv = self._current
        if self._project is None or conv is None or not tag.strip():
            return
        self._project.remove_tag(conv.id, tag)
        self._changed([conv.id])

    @Slot(str, str)
    def renameTag(self, old: str, new: str) -> None:
        """Rename (or merge into an existing tag) everywhere: one Finder undo step."""
        if self._project is None or not old.strip() or not new.strip():
            return
        self._changed(self._project.rename_tag(old, new))

    @Slot(str)
    def deleteTag(self, tag: str) -> None:
        if self._project is None or not tag.strip():
            return
        self._changed(self._project.delete_tag(tag))

    @Slot(str, result=str)
    def quoteTag(self, name: str) -> str:
        """``name`` as written in a tag filter."""
        return quote_tag(name)

    @Slot(str, result=str)
    def tagFilterError(self, expr: str) -> str:
        """Why ``expr`` is not a valid tag filter, or "" if it is."""
        try:
            parse_tag_filter(expr)
        except TagFilterError as e:
            return str(e)
        return ""

    @Slot(str, result=int)
    def tagFilterCount(self, expr: str) -> int:
        """How many conversations match tag filter ``expr``; -1 if it is invalid."""
        if self._project is None:
            return 0
        try:
            return len(self._project.ids(tag_filter=parse_tag_filter(expr)))
        except TagFilterError:
            return -1

    @Slot(str)
    def reviewTagFilter(self, expr: str) -> None:
        """Make the conversations matching tag filter ``expr`` the review queue."""
        if self._project is None:
            return
        try:
            tag_filter = parse_tag_filter(expr)
        except TagFilterError as e:
            self.message.emit(f"Invalid tag filter: {e}")
            return
        self.reviewIds(self._project.ids(tag_filter=tag_filter), f"Tags: {tag_filter.expression}")

    @Slot(int)
    def openConversation(self, conversation_id: int) -> None:
        """Select a conversation for Review (from a Finder result). If the current
        queue doesn't hold it, switch to "all" first."""
        if self._project is None:
            return
        if self._model.row_of(conversation_id) < 0:
            if self._queue == "all":
                return  # doesn't exist
            self.setQueue("all")
        row = self._model.row_of(conversation_id)
        if row >= 0:
            self._select(row)

    @property
    def project(self) -> Project | None:
        return self._project

    def refreshIds(self, ids: list[int]) -> None:
        """Refresh after a bulk change on ``ids`` (from Finder)."""
        self._changed(ids)

    def reviewIds(self, ids: list[int], label: str) -> None:
        """Show ``ids`` as the custom review queue (a snapshot, kept across restarts)."""
        if self._project is None:
            return
        self._custom = (label, list(ids))
        self._project.set_ui_state("queue.label", label)
        self._project.set_ui_state("queue.ids", json.dumps(self._custom[1]))
        self.setQueue(CUSTOM)

    def _changed(self, ids: list[int]) -> None:
        """Refresh after ``ids`` changed (tags, status, or messages from a bulk replace)."""
        if not ids:
            return
        self._model.refresh(self._project, ids)
        if self._current is not None and self._current.id in ids:
            self._current = self._project.get(self._current.id)
            self._messages.update(self._current, validate(self._current))
        self.stateChanged.emit()

    @Slot(int, str)
    def setArchiveReason(self, conversation_id: int, reason: str) -> None:
        """Set why a conversation was archived; ignored if it is no longer archived."""
        if self._project is None:
            return
        try:
            if self._project.get(conversation_id).status != ARCHIVE:
                return
            self._project.set_archive_reason(conversation_id, reason)
        except KeyError:
            return
        self._model.refresh(self._project, [conversation_id])
        if self._current is not None and self._current.id == conversation_id:
            self._current = self._project.get(conversation_id)
        self.stateChanged.emit()

    @Slot()
    def undo(self) -> None:
        """Undo the last change, whatever its scope (the UI uses the scoped slots)."""
        if self._project is None:
            return
        last = self._project.last_change()
        bulk = _bulk_label(last)
        before = {cid: self._turn_count(cid) for cid, _ in last}
        ids = self._project.undo()
        if not ids:
            return
        self._model.refresh(self._project, ids)  # drops rows of conversations that no longer exist
        if bulk is not None:
            # A bulk change spans many conversations: stay where the user is.
            self._select(min(self._current_row, self._model.rowCount() - 1))
            self.undoNote.emit(f"Undone: {bulk}")
            return
        row = self._model.row_of(ids[0])
        self._select(row if row >= 0 else min(self._current_row, self._model.rowCount() - 1))
        note = self._undo_note(before)
        if note:
            self.undoNote.emit(note)

    def _finder_hint(self, last: list[tuple[int, str]]) -> str | None:
        bulk = _bulk_label(last)
        if bulk is None:
            return None
        article = "an" if bulk[0] in "aeiou" else "a"
        return f"Next undo is {article} {bulk}: switch to Finder (Ctrl+2), then Ctrl+Z"

    @Slot()
    def undoFinder(self) -> None:
        """Undo in Finder: bulk operations only (tagging, tag rename / delete, ...).
        Stops at review actions and edits, which are undone from Review."""
        if self._project is None:
            return
        last = self._project.last_change()
        if not last:
            self.undoNote.emit("Nothing to undo")
        elif _bulk_label(last) is not None:
            self.undo()
        elif any(action == "edit" for _, action in last):
            cid = next(cid for cid, action in last if action == "edit")
            self.undoNote.emit(f"Next undo is an edit in #{cid}: open it in Review, press E, then Ctrl+Z")
        else:
            self.undoNote.emit("Next undo is a review action: switch to Review (Ctrl+1), then Ctrl+Z")

    def _turn_count(self, conversation_id: int) -> int | None:
        """Number of turns, or None if the conversation doesn't exist."""
        try:
            return len(self._project.get(conversation_id).messages)
        except KeyError:
            return None

    def _undo_note(self, before: dict[int, int | None]) -> str:
        """Describe an undo only when it removed a conversation or added / removed
        turns. Text edits, moves, status, tags and reasons stay silent."""
        for cid, old in before.items():
            new = self._turn_count(cid)
            if old is not None and new is None:
                return f"Undone: new conversation #{cid} removed"
            if old is None or new is None or new == old:
                continue
            n = abs(new - old)
            turns = "turn" if n == 1 else f"{n} turns"
            if new > old:
                return f"Undone: deleted {turns} restored in #{cid}"
            return f"Undone: added {turns} removed from #{cid}"
        return ""

    @Slot()
    def undoEdit(self) -> None:
        """Undo for edit mode: only steps back through edits of the open conversation
        (turns added / deleted / moved, saved text). Does nothing when the last change
        is anything else, so it never reverts a keep / archive or jumps elsewhere."""
        conv = self._current
        if self._project is None or conv is None:
            return
        last = self._project.last_change()
        if last and all(cid == conv.id and action == "edit" for cid, action in last):
            self.undo()
        else:
            self.undoNote.emit(self._finder_hint(last) or "No more edits to undo in this conversation")

    @Slot()
    def undoReview(self) -> None:
        """Undo outside edit mode: review actions only (keep / archive / reason /
        new conversation). Stops at an edit instead of reverting it; that edit can
        still be undone from edit mode on its conversation. Stopping (rather than
        skipping past it) keeps the history in order."""
        if self._project is None:
            return
        last = self._project.last_change()
        hint = self._finder_hint(last)
        if hint is not None:
            self.undoNote.emit(hint)
            return
        edited = [cid for cid, action in last if action == "edit"]
        if edited:
            self.undoNote.emit(f"Next undo is an edit in #{edited[0]}: open it and press E, then Ctrl+Z")
            return
        self.undo()

    @Slot(int, str)
    def setMessageContent(self, index: int, text: str) -> None:
        """Save new text for one message of the current conversation."""
        conv = self._current
        if self._project is None or conv is None or not 0 <= index < len(conv.messages):
            return
        old = conv.messages[index].content
        if not isinstance(old, str) or old == text:
            return
        edited = copy.deepcopy(conv)
        edited.messages[index].content = text
        self._save_edit(edited)

    @Slot(int)
    def deleteMessage(self, index: int) -> None:
        """Remove one turn from the current conversation (undoable)."""
        conv = self._current
        if self._project is None or conv is None or not 0 <= index < len(conv.messages):
            return
        edited = copy.deepcopy(conv)
        del edited.messages[index]
        self._save_edit(edited)

    @Slot(int, str)
    def insertMessage(self, index: int, role: str) -> None:
        """Insert an empty turn with ``role`` at ``index`` (0..len) of the current
        conversation (undoable). Round-trip hints stay None, so the new message is
        written with the schema's default key order."""
        conv = self._current
        if self._project is None or conv is None or role not in ROLES or not 0 <= index <= len(conv.messages):
            return
        edited = copy.deepcopy(conv)
        edited.messages.insert(index, Message(role, ""))
        self._save_edit(edited)

    @Slot()
    def addSystemTurn(self) -> None:
        """Give the current conversation a system turn at the top (undoable edit),
        filled with the project system prompt, else the data's most common one.
        Does nothing if it already starts with a system turn."""
        conv = self._current
        if self._project is None or conv is None or (conv.messages and conv.messages[0].role == SYSTEM):
            return
        text = self._project.system_prompt() or self._project.common_system_prompt() or ""
        edited = copy.deepcopy(conv)
        edited.messages.insert(0, Message(SYSTEM, text))
        self._save_edit(edited)

    @Slot(int, int)
    def moveMessage(self, index: int, step: int) -> None:
        """Swap turn ``index`` with its neighbour ``step`` (+1 / -1) away (undoable)."""
        conv = self._current
        target = index + step
        if self._project is None or conv is None or step not in (-1, 1):
            return
        if not (0 <= index < len(conv.messages) and 0 <= target < len(conv.messages)):
            return
        edited = copy.deepcopy(conv)
        msgs = edited.messages
        msgs[index], msgs[target] = msgs[target], msgs[index]
        self._save_edit(edited)

    def _save_edit(self, edited: Conversation) -> None:
        issues = self._project.update_conversation(edited)
        self._current = self._project.get(edited.id)
        self._model.refresh(self._project, [edited.id])
        self._messages.update(self._current, issues)
        self.stateChanged.emit()

    # -- helpers -------------------------------------------------------------

    def _decide(self, status: str) -> None:
        conv = self._current
        if self._project is None or conv is None:
            return
        # Re-archiving (e.g. while re-reviewing the archive) keeps the reason.
        self._project.set_status(conv.id, status, conv.archive_reason)
        self._model.refresh(self._project, [conv.id])
        self._select(self._next_row())
        if status == ARCHIVE:
            self.archived.emit(conv.id)

    def _next_row(self) -> int:
        """First row after the current one, wrapping, whose status is the one the
        queue is working through (unreviewed for "all"); else the next row."""
        wanted = _QUEUES[self._queue][1]
        count = self._model.rowCount()
        start = self._current_row
        for step in range(1, count + 1):
            row = (start + step) % count
            if row != start and self._model.status_at(row) == wanted:
                return row
        return min(start + 1, count - 1)

    def _first_row(self) -> int:
        """Where to start in a queue: the first row the queue is working through, else 0."""
        wanted = _QUEUES[self._queue][1]
        return next((r for r in range(self._model.rowCount()) if self._model.status_at(r) == wanted), 0)

    def _select(self, row: int) -> None:
        cid = self._model.id_at(row)
        if self._project is None or cid is None:
            self._current_row = -1
            self._current = None
            self._messages.reset(None)
        else:
            self._current_row = row
            self._current = self._project.get(cid)
            self._messages.reset(self._current, validate(self._current))
            self._project.set_ui_state("current", str(cid))  # reopen here next time
        self.stateChanged.emit()

    def _create(self, source: Path, target: Path, schema: SchemaSpec | None) -> None:
        try:
            project = Project.create(target, source, schema)
        except SchemaDetectionError as e:
            if e.candidates:
                self._pending = (source, target, e.candidates)
                self.schemaChoiceNeeded.emit([c.label for c in e.candidates])
            else:
                self.message.emit(str(e))
            return
        except (DatasetLoadError, ProjectError, OSError) as e:
            self.message.emit(f"Could not import {source.name}: {e}")
            return
        self._set_project(project)
        if not project.roundtrip_exact:
            self.message.emit(
                "This file's formatting could not be reproduced exactly. "
                "Exports will contain the same data, but the formatting may differ."
            )

    @staticmethod
    def _load_custom(project: Project | None) -> tuple[str, list[int]] | None:
        if project is None:
            return None
        label = project.ui_state("queue.label")
        try:
            ids = json.loads(project.ui_state("queue.ids") or "null")
        except ValueError:
            return None
        if not label or not isinstance(ids, list) or not all(isinstance(i, int) for i in ids):
            return None
        return label, ids

    def _reset_model(self) -> None:
        """Load the list for the current queue."""
        if self._queue == CUSTOM and self._custom is not None:
            self._model.reset(self._project, None, self._custom[1])
            # Drop ids of conversations that no longer exist (an undone "new conversation").
            self._custom = (self._custom[0], [self._model.id_at(r) for r in range(self._model.rowCount())])
        else:
            self._model.reset(self._project, _QUEUES[self._queue][0])

    def _set_project(self, project: Project | None) -> None:
        if self._project is not None:
            self._project.close()
        self._project = project
        self._current_row = -1
        queue = project.ui_state("queue", "all") if project is not None else "all"
        self._custom = self._load_custom(project)
        if queue not in _QUEUES or (queue == CUSTOM and self._custom is None):
            queue = "all"
        self._queue = queue
        self._reset_model()
        if project is not None:
            if self._settings is not None:
                self._settings.add_recent(project.path)
            # Reopen where the user left off, else at the first conversation to review.
            last = project.ui_state("current")
            row = self._model.row_of(int(last)) if last and last.isdigit() else -1
            self._select(row if row >= 0 else self._first_row())
        else:
            self._select(-1)
        self.projectChanged.emit()
