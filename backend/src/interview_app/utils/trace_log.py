"""Console log of what each turn is doing, fed by the same trace events the UI reads."""

from contextlib import suppress

from interview_core.telemetry import SpanEvent

from interview_app.utils.logging_config import get_logger

logger = get_logger("interview.trace")


def _short(value: str) -> str:
    # turn_id is chosen by the client: no newlines or control characters in the log.
    return "".join(char for char in value[:8] if char.isprintable())


class LoggingTraceSink:
    """Logs every step start/end (ids and names only), then forwards to ``inner``."""

    def __init__(self, inner=None):
        self.inner = inner

    def __getattr__(self, name):
        # Expose the inner sink's optional capabilities (read, account deletion) and nothing else.
        if name in ("read", "delete_owner") and self.inner is not None and hasattr(self.inner, name):
            return getattr(self.inner, name)
        raise AttributeError(name)

    async def emit(self, event: SpanEvent) -> None:
        with suppress(Exception):
            who = f"session={_short(event.session_id)} turn={_short(event.turn_id or '-')}"
            step = f"{event.name or event.node} ({event.kind})"
            attempt = event.details.get("attempt")
            if attempt:
                step += f" attempt={attempt}"
            if event.status == "running":
                logger.info("%s ▶ %s", who, step)
            elif event.status == "ok":
                logger.info("%s ✔ %s %.0fms", who, step, event.duration_ms)
            else:
                logger.warning("%s ✖ %s %s %.0fms %s", who, step, event.status, event.duration_ms,
                               event.error or "")
        if self.inner is not None:
            await self.inner.emit(event)
