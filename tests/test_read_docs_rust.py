import pytest

from coding_assistant_agent_harness.tools.base import ToolError
from coding_assistant_agent_harness.tools.docs import choose_language, read_docs, rust

LIB_RS = """\
//! A tiny crate for testing.

pub mod time;
pub use time::sleep;

/// A counter that goes up.
#[derive(Debug)]
pub struct Counter {
    value: u32,
}

impl Counter {
    /// Make a new counter.
    pub fn new() -> Self {
        Counter { value: 0 }
    }

    /// Add one.
    pub fn increment(&mut self) {
        self.value += 1; // braces in "strings {" don't count
    }

    fn private_helper(&self) {}
}
"""

TIME_RS = """\
//! Time utilities.

/// Waits for the given duration.
pub async fn sleep(duration: std::time::Duration) -> Sleep {
    Sleep { duration }
}

/// The future returned by sleep.
pub struct Sleep {
    duration: std::time::Duration,
}
"""


@pytest.fixture
def project(tmp_path, monkeypatch):
    crate_src = tmp_path / "registry" / "my-crate-0.3.1" / "src"
    crate_src.mkdir(parents=True)
    (crate_src / "lib.rs").write_text(LIB_RS)
    (crate_src / "time.rs").write_text(TIME_RS)

    app = tmp_path / "app"
    app.mkdir()
    (app / "Cargo.toml").write_text('[package]\nname = "app"\n')

    metadata = {
        "packages": [
            {
                "name": "my-crate",
                "version": "0.3.1",
                "targets": [
                    {
                        "name": "my_crate",
                        "kind": ["lib"],
                        "src_path": str(crate_src / "lib.rs"),
                    }
                ],
            }
        ]
    }
    monkeypatch.setattr(rust, "_cargo_metadata", lambda project_dir: metadata)
    return app


def test_function_with_docs_and_signature(project):
    result = read_docs(project, "my_crate::time::sleep")
    assert "my_crate::time::sleep (fn) from my-crate 0.3.1" in result
    assert (
        "Signature: pub async fn sleep(duration: std::time::Duration) -> Sleep"
        in result
    )
    assert "Waits for the given duration." in result


def test_reexported_item_is_found(project):
    assert "Defined in: src/time.rs:4" in read_docs(project, "my_crate::sleep")


def test_struct_lists_public_methods_only(project):
    result = read_docs(project, "my_crate::Counter")
    assert "A counter that goes up." in result
    assert "increment - Add one." in result and "new - Make a new counter." in result
    assert "private_helper" not in result


def test_module_shows_its_docs_and_items(project):
    result = read_docs(project, "my_crate::time")
    assert "(module)" in result and "Time utilities." in result
    assert "fn sleep - Waits for the given duration." in result


def test_crate_root(project):
    result = read_docs(project, "my_crate", language="rust")
    assert "A tiny crate for testing." in result and "pub use time::sleep" in result


def test_include_source_stops_at_the_closing_brace(project):
    result = read_docs(project, "my_crate::Counter::increment", include_source=True)
    assert "self.value += 1;" in result
    assert "private_helper" not in result


def test_unknown_crate_suggests_close_names(project):
    with pytest.raises(ToolError, match="my_crate"):
        read_docs(project, "my_crat::Counter")


def test_unknown_item(project):
    with pytest.raises(ToolError, match="Couldn't find"):
        read_docs(project, "my_crate::Nothing")


def test_invalid_path_is_refused(project):
    with pytest.raises(ToolError, match="not a valid Rust path"):
        read_docs(project, "my_crate::$(rm -rf /)")


def test_language_choice(tmp_path):
    assert choose_language(tmp_path, "serde::Deserialize", None) == "rust"
    assert choose_language(tmp_path, "json.dumps", None) == "python"
    (tmp_path / "Cargo.toml").write_text("")
    assert choose_language(tmp_path, "serde", None) == "rust"
    with pytest.raises(ToolError, match="supports"):
        choose_language(tmp_path, "x", "cobol")
