import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from itertools import count
from pathlib import Path

from ollama import AsyncClient, ResponseError

from .config import (
    CONTEXT_LENGTH,
    KEEP_ALIVE,
    MAX_STEPS_PER_TURN,
    MODEL_NAME,
    SERVER_ADDRESS,
    THINKING,
)
from .events import (
    AgentError,
    Event,
    TextDelta,
    ThinkingDelta,
    ToolCallFinished,
    ToolCallRetry,
    ToolCallStarted,
    TurnDone,
    TurnStats,
)
from .recovery import CORRECTION, looks_like_text_tool_call
from .tools import TOOLS, needs_approval, preview_tool, run_tool, tool_schemas
from .tools.base import ToolError

PROMPT_PATH = Path(__file__).parent / "prompts" / "system.md"

# Preload and chat must use identical options. If they differ, Ollama reloads
# the model with the new settings on the first real message.
MODEL_OPTIONS = {"num_ctx": CONTEXT_LENGTH}

NANOSECONDS = 1_000_000_000

# The front end supplies this: given a tool name and its arguments, ask the user
# and return True to allow the call. The agent waits for the answer.
ApproveCallback = Callable[[str, dict, str | None], Awaitable[bool]]

# How many times per turn to ask the model to redo a tool call it wrote as text.
# Each retry also uses one of the turn's MAX_STEPS_PER_TURN steps.
MAX_TEXT_TOOL_CALL_RETRIES = 2

DECLINED_MESSAGE = (
    "The user declined to run this. Do not try it again. "
    "Ask the user what they would like to do instead."
)


def load_system_prompt(project_dir: Path) -> str:
    """Read the system prompt and fill in the project directory."""
    text = PROMPT_PATH.read_text(encoding="utf-8")
    return text.replace("{project_dir}", str(project_dir))


class Agent:
    def __init__(
        self,
        project_dir: Path,
        approve: ApproveCallback | None = None,
        client: AsyncClient | None = None,
    ) -> None:
        self.project_dir = project_dir
        # Without a way to ask the user, tools that need approval are always declined.
        self.approve = approve
        # Passing a client in is optional; tests can hand in a fake one.
        self.client = client or AsyncClient(host=SERVER_ADDRESS)
        self.system_prompt = load_system_prompt(project_dir)
        self.tools = tool_schemas()
        self.model = MODEL_NAME  # the default; can be switched mid-conversation
        self.messages: list[dict] = []
        self._call_ids = count(1)  # gives each tool call a unique id for the UI
        self.reset()

    def set_project_dir(self, project_dir: Path) -> None:
        """Point the agent at a different folder. The conversation is cleared,
        because earlier messages describe files the agent can no longer see.
        The model stays loaded, so no reload is needed."""
        self.project_dir = project_dir
        self.system_prompt = load_system_prompt(project_dir)
        self.reset()

    def reset(self) -> None:
        """Start a fresh conversation (keeps the system prompt)."""
        self.messages = [{"role": "system", "content": self.system_prompt}]

    def set_model(self, name: str) -> None:
        """Switch models. The history is untouched, so the new model sees the
        whole conversation so far on its next request."""
        self.model = name

    async def list_models(self) -> list[str]:
        """Names of the models Ollama has downloaded. Raises ConnectionError
        if Ollama isn't running."""
        response = await self.client.list()
        return sorted(model.model for model in response.models if model.model)

    async def preload(self) -> str | None:
        """Load the model into memory without generating anything.

        Returns None on success, or an error message the UI can display.
        """
        try:
            await self.client.chat(
                model=self.model,
                messages=[],
                options=MODEL_OPTIONS,
                keep_alive=KEEP_ALIVE,
            )
        except ConnectionError:
            return "Couldn't reach Ollama. Is the service running?"
        except ResponseError as error:
            return f"Ollama returned an error: {error.error}"
        return None

    async def unload(self) -> None:
        """Free the model's memory now (used when the app quits). Best effort:
        if Ollama isn't reachable there's nothing to unload anyway."""
        try:
            await self.client.chat(model=self.model, messages=[], keep_alive=0)
        except ConnectionError, ResponseError:
            pass

    async def _run_with_approval(self, name: str, arguments: dict) -> str:
        """Preview the call, ask the user, and run it only if they allow it."""
        try:
            preview = await preview_tool(name, arguments, self.project_dir)
        except ToolError as error:
            return f"Error: {error}"
        except (
            Exception  # noqa: BLE001
        ) as error:  # a bug in a preview shouldn't crash the agent
            return (
                f"Error: {name} failed unexpectedly ({type(error).__name__}: {error})"
            )

        if self.approve is None or not await self.approve(name, arguments, preview):
            return DECLINED_MESSAGE
        return await run_tool(name, arguments, self.project_dir)

    async def run(self, user_text: str) -> AsyncIterator[Event]:
        """Handle one user message: call the model, run any tools it asks for,
        and repeat until it gives a plain answer or hits the step limit."""
        turn_start = len(self.messages)  # so a failed turn can be rolled back cleanly
        self.messages.append({"role": "user", "content": user_text})

        retries_left = MAX_TEXT_TOOL_CALL_RETRIES
        for _step in range(MAX_STEPS_PER_TURN):
            reply = ""
            tool_calls = []
            stats = None

            try:
                stream = await self.client.chat(
                    model=self.model,
                    messages=self.messages,
                    tools=self.tools,
                    stream=True,  # SDKs don't stream by default
                    think=THINKING,
                    options=MODEL_OPTIONS,
                    keep_alive=KEEP_ALIVE,  # keep the model loaded between messages
                )
                async for chunk in stream:
                    if chunk.message.thinking:
                        yield ThinkingDelta(chunk.message.thinking)
                    if chunk.message.content:
                        reply += chunk.message.content
                        yield TextDelta(chunk.message.content)
                    if chunk.message.tool_calls:
                        tool_calls.extend(chunk.message.tool_calls)
                    if chunk.done:
                        # The final chunk carries Ollama's timing figures.
                        stats = TurnStats(
                            load_seconds=(chunk.load_duration or 0) / NANOSECONDS,
                            prompt_tokens=chunk.prompt_eval_count or 0,
                            prompt_seconds=(chunk.prompt_eval_duration or 0)
                            / NANOSECONDS,
                            output_tokens=chunk.eval_count or 0,
                            output_seconds=(chunk.eval_duration or 0) / NANOSECONDS,
                        )

            except asyncio.CancelledError:
                # The user stopped generation. Drop this turn's tool exchanges, but
                # keep the question and any partial answer so "continue" still works.
                del self.messages[turn_start:]
                if reply:
                    self.messages.append({"role": "user", "content": user_text})
                    self.messages.append({"role": "assistant", "content": reply})
                raise

            except ConnectionError:
                del self.messages[turn_start:]
                yield AgentError("Couldn't reach Ollama. Is the service running?")
                return

            except ResponseError as error:
                del self.messages[turn_start:]
                yield AgentError(f"Ollama returned an error: {error.error}")
                return

            # Record what the model said, including any tool requests.
            assistant_message = {"role": "assistant", "content": reply}
            if tool_calls:
                assistant_message["tool_calls"] = tool_calls
            self.messages.append(assistant_message)

            if not tool_calls:
                # A tool call written as text never ran. Tell the model and let it
                # try again, instead of ending the turn on a broken reply.
                if retries_left > 0 and looks_like_text_tool_call(reply, set(TOOLS)):
                    retries_left -= 1
                    self.messages.append({"role": "user", "content": CORRECTION})
                    yield ToolCallRetry(reply)
                    continue
                yield TurnDone(reply, stats)  # a plain answer ends the turn
                return

            # Run each requested tool and add its result to the history.
            for call in tool_calls:
                call_id = next(self._call_ids)
                name = call.function.name
                arguments = dict(call.function.arguments or {})
                yield ToolCallStarted(call_id, name, arguments)
                if needs_approval(name):
                    result = await self._run_with_approval(name, arguments)
                else:
                    result = await run_tool(name, arguments, self.project_dir)
                self.messages.append(
                    {"role": "tool", "tool_name": name, "content": result}
                )
                yield ToolCallFinished(call_id, name, result)
            # Loop round: the model now sees the results and continues.

        yield AgentError(
            f"Stopped after {MAX_STEPS_PER_TURN} steps without a final answer. "
            "Try a more specific request."
        )
