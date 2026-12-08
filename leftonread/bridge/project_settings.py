"""Settings → Project, exposed to QML as ``backend.projectSettings``.

The project system prompt (plan §8.1): stored in the project, with an on/off
switch. Saving changes no conversation; *Apply to all* writes it as the first
turn of every conversation in one bulk undo step (undone from Finder or here).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Property, QObject, Signal, Slot

if TYPE_CHECKING:
    from .backend import Backend


class ProjectSettings(QObject):
    changed = Signal()
    notice = Signal(str)  # what Apply did, for a toast

    def __init__(self, backend: Backend):
        super().__init__(backend)
        self._backend = backend
        backend.projectChanged.connect(self.changed)

    def _project(self):
        return self._backend.project

    def _available(self) -> bool:
        return self._project() is not None

    def _system_prompt(self) -> str:
        """The stored prompt; before one is saved, the data's most common one (pre-fill)."""
        p = self._project()
        if p is None:
            return ""
        stored = p.system_prompt()
        return stored if stored is not None else (p.common_system_prompt() or "")

    def _prefilled(self) -> bool:
        p = self._project()
        return p is not None and p.system_prompt() is None and p.common_system_prompt() is not None

    def _enabled(self) -> bool:
        p = self._project()
        return p is not None and p.system_prompt_enabled()

    available = Property(bool, _available, notify=changed)
    systemPrompt = Property(str, _system_prompt, notify=changed)
    prefilled = Property(bool, _prefilled, notify=changed)
    systemPromptEnabled = Property(bool, _enabled, notify=changed)

    @Slot(str, bool)
    def save(self, text: str, enabled: bool) -> None:
        p = self._project()
        if p is None:
            return
        p.set_system_prompt(text, enabled)
        self.changed.emit()

    @Slot(str, result="QVariantMap")
    def plan(self, text: str) -> dict:
        """What Apply to all would do: {"insert": n, "replace": n}."""
        p = self._project()
        if p is None:
            return {"insert": 0, "replace": 0}
        insert, replace = p.system_prompt_plan(text)
        return {"insert": insert, "replace": replace}

    @Slot(str)
    def applyToAll(self, text: str) -> None:
        """Save ``text`` (switched on) and make it the first turn of every conversation."""
        p = self._project()
        if p is None:
            return
        p.set_system_prompt(text, True)
        changed = p.apply_system_prompt(text)
        self.changed.emit()
        self._backend.refreshIds(changed)
        if changed:
            n = len(changed)
            self.notice.emit(f"System prompt applied to {n} conversation{'s' if n != 1 else ''}. Undo with Ctrl+Z")
        else:
            self.notice.emit("Every conversation already starts with this prompt")
