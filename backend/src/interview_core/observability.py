"""A record of each piece of AI work for the monitoring page: how long it took, what it used and what failed."""

import asyncio
import logging
import re
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Literal

from .errors import CoreError
from .telemetry import TraceEvent, collect_events

logger = logging.getLogger(__name__)

# Names, codes and ids. Any other text in the details of a step could be what somebody wrote.
_CODE = re.compile(r'[A-Za-z][\w.:/-]{0,79}', re.ASCII)


@dataclass
class Run:
    """The work for one request, or one review of the coach."""

    action: str
    started_at: float
    duration_ms: int = 0
    status: Literal['success', 'error', 'pending', 'blocked'] = 'success'
    error: str | None = None
    # An answer the guard refused, so that wrong refusals can be found: text, reason, score and threshold.
    blocked: dict | None = None
    steps: list[dict] = field(default_factory=list)

    def fail(self, code: str) -> None:
        self.status, self.error = 'error', code


def _is_code(value) -> bool:
    if isinstance(value, list):
        return all(map(_is_code, value))
    return isinstance(value, (bool, int, float)) or (isinstance(value, str) and _CODE.fullmatch(value) is not None)


def steps(events: list[TraceEvent], started_at: float) -> list[dict]:
    """The events in the order they began, with only names, codes and numbers."""
    return [{
        **{key: value for key, value in event.details.items() if _is_code(value)},
        **({'input_tokens': event.input_tokens, 'output_tokens': event.output_tokens} if event.kind == 'model_call' else {}),
        **({'error': event.error} if event.error and _is_code(event.error) else {}),
        'id': event.span_id, 'parent': event.parent_id, 'kind': event.kind, 'name': event.name, 'status': event.status,
        'start_ms': round((event.started_at - started_at) * 1000), 'ms': round(event.duration_ms),
    } for event in sorted(events, key=lambda event: event.started_at)]


@asynccontextmanager
async def observe(runs, owner_id: str, session_id: str, action: str):
    """Measure the work done inside, and keep it when it asked a model, refused an answer or broke.

    A store that is away is only logged: it must not cost the candidate the work itself.
    """
    run, started, broke = Run(action, time.time()), time.monotonic(), False
    try:
        with collect_events() as events:
            yield run
    except asyncio.CancelledError:
        run.fail('REQUEST_CANCELLED')
        raise
    except CoreError as exc:
        run.fail(exc.code)
        broke = exc.status >= 500
        raise
    except Exception:
        run.fail('INTERNAL_ERROR')
        broke = True
        raise
    finally:
        if runs is not None and (broke or run.blocked or any(event.kind == 'model_call' for event in events)):
            run.duration_ms = round((time.monotonic() - started) * 1000)
            run.steps = steps(events, run.started_at)
            try:
                await runs.save(owner_id, session_id, run)
            except Exception:
                logger.warning('Could not keep a run for the monitoring page', exc_info=True)
