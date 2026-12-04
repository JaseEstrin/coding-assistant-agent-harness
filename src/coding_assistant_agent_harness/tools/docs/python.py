import subprocess
import sys
from pathlib import Path

from ..base import ToolError

TIMEOUT_SECONDS = 60

# Runs inside of the project's Python. Recieves the name to look up, whether to include source and project folder, and prints the result
_HELPER = r"""
import difflib, importlib, importlib.metadata, importlib.util, inspect, sys
from pathlib import Path

name, include_source, project_dir = sys.argv[1], sys.argv[2] == "1", Path(sys.argv[3]).resolve()
MAX_DOC_LINES, MAX_MEMBERS, MAX_SOURCE_LINES = 150, 60, 200


def fail(message):
    print(message)
    sys.exit(1)


def first_line(obj):
    doc = inspect.getdoc(obj) or ""
    return doc.splitlines()[0] if doc else ""


parts = name.split(".")
if not all(part.isidentifier() for part in parts):
    fail(f"{name!r} is not a valid Python name.")

# Find the top-level package manager without importing it
top = parts[0]
try:
    spec = importlib.util.find_spec(top)
except (ImportError, ValueError):
    spec = None
if spec is None:
    fail(f"No installed module called {top!r} in this project's environment.")
locations = [spec.origin] if spec.origin not in (None, "built-in", "frozen") else []
locations += list(spec.submodule_search_locations or [])
if any(Path(location).resolve().is_relative_to(project_dir) for location in locations):
    fail(f"{top!r} is this project's own code, not an installed library.")

# Import the longest part of the name that is a module and walk the attributes
obj, used = None, 0
for i in range(len(parts), 0, -1):
    module_name = ".".join(parts[:i])
    try:
        obj, used = importlib.import_module(module_name), i
        break
    except ImportError:
        continue
    except Exception as error:
        fail(f"Importing {module_name} failed: {type(error).__name__}: {error}")
if obj is None:
    fail(f"Could not import {top!r}.")
for i in range(used, len(parts)):
    try:
        obj.getattr(obj, parts[i])
    except AttributeError:
        close = difflib.get_close_matches(parts[i], dir(obj), n=5)
        hint = f" Did you mean: {', '.join(close)}?" if close else ""
        fail(f"{'.'.join(parts[:i])} has no attribute {parts[i]!r}.{hint}")

kind = ("module" if inspect.ismodule(obj) else "class" if inspect.isclass(obj)
        else "function" if inspect.isroutine(obj) else type(obj).__name__)
header = f"{name} ({kind})"
try:
    distributions = importlib.metadata.packages_distributions().get(top, [])
    if distributions:
        header += f" from {distributions[0]} {importlib.metadata.version(distributions[0])}"
except Exception:
    pass
out = [header]

if callable(obj) and not inspect.ismodule(obj):
    try:
        out.append(f"Signature: {parts[-1]}{inspect.signature(obj)}")
    except (TypeError, ValueError):
        pass

doc_lines = (inspect.getdoc(obj) or "(no docstring)").splitlines()
if len(doc_lines) > MAX_DOC_LINES:
    doc_lines = doc_lines[:MAX_DOC_LINES] + [f"[docstring cut short: {len(doc_lines) - MAX_DOC_LINES} more lines]"]
out += ["", *doc_lines]

if inspect.isclass(obj) or inspect.ismodule(obj):
    if inspect.ismodule(obj):
        names = getattr(obj, "__all__", None) or [
            member for member in dir(obj)
            if not member.startswith("_") and getattr(getattr(obj, member, None), "__module__", None) == obj.__name__
        ]
        own = set(names)
    else:
        names = [member for member in dir(obj) if not member.startswith("_")]
        own = set(vars(obj))
    names = sorted(names, key=lambda member: (member not in own, member))
# defined here first
    if names:
        out += ["", "Members (* = defined here, the rest are inherited):" if inspect.isclass(obj) else "Members:"]
        for member in names[:MAX_MEMBERS]:
            marker = "* " if inspect.isclass(obj) and member in own else ""
            summary = first_line(getattr(obj, member, None))
            out.append(f"{marker}{member}" + (f" - {summary}" if summary else ""))
        if len(names) > MAX_MEMBERS:
            out.append(f"[{len(names) - MAX_MEMBERS} more members not shown; look one up by its fill name]")

if include_source:
    try:
        source_lines = inspect.getsource(obj).splitlines()
        out += ["", f"Source ({inspect.getsourcefile(obj)}):"]
        out += source_lines[:MAX_SOURCE_LINES]
        if len(source_lines) > MAX_SOURCE_LINES:
            out.append(f"[source cur short: {len(source_lines) - MAX_SOURCE_LINES} more lines]")
    except (TypeError, OSError):
        out += ["", "(source not available for this object)"]

print("\n".join(out))
"""


def _project_python(project_dir: Path) -> str:
    """The project's own python if it has a venv, otherwise the harness's"""
    for candidate in (".venv/bin/python", "venv/bin/python"):
        python = project_dir / candidate
        if python.exists():
            return str(python)
    return sys.executable


def lookup(project_dir: Path, name: str, include_source: bool = False) -> str:
    python = _project_python(project_dir)
    try:
        completed = subprocess.run(
            [
                python,
                "-I",
                "-c",
                _HELPER,
                name,
                "1" if include_source else "0",
                str(project_dir),
            ],
            check=False,
            cwd=project_dir,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired:
        raise ToolError(
            f"Lookingup {name} took longer than {TIMEOUT_SECONDS}s and was stopped."
        ) from None

    output = completed.stdout.strip()
    if completed.returncode != 0:
        raise ToolError(
            output or completed.stderr.strip()[-1500:] or f"Looking up {name} failed."
        )
    return f"{output}\n[Looked up with {python}]"
