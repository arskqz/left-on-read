import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

pytest.importorskip("PySide6.QtQml")

from PySide6.QtCore import QObject, QSettings, QUrl  # noqa: E402
from PySide6.QtGui import QColor, QGuiApplication  # noqa: E402

from leftonread.app import create_engine  # noqa: E402
from leftonread.bridge.backend import Backend  # noqa: E402
from leftonread.bridge.models import ConversationListModel, MessageListModel  # noqa: E402
from leftonread.bridge.settings import MAX_RECENT, AppSettings  # noqa: E402
from leftonread.core.model import Conversation, Message, validate  # noqa: E402
from leftonread.core.project import Project  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QGuiApplication.instance() or QGuiApplication([])


@pytest.fixture
def project_file(unsloth_sample, tmp_path):
    path = tmp_path / "p.dsproj"
    Project.create(path, unsloth_sample).close()
    return path


@pytest.fixture
def settings(app, tmp_path):
    store = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    return AppSettings(store, backdrops_dir=tmp_path / "backdrops")


@pytest.fixture
def backend(settings):
    b = Backend(settings=settings)
    yield b
    b.close()


def url(path):
    return QUrl.fromLocalFile(str(path))


# -- models -------------------------------------------------------------------


def test_model_rows(app, project_file):
    model = ConversationListModel()
    with Project.open(project_file) as project:
        project.add_tag(2, "night")
        model.reset(project)
    assert model.rowCount() == 4
    first = model.index(0)
    assert model.data(first, model.IdRole) == 1
    assert model.data(first, model.PreviewRole) == "Good morning, Pip!"
    assert model.data(model.index(2), model.TurnsRole) == 4
    assert model.data(first, model.StatusRole) == "unreviewed"
    assert model.data(model.index(1), model.TagsRole) == ["night"]
    names = {bytes(n.data()) for n in model.roleNames().values()}
    assert names == {b"conversationId", b"preview", b"turns", b"status", b"tags"}


def test_model_refresh(app, project_file):
    model = ConversationListModel()
    changed = []
    model.dataChanged.connect(lambda a, b: changed.append(a.row()))
    with Project.open(project_file) as project:
        model.reset(project)
        project.set_status(3, "keep")
        model.refresh(project, [3])
    assert changed == [2]
    assert model.status_at(2) == "keep" and model.row_of(3) == 2 and model.id_at(2) == 3


def test_message_model(app):
    model = MessageListModel()
    conv = Conversation(messages=[Message("user", "hi"), Message("assistant", [{"type": "text"}])])
    model.reset(conv, validate(conv))
    assert model.rowCount() == 2
    assert model.data(model.index(0), model.RoleRole) == "user"
    assert model.data(model.index(0), model.EditableRole) is True
    assert model.data(model.index(1), model.EditableRole) is False
    assert '"type": "text"' in model.data(model.index(1), model.ContentRole)
    assert model.data(model.index(1), model.IssueRole) == "Content is not plain text"


# -- settings -----------------------------------------------------------------


def test_settings_defaults_and_persistence(settings, tmp_path):
    assert settings.backgroundColor.name() == "#020618"
    assert settings.highlightColor.name() == "#01ffff"
    assert settings.backdrop == ""

    settings.setHighlightColor(QColor("#ff8800"))
    again = AppSettings(QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat), tmp_path / "none")
    assert again.highlightColor.name() == "#ff8800"

    settings.resetAppearance()
    assert settings.highlightColor.name() == "#01ffff"


def test_settings_recent(settings, tmp_path):
    files = []
    for i in range(MAX_RECENT + 2):
        f = tmp_path / f"p{i}.dsproj"
        f.write_bytes(b"")
        files.append(f)
        settings.add_recent(f)
    settings.add_recent(files[5])  # moves to the top, no duplicate

    recent = settings.recentProjects
    assert len(recent) == MAX_RECENT
    assert recent[0]["name"] == "p5.dsproj" and recent[1]["name"] == f"p{MAX_RECENT + 1}.dsproj"
    assert all(r["exists"] for r in recent)

    files[5].unlink()
    assert settings.recentProjects[0]["exists"] is False
    settings.removeRecent(recent[0]["path"])
    assert "p5.dsproj" not in [r["name"] for r in settings.recentProjects]


def test_settings_backdrops(settings, tmp_path):
    folder = tmp_path / "backdrops"
    folder.mkdir()
    (folder / "a.png").write_bytes(b"")
    (folder / "b.JPG").write_bytes(b"")
    (folder / "notes.txt").write_text("x")
    settings.reloadBackdrops()
    names = [u.rsplit("/", 1)[1] for u in settings.backdrops]
    assert names == ["a.png", "b.JPG"]

    settings.setBackdrop(settings.backdrops[0])
    assert settings.backdrop.endswith("a.png")
    (folder / "a.png").unlink()
    assert settings.backdrop == ""  # a vanished file is ignored


def test_background_is_colour_or_backdrop(settings, tmp_path):
    from leftonread.bridge.settings import BACKDROP_DIM

    folder = tmp_path / "backdrops"
    folder.mkdir()
    (folder / "a.png").write_bytes(b"")
    settings.reloadBackdrops()

    settings.setBackgroundColor(QColor("#ffffff"))
    assert settings.effectiveBackground.name() == "#ffffff"

    # A backdrop is dimmed with a neutral colour, not the background colour.
    settings.setBackdrop(settings.backdrops[0])
    assert settings.effectiveBackground.name() == QColor(BACKDROP_DIM).name()

    # Picking a colour turns the backdrop off.
    settings.setBackgroundColor(QColor("#336699"))
    assert settings.backdrop == ""
    assert settings.effectiveBackground.name() == "#336699"


# -- backend ------------------------------------------------------------------


def test_backend_opens_project(backend, settings, project_file):
    messages = []
    backend.message.connect(messages.append)

    backend.openProject(url(project_file))

    assert backend.hasProject and backend.title == "p"
    assert backend.summary.startswith("4 conversations")
    assert backend.conversations.rowCount() == 4
    assert backend.currentRow == 0 and backend.messages.rowCount() == 3
    assert backend.currentStats["id"] == 1
    assert messages == []
    assert settings.recentProjects[0]["name"] == "p.dsproj"
    backend.close()
    assert not backend.hasProject and backend.conversations.rowCount() == 0
    assert backend.currentRow == -1 and backend.messages.rowCount() == 0


def test_backend_review_flow(backend, project_file):
    backend.openProject(url(project_file))
    assert (backend.reviewedCount, backend.totalCount) == (0, 4)

    backend.keep()
    assert backend.currentRow == 1 and backend.reviewedCount == 1
    assert backend.conversations.status_at(0) == "keep"

    backend.archive()
    assert backend.currentRow == 2
    assert backend.counts["archive"] == 1

    backend.skip()
    assert backend.currentRow == 3

    backend.keep()  # wraps around to the skipped one
    assert backend.currentRow == 2 and backend.reviewedCount == 3

    backend.undo()
    assert backend.reviewedCount == 2 and backend.currentRow == 3
    assert backend.conversations.status_at(3) == "unreviewed"


def test_backend_selects_first_unreviewed_on_open(backend, project_file):
    with Project.open(project_file) as project:
        project.set_status(1, "keep")
        project.set_status(2, "archive")
    backend.openProject(url(project_file))
    assert backend.currentRow == 2


def test_backend_edit_message(backend, project_file, tmp_path, unsloth_sample):
    backend.openProject(url(project_file))
    backend.setMessageContent(1, "Good morning, Pip!")  # unchanged: no edit recorded
    assert not backend.canUndo

    backend.setMessageContent(1, "Hello, Pip!")
    assert backend.canUndo
    assert backend.conversations.data(backend.conversations.index(0), ConversationListModel.PreviewRole) == "Hello, Pip!"

    with Project.open(project_file) as project:
        conv = project.get(1)
        assert conv.messages[1].content == "Hello, Pip!"
        assert conv.messages[1].key_order == ["role", "content"]
        assert conv.messages[0].content.startswith("You are Pip")

    backend.undo()
    out = tmp_path / "out.json"
    backend.exportTo(url(out), "all", "")
    assert out.read_bytes() == unsloth_sample.read_bytes()


def test_backend_edit_warns_but_saves(backend, project_file):
    backend.openProject(url(project_file))
    backend.setMessageContent(2, "   ")
    assert "Content is empty" in backend.currentStats["issues"]
    assert backend.messages.data(backend.messages.index(2), MessageListModel.IssueRole) == "Content is empty"


def test_backend_asks_for_schema_when_unsure(backend, tmp_path):
    source = tmp_path / "empty.json"
    source.write_text("[]", "utf-8")
    asked = []
    backend.schemaChoiceNeeded.connect(asked.append)

    backend.newProject(url(source), url(tmp_path / "empty"))

    assert len(asked) == 1 and len(asked[0]) == 3 and not backend.hasProject
    backend.importWithSchema(1)
    assert backend.hasProject and backend.currentRow == -1
    assert (tmp_path / "empty.dsproj").is_file()
    backend.skip()
    backend.keep()  # no conversation: nothing happens


def test_backend_reports_errors(backend, tmp_path):
    messages = []
    backend.message.connect(messages.append)
    backend.openProject(url(tmp_path / "missing.dsproj"))
    assert len(messages) == 1 and not backend.hasProject


def test_export_from_backend(backend, project_file, tmp_path):
    messages = []
    backend.message.connect(messages.append)
    backend.openProject(url(project_file))
    out = tmp_path / "out.json"

    backend.exportTo(url(out), "all", "")

    assert messages == ["Exported 4 conversations to out.json."]


# -- QML ----------------------------------------------------------------------


def test_main_qml_loads_without_warnings(app, settings, project_file, tmp_path):
    backend = Backend(settings=settings)
    warnings = []
    engine = create_engine(backend, settings, lambda ws: warnings.extend(w.toString() for w in ws))
    assert engine.rootObjects()
    window = engine.rootObjects()[0]
    app.processEvents()

    # Bindings that only evaluate with a project open, in each mode, must not warn either.
    backend.openProject(url(project_file))
    app.processEvents()
    review = window.findChild(QObject, "reviewScreen")
    review.setProperty("editing", True)
    app.processEvents()
    backend.keep()
    backend.setMessageContent(1, "Edited")
    app.processEvents()
    window.setProperty("mode", "finder")
    app.processEvents()
    window.findChild(QObject, "finderScreen").focusReplace()
    backend.finder.search("pip", False, False, False, ["user", "assistant"], "all", "")
    app.processEvents()
    window.setProperty("sidebarOpen", False)
    app.processEvents()
    window.setProperty("mode", "settings")
    app.processEvents()
    window.findChild(QObject, "settingsScreen").setProperty("section", "app")
    app.processEvents()
    window.findChild(QObject, "exportOptions").ask()
    app.processEvents()
    window.findChild(QObject, "exportTags").setProperty("text", "night AND")
    app.processEvents()

    folder = tmp_path / "backdrops"
    folder.mkdir()
    (folder / "x.png").write_bytes(b"")
    settings.reloadBackdrops()
    app.processEvents()

    backend.close()
    app.processEvents()
    window.setProperty("mode", "settings")  # Settings without a project: App only
    app.processEvents()

    assert warnings == []
    del engine


def test_backend_delete_message(backend, project_file, tmp_path, unsloth_sample):
    backend.openProject(url(project_file))
    backend.setCurrentRow(2)  # system + 4 turns
    backend.deleteMessage(4)
    assert backend.messages.rowCount() == 4
    assert backend.currentStats["turns"] == 3
    assert "Last message is not from the assistant" in backend.currentStats["issues"]
    with Project.open(project_file) as project:
        assert [m.content for m in project.get(3).messages][-1] == "Thanks, Pip."

    backend.deleteMessage(99)  # out of range: ignored
    backend.undo()
    assert backend.messages.rowCount() == 5
    out = tmp_path / "out.json"
    backend.exportTo(url(out), "all", "")
    assert out.read_bytes() == unsloth_sample.read_bytes()


def test_backend_insert_message(backend, project_file, tmp_path, unsloth_sample):
    backend.openProject(url(project_file))
    backend.setCurrentRow(2)  # system + 4 turns
    backend.insertMessage(5, "user")
    assert backend.messages.rowCount() == 6
    assert "Last message is not from the assistant" in backend.currentStats["issues"]
    backend.setMessageContent(5, "One more thing")
    backend.insertMessage(6, "assistant")
    backend.setMessageContent(6, "Sure.")
    with Project.open(project_file) as project:
        msgs = project.get(3).messages
        assert [(m.role, m.content) for m in msgs[-2:]] == [("user", "One more thing"), ("assistant", "Sure.")]

    backend.insertMessage(99, "user")  # out of range: ignored
    backend.insertMessage(0, "narrator")  # unknown role: ignored
    assert backend.messages.rowCount() == 7

    out = tmp_path / "edited.json"
    backend.exportTo(url(out), "all", "")
    text = out.read_text(encoding="utf-8")
    assert '"One more thing"' in text and '"Sure."' in text

    for _ in range(4):
        backend.undo()
    assert backend.messages.rowCount() == 5
    out = tmp_path / "out.json"
    backend.exportTo(url(out), "all", "")
    assert out.read_bytes() == unsloth_sample.read_bytes()


def test_backend_move_message(backend, project_file, tmp_path, unsloth_sample):
    backend.openProject(url(project_file))
    backend.setCurrentRow(2)  # system, user, assistant, user, assistant
    msgs = backend.messages
    texts = lambda: [msgs.data(msgs.index(i)) for i in range(msgs.rowCount())]  # noqa: E731
    before = texts()
    backend.moveMessage(3, -1)
    assert texts() == before[:2] + [before[3], before[2]] + before[4:]
    assert backend.currentStats["issues"]  # user, user, assistant, assistant: no longer alternating
    backend.moveMessage(0, -1)  # already first: ignored
    backend.moveMessage(4, 1)  # already last: ignored
    backend.moveMessage(1, 2)  # only single steps
    assert backend.canUndo
    backend.undo()
    assert texts() == before
    backend.exportTo(url(tmp_path / "out.json"), "all", "")
    assert (tmp_path / "out.json").read_bytes() == unsloth_sample.read_bytes()


def test_backend_new_conversation(backend, project_file, tmp_path, unsloth_sample):
    backend.openProject(url(project_file))
    backend.setQueue("archive")  # empty queue: a new conversation still shows up
    assert backend.conversations.rowCount() == 0 and backend.currentRow == -1
    backend.newConversation()
    assert backend.conversations.rowCount() == 1 and backend.currentRow == 0
    assert backend.totalCount == 5 and backend.currentStats["id"] == 5
    msgs = backend.messages
    assert msgs.rowCount() == 1
    assert (msgs.data(msgs.index(0), msgs.RoleRole), msgs.data(msgs.index(0))) == ("user", "")

    backend.setQueue("all")
    assert backend.currentRow == 4  # still selected, last row
    backend.close()
    backend.openProject(url(project_file))
    assert backend.currentStats["id"] == 5  # reopens on it

    backend.undo()
    assert backend.conversations.rowCount() == 4 and backend.totalCount == 4
    assert backend.currentRow == 3
    backend.exportTo(url(tmp_path / "out.json"), "all", "")
    assert (tmp_path / "out.json").read_bytes() == unsloth_sample.read_bytes()


def test_backend_undo_edit_stays_in_conversation(backend, project_file):
    backend.openProject(url(project_file))
    backend.keep()  # a review decision on conversation 1; now on 2
    current = backend.currentStats["id"]
    backend.undoEdit()  # last change is not an edit of this conversation: ignored
    assert backend.reviewedCount == 1 and backend.currentStats["id"] == current

    turns = backend.messages.rowCount()
    backend.deleteMessage(1)
    backend.setMessageContent(0, "changed")
    backend.undoEdit()
    assert backend.messages.data(backend.messages.index(0)) != "changed"
    assert backend.messages.rowCount() == turns - 1
    backend.undoEdit()
    assert backend.messages.rowCount() == turns
    backend.undoEdit()  # only the keep is left: untouched
    assert backend.reviewedCount == 1


def test_backend_undo_notes(backend, project_file):
    notes = []
    backend.undoNote.connect(notes.append)
    backend.openProject(url(project_file))
    cid = backend.currentStats["id"]

    backend.setMessageContent(1, "typo")
    backend.moveMessage(1, 1)
    backend.keep()
    backend.undo(); backend.undo(); backend.undo()  # keep, move, text: all silent
    assert notes == []

    backend.deleteMessage(1)
    backend.undo()
    assert notes == [f"Undone: deleted turn restored in #{cid}"]
    backend.insertMessage(1, "user")
    backend.undo()
    assert notes[-1] == f"Undone: added turn removed from #{cid}"
    backend.newConversation()
    new = backend.currentStats["id"]
    backend.undo()
    assert notes[-1] == f"Undone: new conversation #{new} removed"


def test_undo_review_stops_at_edits(backend, project_file):
    notes = []
    backend.undoNote.connect(notes.append)
    backend.openProject(url(project_file))
    first = backend.currentStats["id"]
    backend.deleteMessage(1)  # an edit
    backend.archive()  # then a review decision; moves on
    backend.undoReview()  # reverts the archive
    assert backend.reviewedCount == 0 and backend.currentStats["id"] == first
    turns = backend.messages.rowCount()
    backend.undoReview()  # an accidental second press: the edit is left alone
    assert backend.messages.rowCount() == turns
    assert notes[-1] == f"Next undo is an edit in #{first}: open it and press E, then Ctrl+Z"
    backend.undoEdit()  # from edit mode it works
    assert backend.messages.rowCount() == turns + 1
    backend.undoEdit()
    assert notes[-1] == "No more edits to undo in this conversation"


def test_backend_resumes_where_left(settings, project_file):
    first = Backend(settings=settings)
    first.openProject(url(project_file))
    first.keep()  # row 0 kept -> moves to row 1
    first.setCurrentRow(3)
    first.close()

    again = Backend(settings=settings)
    again.openProject(url(project_file))
    assert again.currentRow == 3 and again.currentStats["id"] == 4
    again.close()


def test_backend_queues_and_archive_reason(backend, project_file):
    archived = []
    backend.archived.connect(archived.append)
    backend.openProject(url(project_file))
    assert backend.queue == "all"
    backend.keep()  # conversation 1
    backend.archive()  # conversation 2
    assert archived == [2]
    assert backend.currentStats["id"] == 3

    backend.setArchiveReason(2, "repetitive")
    backend.setArchiveReason(3, "broken")  # not archived: ignored
    backend.setArchiveReason(99, "broken")  # unknown: ignored

    backend.setQueue("archive")
    assert backend.queue == "archive"
    assert backend.conversations.rowCount() == 1
    assert backend.currentStats["id"] == 2 and backend.currentStats["archiveReason"] == "repetitive"
    backend.archive()  # re-archiving while re-reviewing keeps the reason
    assert backend.currentStats["archiveReason"] == "repetitive"

    backend.setQueue("unreviewed")
    assert [backend.conversations.id_at(r) for r in range(backend.conversations.rowCount())] == [3, 4]
    backend.keep()  # 3 stays listed (marked kept) until the queue is reloaded
    assert backend.conversations.rowCount() == 2 and backend.currentStats["id"] == 4
    backend.setQueue("unreviewed")
    assert backend.conversations.rowCount() == 1

    backend.setQueue("nonsense")
    assert backend.queue == "unreviewed"
    path = backend._project.path
    backend.close()
    backend.openProject(url(path))
    assert backend.queue == "unreviewed" and backend.currentStats["id"] == 4


def test_edit_mode_keyboard(app, settings, project_file):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    backend = Backend(settings=settings)
    warnings = []
    engine = create_engine(backend, settings, lambda ws: warnings.extend(w.toString() for w in ws))
    window = engine.rootObjects()[0]
    window.show()
    window.requestActivate()
    assert QTest.qWaitForWindowActive(window)
    backend.openProject(url(project_file))
    backend.setCurrentRow(2)  # system + 4 turns
    review = window.findChild(QObject, "reviewScreen")
    view = window.findChild(QObject, "messageView")

    def key(k, mods=Qt.KeyboardModifier.NoModifier):
        QTest.keyClick(window, k, mods)
        for _ in range(5):
            app.processEvents()

    key(Qt.Key.Key_E)
    assert review.property("editing") is True
    assert view.property("currentTurn") == 1  # system prompt is collapsed, so the first user turn

    key(Qt.Key.Key_Tab)
    assert view.property("currentTurn") == 2
    for _ in range(10):  # Down moves through the lines, then into the next turn
        key(Qt.Key.Key_Down)
        if view.property("currentTurn") != 2:
            break
    assert view.property("currentTurn") == 3
    key(Qt.Key.Key_Up)  # cursor is at the start of turn 3: back into turn 2
    assert view.property("currentTurn") == 2
    key(Qt.Key.Key_Backtab, Qt.KeyboardModifier.ShiftModifier)
    assert view.property("currentTurn") == 1

    key(Qt.Key.Key_Right)  # moves the text cursor, not keep
    key(Qt.Key.Key_K)  # types a letter, not keep
    assert backend.reviewedCount == 0

    key(Qt.Key.Key_D, Qt.KeyboardModifier.ControlModifier)
    assert backend.messages.rowCount() == 4
    assert backend.currentStats["turns"] == 3

    # Ctrl+Z inside a turn brings the whole deleted turn back (not a text undo),
    # and the cursor returns to that position.
    key(Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert backend.messages.rowCount() == 5
    assert view.property("currentTurn") == 1
    key(Qt.Key.Key_D, Qt.KeyboardModifier.ControlModifier)
    assert backend.messages.rowCount() == 4

    # Shift+Enter adds a turn after the focused one (turn 1, now the assistant reply)
    # with the alternating role, and puts the cursor in it; no line break is typed.
    msgs = backend.messages
    before = msgs.data(msgs.index(1))
    key(Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier)
    assert msgs.rowCount() == 5
    assert [msgs.data(msgs.index(i), msgs.RoleRole) for i in (1, 2)] == ["assistant", "user"]
    assert msgs.data(msgs.index(1)) == before
    assert view.property("currentTurn") == 2
    key(Qt.Key.Key_H)
    key(Qt.Key.Key_Tab)  # leaving the turn saves it
    assert backend.messages.data(backend.messages.index(2)) == "h"

    # Alt+Up moves the focused turn (3) up; the cursor follows it, and
    # unsaved text in it is saved first.
    assert view.property("currentTurn") == 3
    third = msgs.data(msgs.index(3))
    key(Qt.Key.Key_X)  # Tab put the cursor at the start
    key(Qt.Key.Key_Up, Qt.KeyboardModifier.AltModifier)
    assert msgs.data(msgs.index(2)) == "x" + third and msgs.data(msgs.index(3)) == "h"
    assert view.property("currentTurn") == 2

    # After archiving, 1-4 pick a reason for the conversation just archived.
    key(Qt.Key.Key_E, Qt.KeyboardModifier.ControlModifier)
    toast = window.findChild(QObject, "reasonToast")
    key(Qt.Key.Key_A)
    assert toast.property("visible") is True and toast.property("conversationId") == 3
    key(Qt.Key.Key_2)
    assert toast.property("visible") is False
    with Project.open(project_file) as project:
        assert project.get(3).archive_reason == "out of character"

    # N starts a blank conversation in edit mode with the cursor in its user turn.
    key(Qt.Key.Key_N)
    assert review.property("editing") is True
    assert backend.totalCount == 5 and backend.currentStats["id"] == 5
    assert view.property("currentTurn") == 0
    key(Qt.Key.Key_H)
    key(Qt.Key.Key_N)  # while typing, N is a letter
    key(Qt.Key.Key_E, Qt.KeyboardModifier.ControlModifier)  # done: saves
    assert backend.messages.data(backend.messages.index(0)) == "hn"
    assert backend.totalCount == 5
    review.setEditing(True)

    key(Qt.Key.Key_E, Qt.KeyboardModifier.ControlModifier)
    assert review.property("editing") is False
    assert warnings == []
    backend.close()
    del engine


# -- tags (Phase 3a) ------------------------------------------------------------


def test_backend_tags(backend, project_file):
    backend.openProject(url(project_file))
    cid = backend.currentStats["id"]
    backend.addTag("Night")
    backend.addTag("night")  # same tag
    backend.addTag("  ")  # ignored
    assert backend.currentStats["tags"] == ["Night"]
    assert backend.allTags == [{"name": "Night", "count": 1}]
    assert backend.conversations.data(backend.conversations.index(0), backend.conversations.TagsRole) == ["Night"]
    backend.removeTag("NIGHT")
    assert backend.currentStats["tags"] == [] and backend.allTags == []
    backend.undoReview()  # a single tag is a review action
    assert backend.currentStats["tags"] == ["Night"] and backend.currentStats["id"] == cid
    assert "No tags" not in backend.currentStats["issues"]
    backend.setCurrentRow(1)  # untagged, and the project uses tags: a warning
    assert "No tags" in backend.currentStats["issues"]
    backend.setCurrentRow(0)
    backend.removeTag("Night")  # back to a project without tags: no warning anywhere
    backend.setCurrentRow(1)
    assert "No tags" not in backend.currentStats["issues"]


USER_ASSISTANT = ["user", "assistant"]


def finder_search(backend, text="", tags="", status="all", roles=USER_ASSISTANT, case=False, word=False, regex=False):
    backend.finder.search(text, case, word, regex, roles, status, tags)
    return backend.finder


def test_finder_search(backend, project_file):
    backend.openProject(url(project_file))
    f = finder_search(backend)
    assert f.conversationCount == 4 and f.matchCount == 0 and not f.searchActive and f.error == ""
    assert f.results.rowCount() == 4 and f.results.row(0).message_index == -1

    f = finder_search(backend, "pip")
    assert (f.matchCount, f.conversationCount, f.searchActive) == (2, 2, True)
    row = f.results.row(0)
    assert (row.conversation_id, row.message_index, row.role, row.hit) == (1, 1, "user", "Pip")
    assert finder_search(backend, "pip", roles=["user", "assistant", "system"]).matchCount == 6
    assert finder_search(backend, "PIP", case=True).matchCount == 0
    assert finder_search(backend, "light", word=True, roles=["system"]).matchCount == 0

    f = finder_search(backend, "(", regex=True)
    assert f.error.startswith("Invalid regex") and f.results.rowCount() == 0 and f.conversationCount == 0
    f = finder_search(backend, "pip", tags="x AND")
    assert f.error.startswith("Tag filter") and not f.canBulkStatus

    backend.setCurrentRow(2)
    backend.addTag("night")  # the open search follows data changes once Finder is active
    f = finder_search(backend, "", tags="night")
    assert f.conversationCount == 1 and f.canBulkStatus
    backend.setCurrentRow(0)
    backend.addTag("night")
    assert f.conversationCount == 1  # Finder not on screen: stale until it is
    f.active = True
    assert f.conversationCount == 2
    assert not finder_search(backend, "pip", tags="night").canBulkStatus  # search text: no bulk status


def test_finder_preview_and_open(backend, project_file):
    backend.openProject(url(project_file))
    conv = Project.open(project_file)
    c = conv.get(3)
    c.messages[1].content = "Any <ships> tonight?"
    conv.update_conversation(c)
    conv.close()
    backend.close()
    backend.openProject(url(project_file))

    f = finder_search(backend, "ships")
    f.setColors("#ff0000", "#000000")
    f.select(0)
    assert f.previewId == 3 and f.previewFocus == 1
    html = f.preview.row(1).html
    assert html == 'Any &lt;<span style="background-color:#ff0000; color:#000000">ships</span>&gt; tonight?'
    assert f.preview.row(1).has_match and not f.preview.row(0).has_match

    backend.setQueue("keep")  # conversation 3 isn't in this queue
    backend.openConversation(3)
    assert backend.queue == "all" and backend.currentStats["id"] == 3
    backend.openConversation(1)  # already in the queue
    assert backend.queue == "all" and backend.currentStats["id"] == 1


def test_finder_review_and_tag_set(backend, project_file):
    notes = []
    backend.undoNote.connect(notes.append)
    backend.openProject(url(project_file))
    f = finder_search(backend, "pip")
    f.reviewSet()
    assert backend.queue == "custom" and backend.customQueue == {"label": "Search: pip", "count": 2}

    notices = []
    f.notice.connect(notices.append)
    f.tagSet("named")
    assert backend.allTags == [{"name": "named", "count": 2}]
    assert notices[-1] == "Tagged 2 conversations “named”"
    f.tagSet("NAMED")
    assert notices[-1] == "All 2 conversations already have “named”"
    backend.openConversation(1)
    backend.addTag("Alpha")
    f = finder_search(backend, "pip")  # match rows carry their conversation's tags
    assert f.results.row(0).tags == ("Alpha", "named") and f.results.row(1).tags == ("named",)
    backend.undoReview()  # the Alpha tag
    f.active = True
    f = finder_search(backend, "", tags="named", status="unreviewed")
    assert f.conversationCount == 2
    f.reviewSet()
    assert backend.customQueue["label"] == "Tags: named · Unreviewed"
    backend.undoFinder()  # the second tagSet changed nothing, so this undoes the first
    assert notes[-1] == "Undone: tagging in 2 conversations" and backend.allTags == []
    assert f.conversationCount == 0  # re-ran after the undo


def test_bulk_status_through_tag_filter(backend, project_file):
    notes = []
    backend.undoNote.connect(notes.append)
    backend.openProject(url(project_file))
    for row in (0, 2):
        backend.setCurrentRow(row)
        backend.addTag("love")

    f = finder_search(backend, "pip", tags="love")
    f.setSetStatus("archive", "")  # search text: not a pure tag set
    assert backend.counts["archive"] == 0
    f = finder_search(backend, tags="love")
    f.setSetStatus("maybe", "")  # ignored
    assert backend.counts["archive"] == 0

    row = backend.currentRow
    f.setSetStatus("archive", "out of character")
    assert backend.counts["archive"] == 2 and backend.currentRow == row
    assert backend.currentStats["status"] == "archive"
    assert backend.currentStats["archiveReason"] == "out of character"

    backend.undoReview()  # Review stops at the bulk step
    assert notes[-1] == "Next undo is an archive in 2 conversations: switch to Finder (Ctrl+2), then Ctrl+Z"
    backend.undoFinder()
    assert notes[-1] == "Undone: archive in 2 conversations"
    assert backend.counts["archive"] == 0 and backend.currentRow == row


def test_tag_filter_helpers(backend, project_file):
    backend.openProject(url(project_file))
    assert backend.tagFilterCount("night") == 0
    assert backend.tagFilterCount("night AND") == -1
    assert backend.tagFilterError("night AND") != "" and backend.tagFilterError("night") == ""
    assert backend.quoteTag("calendar gag") == '"calendar gag"'


def test_custom_queue_from_tag_filter(settings, project_file):
    b = Backend(settings=settings)
    b.openProject(url(project_file))
    with Project.open(project_file) as p:
        p.tag_many([2, 4], "night")
        p.add_tag(4, "fix-later")
    b.close()
    b.openProject(url(project_file))

    b.reviewTagFilter("night AND NOT fix-later")
    assert b.queue == "custom"
    assert b.customQueue == {"label": "Tags: night AND NOT fix-later", "count": 1}
    assert b.conversations.rowCount() == 1 and b.currentStats["id"] == 2

    b.reviewTagFilter("night")
    assert [b.conversations.data(b.conversations.index(r), b.conversations.IdRole) for r in range(2)] == [2, 4]
    b.keep()  # moves on through the custom queue
    assert b.currentStats["id"] == 4

    b.close()  # the custom queue survives a reopen
    b.openProject(url(project_file))
    assert b.queue == "custom" and b.customQueue["count"] == 2 and b.conversations.rowCount() == 2
    b.setQueue("all")
    assert b.conversations.rowCount() == 4 and b.customQueue["count"] == 2  # still available
    b.close()


def test_undo_scopes_with_bulk_ops(backend, project_file):
    notes = []
    backend.undoNote.connect(notes.append)
    backend.openProject(url(project_file))
    backend.addTag("night")
    backend.setCurrentRow(1)
    backend.addTag("night")
    backend.renameTag("night", "evening")  # bulk: 2 conversations
    assert backend.allTags == [{"name": "evening", "count": 2}]

    backend.undoReview()  # Review stops at the bulk step
    assert notes[-1] == "Next undo is a tag rename in 2 conversations: switch to Finder (Ctrl+2), then Ctrl+Z"
    backend.undoEdit()  # and so does edit mode
    assert notes[-1].startswith("Next undo is a tag rename")
    assert backend.allTags == [{"name": "evening", "count": 2}]

    row = backend.currentRow
    backend.undoFinder()
    assert backend.allTags == [{"name": "night", "count": 2}]
    assert notes[-1] == "Undone: tag rename in 2 conversations"
    assert backend.currentRow == row  # a bulk undo doesn't jump

    backend.undoFinder()  # next is a single tag: a review action
    assert notes[-1] == "Next undo is a review action: switch to Review (Ctrl+1), then Ctrl+Z"
    backend.undoReview()
    assert backend.allTags == [{"name": "night", "count": 1}]

    backend.deleteTag("night")
    assert backend.allTags == []
    backend.undoFinder()
    assert notes[-1] == "Undone: tag delete in 1 conversation"
    backend.undoReview()
    backend.undoFinder()
    assert notes[-1] == "Nothing to undo"


def test_tag_popup_and_finder_keyboard(app, settings, project_file):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    backend = Backend(settings=settings)
    warnings = []
    engine = create_engine(backend, settings, lambda ws: warnings.extend(w.toString() for w in ws))
    window = engine.rootObjects()[0]
    window.show()
    window.requestActivate()
    assert QTest.qWaitForWindowActive(window)
    backend.openProject(url(project_file))
    popup = window.findChild(QObject, "tagPopup")

    def key(k, mods=Qt.KeyboardModifier.NoModifier):
        QTest.keyClick(window, k, mods)
        for _ in range(5):
            app.processEvents()

    def type_text(text):  # lowercase letters only
        for ch in text:
            key(getattr(Qt.Key, f"Key_{ch.upper()}"))

    key(Qt.Key.Key_T)
    assert popup.property("opened") is True
    type_text("night")
    key(Qt.Key.Key_Return)
    type_text("fix")
    key(Qt.Key.Key_Return)
    assert backend.currentStats["tags"] == ["fix", "night"]
    key(Qt.Key.Key_K)  # typing in the field: a letter, not keep
    assert backend.reviewedCount == 0
    key(Qt.Key.Key_Backspace)  # clears the "k"
    key(Qt.Key.Key_Backspace)  # empty field: removes the last tag
    assert backend.currentStats["tags"] == ["fix"]
    key(Qt.Key.Key_Escape)
    assert popup.property("opened") is False

    backend.setCurrentRow(1)
    key(Qt.Key.Key_T)
    type_text("f")
    key(Qt.Key.Key_Down)  # picks the suggestion "fix"
    key(Qt.Key.Key_Return)
    key(Qt.Key.Key_Escape)
    assert backend.currentStats["tags"] == ["fix"]
    assert backend.allTags == [{"name": "fix", "count": 2}]

    # Finder: filter by tag; Enter moves into the results, ↓ picks the second,
    # Enter opens it in Review.
    key(Qt.Key.Key_2, Qt.KeyboardModifier.ControlModifier)
    assert window.property("mode") == "finder"
    field = window.findChild(QObject, "tagFilterField")
    field.forceActiveFocus()
    type_text("fix")
    QTest.qWait(400)  # debounce
    assert backend.finder.conversationCount == 2
    key(Qt.Key.Key_Return)
    assert backend.finder.currentRow == 0
    key(Qt.Key.Key_Down)
    assert backend.finder.currentRow == 1 and backend.finder.previewId == 2
    key(Qt.Key.Key_Return)
    assert window.property("mode") == "review" and backend.currentStats["id"] == 2

    # Ctrl+F from Review: Finder with the search field focused.
    key(Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)
    assert window.property("mode") == "finder"
    search = window.findChild(QObject, "searchField")
    assert search.property("activeFocus") is True
    type_text("ships")
    QTest.qWait(400)
    assert backend.finder.matchCount == 0  # the "fix" tag filter still applies
    field.setProperty("text", "")
    QTest.qWait(400)
    assert backend.finder.matchCount == 1
    key(Qt.Key.Key_Down)
    key(Qt.Key.Key_Return)
    assert window.property("mode") == "review" and backend.currentStats["id"] == 3

    # Tag all through the dialog: OK is off until a name is typed, Enter adds it.
    from PySide6.QtCore import QPointF

    key(Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)  # "ships" is still in the field
    button = window.findChild(QObject, "tagSetButton")
    centre = button.mapToScene(QPointF(button.width() / 2, button.height() / 2)).toPoint()
    QTest.mouseClick(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, centre)
    dialog = window.findChild(QObject, "tagSetDialog")
    assert dialog.property("opened") is True
    key(Qt.Key.Key_Return)  # empty name: stays open, nothing tagged
    assert dialog.property("opened") is True
    type_text("sea")
    key(Qt.Key.Key_Return)
    assert dialog.property("opened") is False
    assert {"name": "sea", "count": 1} in backend.allTags
    assert warnings == []
    backend.close()
    del engine


# -- Phase 3c-3e: replace, system prompt, export with tag filter ------------------


def test_finder_replace(backend, project_file):
    notes, notices = [], []
    backend.undoNote.connect(notes.append)
    backend.openProject(url(project_file))
    f = finder_search(backend, "pip")
    f.active = True  # on screen: re-runs after data changes
    f.notice.connect(notices.append)
    assert not f.replaceActive and not f.canReplace and f.results.row(0).replacement == ""

    f.setReplace(True, "Bo")
    assert f.replaceActive and f.canReplace and f.replaceCount == 2
    assert [(r.hit, r.replacement, r.checked) for r in f.results.rows()] == [("Pip", "Bo", True), ("Pip", "Bo", True)]
    f.setColors("#ff0000", "#000000")
    f.select(0)
    assert '<s>Pip</s></span><span style="color:#ff0000"><b>Bo</b></span>' in f.preview.row(1).html

    f.setChecked(1, False)  # leave #3's "Pip" alone
    assert f.replaceCount == 1 and not f.results.row(1).checked
    f.rerun()
    assert not f.results.row(1).checked  # unchecked survives a re-run
    backend.openConversation(1)
    f.applyReplace()
    assert notices[-1] == "Replaced 1 match in 1 conversation"
    assert backend.messages.data(backend.messages.index(1)) == "Good morning, Bo!"  # open conversation refreshed
    assert f.matchCount == 1 and f.results.row(0).conversation_id == 3  # search re-ran

    backend.undoReview()  # Review stops at the bulk step
    assert notes[-1].startswith("Next undo is a replace in 1 conversation")
    backend.undoFinder()
    assert notes[-1] == "Undone: replace in 1 conversation"
    assert backend.messages.data(backend.messages.index(1)) == "Good morning, Pip!"

    f.setAllChecked(False)
    assert f.replaceCount == 0 and not f.canReplace
    f.setAllChecked(True)
    assert f.replaceCount == 2

    f = finder_search(backend, r"(P)ip", regex=True)
    f.setReplace(True, r"\2")
    assert f.error.startswith("Invalid replacement") and not f.canReplace
    f.setReplace(True, r"\1op")
    assert f.error == "" and f.results.row(0).replacement == "Pop"
    f.setReplace(False, r"\1op")
    assert not f.canReplace and f.results.row(0).replacement == ""


def test_add_system_turn(backend, project_file):
    backend.openProject(url(project_file))
    prompt = backend.messages.data(backend.messages.index(0))
    backend.addSystemTurn()  # already starts with one: nothing happens
    assert backend.messages.rowCount() == 3

    backend.deleteMessage(0)
    backend.addSystemTurn()  # back at the top, with the data's common prompt
    assert backend.messages.rowCount() == 3
    assert backend.messages.data(backend.messages.index(0), MessageListModel.RoleRole) == "system"
    assert backend.messages.data(backend.messages.index(0)) == prompt
    backend.undoEdit()
    assert backend.messages.data(backend.messages.index(0), MessageListModel.RoleRole) == "user"

    backend.projectSettings.save("You are Bo.", False)  # a stored prompt wins, even when off
    backend.addSystemTurn()
    assert backend.messages.data(backend.messages.index(0)) == "You are Bo."


def test_project_settings_system_prompt(backend, project_file):
    ps = backend.projectSettings
    assert not ps.available and ps.systemPrompt == ""
    backend.openProject(url(project_file))
    common = backend.messages.data(backend.messages.index(0))
    assert ps.available and ps.prefilled and ps.systemPrompt == common and not ps.systemPromptEnabled

    backend.newConversation()  # off: no system turn
    assert backend.messages.rowCount() == 1
    backend.undoReview()

    ps.save("You are Bo.", True)
    assert not ps.prefilled and ps.systemPrompt == "You are Bo." and ps.systemPromptEnabled
    assert ps.plan("You are Bo.") == {"insert": 0, "replace": 4}
    backend.newConversation()  # on: starts with the prompt
    assert backend.messages.rowCount() == 2
    assert backend.messages.data(backend.messages.index(0)) == "You are Bo."
    backend.undoReview()

    notes, notices = [], []
    backend.undoNote.connect(notes.append)
    ps.notice.connect(notices.append)
    backend.setCurrentRow(0)
    ps.applyToAll("You are Pip.")
    assert notices[-1] == "System prompt applied to 4 conversations. Undo with Ctrl+Z"
    assert backend.messages.data(backend.messages.index(0)) == "You are Pip."  # open conversation refreshed
    ps.applyToAll("You are Pip.")
    assert notices[-1] == "Every conversation already starts with this prompt"
    backend.undoFinder()
    assert notes[-1] == "Undone: system prompt apply in 4 conversations"
    assert backend.messages.data(backend.messages.index(0)) == common
    assert ps.systemPrompt == "You are Pip."  # the setting itself is not undone


def test_export_with_tag_filter(backend, project_file, tmp_path):
    backend.openProject(url(project_file))
    backend.addTag("night")
    backend.keep()
    backend.addTag("night")
    assert backend.exportCount("all", "") == 4
    assert backend.exportCount("all", "night") == 2
    assert backend.exportCount("keep", "night") == 1
    assert backend.exportCount("all", "night AND") == -1
    assert backend.exportCount("bogus", "") == 0

    messages = []
    backend.message.connect(messages.append)
    out = tmp_path / "out.json"
    backend.exportTo(url(out), "all", "NIGHT")
    assert messages[-1] == "Exported 2 conversations to out.json." and len(json.loads(out.read_text("utf-8"))) == 2
    backend.exportTo(url(out), "all", "(")
    assert messages[-1].startswith("Export failed: invalid tag filter")


def test_replace_settings_and_system_turn_keyboard(app, settings, project_file):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    backend = Backend(settings=settings)
    warnings = []
    engine = create_engine(backend, settings, lambda ws: warnings.extend(w.toString() for w in ws))
    window = engine.rootObjects()[0]
    window.show()
    window.requestActivate()
    assert QTest.qWaitForWindowActive(window)
    backend.openProject(url(project_file))

    def key(k, mods=Qt.KeyboardModifier.NoModifier):
        QTest.keyClick(window, k, mods)
        for _ in range(5):
            app.processEvents()

    def type_text(text):  # lowercase letters only
        for ch in text:
            key(getattr(Qt.Key, f"Key_{ch.upper()}"))

    # "+ system" in edit mode: the turn goes to the top, filled and shown.
    review = window.findChild(QObject, "reviewScreen")
    view = window.findChild(QObject, "messageView")
    prompt = backend.messages.data(backend.messages.index(0))
    backend.deleteMessage(0)
    key(Qt.Key.Key_E)
    review.insertTurn(backend.messages.rowCount(), "system")
    QTest.qWait(50)
    assert backend.messages.data(backend.messages.index(0)) == prompt
    assert view.property("showSystem") is True and view.property("currentTurn") == 0
    key(Qt.Key.Key_E, Qt.KeyboardModifier.ControlModifier)
    assert review.property("editing") is False

    # Ctrl+H with an empty search: replace opens, the cursor goes to the search field.
    key(Qt.Key.Key_H, Qt.KeyboardModifier.ControlModifier)
    assert window.property("mode") == "finder"
    assert window.findChild(QObject, "searchField").property("activeFocus") is True
    type_text("pip")
    QTest.qWait(400)
    key(Qt.Key.Key_H, Qt.KeyboardModifier.ControlModifier)  # now the replacement field
    assert window.findChild(QObject, "replaceField").property("activeFocus") is True
    type_text("bo")
    QTest.qWait(400)
    assert backend.finder.replaceCount == 2 and backend.finder.canReplace
    key(Qt.Key.Key_Return)  # into the results
    key(Qt.Key.Key_Space)  # uncheck the first match
    assert backend.finder.replaceCount == 1 and not backend.finder.results.row(0).checked
    key(Qt.Key.Key_Space)
    assert backend.finder.replaceCount == 2

    # Replace through the dialog with the cursor in the replacement field: Ctrl+Z
    # afterwards undoes the replace, not the field's text.
    from PySide6.QtCore import QMetaObject

    window.findChild(QObject, "replaceField").forceActiveFocus()
    dialog = window.findChild(QObject, "replaceDialog")
    dialog.open()
    QTest.qWait(300)
    QMetaObject.invokeMethod(dialog, "accept")
    QTest.qWait(300)
    assert backend.finder.matchCount == 0  # every "Pip" replaced
    key(Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert backend.finder.matchCount == 2
    assert window.findChild(QObject, "replaceField").property("text") == "bo"

    # Ctrl+, opens Settings on the Project section, pre-filled.
    key(Qt.Key.Key_Comma, Qt.KeyboardModifier.ControlModifier)
    assert window.property("mode") == "settings"
    editor = window.findChild(QObject, "promptEditor")
    assert editor.property("text") == prompt
    assert window.findChild(QObject, "prefillNote").property("visible") is True

    # Apply to all from the editor, then Ctrl+Z undoes the apply (not the editor's text).
    editor.forceActiveFocus()
    type_text("x")
    switch = window.findChild(QObject, "promptSwitch")
    switch.toggle()
    switch.toggled.emit()
    dialog = window.findChild(QObject, "applyPromptDialog")
    QMetaObject.invokeMethod(dialog, "ask")
    QTest.qWait(300)
    QMetaObject.invokeMethod(dialog, "accept")
    QTest.qWait(300)
    first = backend.project.get(1).messages[0].content
    assert first != prompt and first.replace("x", "", 1) == prompt
    key(Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert backend.project.get(1).messages[0].content == prompt

    key(Qt.Key.Key_1, Qt.KeyboardModifier.ControlModifier)
    assert window.property("mode") == "review"
    backend.close()  # back to the start screen after both dialogs were shown: no binding loops
    QTest.qWait(100)
    assert warnings == []
    del engine
