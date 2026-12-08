from coding_assistant_agent_harness.recovery import looks_like_text_tool_call

TOOLS = {"read_file", "list_directory", "search_files", "read_docs", "run_command"}


def test_qwen_xml_function_tag():
    text = "Let me check.\n<function=list_directory> <parameter=path>"
    assert looks_like_text_tool_call(text, TOOLS)


def test_tool_call_wrapper_tags():
    assert looks_like_text_tool_call('<tool_call>{"name": "x"}</tool_call>', TOOLS)


def test_json_call_with_arguments():
    text = 'I will run: {"name": "read_file", "arguments": {"path": "pyproject.toml"}}'
    assert looks_like_text_tool_call(text, TOOLS)


def test_plain_mention_is_not_a_call():
    assert not looks_like_text_tool_call("Use read_file to open pyproject.toml.", TOOLS)


def test_code_that_calls_a_function_is_not_a_call():
    # The harness is often used on its own code, which contains read_file(...).
    text = "Line 12 calls `read_file(project_dir, path)` and returns the text."
    assert not looks_like_text_tool_call(text, TOOLS)


def test_json_with_unknown_name_is_not_a_call():
    text = '{"name": "Alice", "arguments": {"age": 3}}'
    assert not looks_like_text_tool_call(text, TOOLS)


def test_json_without_arguments_is_not_a_call():
    assert not looks_like_text_tool_call('{"name": "read_file"}', TOOLS)


def test_empty_reply():
    assert not looks_like_text_tool_call("", TOOLS)
