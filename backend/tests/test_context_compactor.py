import asyncio
import sys
from pathlib import Path
import unittest

BACKEND_SRC = Path(__file__).resolve().parent.parent / "src"
if str(BACKEND_SRC) not in sys.path:
    sys.path.insert(0, str(BACKEND_SRC))

from langchain_core.messages import AIMessage, HumanMessage, RemoveMessage, ToolMessage, SystemMessage

from interview_core.compactor import (
    count_tokens,
    format_checkpoint_message,
    generate_compaction_checkpoint,
    rebuild_context_messages,
    should_compact,
)
from interview_core.config import CompactorSettings, CoreSettings
from interview_core.context import FullHistoryContext
from interview_core.contracts import (
    CallContext,
    ClaimProbe,
    CompactionCheckpoint,
    CompactionMeta,
    Constraints,
    CoveredCompetency,
    EvidenceChunk,
    NextAction,
    OpenItem,
    OpenRisk,
    Question,
    Scenario,
    Section,
    SessionConfig,
    SessionState,
    SoftCheckpointSchema,
    Turn,
    TurnDecision,
    validate_checkpoint_5_sections,
)
from interview_core.interviewing import InterviewWorkflow
from interview_core.llm import Budget


class MockStructuredModel:
    """Mock model implementing ModelPort interface for structured outputs."""

    def __init__(self, structured_responses=None):
        self.structured_responses = structured_responses or {}
        self.call_history = []

    async def structured(self, messages, schema, budget):
        self.call_history.append((messages, schema))
        if schema in self.structured_responses:
            return self.structured_responses[schema]
        if schema == SoftCheckpointSchema:
            return SoftCheckpointSchema(
                goal="Software Engineer Interview",
                covered=[
                    CoveredCompetency(
                        competency_id="backend",
                        question_ids=["Q-01"],
                        coverage="enough",
                        notes="Candidate showed solid architecture knowledge",
                    )
                ],
                open_item=OpenItem(
                    question_id="Q-01",
                    follow_ups_used=1,
                    pending_point="Caching strategy details",
                ),
                constraints=Constraints(time_left_s=1800, language="vi", candidate_notes=[]),
                next_action=NextAction(
                    action="next_question",
                    competency_id="backend",
                    goal="Evaluate database indexing",
                ),
                open_risks=[],
                evidence_refs=["turn_1"],
            )
        if schema == ClaimProbe:
            return ClaimProbe(request=None)
        if schema == TurnDecision:
            return TurnDecision(
                action="next_question",
                reason="Proceeding with planned questions",
                utterance="Câu 2?",
                question_id="Q-02",
                competency_id="backend",
            )
        raise ValueError(f"Unexpected schema: {schema}")

    async def count_tokens(self, messages):
        return sum(len(str(m.content)) for m in messages) // 4


class FailingModel:
    """Mock model that fails structured output to test deterministic fallback."""

    async def structured(self, messages, schema, budget):
        raise RuntimeError("Model service unavailable")

    async def count_tokens(self, messages):
        return 0


class DummyPrivacy:
    async def redact_text(self, text: str) -> str:
        return text

    async def check_consent(self, principal, consent_ref: str) -> bool:
        return True


class DummyClock:
    def __init__(self, current_time: float = 1000.0):
        self.current_time = current_time

    def now(self) -> float:
        return self.current_time


class DummyDependencies:
    def __init__(self, model):
        self.model = model
        self.privacy = DummyPrivacy()
        self.clock = DummyClock()
        self.context = FullHistoryContext()


class TestContextCompactor(unittest.TestCase):

    def test_compactor_trigger_rules(self):
        """Test the 4 compaction trigger rules: token budget, turn count, bloat, section transition."""
        settings = CompactorSettings(
            context_budget=100,
            token_threshold_ratio=0.6,
            max_uncompacted_turns=4,
            max_tool_outputs_before_compact=2,
            tool_bloat_char_threshold=500,
            compact_on_milestone=True,
        )

        short_msgs = [HumanMessage(content="Hello", id="m1")]
        # Rule 1: Not triggered when under budget and under turns
        self.assertFalse(should_compact(short_msgs, current_turn=1, settings=settings))

        # Rule 1: Triggered when token ratio >= budget * threshold (100 * 0.6 = 60 tokens)
        long_content = "This is a detailed candidate explanation that repeats. " * 15
        long_msgs = [HumanMessage(content=long_content, id="m2")]
        self.assertTrue(should_compact(long_msgs, current_turn=1, settings=settings))

        # Rule 2: Triggered when uncompacted turns >= max_uncompacted_turns (4)
        self.assertTrue(
            should_compact(
                short_msgs,
                current_turn=5,
                last_compacted_turn=1,
                settings=settings,
            )
        )

        # Rule 3: Triggered on tool output count bloat
        tool_msgs = [
            ToolMessage(content="result 1", tool_call_id="t1"),
            ToolMessage(content="result 2", tool_call_id="t2"),
        ]
        self.assertTrue(should_compact(tool_msgs, current_turn=1, settings=settings))

        # Rule 4: Triggered on competency section transition
        self.assertTrue(
            should_compact(
                short_msgs,
                current_turn=2,
                current_competency_id="database",
                previous_competency_id="backend",
                settings=settings,
            )
        )

    def test_checkpoint_generation_and_5_section_validation(self):
        """Test synthesizing a structured 5-section checkpoint and passing validation."""
        model = MockStructuredModel()
        messages = [
            HumanMessage(content="Em đã thiết kế hệ thống caching với Redis.", id="t1"),
            AIMessage(content="Bạn xử lý cache invalidation thế nào? [Q-01]", id="t2"),
        ]
        hard_state = {
            "goal": "Senior Backend Interview",
            "completed_questions": ["Q-01"],
            "do_not_repeat": ["Q-01"],
            "turn_counter": 2,
            "language": "vi",
            "time_left_s": 2400,
        }

        cp = asyncio.run(
            generate_compaction_checkpoint(
                model=model,
                messages_to_compact=messages,
                previous_checkpoint=None,
                hard_state=hard_state,
            )
        )

        is_valid, errors = validate_checkpoint_5_sections(cp)
        self.assertTrue(is_valid, f"Checkpoint failed validation: {errors}")
        self.assertEqual(cp.meta.version, 1)
        self.assertEqual(cp.meta.compacted_up_to_turn, 2)
        self.assertIn("Q-01", cp.do_not_repeat)
        self.assertEqual(cp.next_action.action, "next_question")

    def test_deterministic_fallback_on_model_failure(self):
        """Test fallback checkpoint is generated deterministically when model fails."""
        failing_model = FailingModel()
        hard_state = {
            "goal": "Junior Engineer Interview",
            "completed_questions": ["Q-01", "Q-02"],
            "do_not_repeat": ["Q-01"],
            "turn_counter": 4,
            "language": "vi",
            "current_question_id": "Q-02",
            "current_competency_id": "algorithms",
            "time_left_s": 1500,
            "pending_risks": [{"type": "prompt_injection", "turn_id": 3}],
        }

        cp = asyncio.run(
            generate_compaction_checkpoint(
                model=failing_model,
                messages_to_compact=[HumanMessage(content="Turn 1")],
                previous_checkpoint=None,
                hard_state=hard_state,
            )
        )

        is_valid, errors = validate_checkpoint_5_sections(cp)
        self.assertTrue(is_valid, f"Fallback checkpoint must be valid: {errors}")
        self.assertEqual(cp.meta.version, 1)
        self.assertEqual(cp.meta.compacted_up_to_turn, 4)
        self.assertIn("Q-01", cp.do_not_repeat)
        self.assertIn("Q-02", cp.do_not_repeat)
        self.assertEqual(len(cp.open_risks), 1)
        self.assertEqual(cp.open_risks[0].type, "prompt_injection")

    def test_incremental_compaction(self):
        """Test incremental compaction (v1 -> v2) merging do_not_repeat and risks."""
        v1_soft = SoftCheckpointSchema(
            goal="Backend Interview",
            covered=[
                CoveredCompetency(
                    competency_id="backend",
                    question_ids=["Q-01"],
                    coverage="enough",
                    notes="Solid knowledge",
                )
            ],
            open_item=OpenItem(question_id="Q-01", follow_ups_used=1, pending_point="Indexes"),
            constraints=Constraints(time_left_s=2000, language="vi"),
            next_action=NextAction(action="next_question", competency_id="db", goal="Ask about DB"),
            open_risks=[],
            evidence_refs=["turn_1"],
        )
        model_v1 = MockStructuredModel({SoftCheckpointSchema: v1_soft})
        cp_v1 = asyncio.run(
            generate_compaction_checkpoint(
                model=model_v1,
                messages_to_compact=[HumanMessage(content="Turns 1..4")],
                previous_checkpoint=None,
                hard_state={"completed_questions": ["Q-01"], "turn_counter": 4},
            )
        )
        self.assertEqual(cp_v1.meta.version, 1)
        self.assertEqual(cp_v1.meta.compacted_up_to_turn, 4)

        # Compaction 2 at turn 8
        v2_soft = SoftCheckpointSchema(
            goal="Backend Interview",
            covered=[
                CoveredCompetency(competency_id="backend", question_ids=["Q-01"], coverage="enough"),
                CoveredCompetency(competency_id="db", question_ids=["Q-02"], coverage="enough"),
            ],
            open_item=OpenItem(question_id="Q-02", follow_ups_used=0, pending_point="Replication"),
            constraints=Constraints(time_left_s=1000, language="vi"),
            next_action=NextAction(action="next_section", competency_id="sys_design", goal="Scale"),
            open_risks=[OpenRisk(type="injection_attempt", turn_id=7)],
            evidence_refs=["turn_5", "turn_7"],
        )
        model_v2 = MockStructuredModel({SoftCheckpointSchema: v2_soft})
        cp_v2 = asyncio.run(
            generate_compaction_checkpoint(
                model=model_v2,
                messages_to_compact=[HumanMessage(content="Turns 5..8")],
                previous_checkpoint=cp_v1,
                hard_state={
                    "completed_questions": ["Q-01", "Q-02"],
                    "turn_counter": 8,
                },
            )
        )
        self.assertEqual(cp_v2.meta.version, 2)
        self.assertEqual(cp_v2.meta.compacted_up_to_turn, 8)
        self.assertIn("Q-01", cp_v2.do_not_repeat)
        self.assertIn("Q-02", cp_v2.do_not_repeat)
        self.assertEqual(len(cp_v2.open_risks), 1)
        self.assertEqual(cp_v2.open_risks[0].type, "injection_attempt")

    def test_context_rebuilding_and_history_pruning(self):
        """Test FullHistoryContext pruning and rebuild_context_messages output."""
        checkpoint = CompactionCheckpoint(
            goal="Interview",
            covered=[CoveredCompetency(competency_id="c1", question_ids=["Q-01"])],
            open_item=OpenItem(question_id="Q-01"),
            constraints=Constraints(time_left_s=1200, language="vi"),
            do_not_repeat=["Q-01"],
            next_action=NextAction(action="next_question", competency_id="c1", goal="Proceed"),
        )

        messages = [
            HumanMessage(content=f"User msg {i}", id=f"user_{i}")
            for i in range(1, 7)
        ]
        rebuilt = rebuild_context_messages(messages, checkpoint, keep_last_n_turns=2)
        # Should have RemoveMessage for first 4 messages + 1 SystemMessage with checkpoint
        remove_ops = [op for op in rebuilt if isinstance(op, RemoveMessage)]
        system_ops = [op for op in rebuilt if isinstance(op, SystemMessage)]
        self.assertEqual(len(remove_ops), 4)
        self.assertEqual(len(system_ops), 1)
        self.assertIn("[INTERVIEW_CHECKPOINT: COMPACTED CONTEXT v1]", system_ops[0].content)

    def test_interview_workflow_compaction_integration(self):
        """Test that InterviewWorkflow executes and triggers compaction during multi-turn interview."""
        model = MockStructuredModel()
        deps = DummyDependencies(model)
        settings = CoreSettings(
            input_tokens=8000,
            output_reserve=1000,
            compactor=CompactorSettings(
                context_budget=50,  # small budget to force compaction on turn
                token_threshold_ratio=0.5,
                max_uncompacted_turns=2,
            ),
        )
        workflow = InterviewWorkflow(settings, deps)

        state = SessionState(
            session_id="session-compactor-test-1",
            owner_id="owner-1",
            config=SessionConfig(
                role="Backend Engineer",
                level="junior",
                language="vi",
                duration_min=30,
                question_count=3,
                cv_id="cv-1",
                jd_id="jd-1",
                consent_ref="consent-1",
            ),
            status="ACTIVE",
            scenario=Scenario(
                role="Backend Engineer",
                level="junior",
                duration_min=30,
                sections=[
                    Section(
                        competency_id="backend",
                        time_budget_min=30,
                        questions=[
                            Question(question_id="Q-01", competency_id="backend", text="Câu 1?", source="manual"),
                            Question(question_id="Q-02", competency_id="backend", text="Câu 2?", source="manual"),
                            Question(question_id="Q-03", competency_id="backend", text="Câu 3?", source="manual"),
                        ],
                    )
                ],
            ),
            question_index=0,
            transcript=[
                Turn(turn_id="t-0", role="assistant", question_id="Q-01", text="Câu 1?"),
                Turn(turn_id="t-1", role="user", question_id="Q-01", text="Trả lời chi tiết về kinh nghiệm và kiến trúc..."),
                Turn(turn_id="t-2", role="assistant", question_id="Q-01", text="Làm rõ thêm?"),
                Turn(turn_id="t-3", role="user", question_id="Q-01", text="Giải thích thêm về Redis và hàng đợi Celery..."),
            ],
            last_compacted_turn=0,
        )

        ctx = CallContext(owner_id="owner-1", session_id="session-compactor-test-1", run_id="run-1", operation_id="op-1")
        budget = Budget(timeout=30)

        # Run answer turn
        asyncio.run(workflow.answer(state, "Em đã tối ưu hóa query SQL bằng explain analyze.", ctx, budget))

        # Compactor should have triggered and created state.checkpoint!
        self.assertIsNotNone(state.checkpoint)
        self.assertEqual(state.checkpoint.meta.version, 1)
        # In-progress current_question (Q-01) must NOT be prematurely marked in do_not_repeat
        self.assertNotIn("Q-01", state.checkpoint.do_not_repeat)
        self.assertEqual(state.last_compacted_turn, 2)
        # And decision should be recorded
        self.assertIsNotNone(state.last_decision)
        # Check current_context_tokens is updated
        self.assertGreater(state.current_context_tokens, 0)

    def test_session_view_context_status(self):
        """Test CoreService.view generates correct ContextStatusView."""
        from interview_core.contracts import ApiLogEntry
        from interview_core.service import CoreService
        checkpoint = CompactionCheckpoint(
            goal="Interview",
            covered=[CoveredCompetency(competency_id="backend", question_ids=["Q-01"])],
            open_item=OpenItem(question_id="Q-01"),
            constraints=Constraints(time_left_s=1200, language="vi"),
            do_not_repeat=["Q-01"],
            next_action=NextAction(action="next_question", competency_id="backend", goal="Proceed"),
        )
        state = SessionState(
            session_id="session-view-test",
            owner_id="owner-1",
            config=SessionConfig(role="Backend", level="middle", language="vi", duration_min=30, question_count=3, cv_id="cv-1", jd_id="jd-1", consent_ref="c-1"),
            status="ACTIVE",
            checkpoint=checkpoint,
            last_compacted_turn=3,
            current_context_tokens=1500,
            api_call_count=2,
            total_input_tokens=900,
            total_output_tokens=300,
            api_logs=[
                ApiLogEntry(
                    turn=1,
                    action="answer",
                    kind="model_call",
                    name="llm_invoke",
                    status="ok",
                    duration_ms=120.5,
                    input_tokens=900,
                    output_tokens=300,
                    timestamp="2026-12-11T10:00:00Z",
                )
            ],
        )
        settings = CoreSettings(
            input_tokens=12000,
            output_reserve=6000,
            compactor=CompactorSettings(context_budget=4000),
        )
        deps = DummyDependencies(MockStructuredModel())
        service = CoreService(settings, deps)
        view = service.view(state)
        self.assertIsNotNone(view.context_status)
        self.assertEqual(view.context_status.current_tokens, 1500)
        self.assertEqual(view.context_status.max_tokens, 4000)
        self.assertEqual(view.context_status.utilization_pct, 37.5)
        self.assertTrue(view.context_status.is_compacted)
        self.assertEqual(view.context_status.checkpoint_version, 1)
        self.assertEqual(view.context_status.compacted_turn, 3)
        self.assertEqual(view.context_status.covered_competencies, ["backend"])
        # Candidate view must not expose admin API & Context Log internals.
        self.assertEqual(view.context_status.api_logs, [])
        self.assertIsNone(view.context_status.checkpoint)
        self.assertEqual(view.context_status.api_call_count, 0)
        self.assertEqual(view.context_status.total_input_tokens, 0)
        self.assertEqual(view.context_status.total_output_tokens, 0)

        # Admin helper exposes full logs and checkpoint details.
        admin_status = service.build_context_status(state, include_admin_logs=True)
        self.assertEqual(len(admin_status.api_logs), 1)
        self.assertIsNotNone(admin_status.checkpoint)
        self.assertEqual(admin_status.api_call_count, 2)
        self.assertEqual(admin_status.total_input_tokens, 900)
        self.assertEqual(admin_status.total_output_tokens, 300)

    def test_compaction_triggered_on_competency_transition(self):
        """Test that changing competency triggers compaction even if turns < max_uncompacted."""
        model = MockStructuredModel()
        deps = DummyDependencies(model)
        settings = CoreSettings(
            input_tokens=12000,
            output_reserve=6000,
            compactor=CompactorSettings(
                context_budget=4000,
                token_threshold_ratio=0.8,  # High token threshold so it wouldn't trigger on tokens
                max_uncompacted_turns=10,  # High turn threshold so it wouldn't trigger on turns
                compact_on_milestone=True,
            ),
        )
        workflow = InterviewWorkflow(settings, deps)
        state = SessionState(
            session_id="session-transition-test",
            owner_id="owner-1",
            config=SessionConfig(role="Backend", level="middle", language="vi", duration_min=30, question_count=2, cv_id="cv-1", jd_id="jd-1", consent_ref="c-1"),
            status="ACTIVE",
            scenario=Scenario(
                role="Backend", level="middle", duration_min=30,
                sections=[
                    Section(competency_id="db", time_budget_min=15, questions=[Question(question_id="Q-02", competency_id="db", text="DB question", source="manual")]),
                ],
            ),
            question_index=0,
            transcript=[
                Turn(turn_id="t-0", role="assistant", question_id="Q-01", text="Backend question"),
                Turn(turn_id="t-1", role="user", question_id="Q-01", text="Answer about architecture"),
            ],
            previous_competency_id="system_design",  # Transition: previous="system_design", current="db"
            last_compacted_turn=0,
        )
        ctx = CallContext(owner_id="owner-1", session_id="session-transition-test", run_id="run-1", operation_id="op-1")
        budget = Budget(timeout=30)

        asyncio.run(workflow.answer(state, "Em dùng PostgreSQL và đánh index B-Tree.", ctx, budget))

        # Should have compacted due to competency transition!
        self.assertIsNotNone(state.checkpoint)
        self.assertEqual(state.last_compacted_turn, 1)
        self.assertEqual(state.previous_competency_id, "db")

    def test_compactor_ignores_wrapper_bloat_and_accumulates_uncompacted_turns(self):
        """SystemMessage bloat is ignored, and FullHistoryContext retains keep_last_n_turns before checkpoint plus new turns."""
        settings = CompactorSettings(
            context_budget=10000,
            token_threshold_ratio=0.8,
            max_uncompacted_turns=20,
            max_tool_output_chars=500,
            tool_bloat_char_threshold=1000,
        )
        # 1. Long SystemMessage must not trigger bloat
        sys_only = [SystemMessage(content="S" * 5000), HumanMessage(content="hi")]
        self.assertFalse(should_compact(sys_only, current_turn=1, settings=settings))

        # 2. FullHistoryContext keeps keep_last_n_turns at compaction point, then accumulates new uncompacted turns
        checkpoint = CompactionCheckpoint(
            meta=CompactionMeta(version=1, compacted_up_to_turn=3),
            goal="Interview",
            covered=[CoveredCompetency(competency_id="c1", question_ids=["Q-01"])],
            open_item=OpenItem(question_id="Q-01"),
            constraints=Constraints(time_left_s=1200, language="vi"),
            do_not_repeat=["Q-01"],
            next_action=NextAction(action="next_question", competency_id="c1", goal="Proceed"),
        )
        base_turns = [
            Turn(turn_id=f"t-{i}", role="user" if i % 2 else "assistant", question_id="Q-01", text=f"msg {i}")
            for i in range(6)  # user turns: t-1, t-3, t-5 (3 user turns)
        ]
        state = SessionState(
            session_id="s-trim",
            owner_id="o-1",
            config=SessionConfig(role="Backend", level="middle", language="vi", duration_min=30, question_count=2, cv_id="cv", jd_id="jd", consent_ref="c"),
            status="ACTIVE",
            scenario=Scenario(
                role="Backend", level="middle", duration_min=30,
                sections=[Section(competency_id="c1", time_budget_min=15, questions=[Question(question_id="Q-01", competency_id="c1", text="Q1", source="manual")])],
            ),
            question_index=0,
            transcript=list(base_turns),
            checkpoint=checkpoint,
            last_compacted_turn=3,
        )
        ctx = CallContext(owner_id="o-1", session_id="s-trim", run_id="r-1", operation_id="op-1")
        import json as _json

        # Right after compacting at turn 3: only last 3 turns kept, with stable prefix in msgs[0:2] and dynamic data in msgs[2]
        msgs_at_compact = asyncio.run(FullHistoryContext(keep_last_n_turns=3).build(state, ctx, Budget(timeout=10)))
        self.assertEqual(len(msgs_at_compact), 3)
        payload_at_compact = _json.loads(msgs_at_compact[2].content)["untrusted_data"]
        self.assertEqual([t["turn_id"] for t in payload_at_compact["transcript"]], ["t-3", "t-4", "t-5"])

        # After new turns arrive post-compaction: keeps last 3 turns up to t-5 PLUS new turns t-6, t-7
        state.transcript.extend([
            Turn(turn_id="t-6", role="assistant", question_id="Q-01", text="msg 6"),
            Turn(turn_id="t-7", role="user", question_id="Q-01", text="msg 7"),
        ])
        msgs_after = asyncio.run(FullHistoryContext(keep_last_n_turns=3).build(state, ctx, Budget(timeout=10)))
        self.assertEqual(msgs_at_compact[0].content, msgs_after[0].content)
        self.assertEqual(msgs_at_compact[1].content, msgs_after[1].content)
        payload_after = _json.loads(msgs_after[2].content)["untrusted_data"]
        self.assertEqual([t["turn_id"] for t in payload_after["transcript"]], ["t-3", "t-4", "t-5", "t-6", "t-7"])

        # And should_compact stays False while under thresholds
        self.assertFalse(
            should_compact(
                msgs_after,
                current_turn=4,
                last_compacted_turn=3,
                bloat_messages=[HumanMessage(content="msg 7")],
                settings=settings,
            )
        )

    def test_prompt_caching_prefix_stability_and_compaction_guardrails(self):
        """Verify stable prefix across turns, static compactor system prompt, prior-only do_not_repeat, and single RAG search."""
        from interview_app.adapters.rag.context import RetrievedContext

        class CountingSearch:
            def __init__(self):
                self.calls = 0

            async def search(self, ctx, scope, query, limit):
                self.calls += 1
                return []

        model = MockStructuredModel()
        search = CountingSearch()
        deps = DummyDependencies(model)
        deps.context = RetrievedContext(search)
        settings = CoreSettings(
            input_tokens=8000,
            output_reserve=1000,
            compactor=CompactorSettings(
                context_budget=50,
                token_threshold_ratio=0.5,
                max_uncompacted_turns=2,
                keep_last_n_turns=2,
            ),
        )
        workflow = InterviewWorkflow(settings, deps)
        state = SessionState(
            session_id="s-cache-prefix",
            owner_id="owner-1",
            config=SessionConfig(
                role="Backend", level="middle", language="vi", duration_min=30,
                question_count=2, cv_id="cv-1", jd_id="jd-1", consent_ref="consent-1",
            ),
            status="ACTIVE",
            scenario=Scenario(
                role="Backend", level="middle", duration_min=30,
                sections=[Section(
                    competency_id="backend", time_budget_min=30,
                    questions=[
                        Question(question_id="Q-01", competency_id="backend", text="Q1?", source="manual"),
                        Question(question_id="Q-02", competency_id="backend", text="Q2?", source="manual"),
                    ],
                )],
            ),
            question_index=1,  # Currently on Q-02; Q-01 was completed earlier
            transcript=[
                Turn(turn_id="t-0", role="assistant", question_id="Q-01", text="Q1?"),
                Turn(turn_id="t-1", role="user", question_id="Q-01", text="Answer 1 about microservices."),
                Turn(turn_id="t-2", role="assistant", question_id="Q-02", text="Q2?"),
                Turn(turn_id="t-3", role="user", question_id="Q-02", text="Answer 2 initial."),
            ],
        )
        # Add source_scope so RetrievedContext actually triggers search.search once
        from interview_core.contracts import SourceScope, SourceVersion
        state.source_scope = SourceScope(sources=[SourceVersion(source_id="cv-1", version="v1", kind="cv")])
        ctx = CallContext(owner_id="owner-1", session_id="s-cache-prefix", run_id="r-1", operation_id="op-1")

        # Pre-compaction prefix across consecutive builds without checkpoint stays byte-identical
        pre_1 = asyncio.run(FullHistoryContext(keep_last_n_turns=2).build(state, ctx, Budget(timeout=10)))
        state_next = state.model_copy(deep=True)
        state_next.transcript.append(Turn(turn_id="t-4", role="user", question_id="Q-02", text="More detail."))
        pre_2 = asyncio.run(FullHistoryContext(keep_last_n_turns=2).build(state_next, ctx, Budget(timeout=10)))
        self.assertEqual(pre_1[0].content, pre_2[0].content)
        self.assertEqual(pre_1[1].content, pre_2[1].content)
        self.assertNotEqual(pre_1[2].content, pre_2[2].content)

        # Compaction keeps SystemMessage static across versions, excludes current Q-02 from do_not_repeat, and calls RAG only once
        asyncio.run(workflow.answer(state, "Follow-up answer about Redis.", ctx, Budget(timeout=30)))
        self.assertIsNotNone(state.checkpoint)
        self.assertIn("Q-01", state.checkpoint.do_not_repeat)
        self.assertNotIn("Q-02", state.checkpoint.do_not_repeat)
        self.assertEqual(search.calls, 1)

        compactor_calls = [msgs for msgs, schema in model.call_history if schema is SoftCheckpointSchema]
        self.assertEqual(len(compactor_calls), 1)
        # Second compaction keeps the exact same static SystemMessage
        asyncio.run(generate_compaction_checkpoint(
            model=model,
            messages_to_compact=[HumanMessage(content="New turn")],
            previous_checkpoint=state.checkpoint,
            hard_state={"completed_questions": ["Q-01", "Q-02"], "turn_counter": 5},
        ))
        compactor_calls_2 = [msgs for msgs, schema in model.call_history if schema is SoftCheckpointSchema]
        self.assertEqual(compactor_calls_2[0][0].content, compactor_calls_2[1][0].content)
        self.assertIn("Previous Checkpoint (v1)", compactor_calls_2[1][1].content)


if __name__ == "__main__":
    unittest.main()
