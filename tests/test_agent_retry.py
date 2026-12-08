import asyncio
from types import SimpleNamespace
from typing import cast

from ollama import AsyncClient

from coding_assistant_agent_harness.agent import MAX_TEXT_TOOL_CALL_RETRIES, Agent
from coding_assistant_agent_harness.events import (
    ToolCallFinished,
    ToolCallRetry,
    TurnDone,
)
from coding_assistant_agent_harness.recovery import CORRECTION

BROKEN = "Let me look.\n<function=read_file> <parameter=path>"


def _chunk(content="", tool_calls=None):
    message = SimpleNamespace(thinking=None, content=content, tool_calls=tool_calls)
    return SimpleNamespace(
        message=message,
        done=True,
        load_duration=0,
        prompt_eval_count=0,
        prompt_eval_duration=0,
        eval_count=0,
        eval_duration=0,
    )


def _read_call(path):
    return SimpleNamespace(
        function=SimpleNamespace(name="read_file", arguments={"path": path})
    )


class ScriptedClient:
    """Replays one scripted reply per request, and records what was sent."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.sent = []

    async def chat(self, **kwargs):
        self.sent.append([dict(message) for message in kwargs["messages"]])
        chunk = self.replies.pop(0)

        async def stream():
            yield chunk

        return stream()


def _run(tmp_path, replies):
    client = ScriptedClient(replies)
    agent = Agent(tmp_path, client=cast(AsyncClient, client))

    async def collect():
        return [event async for event in agent.run("what's in notes.txt?")]

    return asyncio.run(collect()), client


def test_text_tool_call_is_retried_and_then_runs(tmp_path):
    (tmp_path / "notes.txt").write_text("hello from the file\n")
    events, client = _run(
        tmp_path,
        [
            _chunk(BROKEN),  # 1. call written as text
            _chunk(
                tool_calls=[_read_call("notes.txt")]
            ),  # 2. proper call after the nudge
            _chunk("It says hello."),  # 3. final answer
        ],
    )

    assert any(isinstance(event, ToolCallRetry) for event in events)
    # The second request included the correction, right after the broken reply.
    assert client.sent[1][-1] == {"role": "user", "content": CORRECTION}
    finished = [event for event in events if isinstance(event, ToolCallFinished)]
    assert "hello from the file" in finished[0].result
    assert isinstance(events[-1], TurnDone) and events[-1].reply == "It says hello."


def test_plain_answer_is_not_retried(tmp_path):
    events, client = _run(tmp_path, [_chunk("Use read_file to open it.")])
    assert not any(isinstance(event, ToolCallRetry) for event in events)
    assert len(client.sent) == 1


def test_retries_are_limited(tmp_path):
    # A model that keeps writing broken calls gets a limited number of retries.
    events, client = _run(tmp_path, [_chunk(BROKEN)] * (MAX_TEXT_TOOL_CALL_RETRIES + 1))
    retries = [event for event in events if isinstance(event, ToolCallRetry)]
    assert len(retries) == MAX_TEXT_TOOL_CALL_RETRIES
    assert isinstance(events[-1], TurnDone)
    assert len(client.sent) == MAX_TEXT_TOOL_CALL_RETRIES + 1
