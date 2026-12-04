import difflib
import json
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from ..base import ToolError

TIMEOUT_SECONDS = 60
MAX_DOC_LINES = 150
MAX_MEMBERS = 60 
MAX_SOURCE_LINES = 200
MAX_OTHER_MATCHES = 5
MAX_FILE_BYTES = 2_000_000
STD_CRATES = {"std", "core", "alloc", "proc_macro", "test"}
IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

_QUALIFIERS = r'(?:(?:async|unsafe|const|default|extern(?:\s+"[^"]*")?)\s+)*'
_KINDS = r"fn|struct|enum|trait|type|const|static|union|mod"


@dataclass(frozen=True)
class Crate:
    name: str
    package: str
    version: str
    root_file: Path

    @property
    def src_dir(self) -> Path:
        return self.root_file.parent

    @property
    def crate_dir(self) -> Path:
        return self.src_dir.parent


@dataclass(frozen=True)
class Match:
    file: Path
    line: int
    kind: str
    is_public: bool


def _cargo_metadata(project_dir: Path) -> dict:
    """
    Ask cargo about the project's dependencies without changing anything.
    Offline: never download
    Locked: never rewrite Cargo.lock
    """
    if shutil.which("cargo") is None:
        raise ToolError(
            "cargo is not installed, so Rust documentation cannot be looked up."
        )
    try:
        completed = subprocess.run(
            ["cargo", "metadata", "--format-version", "1", "--offline", "--locked"],
            check=False,
            cwd=project_dir,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired:
        raise ToolError("cargo metadata took too long and was stopped.") from None
    if completed.returncode != 0:
        detail = completed.stderr.strip()[-800:]
        raise ToolError(
            f"cargo metadata failed:\n{detail}\n"
            "If the dependencies haven't been downloaded yet, run 'cargo fetch' first. "
            "If Cargo.lock is missing or out of date, run 'cargo generate-lockfile'."
        )
    return json.loads(completed.stdout)


def _std_crate(name: str) -> Crate:
    """The standard library, from the rust-src component of the active toolchain."""
    if shutil.which("rustc") is None:
        raise ToolError(
            "rustc is not installed, so the standard library can't be looked up."
        )
    sysroot = subprocess.run(
        ["rustc", "--print", "sysroot"], check=False, capture_output=True, text=True
    ).stdout.strip()
    root_file = (
        Path(sysroot)
        / "lib"
        / "rustlib"
        / "src"
        / "rust"
        / "library"
        / name
        / "src"
        / "lib.rs"
    )
    if not root_file.exists():
        raise ToolError(
            "The Rust standard library source isn't installed. "
            "Install it with: rustup component add rust-src"
        )
    version = subprocess.run(
        ["rustc", "--version"], check=False, capture_output=True, text=True
    ).stdout.strip()
    return Crate(name=name, package=name, version=version, root_file=root_file)


def _find_crate(project_dir: Path, crate_name: str) -> Crate:
    if crate_name in STD_CRATES:
        return _std_crate(crate_name)
    library_kinds = {"lib", "rlib", "dylib", "cdylib", "staticlib", "proc-macro"}
    available: list[str] = []
    for package in _cargo_metadata(project_dir).get("packages", []):
        for target in package.get("targets", []):
            if not library_kinds & set(target.get("kind", [])):
                continue
            target_name = target["name"].replace("-", "_")
            available.append(target_name)
            if target_name == crate_name:
                return Crate(
                    target_name,
                    package["name"],
                    package["version"],
                    Path(target["src_path"]),
                )
    close = difflib.get_close_matches(crate_name, available, n=5)
    hint = f" Did you mean: {', '.join(close)}?" if close else ""
    raise ToolError(
        f"No crate called {crate_name!r} among this project's dependencies.{hint}"
    )


def _read_lines(file: Path) -> list[str]:
    try:
        if file.stat().st_size > MAX_FILE_BYTES:
            return []
        return file.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []


def _doc_comment_above(lines: list[str], index: int) -> list[str]:
    docs: list[str] = []
    i = index - 1
    while i >= 0:
        stripped = lines[i].strip()
        if stripped.startswith("///"):
            docs.append(stripped[3:].removeprefix(" "))
        elif stripped.startswith(("#[", "#![")):
            pass
        else:
            break
        i -= 1
    return list(reversed(docs))


def _inner_docs(lines: list[str]) -> list[str]:
    docs = []
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("//!"):
            docs.append(stripped[3:].removeprefix(" "))
        elif stripped and not stripped.startswith(("#!", "//")):
            break
    return docs


def _strip_for_braces(line: str) -> str:
    """Remove // comments and simple string/char literals so stray braces don't count."""
    line = re.sub(r'"(?:\\.|[^"\\])*"', '""', line)
    line = re.sub(r"'(?:\\.|[^'\\])'", "''", line)
    return line.split("//", 1)[0]


def _block_end(lines: list[str], start: int) -> int:
    depth = 0
    opened = False
    for i in range(start, len(lines)):
        code = _strip_for_braces(lines[i])
        for char in code:
            if char == "{":
                depth += 1
                opened = True
            elif char == "}":
                depth -= 1
        if opened and depth <= 0:
            return i
        if not opened and code.rstrip().endswith(";"):
            return i
    return len(lines) - 1


def _signature(lines: list[str], start: int) -> str:
    parts = []
    for line in lines[start : start + 15]:
        code = _strip_for_braces(line)
        if "{" in code:
            parts.append(line[: line.index("{")] if "{" in line else line)
            break
        parts.append(line)
        if code.rstrip().endswith(";"):
            break
    return " ".join(part.strip() for part in parts).rstrip(" {;").strip()


def _first_sentence(docs: list[str]) -> str:
    return docs[0].strip() if docs else ""


def _module_file(crate: Crate, segments: list[str]) -> Path | None:
    directory = crate.src_dir
    file = crate.root_file
    for segment in segments:
        flat = directory / f"{segment}.rs"
        nested = directory / segment / "mod.rs"
        if flat.exists():
            file, directory = flat, directory / segment
        elif nested.exists():
            file, directory = nested, directory / segment
        else:
            return None
    return file


def _find_definitions(crate: Crate, name: str, module_hint: list[str]) -> list[Match]:
    """
    Every definition of 'name' in the crate, best guesses first.

    Rust code often defines an item in a private module and
    re-exports it somewhere else ('pub use time::sleep;').
    The search covers the whole crate, then ranks public
    items whose file path matches the requested module path
    highest.
    """
    pattern = re.compile(
        rf"^\s*(?P<pub>pub(?:\([^)]*\))?\s+)?{_QUALIFIERS}(?P<kind>{_KINDS})\s+{re.escape(name)}\b"
        rf"|^\s*macro_rules!\s*{re.escape(name)}\b"
    )
    scored: list[tuple[int, Match]] = []
    for file in sorted(crate.src_dir.rglob("*.rs")):
        for index, line in enumerate(_read_lines(file)):
            found = pattern.match(line)
            if not found:
                continue
            kind = found.group("kind") or "macro"
            is_public = bool(found.group("pub")) or kind == "macro"
            path_parts = set(file.relative_to(crate.src_dir).with_suffix("").parts)
            score = (10 if is_public else 0) + sum(
                1 for part in module_hint if part in path_parts
            )
            if kind == "mod":
                score -= 5
            scored.append((score, Match(file, index, kind, is_public)))
    scored.sort(key=lambda pair: -pair[0])
    return [match for _, match in scored]


def _members(crate: Crate, name: str, kind: str, match: Match) -> list[str]:
    """Public methods of a struct/enum (from `impl Name` blocks), or a trait's methods."""
    members: list[str] = []
    if kind == "trait":
        # A trait's methods are inside the trait's own block.
        lines = _read_lines(match.file)
        end = _block_end(lines, match.line)
        method = re.compile(rf"^\s*{_QUALIFIERS}fn\s+(\w+)")
        for i in range(match.line + 1, end):
            found = method.match(lines[i])
            if found:
                members.append(
                    f"{found.group(1)} - {_first_sentence(_doc_comment_above(lines, i))}".rstrip(
                        " -"
                    )
                )
        return members

    # A struct's or enum's methods live in separate `impl Name` blocks, possibly in
    # other files. `(?!\s*for\b)` skips trait impls like `impl Display for Name`.
    impl_header = re.compile(
        rf"^\s*impl(?:<[^{{]*>)?\s+{re.escape(name)}\b(?!\s*for\b)"
    )
    public_fn = re.compile(rf"^\s*pub(?:\([^)]*\))?\s+{_QUALIFIERS}fn\s+(\w+)")
    for file in sorted(crate.src_dir.rglob("*.rs")):
        lines = _read_lines(file)
        for start, line in enumerate(lines):
            if not impl_header.match(line):
                continue
            end = _block_end(lines, start)
            for i in range(start + 1, end):
                found = public_fn.match(lines[i])
                if found:
                    summary = _first_sentence(_doc_comment_above(lines, i))
                    members.append(
                        f"{found.group(1)}" + (f" - {summary}" if summary else "")
                    )
    return members


def _relative(crate: Crate, file: Path) -> str:
    try:
        return str(file.relative_to(crate.crate_dir))
    except ValueError:
        return str(file)


def _describe_module(
    crate: Crate, full_name: str, file: Path, include_source: bool
) -> str:
    lines = _read_lines(file)
    out = [
        f"{full_name} (module) from {crate.package} {crate.version}",
        f"File: {_relative(crate, file)}",
        "",
    ]
    docs = _inner_docs(lines) or ["(no module documentation)"]
    out += docs[:MAX_DOC_LINES]

    public_item = re.compile(
        rf"^pub(?:\([^)]*\))?\s+{_QUALIFIERS}(?P<kind>{_KINDS})\s+(?P<name>\w+)"
    )
    reexport = re.compile(r"^pub\s+use\s+(?P<path>[^;]+);")
    items, reexports = [], []
    for i, line in enumerate(
        lines
    ):  # top-level items start at column 0 in rustfmt code
        if found := public_item.match(line):
            summary = _first_sentence(_doc_comment_above(lines, i))
            items.append(
                f"{found.group('kind')} {found.group('name')}"
                + (f" - {summary}" if summary else "")
            )
        elif found := reexport.match(line):
            reexports.append(f"pub use {found.group('path').strip()}")
    if items:
        out += ["", "Public items:", *items[:MAX_MEMBERS]]
    if reexports:
        out += ["", "Re-exports:", *reexports[:MAX_MEMBERS]]
    if include_source:
        out += ["", "Source:", *lines[:MAX_SOURCE_LINES]]
    return "\n".join(out)


def _describe_item(
    crate: Crate, full_name: str, name: str, matches: list[Match], include_source: bool
) -> str:
    best = matches[0]
    lines = _read_lines(best.file)
    out = [
        f"{full_name} ({best.kind}) from {crate.package} {crate.version}",
        f"Defined in: {_relative(crate, best.file)}:{best.line + 1}",
        f"Signature: {_signature(lines, best.line)}",
        "",
    ]
    docs = _doc_comment_above(lines, best.line) or ["(no doc comment)"]
    if len(docs) > MAX_DOC_LINES:
        docs = docs[:MAX_DOC_LINES] + [
            f"[doc comment cut short: {len(docs) - MAX_DOC_LINES} more lines]"
        ]
    out += docs

    if best.kind in ("struct", "enum", "union", "trait"):
        members = _members(crate, name, best.kind, best)
        if members:
            label = (
                "Methods:"
                if best.kind == "trait"
                else "Public methods (from impl blocks):"
            )
            out += ["", label, *members[:MAX_MEMBERS]]
            if len(members) > MAX_MEMBERS:
                out.append(f"[{len(members) - MAX_MEMBERS} more not shown]")

    if include_source:
        end = _block_end(lines, best.line)
        source = lines[best.line : end + 1]
        out += ["", "Source:", *source[:MAX_SOURCE_LINES]]
        if len(source) > MAX_SOURCE_LINES:
            out.append(
                f"[source cut short: {len(source) - MAX_SOURCE_LINES} more lines]"
            )

    others = matches[1 : 1 + MAX_OTHER_MATCHES]
    if others:
        out += [
            "",
            "Other definitions with this name (look one up by a more specific path if needed):",
        ]
        out += [f"{_relative(crate, m.file)}:{m.line + 1} ({m.kind})" for m in others]
    return "\n".join(out)


def lookup(project_dir: Path, name: str, include_source: bool = False) -> str:
    segments = [segment.replace("-", "_") for segment in name.split("::")]
    if not all(IDENTIFIER.match(segment) for segment in segments):
        raise ToolError(
            f"{name!r} is not a valid Rust path. Use a path like tokio::time::sleep"
        )

    crate = _find_crate(project_dir, segments[0])
    rest = segments[1:]

    module_file = _module_file(crate, rest)
    if module_file is not None:
        return _describe_module(crate, name, module_file, include_source)

    matches = _find_definitions(crate, rest[-1], module_hint=rest[:-1])
    if not matches:
        raise ToolError(
            f"Couldn't find a definition of {rest[-1]!r} in {crate.package} {crate.version}. "
            f"Try looking up the crate ({segments[0]}) or a module to see what it contains."
        )
    return _describe_item(crate, name, rest[-1], matches, include_source)
