import json
import re

# Qwen-style XML: <tool_call>, <function=name>, <parameter=name>
_XML_FUNCTION = re.compile(r"<function=\s*([A-Za-z_]\w*)")
_XML_MARKERS = ("<tool_call>", "</tool_call>", "<parameter=")

# JSON-style: {"name": "read_file", "arguments": {...}}
_JSON_OBJECT = re.compile(
    r"\{[^{}]*\"name\"\s*:\s*\"([A-Za-z_]\w*)\"[^{}]*(?:\{[^{}]*\}[^{}]*)?\}", re.DOTALL
)


def looks_like_text_tool_call(text: str, tool_names: set[str]) -> bool:
    """Returns true if text contains what looks like a failed tool call."""
    if not text:
        return False

    for found in _XML_FUNCTION.finditer(text):
        if found.group(1) in tool_names:
            return True
    if any(marker in text for marker in _XML_MARKERS):
        return True

    for found in _JSON_OBJECT.finditer(text):
        if found.group(1) not in tool_names:
            continue
        try:
            data = json.loads(found.group(0))
        except json.JSONDecodeError:
            data = None
        if isinstance(data, dict) and ("arguments" in data or "parameters" in data):
            return True

    return False


CORRECTION = (
    "Your last message contained a tool call written as text, so it was not run. "
    "If you meant to use a tool, call it again using the tool-calling format. "
    "If you didn't mean to call a tool, just give your answer."
)
