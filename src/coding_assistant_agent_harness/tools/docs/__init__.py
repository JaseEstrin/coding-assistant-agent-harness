from pathlib import Path

from ..base import Tool, ToolError
from . import python, rust

PROVIDERS = {
    "python": python.lookup,
    "rust": rust.lookup,
}

MARKERS = {
    "python": ("pyproject.toml", "setup.py", "setup.cfg", "requirements.txt", ".venv"),
    "rust": ("Cargo.toml",),
}


def detect_languages(project_dir: Path) -> list[str]:
    return [
        language
        for language, files in MARKERS.items()
        if any((project_dir / file).exists() for file in files)
    ]


def choose_language(project_dir: Path, name: str, language: str | None) -> str:
    """Pick a provider: the model's explicit choice, then the name's style, then the project."""
    if language:
        chosen = language.strip().lower()
        if chosen not in PROVIDERS:
            raise ToolError(
                f"read_docs supports: {', '.join(PROVIDERS)}. Got {language!r}."
            )
        return chosen
    if "::" in name:
        return "rust"
    if detect_languages(project_dir) == ["rust"]:
        return "rust"
    return "python"


def read_docs(
    project_dir: Path,
    name: str,
    include_source: bool = False,
    language: str | None = None,
) -> str:
    name = name.strip()
    if not name:
        raise ToolError("name must not be empty.")
    chosen = choose_language(project_dir, name, language)
    return PROVIDERS[chosen](project_dir, name, include_source)


READ_DOCS = Tool(
    name="read_docs",
    description=(
        "Read the documentation of an installed library (Python packages or Rust crates): "
        "its signature, doc comments, and members. Python names use dots "
        "(textual.widget.Widget.set_interval); Rust paths use :: (tokio::time::sleep). "
        "Set include_source to true to see the code. Use this before relying on how a "
        "library works. For this project's own code, use read_file instead."
    ),
    parameters={
        "type": "object",
        "properties": {
            "name": {
                "type": "string",
                "description": "Full name, e.g. textual.reactive.reactive or serde::Deserialize",
            },
            "include_source": {
                "type": "boolean",
                "description": "Also return the source code (default false).",
            },
            "language": {
                "type": "string",
                "enum": list(PROVIDERS),
                "description": "Only needed if it can't be told from the name or the project.",
            },
        },
        "required": ["name"],
    },
    function=read_docs,
)
