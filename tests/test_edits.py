import os
import stat

import pytest

from coding_assistant_agent_harness.tools import needs_approval
from coding_assistant_agent_harness.tools.base import ToolError
from coding_assistant_agent_harness.tools.edits import (
    create_file,
    edit_file,
    preview_create,
    preview_edit,
)

SOURCE = "def greet(name):\n    return 'hi ' + name\n\n\ndef farewell(name):\n    return 'bye ' + name\n"


@pytest.fixture
def project(tmp_path):
    (tmp_path / "app.py").write_text(SOURCE)
    return tmp_path


def test_edit_tools_need_approval():
    assert needs_approval("edit_file") and needs_approval("create_file")


def test_preview_shows_a_diff_and_changes_nothing(project):
    diff = preview_edit(project, "app.py", "'hi '", "'hello '")
    assert "-    return 'hi ' + name" in diff and "+    return 'hello ' + name" in diff
    assert "a/app.py" in diff and "b/app.py" in diff
    assert (project / "app.py").read_text() == SOURCE  # untouched


def test_edit_replaces_exactly_one_place(project):
    result = edit_file(project, "app.py", "'hi '", "'hello '")
    assert "line 2" in result
    assert (project / "app.py").read_text() == SOURCE.replace("'hi '", "'hello '")


def test_empty_new_text_deletes(project):
    edit_file(
        project, "app.py", "\n\ndef farewell(name):\n    return 'bye ' + name\n", ""
    )
    assert "farewell" not in (project / "app.py").read_text()


def test_text_not_found_gives_a_hint(project):
    with pytest.raises(ToolError, match="not found.*closest line"):
        preview_edit(project, "app.py", "def greet(nme):", "def greet(person):")


def test_ambiguous_text_is_refused(project):
    with pytest.raises(ToolError, match="appears 2 times"):
        preview_edit(project, "app.py", "return", "yield")


def test_no_op_and_empty_old_text_are_refused(project):
    with pytest.raises(ToolError, match="the same"):
        preview_edit(project, "app.py", "greet", "greet")
    with pytest.raises(ToolError, match="must not be empty"):
        preview_edit(project, "app.py", "", "x")


def test_windows_line_endings_are_kept(tmp_path):
    (tmp_path / "win.txt").write_bytes(b"one\r\ntwo\r\nthree\r\n")
    edit_file(tmp_path, "win.txt", "two\nthree", "2\n3")
    assert (tmp_path / "win.txt").read_bytes() == b"one\r\n2\r\n3\r\n"


def test_permissions_are_kept(project):
    script = project / "run.sh"
    script.write_text("echo hi\n")
    script.chmod(0o755)
    edit_file(project, "run.sh", "hi", "hello")
    assert stat.S_IMODE(os.stat(script).st_mode) == 0o755


def test_refuses_outside_project_and_git_folder(project):
    (project / ".git").mkdir()
    (project / ".git" / "config").write_text("[core]\n")
    with pytest.raises(ToolError, match="outside"):
        preview_edit(project, "../elsewhere.py", "a", "b")
    with pytest.raises(ToolError, match="protected"):
        preview_edit(project, ".git/config", "core", "x")


def test_missing_file_points_to_create_file(project):
    with pytest.raises(ToolError, match="create_file"):
        preview_edit(project, "nope.py", "a", "b")


def test_binary_file_is_refused(project):
    (project / "image.png").write_bytes(b"\x89PNG\0\0data")
    with pytest.raises(ToolError, match="binary"):
        preview_edit(project, "image.png", "data", "x")


def test_create_file_with_new_folders(project):
    preview = preview_create(project, "pkg/new.py", "print('new')\n")
    assert "+print('new')" in preview and "/dev/null" in preview
    assert not (project / "pkg").exists()  # preview doesn't create anything
    create_file(project, "pkg/new.py", "print('new')\n")
    assert (project / "pkg" / "new.py").read_text() == "print('new')\n"


def test_create_refuses_to_overwrite(project):
    with pytest.raises(ToolError, match="already exists"):
        preview_create(project, "app.py", "x")


def test_no_temporary_files_left_behind(project):
    edit_file(project, "app.py", "'hi '", "'hello '")
    assert sorted(p.name for p in project.iterdir()) == ["app.py"]
