"""The project file: a SQLite database holding one imported dataset.

    source.json ──import──▶ name.dsproj ──export──▶ keep.json / archive.json
    (never modified)        (edits, status, tags,   (clean: same schema and
                             undo history)            format as the source)

Every change is committed immediately and recorded in ``history`` as a
before/after snapshot of the conversation, so anything can be undone. Changes
made inside :meth:`Project.batch` form one undo step.
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator

from . import io
from .io import FileFormat
from .model import ARCHIVE, STATUSES, SYSTEM, Conversation, Issue, Message, validate
from .schema import SchemaSpec
from .search import Match, Replacer, SearchResult, find_all, replace_spans, snippet
from .tags import TagFilter

SCHEMA_VERSION = 1
PROJECT_SUFFIX = ".dsproj"
SEARCH_LIMIT = 1000  # matches returned by Project.search; the counts cover all of them

_DDL = """
CREATE TABLE project (key TEXT PRIMARY KEY, value TEXT NOT NULL);

CREATE TABLE conversations (
    id             INTEGER PRIMARY KEY,
    source_index   INTEGER,              -- position in the source file; NULL if created in the app
    data_json      TEXT NOT NULL,        -- messages
    extra_json     TEXT NOT NULL,        -- other item keys + round-trip hints
    status         TEXT NOT NULL DEFAULT 'unreviewed'
                   CHECK (status IN ('unreviewed', 'keep', 'archive')),
    archive_reason TEXT,
    updated_at     TEXT NOT NULL
);
CREATE INDEX conversations_status ON conversations(status);

CREATE TABLE tags (
    conversation_id INTEGER NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    tag             TEXT NOT NULL,
    PRIMARY KEY (conversation_id, tag)
);
CREATE INDEX tags_tag ON tags(tag);

CREATE TABLE history (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id        INTEGER NOT NULL,    -- one undo step
    conversation_id INTEGER NOT NULL,
    action          TEXT NOT NULL,
    before_json     TEXT,                -- NULL: conversation did not exist
    after_json      TEXT,
    ts              TEXT NOT NULL
);
CREATE INDEX history_group ON history(group_id);

CREATE VIRTUAL TABLE messages_fts USING fts5(
    conversation_id UNINDEXED,
    role UNINDEXED,
    content,
    tokenize = 'unicode61 remove_diacritics 0'
);
"""

# History actions of bulk operations start with this; they form their own undo scope
# (undone from Finder), separate from review actions and single-conversation edits.
BULK_PREFIX = "bulk."

_ORDER = "ORDER BY source_index IS NULL, source_index, id"
_UI_PREFIX = "ui."
# Project configuration (Settings → Project). Stored in the project table; not
# part of undo history and never exported (only an applied prompt is data).
_SYSTEM_PROMPT = "system_prompt"
_SYSTEM_PROMPT_ENABLED = "system_prompt.enabled"


class ProjectError(Exception):
    pass


class SourceState(Enum):
    UNCHANGED = "unchanged"
    CHANGED = "changed"
    MISSING = "missing"


class Project:
    """An open project file. Use :meth:`create` or :meth:`open`, then :meth:`close`."""

    def __init__(self, path: Path, conn: sqlite3.Connection):
        self.path = path
        self._conn = conn
        self._group: int | None = None
        self._meta: dict[str, str] = dict(conn.execute("SELECT key, value FROM project"))

    # -- lifecycle -----------------------------------------------------------

    @classmethod
    def create(cls, path: str | Path, source: str | Path, schema: SchemaSpec | None = None) -> Project:
        """Import ``source`` into a new project file at ``path``.

        Raises the errors of :func:`leftonread.core.io.load`; on
        SchemaDetectionError, ask the user and call again with ``schema``.
        """
        path = Path(path)
        source = Path(source).resolve()
        if path.exists():
            raise ProjectError(f"{path} already exists.")

        dataset = io.load(source, schema)
        conn = _connect(path)
        try:
            conn.executescript(_DDL)
            now = _now()
            meta = {
                "schema_version": str(SCHEMA_VERSION),
                "source_path": str(source),
                "source_hash": dataset.sha256,
                "schema": json.dumps(dataset.schema.to_dict()),
                "format": json.dumps(dataset.format.to_dict()),
                "roundtrip_exact": "1" if dataset.exact else "0",
                "created_at": now,
            }
            with conn:
                conn.executemany("INSERT INTO project (key, value) VALUES (?, ?)", meta.items())
                for index, conv in enumerate(dataset.conversations):
                    data_json, extra_json = _encode(conv)
                    conn.execute(
                        "INSERT INTO conversations (id, source_index, data_json, extra_json, updated_at)"
                        " VALUES (?, ?, ?, ?, ?)",
                        (conv.id, index, data_json, extra_json, now),
                    )
                    _index_messages(conn, conv.id, conv.messages)
        except BaseException:
            conn.close()
            path.unlink(missing_ok=True)
            raise
        return cls(path, conn)

    @classmethod
    def open(cls, path: str | Path) -> Project:
        path = Path(path)
        if not path.is_file():
            raise ProjectError(f"{path} does not exist.")
        conn = _connect(path)
        try:
            row = conn.execute("SELECT value FROM project WHERE key = 'schema_version'").fetchone()
        except sqlite3.DatabaseError as e:
            conn.close()
            raise ProjectError(f"{path} is not a project file.") from e
        if row is None or int(row[0]) != SCHEMA_VERSION:
            conn.close()
            raise ProjectError(f"{path} has an unsupported project version.")
        return cls(path, conn)

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> Project:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # -- metadata ------------------------------------------------------------

    @property
    def source_path(self) -> Path:
        return Path(self._meta["source_path"])

    @property
    def schema(self) -> SchemaSpec:
        return SchemaSpec.from_dict(json.loads(self._meta["schema"]))

    @property
    def format(self) -> FileFormat:
        return FileFormat.from_dict(json.loads(self._meta["format"]))

    @property
    def roundtrip_exact(self) -> bool:
        """Whether an unedited export reproduces the source byte for byte."""
        return self._meta["roundtrip_exact"] == "1"

    def check_source(self) -> SourceState:
        """Has the source file changed since import?"""
        if not self.source_path.is_file():
            return SourceState.MISSING
        if io.file_sha256(self.source_path) != self._meta["source_hash"]:
            return SourceState.CHANGED
        return SourceState.UNCHANGED

    # -- workspace state -----------------------------------------------------

    # Where the user left off (queue, current conversation, ...). Stored in the
    # project table under a "ui." prefix; not part of undo history or exports.

    def ui_state(self, key: str, default: str | None = None) -> str | None:
        return self._meta.get(_UI_PREFIX + key, default)

    def set_ui_state(self, key: str, value: str | None) -> None:
        self._set_meta(_UI_PREFIX + key, value)

    def _set_meta(self, full: str, value: str | None) -> None:
        if self._meta.get(full) == value:
            return
        with self._conn:
            if value is None:
                self._conn.execute("DELETE FROM project WHERE key = ?", (full,))
                self._meta.pop(full, None)
            else:
                self._conn.execute(
                    "INSERT INTO project (key, value) VALUES (?, ?)"
                    " ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                    (full, value),
                )
                self._meta[full] = value

    # -- project system prompt -----------------------------------------------

    # The prompt every conversation should start with (plan §8.1). Saving it
    # changes no conversation: apply_system_prompt() does, as one bulk step.

    def system_prompt(self) -> str | None:
        """The stored project system prompt, or None if none was saved yet."""
        return self._meta.get(_SYSTEM_PROMPT)

    def system_prompt_enabled(self) -> bool:
        return self._meta.get(_SYSTEM_PROMPT_ENABLED) == "1"

    def set_system_prompt(self, text: str, enabled: bool) -> None:
        self._set_meta(_SYSTEM_PROMPT, text)
        self._set_meta(_SYSTEM_PROMPT_ENABLED, "1" if enabled else "0")

    def common_system_prompt(self) -> str | None:
        """The most common text of a leading system turn, or None if no
        conversation starts with one (ties: the one seen first)."""
        mask = (1 << _FTS_SHIFT) - 1
        counts = Counter(
            content for rowid, content in self._conn.execute(
                "SELECT rowid, content FROM messages_fts WHERE role = ? ORDER BY rowid", (SYSTEM,)
            ) if rowid & mask == 0
        )
        return counts.most_common(1)[0][0] if counts else None

    def _system_prompt_changes(self, text: str) -> tuple[list[int], list[int]]:
        """(ids that need a system turn inserted, ids whose leading one differs)."""
        insert, replace = [], []
        for cid, data_json in self._conn.execute(f"SELECT id, data_json FROM conversations {_ORDER}"):
            messages = json.loads(data_json)
            if not messages or messages[0]["role"] != SYSTEM:
                insert.append(cid)
            elif messages[0].get("content") != text:
                replace.append(cid)
        return insert, replace

    def system_prompt_plan(self, text: str) -> tuple[int, int]:
        """How many conversations applying ``text`` would give a new system turn,
        and how many would have their leading one replaced."""
        insert, replace = self._system_prompt_changes(text)
        return len(insert), len(replace)

    def apply_system_prompt(self, text: str) -> list[int]:
        """Make ``text`` the first turn of every conversation: replace a leading
        system turn's text, or insert one. One undo step (``bulk.system_prompt``).
        Returns the changed ids."""
        insert, replace = self._system_prompt_changes(text)
        changed = set(insert) | set(replace)
        ids = [cid for cid in self.ids() if cid in changed]
        with self.batch():
            for cid in ids:
                conv = self.get(cid)
                if conv.messages and conv.messages[0].role == SYSTEM:
                    conv.messages[0].content = text
                else:
                    conv.messages.insert(0, Message(SYSTEM, text))
                self._write(conv, BULK_PREFIX + "system_prompt")
        return ids

    # -- reading -------------------------------------------------------------

    def count(self, statuses: str | Iterable[str] | None = None) -> int:
        where, params = _status_filter(statuses)
        return self._conn.execute(f"SELECT COUNT(*) FROM conversations {where}", params).fetchone()[0]

    def counts(self) -> dict[str, int]:
        result = dict.fromkeys(STATUSES, 0)
        result.update(self._conn.execute("SELECT status, COUNT(*) FROM conversations GROUP BY status"))
        return result

    def ids(self, statuses: str | Iterable[str] | None = None, tag_filter: TagFilter | None = None) -> list[int]:
        where, params = _status_filter(statuses)
        ids = [r[0] for r in self._conn.execute(f"SELECT id FROM conversations {where} {_ORDER}", params)]
        if tag_filter is None:
            return ids
        tags = self._tag_map()
        return [cid for cid in ids if tag_filter.matches(tags.get(cid, set()))]

    def _tag_map(self) -> dict[int, set[str]]:
        tags: dict[int, set[str]] = {}
        for cid, tag in self._conn.execute("SELECT conversation_id, tag FROM tags"):
            tags.setdefault(cid, set()).add(tag)
        return tags

    def tag_counts(self) -> list[tuple[str, int]]:
        """Every tag with the number of conversations that have it, most used first."""
        rows = self._conn.execute("SELECT tag, COUNT(*) FROM tags GROUP BY tag").fetchall()
        return sorted(rows, key=lambda r: (-r[1], r[0].casefold()))

    def get(self, conversation_id: int) -> Conversation:
        row = self._conn.execute(
            "SELECT id, data_json, extra_json, status, archive_reason FROM conversations WHERE id = ?",
            (conversation_id,),
        ).fetchone()
        if row is None:
            raise KeyError(conversation_id)
        tags = {r[0] for r in self._conn.execute("SELECT tag FROM tags WHERE conversation_id = ?", (conversation_id,))}
        return _decode(row, tags)

    def conversations(self, statuses: str | Iterable[str] | None = None) -> Iterator[Conversation]:
        tags = self._tag_map()
        where, params = _status_filter(statuses)
        rows = self._conn.execute(
            f"SELECT id, data_json, extra_json, status, archive_reason FROM conversations {where} {_ORDER}", params
        )
        for row in rows:
            yield _decode(row, tags.get(row[0], set()))

    def search(
        self, pattern: re.Pattern[str], roles: Iterable[str], ids: Iterable[int], limit: int = SEARCH_LIMIT
    ) -> SearchResult:
        """Find ``pattern`` in the text messages of the conversations ``ids`` (in
        that order), only in messages whose role is in ``roles``. At most
        ``limit`` matches are returned; the counts cover every match."""
        roles = set(roles)
        order = list(ids)
        wanted = set(order)
        mask = (1 << _FTS_SHIFT) - 1
        found: dict[int, list[tuple[Match, str]]] = {}
        for rowid, role, content in self._conn.execute("SELECT rowid, role, content FROM messages_fts ORDER BY rowid"):
            cid = rowid >> _FTS_SHIFT
            if cid not in wanted or role not in roles:
                continue
            spans = find_all(pattern, content)
            if spans:
                index = rowid & mask
                found.setdefault(cid, []).extend((Match(cid, index, role, s, e), content) for s, e in spans)
        matches: list[Match] = []
        snippets: list[tuple[str, str, str]] = []
        total = 0
        conversation_ids = []
        for cid in order:
            hits = found.get(cid)
            if not hits:
                continue
            conversation_ids.append(cid)
            total += len(hits)
            for match, content in hits[: max(0, limit - len(matches))]:
                matches.append(match)
                snippets.append(snippet(content, match.start, match.end))
        return SearchResult(matches, total, conversation_ids, snippets)

    def statuses(self, conversation_ids: Iterable[int]) -> dict[int, str]:
        """Status of each of the given conversations (missing ids are left out)."""
        wanted = set(conversation_ids)
        return {cid: status for cid, status in self._conn.execute("SELECT id, status FROM conversations")
                if cid in wanted}

    def tags_of(self, conversation_ids: Iterable[int]) -> dict[int, set[str]]:
        """Tags of each of the given conversations (untagged ones are left out)."""
        wanted = set(conversation_ids)
        return {cid: tags for cid, tags in self._tag_map().items() if cid in wanted}

    def message_count(self) -> int:
        """Number of text messages in the search index."""
        return self._conn.execute("SELECT COUNT(*) FROM messages_fts").fetchone()[0]

    def validate_all(self) -> dict[int, list[Issue]]:
        return {c.id: issues for c in self.conversations() if (issues := validate(c))}

    # -- changing ------------------------------------------------------------

    @contextmanager
    def batch(self) -> Iterator[None]:
        """Group the changes made inside into one transaction and one undo step."""
        if self._group is not None:
            yield
            return
        self._group = self._conn.execute("SELECT COALESCE(MAX(group_id), 0) + 1 FROM history").fetchone()[0]
        try:
            with self._conn:
                yield
        finally:
            self._group = None

    def update_conversation(self, conversation: Conversation) -> list[Issue]:
        """Save edited messages / extra keys. Status and tags are not touched.

        Returns validation warnings for the saved conversation.
        """
        if conversation.id is None:
            raise ValueError("Conversation has no id.")
        self._write(conversation, "edit")
        return validate(conversation)

    def _write(self, conversation: Conversation, action: str) -> None:
        """Store the messages / extra keys of ``conversation`` as history ``action``."""
        data_json, extra_json = _encode(conversation)

        def mutate() -> None:
            self._conn.execute(
                "UPDATE conversations SET data_json = ?, extra_json = ?, updated_at = ? WHERE id = ?",
                (data_json, extra_json, _now(), conversation.id),
            )
            _index_messages(self._conn, conversation.id, conversation.messages)

        self._change(conversation.id, action, mutate)

    def replace(
        self,
        pattern: re.Pattern[str],
        replacer: Replacer,
        roles: Iterable[str],
        ids: Iterable[int],
        exclude: Iterable[tuple[int, int, int, int]] = (),
    ) -> tuple[list[int], int]:
        """Replace every match of ``pattern`` in the text messages with a role in
        ``roles`` of the conversations ``ids``, except the matches in ``exclude``
        (conversation id, message index, start, end). One undo step
        (``bulk.replace``). Returns the changed ids (in ``ids`` order) and the
        number of replacements. Raises SearchError for an invalid replacement,
        before anything is stored."""
        roles = set(roles)
        order = list(ids)
        wanted = set(order)
        skip: dict[tuple[int, int], set[tuple[int, int]]] = {}
        for cid, index, start, end in exclude:
            skip.setdefault((cid, index), set()).add((start, end))
        mask = (1 << _FTS_SHIFT) - 1
        hits: dict[int, list[int]] = {}  # cid -> message indexes with a match
        for rowid, role, content in self._conn.execute("SELECT rowid, role, content FROM messages_fts ORDER BY rowid"):
            cid = rowid >> _FTS_SHIFT
            if cid in wanted and role in roles and find_all(pattern, content):
                hits.setdefault(cid, []).append(rowid & mask)
        changed: list[int] = []
        total = 0
        with self.batch():
            for cid in order:
                if cid not in hits:
                    continue
                conv = self.get(cid)
                count = 0
                for index in hits[cid]:
                    msg = conv.messages[index]
                    if not isinstance(msg.content, str):
                        continue
                    msg.content, n = replace_spans(msg.content, pattern, replacer, skip.get((cid, index), ()))
                    count += n
                if count:
                    self._write(conv, BULK_PREFIX + "replace")
                    changed.append(cid)
                    total += count
        return changed, total

    def add_conversation(self, conversation: Conversation) -> int:
        """Add a conversation created in the app (one undo step). Returns its id.

        It gets the next free id, status unreviewed and no source position, so
        it sorts after the imported conversations in lists and exports. The id
        on ``conversation`` is ignored.
        """
        data_json, extra_json = _encode(conversation)
        with self.batch():
            cid = self._conn.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM conversations").fetchone()[0]
            self._conn.execute(
                "INSERT INTO conversations (id, source_index, data_json, extra_json, updated_at)"
                " VALUES (?, NULL, ?, ?, ?)",
                (cid, data_json, extra_json, _now()),
            )
            _index_messages(self._conn, cid, conversation.messages)
            self._conn.execute(
                "INSERT INTO history (group_id, conversation_id, action, before_json, after_json, ts)"
                " VALUES (?, ?, 'create', NULL, ?, ?)",
                (self._group, cid, json.dumps(self._snapshot(cid)), _now()),
            )
        return cid

    def set_status(self, conversation_id: int, status: str, reason: str | None = None) -> None:
        """Set keep / archive / unreviewed. ``reason`` is kept only for archive."""
        _check_status(status)
        reason = reason if status == ARCHIVE else None
        self._change(
            conversation_id,
            "status",
            lambda: self._conn.execute(
                "UPDATE conversations SET status = ?, archive_reason = ?, updated_at = ? WHERE id = ?",
                (status, reason, _now(), conversation_id),
            ),
        )

    def set_archive_reason(self, conversation_id: int, reason: str | None) -> None:
        """Set or clear why an archived conversation was archived (own undo step)."""
        if self.get(conversation_id).status != ARCHIVE:
            raise ValueError(f"Conversation {conversation_id} is not archived.")
        reason = (reason or "").strip() or None
        self._change(
            conversation_id,
            "reason",
            lambda: self._conn.execute(
                "UPDATE conversations SET archive_reason = ?, updated_at = ? WHERE id = ?",
                (reason, _now(), conversation_id),
            ),
        )

    # Tags are case-insensitive: "Night" and "night" are one tag, spelled the way it
    # was first used. _spelling() maps a name onto an existing tag.

    def _spelling(self, tag: str, exclude: str | None = None) -> str:
        tag = _clean_tag(tag)
        key = tag.casefold()
        for (existing,) in self._conn.execute("SELECT DISTINCT tag FROM tags"):
            if existing.casefold() == key and existing != exclude:
                return existing
        return tag

    def tag_spelling(self, tag: str) -> str:
        """How ``tag`` is spelled in this project (an existing tag's spelling wins)."""
        return self._spelling(tag)

    def _tag_ids(self, tag: str) -> list[int]:
        return [r[0] for r in self._conn.execute(
            "SELECT conversation_id FROM tags WHERE tag = ? ORDER BY conversation_id", (tag,)
        )]

    def add_tag(self, conversation_id: int, tag: str) -> None:
        tag = self._spelling(tag)
        self._change(
            conversation_id,
            "tag",
            lambda: self._conn.execute(
                "INSERT OR IGNORE INTO tags (conversation_id, tag) VALUES (?, ?)", (conversation_id, tag)
            ),
        )

    def remove_tag(self, conversation_id: int, tag: str) -> None:
        tag = self._spelling(tag)
        self._change(
            conversation_id,
            "untag",
            lambda: self._conn.execute(
                "DELETE FROM tags WHERE conversation_id = ? AND tag = ?", (conversation_id, tag)
            ),
        )

    # Bulk tag operations: each is one undo step (a "bulk.*" history group).
    # They return the ids of the conversations that actually changed.

    def tag_many(self, conversation_ids: Iterable[int], tag: str) -> list[int]:
        tag = self._spelling(tag)
        have = set(self._tag_ids(tag))
        changed = [cid for cid in dict.fromkeys(conversation_ids) if cid not in have]
        with self.batch():
            for cid in changed:
                self._change(cid, BULK_PREFIX + "tag", lambda cid=cid: self._conn.execute(
                    "INSERT OR IGNORE INTO tags (conversation_id, tag) VALUES (?, ?)", (cid, tag)
                ))
        return changed

    def untag_many(self, conversation_ids: Iterable[int], tag: str) -> list[int]:
        tag = self._spelling(tag)
        have = set(self._tag_ids(tag))
        changed = [cid for cid in dict.fromkeys(conversation_ids) if cid in have]
        with self.batch():
            for cid in changed:
                self._change(cid, BULK_PREFIX + "untag", lambda cid=cid: self._conn.execute(
                    "DELETE FROM tags WHERE conversation_id = ? AND tag = ?", (cid, tag)
                ))
        return changed

    def set_status_many(self, conversation_ids: Iterable[int], status: str, reason: str | None = None) -> list[int]:
        """Set keep / archive / unreviewed on many conversations (one undo step,
        history action ``bulk.<status>``). ``reason`` is kept only for archive.
        Conversations that already have this status and reason are left alone."""
        _check_status(status)
        reason = ((reason or "").strip() or None) if status == ARCHIVE else None
        ids = list(dict.fromkeys(conversation_ids))
        current: dict[int, tuple[str, str | None]] = {}
        for chunk in range(0, len(ids), 500):
            part = ids[chunk:chunk + 500]
            marks = ",".join("?" * len(part))
            current.update((r[0], (r[1], r[2])) for r in self._conn.execute(
                f"SELECT id, status, archive_reason FROM conversations WHERE id IN ({marks})", part
            ))
        changed = [cid for cid in ids if cid in current and current[cid] != (status, reason)]
        with self.batch():
            for cid in changed:
                self._change(cid, BULK_PREFIX + status, lambda cid=cid: self._conn.execute(
                    "UPDATE conversations SET status = ?, archive_reason = ?, updated_at = ? WHERE id = ?",
                    (status, reason, _now(), cid),
                ))
        return changed

    def has_tags(self) -> bool:
        """Whether any conversation in the project has a tag."""
        return self._conn.execute("SELECT EXISTS (SELECT 1 FROM tags)").fetchone()[0] == 1

    def rename_tag(self, old: str, new: str) -> list[int]:
        """Rename tag ``old`` everywhere. If ``new`` is another existing tag the two
        merge. Changing only the case ("night" -> "Night") respells it."""
        old = self._spelling(old)
        new = self._spelling(new, exclude=old)
        if new == old:
            return []
        ids = self._tag_ids(old)

        def mutate(cid: int) -> None:
            self._conn.execute("DELETE FROM tags WHERE conversation_id = ? AND tag = ?", (cid, old))
            self._conn.execute("INSERT OR IGNORE INTO tags (conversation_id, tag) VALUES (?, ?)", (cid, new))

        with self.batch():
            for cid in ids:
                self._change(cid, BULK_PREFIX + "rename_tag", lambda cid=cid: mutate(cid))
        return ids

    def delete_tag(self, tag: str) -> list[int]:
        """Remove ``tag`` from every conversation (one undo step)."""
        tag = self._spelling(tag)
        ids = self._tag_ids(tag)
        with self.batch():
            for cid in ids:
                self._change(cid, BULK_PREFIX + "delete_tag", lambda cid=cid: self._conn.execute(
                    "DELETE FROM tags WHERE conversation_id = ? AND tag = ?", (cid, tag)
                ))
        return ids

    @property
    def can_undo(self) -> bool:
        return self._conn.execute("SELECT EXISTS (SELECT 1 FROM history)").fetchone()[0] == 1

    def last_change(self) -> list[tuple[int, str]]:
        """The (conversation id, action) pairs the next ``undo()`` reverts; empty if none."""
        return self._conn.execute(
            "SELECT conversation_id, action FROM history"
            " WHERE group_id = (SELECT MAX(group_id) FROM history) ORDER BY id"
        ).fetchall()

    def undo(self) -> list[int]:
        """Undo the last change (or batch). Returns the affected conversation ids."""
        with self._conn:
            group = self._conn.execute("SELECT MAX(group_id) FROM history").fetchone()[0]
            if group is None:
                return []
            rows = self._conn.execute(
                "SELECT conversation_id, before_json FROM history WHERE group_id = ? ORDER BY id DESC", (group,)
            ).fetchall()
            for cid, before in rows:
                self._restore(cid, json.loads(before) if before is not None else None)
            self._conn.execute("DELETE FROM history WHERE group_id = ?", (group,))
        return sorted({cid for cid, _ in rows})

    def _change(self, conversation_id: int, action: str, mutate: Callable[[], Any]) -> None:
        with self.batch():
            before = self._snapshot(conversation_id)
            if before is None:
                raise KeyError(conversation_id)
            mutate()
            after = self._snapshot(conversation_id)
            if after != before:
                self._conn.execute(
                    "INSERT INTO history (group_id, conversation_id, action, before_json, after_json, ts)"
                    " VALUES (?, ?, ?, ?, ?, ?)",
                    (self._group, conversation_id, action, json.dumps(before), json.dumps(after), _now()),
                )

    def _snapshot(self, conversation_id: int) -> dict[str, Any] | None:
        row = self._conn.execute(
            "SELECT data_json, extra_json, status, archive_reason FROM conversations WHERE id = ?",
            (conversation_id,),
        ).fetchone()
        if row is None:
            return None
        tags = [r[0] for r in self._conn.execute(
            "SELECT tag FROM tags WHERE conversation_id = ? ORDER BY tag", (conversation_id,)
        )]
        return {"data": row[0], "extra": row[1], "status": row[2], "archive_reason": row[3], "tags": tags}

    def _restore(self, conversation_id: int, snapshot: dict[str, Any] | None) -> None:
        if snapshot is None:
            self._conn.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,))
            _index_messages(self._conn, conversation_id, [])
            return
        self._conn.execute(
            "UPDATE conversations SET data_json = ?, extra_json = ?, status = ?, archive_reason = ?, updated_at = ?"
            " WHERE id = ?",
            (snapshot["data"], snapshot["extra"], snapshot["status"], snapshot["archive_reason"], _now(),
             conversation_id),
        )
        self._conn.execute("DELETE FROM tags WHERE conversation_id = ?", (conversation_id,))
        self._conn.executemany(
            "INSERT INTO tags (conversation_id, tag) VALUES (?, ?)", [(conversation_id, t) for t in snapshot["tags"]]
        )
        messages = [Message.from_record(r) for r in json.loads(snapshot["data"])]
        _index_messages(self._conn, conversation_id, messages)

    # -- export --------------------------------------------------------------

    def export(
        self, path: str | Path, statuses: str | Iterable[str] | None = None, tag_filter: TagFilter | None = None
    ) -> int:
        """Write the conversations with the given statuses (all if None) that
        match ``tag_filter`` (all if None) to ``path``.

        The output uses the source's schema and formatting and contains no
        project-only data (status, tags, archive reasons). Returns the count.
        """
        path = Path(path)
        if path.resolve() == self.source_path.resolve():
            raise ProjectError("Refusing to overwrite the source file.")
        conversations = list(self.conversations(statuses))
        if tag_filter is not None:
            conversations = [c for c in conversations if tag_filter.matches(c.tags)]
        io.save(path, conversations, self.schema, self.format)
        return len(conversations)


# -- helpers ------------------------------------------------------------------


def _connect(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _check_status(status: str) -> None:
    if status not in STATUSES:
        raise ValueError(f"Unknown status {status!r}; expected one of {STATUSES}.")


def _clean_tag(tag: str) -> str:
    tag = tag.strip()
    if not tag:
        raise ValueError("Tag is empty.")
    return tag


def _status_filter(statuses: str | Iterable[str] | None) -> tuple[str, list[str]]:
    if statuses is None:
        return "", []
    wanted = [statuses] if isinstance(statuses, str) else list(statuses)
    for status in wanted:
        _check_status(status)
    return f"WHERE status IN ({', '.join('?' * len(wanted))})", wanted


def _encode(conv: Conversation) -> tuple[str, str]:
    data = [m.to_record() for m in conv.messages]
    extra = {"extra": conv.extra, "key_order": conv.key_order}
    return _dumps(data), _dumps(extra)


def _decode(row: tuple, tags: set[str]) -> Conversation:
    cid, data_json, extra_json, status, archive_reason = row
    extra = json.loads(extra_json)
    return Conversation(
        messages=[Message.from_record(r) for r in json.loads(data_json)],
        extra=extra["extra"],
        id=cid,
        status=status,
        archive_reason=archive_reason,
        tags=set(tags),
        key_order=extra["key_order"],
    )


def _dumps(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


# Search rows get rowid = conversation_id << 20 | message index, so all rows of
# one conversation form a rowid range: deleting them is an indexed range
# lookup instead of a scan of the whole FTS table.
_FTS_SHIFT = 20


def _index_messages(conn: sqlite3.Connection, conversation_id: int, messages: list[Message]) -> None:
    first = conversation_id << _FTS_SHIFT
    conn.execute("DELETE FROM messages_fts WHERE rowid BETWEEN ? AND ?", (first, first + (1 << _FTS_SHIFT) - 1))
    conn.executemany(
        "INSERT INTO messages_fts (rowid, conversation_id, role, content) VALUES (?, ?, ?, ?)",
        [
            (first + i, conversation_id, str(m.role), m.content)
            for i, m in enumerate(messages[: 1 << _FTS_SHIFT])
            if isinstance(m.content, str)
        ],
    )
