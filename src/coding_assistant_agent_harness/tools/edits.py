import difflib
import os
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .base import Tool, ToolError, resolve_in_project

MAX_FILE_BYTES = 1_000_000
PROTECTED_FOLDERS = {".git"}


def _target(project_dir: Path, path: str) -> tuple[Path, str]:
    """Resolve and check a path for writing. Returns the real path and a display path."""
    file = resolve_in_project(project_dir, path)
    relative = file.relative_to(project_dir.resolve())
    if PROTECTED_FOLDERS & set(relative.parts):
        raise ToolError(
            f"{path} is inside a protected folder (.git) and can't be changed."
        )
    return file, str(relative)


def _read_text(file: Path, path: str) -> str:
    if not file.exists():
        raise ToolError(f"No such file: {path}. To make a new file, use create_file.")
    if file.is_dir():
        raise ToolError(f"{path} is a directory, not a file.")
    if file.stat().st_size > MAX_FILE_BYTES:
        raise ToolError(f"{path} is too large to edit (over 1 MB).")
    data = file.read_bytes()
    if b"\0" in data[:8192]:
        raise ToolError(
            f"{path} looks like a binary file, which can't be edited as text."
        )
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        raise ToolError(
            f"{path} isn't valid UTF-8 text, so it can't be edited safely."
        ) from None


def _diff(before: str, after: str, display_path: str, new_file: bool = False) -> str:
    lines = difflib.unified_diff(
        before.splitlines(keepends=True),
        after.splitlines(keepends=True),
        fromfile="/dev/null" if new_file else f"a/{display_path}",
        tofile=f"b/{display_path}",
        n=3,
    )
    return "".join(
        line if line.endswith("\n") else line + "\n" for line in lines
    ).rstrip("\n")


def _write_atomically(file: Path, text: str) -> None:
    """Write via a temporary file and rename, so a crash can't leave a half written file."""
    file.parent.mkdir(parents=True, exist_ok=True)
    handle, temp_name = tempfile.mkstemp(
        dir=file.parent, prefix=f".{file.name}", suffix=".tmp"
    )
    temp = Path(temp_name)
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="") as stream:
            stream.write(text)
        if file.exists():
            shutil.copymode(file, temp)
        os.replace(temp, file)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise


@dataclass(frozen=True)
class EditPlan:
    file: Path
    display_path: str
    before: str
    after: str
    start_line: int
    removed_lines: int
    added_lines: int


def _plan_edit(project_dir: Path, path: str, old_text: str, new_text: str) -> EditPlan:
    """Work out an edit without applying it."""
    file, display_path = _target(project_dir, path)
    before = _read_text(file, path)

    if not old_text:
        raise ToolError(
            "old_text must not be empty. Copy the exact lines to replace from read_file."
        )
    if old_text == new_text:
        raise ToolError(
            "old_text and new_text are the same, so there is nothing to change."
        )

    # models send \n line endings. If the file uses Windows \r\n, match it
    if "\r\n" in before and "\r\n" not in old_text:
        old_text = old_text.replace("\n", "\r\n")
        new_text = new_text.replace("\n", "\r\n")

    count = before.count(old_text)
    if count == 0:
        hint = ""
        first_line = (
            old_text.strip().splitlines()[0].strip() if old_text.strip() else ""
        )
        candidates = [line.strip() for line in before.splitlines() if line.strip()]
        close = difflib.get_close_matches(first_line, candidates, n=1, cutoff=0.6)
        if close:
            hint = f" The closest line in the file is: {close[0]!r}."
        raise ToolError(
            f"old_text was not found in {path}. It must match the file exactly, including "
            f"indentation and blank lines. Read the file again before retrying.{hint}"
        )
    if count > 1:
        raise ToolError(
            f"old_text appears {count} times in {path}. Include more surrounding lines "
            "so it matches exactly in one place."
        )

    position = before.index(old_text)
    return EditPlan(
        file=file,
        display_path=display_path,
        before=before,
        after=before[:position] + new_text + before[position + len(old_text) :],
        start_line=before.count("\n", 0, position) + 1,
        removed_lines=len(old_text.splitlines()) or 1,
        added_lines=len(new_text.splitlines()),
    )


def preview_edit(project_dir: Path, path: str, old_text: str, new_text: str) -> str:
    plan = _plan_edit(project_dir, path, old_text, new_text)
    return _diff(plan.before, plan.after, plan.display_path)


def edit_file(project_dir: Path, path: str, old_text: str, new_text: str) -> str:
    plan = _plan_edit(project_dir, path, old_text, new_text)
    _write_atomically(plan.file, plan.after)
    return (
        f"Edited {plan.display_path} at line {plan.start_line}: replaced "
        f"{plan.removed_lines} line(s) with {plan.added_lines}. "
        "Read the changed lines or run the tests to check the result."
    )


EDIT_FILE = Tool(
    name="edit_file",
    description=(
        "Change a file by replacing one exact piece of text with new text. old_text must match "
        "the file exactly (copy it from read_file, without the line numbers) and must appear "
        "only once; include a few surrounding lines to make it unique. Use an empty new_text "
        "to delete. Keep each edit small. The user sees a diff and must approve it."
    ),
    parameters={
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": "File path, relative to the project root.",
            },
            "old_text": {"type": "string", "description": "The exact text to replace."},
            "new_text": {
                "type": "string",
                "description": "The text to put in its place.",
            },
        },
        "required": ["path", "old_text", "new_text"],
    },
    function=edit_file,
    needs_approval=True,
    preview=preview_edit,
)


def _plan_create(project_dir: Path, path: str) -> tuple[Path, str]:
    file, display_path = _target(project_dir, path)
    if file.exists():
        raise ToolError(f"{path} already exists. To change it, use edit_file.")
    return file, display_path


def preview_create(project_dir: Path, path: str, content: str) -> str:
    _, display_path = _plan_create(project_dir, path)
    return _diff("", content, display_path, new_file=True)


def create_file(project_dir: Path, path: str, content: str) -> str:
    file, display_path = _plan_create(project_dir, path)
    _write_atomically(file, content)
    return f"Created {display_path} ({len(content.splitlines())} lines)."


CREATE_FILE = Tool(
    name="create_file",
    description=(
        "Create a new file with the given content. Folders are created as needed. "
        "Refuses to overwrite an existing file: use edit_file for that. "
        "The user sees the content and must approve it."
    ),
    parameters={
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": "New file path, relative to the project root.",
            },
            "content": {
                "type": "string",
                "description": "The full content of the new file.",
            },
        },
        "required": ["path", "content"],
    },
    function=create_file,
    needs_approval=True,
    preview=preview_create,
)
