"""A small tool-using agent: the model picks tools until it submits its report."""

import asyncio
import json
from collections.abc import Awaitable, Callable
from typing import Any
from uuid import uuid4

from langchain_core.messages import HumanMessage, ToolMessage
from langchain_core.tools import StructuredTool
from pydantic import BaseModel, ValidationError

from .llm import external, misfit
from .telemetry import span

MAX_TOOL_CHARS = 12_000
# What an agent may read in total before it has to report.
MAX_READ_CHARS = 120_000


class InvalidToolUse(Exception):
    """A tool call the agent can correct; the message is shown to it. ``problems``: codes of what was wrong, for the
    trace."""

    def __init__(self, message: str, problems: list[str] | None = None):
        super().__init__(message)
        self.problems = problems or []


def declare_tool(name: str, description: str, schema: type[BaseModel]) -> StructuredTool:
    """A tool the model sees. The loop runs it through ``use``, never through LangChain."""
    return StructuredTool.from_function(func=lambda **_: '', name=name, description=description, args_schema=schema)


async def run_agent(model, messages: list, tools: list[StructuredTool],
                    use: Callable[[str, dict], Awaitable[tuple[Any, bool]]], *, budget,
                    redact: Callable[[str], Awaitable[str]], max_steps: int) -> None:
    """Call the model and its tools until ``use`` says the report is accepted.

    ``use(name, args)`` returns (output for the model, finished). Calls of one response run together.
    """
    known = {tool.name for tool in tools}

    async def run(call: dict) -> tuple[ToolMessage, bool]:
        name, finished = call.get('name', ''), False
        async with span('tool_call', name if name in known else 'unknown_tool') as step:
            try:
                budget.tool_execution()
                if name not in known:
                    raise InvalidToolUse(f'Unknown tool {name}.')
                output, finished = await use(name, call.get('args') or {})
            except (InvalidToolUse, ValidationError) as exc:
                step.error = 'INVALID_TOOL_USE'
                step.details['problem'] = misfit(exc) if isinstance(exc, ValidationError) else exc.problems
                output = {'error': str(exc)[:1_500]}
        content = await redact(json.dumps(output, ensure_ascii=False)[:MAX_TOOL_CHARS])
        return ToolMessage(tool_call_id=call.get('id') or str(uuid4()), content=content), finished

    read = 0
    for step in range(max_steps):
        if step == max_steps - 2 or read > MAX_READ_CHARS:
            messages.append(HumanMessage(content=f'Stop gathering. Call {tools[-1].name} now with what you have.'))
        reply = await external(model.invoke_tools(messages, tools, budget), budget)
        messages.append(reply)
        calls = list(getattr(reply, 'tool_calls', None) or [])
        if not calls:
            return
        results = await asyncio.gather(*(run(call) for call in calls))
        messages.extend(message for message, _ in results)
        read += sum(len(message.content) for message, _ in results)
        if any(finished for _, finished in results):
            return
