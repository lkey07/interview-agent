from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from typing import TYPE_CHECKING, Protocol, TypeVar

from langchain_core.messages import BaseMessage
from pydantic import BaseModel

from .contracts import (
    BankQuestion,
    CallContext,
    CandidateMemory,
    CoachPlan,
    CommandResult,
    CompetencyFramework,
    FeedbackRequest,
    GradeRequest,
    GradingOutcome,
    PracticeFeedback,
    Principal,
    Question,
    QuestionType,
    ReadmeSelection,
    ReferencePassage,
    SessionState,
    SourceBundle,
)
from .prompt_guard import PromptGuardResult

if TYPE_CHECKING:
    from .investigation import CodeRepository

T = TypeVar('T', bound=BaseModel)


class UsagePort(Protocol):
    # Counts one use ('interview', 'prepare', ...) and raises CoreError 429 when none is left.
    async def take(self, principal: Principal, kind: str) -> None: ...


class SourcePort(Protocol):
    async def load_sources(self, ctx: CallContext, cv_id: str, jd_id: str) -> SourceBundle: ...


class ReadmePort(Protocol):
    # Choose the few README chunks worth asking about, for the GitHub repositories linked in
    # the session's CV. focus: competency_id -> search text (see KnowledgePort.search_questions).
    async def select_readme(self, ctx: CallContext, cv_id: str,
                            focus: dict[str, str]) -> ReadmeSelection: ...


class CodePort(Protocol):
    # Source files of the repositories linked in the CV, each at one commit, secrets masked.
    # An empty list when the CV links none or none can be read. With ``commits`` (source_id -> SHA)
    # exactly those repositories are read again as they were.
    async def load_repositories(self, ctx: CallContext, cv_id: str,
                                commits: dict[str, str] | None = None) -> list['CodeRepository']: ...


class ReferencePort(Protocol):
    # Official documentation, searched by English keywords.
    async def search(self, ctx: CallContext, query: str, source: str | None = None, limit: int = 5
                     ) -> list[ReferencePassage]: ...
    async def sources(self, ctx: CallContext) -> list[str]: ...


class KnowledgePort(Protocol):
    async def get_competencies(self, ctx: CallContext, role: str, level: str) -> CompetencyFramework: ...
    async def search_questions(self, ctx: CallContext, competency_ids: list[str], level: str,
                               language: str, limit: int, *, difficulty: str | None = None,
                               question_type: QuestionType | None = None,
                               focus: dict[str, str] | None = None) -> list[BankQuestion]: ...
    # focus: competency_id -> search text built from the JD requirement and CV evidence, so that
    # semantic banks return questions about this job rather than the role in general.


class GradingPort(Protocol):
    # on_scores: called with the scores as soon as they are final, before the summary about them is written.
    async def grade(self, ctx: CallContext, request: GradeRequest,
                    on_scores: Callable[[GradingOutcome], None] | None = None) -> GradingOutcome: ...


class MemoryPort(Protocol):
    async def memory_read(self, owner_id: str) -> CandidateMemory | None: ...
    async def memory_write(self, owner_id: str, memory: CandidateMemory) -> CandidateMemory: ...
    async def memory_delete(self, owner_id: str) -> bool: ...
    async def purge_expired(self, now_ts: float | None = None) -> int: ...


class CoachPort(Protocol):
    # The coach's current plan, whose weak points the next interview checks again.
    async def load(self, owner_id: str, role: str, level: str) -> CoachPlan | None: ...


class FeedbackPort(Protocol):
    async def generate_feedback(self, ctx: CallContext, request: FeedbackRequest) -> PracticeFeedback: ...


# What run_script returns when no worker picked the script up in time.
SANDBOX_BUSY = 'The sandbox is busy; the script did not run.'
NOTHING_PRINTED = '(nothing was printed)'


class CodingSandboxPort(Protocol):
    # Run a plain script and return what it printed, or its error.
    async def run_script(self, ctx: CallContext, source: str) -> str: ...

    # Run a program on the hidden tests of a live-coding problem. The verdicts can be read once; None while
    # it still runs.
    async def start_judging(self, ctx: CallContext, problem_id: str, source: str) -> str: ...
    async def judged(self, ctx: CallContext, job_id: str) -> dict | None: ...


class PrivacyPort(Protocol):
    async def check_consent(self, principal: Principal, consent_ref: str) -> bool: ...
    async def redact_text(self, text: str) -> str: ...


class PromptGuardPort(Protocol):
    async def check(self, text: str) -> PromptGuardResult: ...


class Clock(Protocol):
    def now(self) -> float: ...


class ModelPort(Protocol):
    async def structured(self, messages: list[BaseMessage], schema: type[T], budget) -> T: ...
    async def count_tokens(self, messages: list[BaseMessage]) -> int: ...


class ContextPort(Protocol):
    async def build(self, state: SessionState, ctx: CallContext, budget) -> list[BaseMessage]: ...


class RunStore(Protocol):
    """Keeps the runs of the monitoring page (observability.Run)."""
    async def save(self, owner_id: str, session_id: str, run) -> None: ...
    async def overview(self, days: int, offset_min: int) -> dict: ...
    async def page(self, days: int, offset_min: int, *, show: str, action: str | None, session_id: str | None,
                   page: int) -> dict: ...
    async def get(self, run_id: int) -> dict | None: ...


class TraceSink(Protocol):
    """Gets the start and the end of every span of a turn while it runs."""
    async def emit(self, event) -> None: ...


class TraceReader(Protocol):
    """Optional capability of such a sink: read back one turn's display events by cursor.

    A sink that stores events should also offer ``async delete_owner(owner_id)``, called when
    the account is deleted.
    """
    async def read(self, owner_id: str, session_id: str, turn_id: str, after: int, limit: int) -> list: ...


class SessionOperation(Protocol):
    cached_result: CommandResult | None
    state: SessionState | None
    operation_id: str
    base_revision: int
    async def commit(self, state: SessionState, result: CommandResult) -> None: ...


class SessionStore(Protocol):
    async def get_owned(self, session_id: str, owner_id: str) -> SessionState: ...
    async def asked_questions(self, owner_id: str, kind: str) -> list[Question]: ...
    def operation(self, owner_id: str, session_id: str | None, action: str, key: str,
                  fingerprint: str, expected_revision: int | None) -> AbstractAsyncContextManager[SessionOperation]: ...
