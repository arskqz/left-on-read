import json
import shutil

import pytest

from conftest import SAMPLE_FILES
from leftonread.core import io
from leftonread.core.model import Message
from leftonread.core.project import Project, ProjectError, SourceState


@pytest.fixture
def project(unsloth_sample, tmp_path):
    source = tmp_path / unsloth_sample.name
    shutil.copy(unsloth_sample, source)
    with Project.create(tmp_path / "p.dsproj", source) as p:
        yield p


@pytest.mark.parametrize("sample", SAMPLE_FILES, ids=lambda p: p.name)
def test_import_export_is_byte_identical(sample, tmp_path):
    out = tmp_path / sample.name
    with Project.create(tmp_path / "p.dsproj", sample) as p:
        assert p.roundtrip_exact
        p.export(out)
    assert out.read_bytes() == sample.read_bytes()


def test_state_survives_reopen(project):
    project.set_status(1, "keep")
    project.set_status(2, "archive", reason="repetitive")
    project.add_tag(2, " night ")
    project.close()

    with Project.open(project.path) as p:
        assert p.counts() == {"unreviewed": 2, "keep": 1, "archive": 1}
        c = p.get(2)
        assert (c.status, c.archive_reason, c.tags) == ("archive", "repetitive", {"night"})
        assert p.ids("unreviewed") == [3, 4]


def test_export_filters_by_status_and_is_clean(project, tmp_path):
    project.set_status(1, "keep")
    project.set_status(3, "keep")
    project.add_tag(3, "night")
    out = tmp_path / "keep.json"

    assert project.export(out, "keep") == 2

    source_items = json.loads(project.source_path.read_text("utf-8"))
    assert json.loads(out.read_text("utf-8")) == [source_items[0], source_items[2]]


def test_archive_reason_only_kept_for_archive(project):
    project.set_status(1, "keep", reason="ignored")
    assert project.get(1).archive_reason is None


def test_set_archive_reason(project, tmp_path):
    with pytest.raises(ValueError):
        project.set_archive_reason(1, "broken")  # not archived
    project.set_status(1, "archive")
    project.set_archive_reason(1, "  broken ")
    assert project.get(1).archive_reason == "broken"
    project.set_archive_reason(1, "")
    assert project.get(1).archive_reason is None
    project.undo()
    assert project.get(1).archive_reason == "broken"
    project.undo()
    assert project.get(1).archive_reason is None and project.get(1).status == "archive"

    out = tmp_path / "out.json"
    project.set_archive_reason(1, "broken")
    project.export(out)
    assert "broken" not in out.read_text(encoding="utf-8")


def test_add_conversation(project, unsloth_sample, tmp_path):
    from leftonread.core.model import Conversation

    cid = project.add_conversation(Conversation(messages=[Message("user", "Hello there")], id=999))
    assert cid == 5
    assert project.get(cid).status == "unreviewed" and project.count() == 5
    assert project.ids()[-1] == cid  # after the imported ones
    project.add_tag(cid, "new")
    project.close()

    with Project.open(project.path) as p:
        out = tmp_path / "out.json"
        p.export(out)
        items = json.loads(out.read_text(encoding="utf-8"))
        assert items[-1] == {"conversations": [{"role": "user", "content": "Hello there"}]}

        p.undo()  # the tag
        p.undo()  # the creation
        assert p.count() == 4
        with pytest.raises(KeyError):
            p.get(cid)
        assert p._conn.execute("SELECT COUNT(*) FROM tags").fetchone()[0] == 0
        p.export(out)
    assert out.read_bytes() == unsloth_sample.read_bytes()


def test_ui_state(project):
    assert project.ui_state("current") is None
    assert project.ui_state("queue", "all") == "all"
    project.set_ui_state("current", "3")
    project.set_ui_state("queue", "archive")
    project.set_ui_state("queue", None)
    assert not project.can_undo  # not part of history
    project.close()
    with Project.open(project.path) as p:
        assert p.ui_state("current") == "3" and p.ui_state("queue") is None


def test_edit_and_undo(project):
    original = project.get(1)
    edited = project.get(1)
    edited.messages[1].content = "Hello there"
    edited.messages.append(Message("user", "dangling"))

    issues = project.update_conversation(edited)

    assert [i.code for i in issues] == ["last_not_assistant"]
    assert project.get(1).messages[1].content == "Hello there"
    assert project.undo() == [1]
    assert project.get(1) == original
    assert not project.can_undo


def test_last_change(project):
    assert project.last_change() == []
    project.set_status(4, "keep")
    edited = project.get(1)
    edited.messages[1].content = "Hi"
    with project.batch():
        project.update_conversation(edited)
        project.add_tag(2, "x")
    assert project.last_change() == [(1, "edit"), (2, "tag")]
    project.undo()
    assert project.last_change() == [(4, "status")]


def test_batch_is_one_undo_step(project):
    project.set_status(4, "keep")
    with project.batch():
        project.set_status(1, "archive")
        project.add_tag(2, "fix-later")
    assert project.undo() == [1, 2]
    assert project.get(1).status == "unreviewed" and project.get(2).tags == set()
    assert project.get(4).status == "keep"
    assert project.undo() == [4]
    assert project.undo() == []


def test_no_op_change_adds_no_history(project):
    project.remove_tag(1, "missing")
    assert not project.can_undo


def test_unknown_conversation_and_bad_input(project):
    with pytest.raises(KeyError):
        project.set_status(999, "keep")
    with pytest.raises(ValueError):
        project.set_status(1, "maybe")
    with pytest.raises(ValueError):
        project.add_tag(1, "  ")


def test_search_index_follows_edits(project):
    def hits(word):
        return [
            r[0]
            for r in project._conn.execute(
                "SELECT conversation_id FROM messages_fts WHERE messages_fts MATCH ?", (word,)
            )
        ]

    assert hits("mustikkatee") == [2]
    conv = project.get(2)
    conv.messages[2].content = "Kamomillatee!"
    project.update_conversation(conv)
    assert hits("mustikkatee") == [] and hits("kamomillatee") == [2]
    project.undo()
    assert hits("mustikkatee") == [2]


def test_source_change_detection(project):
    assert project.check_source() is SourceState.UNCHANGED
    project.source_path.write_text("[]", "utf-8")
    assert project.check_source() is SourceState.CHANGED
    project.source_path.unlink()
    assert project.check_source() is SourceState.MISSING


def test_refuses_to_overwrite(project, unsloth_sample):
    with pytest.raises(ProjectError):
        Project.create(project.path, unsloth_sample)
    with pytest.raises(ProjectError):
        project.export(project.source_path)


def test_failed_import_leaves_no_project_file(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text("[", "utf-8")
    with pytest.raises(io.DatasetLoadError):
        Project.create(tmp_path / "p.dsproj", bad)
    assert not (tmp_path / "p.dsproj").exists()


def test_open_rejects_non_projects(tmp_path):
    junk = tmp_path / "junk.dsproj"
    junk.write_text("hello" * 100, "utf-8")
    with pytest.raises(ProjectError):
        Project.open(junk)
    with pytest.raises(ProjectError):
        Project.open(tmp_path / "missing.dsproj")


# -- tags ---------------------------------------------------------------------


def test_tags_are_case_insensitive(project):
    project.add_tag(1, "Night")
    project.add_tag(2, "night")  # joins the existing spelling
    assert project.get(2).tags == {"Night"}
    project.remove_tag(1, "NIGHT")
    assert project.get(1).tags == set()
    assert project.tag_counts() == [("Night", 1)]


def test_tag_counts_and_filter(project):
    from leftonread.core.tags import parse_tag_filter

    for cid in (1, 2, 3):
        project.add_tag(cid, "night")
    project.add_tag(2, "fix-later")
    assert project.tag_counts() == [("night", 3), ("fix-later", 1)]
    assert project.ids(tag_filter=parse_tag_filter("night AND NOT fix-later")) == [1, 3]
    project.set_status(3, "keep")
    assert project.ids("keep", parse_tag_filter("night")) == [3]


def test_bulk_tag_ops_are_one_undo_step_each(project):
    project.add_tag(1, "night")
    assert project.tag_many([1, 2, 3, 2], "Night") == [2, 3]  # 1 already had it
    assert project.last_change() == [(2, "bulk.tag"), (3, "bulk.tag")]
    assert project.tag_counts() == [("night", 3)]

    assert project.untag_many([3, 4], "night") == [3]
    assert project.rename_tag("night", "evening") == [1, 2]
    assert project.tag_counts() == [("evening", 2)]

    project.add_tag(4, "late")
    assert project.rename_tag("evening", "LATE") == [1, 2]  # merges into "late"
    assert project.tag_counts() == [("late", 3)]
    assert project.delete_tag("late") == [1, 2, 4]
    assert project.tag_counts() == []

    project.undo()  # delete
    assert project.tag_counts() == [("late", 3)]
    project.undo()  # merge
    project.undo()  # add_tag(4, "late")
    assert project.tag_counts() == [("evening", 2)]
    project.undo()  # rename
    project.undo()  # untag
    assert project.tag_counts() == [("night", 3)]
    project.undo()  # tag_many
    assert project.tag_counts() == [("night", 1)]


def test_set_status_many_is_one_bulk_step(project):
    project.set_status(1, "keep")
    assert project.set_status_many([1, 2, 3, 2, 99], "keep") == [2, 3]  # 1 already kept, 99 missing
    assert project.last_change() == [(2, "bulk.keep"), (3, "bulk.keep")]
    assert project.counts()["keep"] == 3

    assert project.set_status_many([1, 2], "archive", " broken ") == [1, 2]
    assert project.get(1).archive_reason == "broken"
    assert project.set_status_many([1, 2], "archive", "broken") == []  # nothing differs
    assert project.set_status_many([2], "archive", None) == [2]  # reason differs
    assert project.set_status_many([1], "keep", "broken") == [1]
    assert project.get(1).archive_reason is None  # reason only for archive

    project.undo()
    project.undo()
    project.undo()  # the archive of 1 and 2
    assert [project.get(c).status for c in (1, 2, 3)] == ["keep", "keep", "keep"]
    project.undo()  # the bulk keep
    assert [project.get(c).status for c in (1, 2, 3)] == ["keep", "unreviewed", "unreviewed"]
    with pytest.raises(ValueError):
        project.set_status_many([1], "maybe")


def test_search(project):
    from leftonread.core.search import SearchOptions, compile_search

    def run(text, roles=("user", "assistant"), ids=None, limit=1000, **kw):
        pattern = compile_search(SearchOptions(text, **kw))
        return project.search(pattern, roles, project.ids() if ids is None else ids, limit)

    result = run("light", roles=("user", "assistant", "system"))
    assert result.total_matches == 6 and result.conversation_ids == [1, 2, 3, 4]
    assert [(m.conversation_id, m.message_index) for m in result.matches[:3]] == [(1, 0), (2, 0), (3, 0)]
    assert result.snippets[0][1] == "light"

    assert run("light", whole_word=True, roles=("user", "assistant", "system")).conversation_ids == [3]
    assert run("pip").conversation_ids == [1, 3]  # system turns are not searched
    assert run("pip", ids=[3, 1]).conversation_ids == [3, 1]  # in the order given
    assert run("pip", ids=[1]).total_matches == 1

    capped = run("light", roles=("user", "assistant", "system"), limit=2)
    assert len(capped.matches) == 2 and capped.total_matches == 6 and capped.truncated
    assert len(capped.snippets) == 2

    conv = project.get(2)
    conv.messages[1].content = "Pip, any tea?"
    project.update_conversation(conv)  # the search index follows edits
    assert run("pip").conversation_ids == [1, 2, 3]
    assert project.message_count() == 14
    assert project.statuses([1, 99]) == {1: "unreviewed"}


def test_has_tags(project):
    assert not project.has_tags()
    project.add_tag(1, "night")
    assert project.has_tags()


def test_rename_tag_can_respell(project):
    project.tag_many([1, 2], "night")
    assert project.rename_tag("night", "Night") == [1, 2]
    assert project.tag_counts() == [("Night", 2)]
    assert project.rename_tag("Night", "night ") == [1, 2]
    assert project.rename_tag("night", "night") == []


def _replace(project, text, template, roles=("user", "assistant"), exclude=(), **kw):
    from leftonread.core.search import SearchOptions, compile_replacement, compile_search

    options = SearchOptions(text, **kw)
    return project.replace(
        compile_search(options), compile_replacement(options, template), roles, project.ids(), exclude
    )


def test_replace_is_one_bulk_undo_step(project, unsloth_sample, tmp_path):
    before = {c.id: c for c in project.conversations()}
    changed, count = _replace(project, "pip", "Bo")
    assert (changed, count) == ([1, 3], 2)
    assert project.get(1).messages[1].content == "Good morning, Bo!"
    assert "Pip" in project.get(1).messages[0].content  # system role not searched
    assert {a for _, a in project.last_change()} == {"bulk.replace"}

    # The search index follows, and the messages keep their round-trip hints.
    from leftonread.core.search import SearchOptions, compile_search

    found = project.search(compile_search(SearchOptions("bo", whole_word=True)), ["user", "assistant"], project.ids())
    assert found.conversation_ids == [1, 3]
    assert project.get(1).messages[1].key_order == before[1].messages[1].key_order

    assert project.undo() == [1, 3]
    assert {c.id: c for c in project.conversations()} == before
    out = tmp_path / "out.json"
    project.export(out)
    assert out.read_bytes() == unsloth_sample.read_bytes()


def test_replace_excludes_and_roles(project):
    # "light" in #3 assistant (message 4): "Keeping the light on" — exclude it.
    text = project.get(3).messages[4].content
    start = text.index("light")
    changed, count = _replace(
        project, "light", "lamp", roles=("system", "user", "assistant"), exclude=[(3, 4, start, start + 5)]
    )
    assert count == 5  # 6 matches, minus the excluded one
    assert "light on" in project.get(3).messages[4].content
    assert project.get(1).messages[0].content.startswith("You are Pip, a cheerful lamphouse")
    assert changed == [1, 2, 3, 4]
    assert _replace(project, "nothing-here", "x") == ([], 0)


def test_system_prompt_config_and_apply(project):
    assert project.system_prompt() is None and not project.system_prompt_enabled()
    common = project.get(1).messages[0].content
    assert project.common_system_prompt() == common

    project.set_system_prompt("You are Bo.", True)
    assert project.system_prompt() == "You are Bo." and project.system_prompt_enabled()
    assert not project.can_undo  # configuration is not history

    conv = project.get(2)
    del conv.messages[0]
    project.update_conversation(conv)
    assert project.system_prompt_plan("You are Bo.") == (1, 3)
    assert project.system_prompt_plan(common) == (1, 0)

    before = {c.id: c for c in project.conversations()}
    assert project.apply_system_prompt("You are Bo.") == [1, 2, 3, 4]
    for c in project.conversations():
        assert c.messages[0].role == "system" and c.messages[0].content == "You are Bo."
        assert sum(m.role == "system" for m in c.messages) == 1
    assert project.get(1).messages[0].key_order == before[1].messages[0].key_order
    assert {a for _, a in project.last_change()} == {"bulk.system_prompt"}
    assert project.apply_system_prompt("You are Bo.") == []

    project.undo()
    assert {c.id: c for c in project.conversations()} == before

    project.close()
    with Project.open(project.path) as p:
        assert p.system_prompt() == "You are Bo." and p.system_prompt_enabled()


def test_export_with_tag_filter(project, tmp_path):
    from leftonread.core.tags import parse_tag_filter

    project.tag_many([1, 3], "night")
    project.add_tag(3, "fix-later")
    project.set_status(1, "keep")
    out = tmp_path / "out.json"
    assert project.export(out, tag_filter=parse_tag_filter("night AND NOT fix-later")) == 1
    assert project.export(out, "keep", parse_tag_filter("night")) == 1
    assert project.export(out, "archive", parse_tag_filter("night")) == 0
    assert project.export(out, None, parse_tag_filter("night")) == 2
    data = json.loads(out.read_text(encoding="utf-8"))
    assert len(data) == 2 and "fix-later" not in out.read_text(encoding="utf-8")
