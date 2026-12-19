from __future__ import annotations

import inspect
import json
from typing import Any, Dict, List, Optional, Sequence
from langchain_core.messages import (
    BaseMessage,
    HumanMessage,
    RemoveMessage,
    SystemMessage,
    ToolMessage,
)

from .config import CompactorSettings
from .prompt_guard import CANDIDATE_RESPONSE_TAG_RULE, wrap_candidate_response
from .contracts import (
    CompactionCheckpoint,
    CompactionMeta,
    Constraints,
    CoveredCompetency,
    NextAction,
    OpenItem,
    OpenRisk,
    SoftCheckpointSchema,
    validate_checkpoint_5_sections,
)


def count_tokens(messages: Sequence[BaseMessage]) -> int:
    """Estimate token usage across messages with deterministic fallback."""
    if not messages:
        return 0
    full_text = "\n".join(
        m.content if isinstance(m.content, str) else json.dumps(m.content, ensure_ascii=False)
        for m in messages
    )
    try:
        import tiktoken  # type: ignore[import-not-found]

        enc = tiktoken.get_encoding("cl100k_base")
        return len(enc.encode(full_text)) + (4 * len(messages))
    except Exception:
        return max(1, len(full_text) // 4) + (4 * len(messages))


def _detect_tool_or_code_bloat(
    messages: Sequence[BaseMessage],
    settings: CompactorSettings,
) -> bool:
    """Check whether tool outputs or long submissions exceed configured thresholds."""
    tool_count = 0
    bloat_chars = 0
    for msg in messages:
        if isinstance(msg, SystemMessage):
            continue
        content = msg.content if isinstance(msg.content, str) else str(msg.content)
        is_tool = isinstance(msg, ToolMessage) or '"type": "pruned_' in content or "<retrieved_context>" in content
        if is_tool:
            tool_count += 1
            bloat_chars += len(content)
        elif len(content) >= settings.max_tool_output_chars:
            bloat_chars += len(content)

    if tool_count >= settings.max_tool_outputs_before_compact:
        return True
    if bloat_chars >= settings.tool_bloat_char_threshold:
        return True
    return False


def should_compact(
    messages: Sequence[BaseMessage],
    context_budget: int | None = None,
    threshold: float | None = None,
    max_uncompacted_turns: int | None = None,
    current_turn: int = 0,
    last_compacted_turn: int = 0,
    *,
    bloat_messages: Sequence[BaseMessage] | None = None,
    milestone_reached: bool = False,
    current_competency_id: str | None = None,
    previous_competency_id: str | None = None,
    settings: CompactorSettings = CompactorSettings(),
) -> bool:
    """
    Evaluate whether context compaction should be triggered based on:
    1. Token utilization ratio >= context_budget * threshold
    2. Uncompacted turns >= max_uncompacted_turns
    3. Tool output / large content bloat threshold exceeded
    4. Milestone reached or competency section transition
    """
    budget = settings.context_budget if context_budget is None else context_budget
    ratio = settings.token_threshold_ratio if threshold is None else threshold
    max_turns = settings.max_uncompacted_turns if max_uncompacted_turns is None else max_uncompacted_turns

    # 1. Token budget threshold
    tokens = count_tokens(messages)
    if tokens >= int(budget * ratio):
        return True

    # 2. Uncompacted turn count threshold
    uncompacted_turns = current_turn - last_compacted_turn
    if current_turn > 0 and uncompacted_turns >= max_turns:
        return True

    # 3. Tool output / code / sandbox bloat threshold
    if _detect_tool_or_code_bloat(messages if bloat_messages is None else bloat_messages, settings):
        return True

    # 4. Milestone or competency section transition
    if settings.compact_on_milestone:
        if milestone_reached:
            return True
        if (
            current_competency_id
            and previous_competency_id
            and current_competency_id != previous_competency_id
        ):
            return True

    return False


def _build_fallback_soft_checkpoint(
    previous_checkpoint: Optional[CompactionCheckpoint],
    hard_state: Dict[str, Any],
) -> SoftCheckpointSchema:
    goal = (
        hard_state.get("goal")
        or (previous_checkpoint.goal if previous_checkpoint else None)
        or "Technical Interview Session"
    )
    completed = list(hard_state.get("completed_questions") or [])
    if previous_checkpoint and previous_checkpoint.covered:
        covered = list(previous_checkpoint.covered)
    else:
        covered = [
            CoveredCompetency(
                competency_id=hard_state.get("current_competency_id") or "general_technical",
                question_ids=completed or ["Q-INIT"],
                coverage="partial",
                notes="Fallback deterministic checkpoint summary",
            )
        ]
    open_item = (
        previous_checkpoint.open_item
        if previous_checkpoint and previous_checkpoint.open_item
        else OpenItem(
            question_id=hard_state.get("current_question_id") or (completed[-1] if completed else "Q-01"),
            follow_ups_used=int(hard_state.get("follow_ups_used", 0)),
            pending_point="Continue evaluating candidate depth",
        )
    )
    constraints = Constraints(
        time_left_s=int(hard_state.get("time_left_s", 3600)),
        language=str(hard_state.get("language", "vi")),
        candidate_notes=(
            list(previous_checkpoint.constraints.candidate_notes)
            if previous_checkpoint and previous_checkpoint.constraints
            else []
        ),
    )
    next_action = NextAction(
        action="next_question",
        competency_id=hard_state.get("current_competency_id") or "general_technical",
        goal="Proceed to next planned question without repeating completed items",
    )
    raw_risks = hard_state.get("pending_risks") or []
    open_risks: List[OpenRisk] = []
    for r in raw_risks:
        if isinstance(r, OpenRisk):
            open_risks.append(r)
        elif isinstance(r, dict) and "type" in r:
            open_risks.append(OpenRisk(type=r["type"], turn_id=r.get("turn_id", 0)))

    return SoftCheckpointSchema(
        goal=goal,
        covered=covered,
        open_item=open_item,
        constraints=constraints,
        next_action=next_action,
        open_risks=open_risks,
        evidence_refs=[f"turn_{hard_state.get('turn_counter', 1)}"],
    )


async def generate_compaction_checkpoint(
    model: Any,
    messages_to_compact: Sequence[BaseMessage],
    previous_checkpoint: Optional[CompactionCheckpoint] = None,
    hard_state: Optional[Dict[str, Any]] = None,
    settings: CompactorSettings = CompactorSettings(),
    budget: Any = None,
) -> CompactionCheckpoint:
    """
    Generate a structured CompactionCheckpoint by combining LLM soft synthesis
    with deterministic hard_state invariants (do_not_repeat, version, compacted_up_to_turn).
    Includes validation and deterministic fallback if the LLM fails.
    """
    hard_state = hard_state or {}
    prev_version = previous_checkpoint.meta.version if previous_checkpoint else 0
    next_version = prev_version + 1
    turn_counter = int(hard_state.get("turn_counter", 0))

    # Deterministic merge of do_not_repeat invariants
    merged_do_not_repeat: List[str] = []
    for source_list in (
        previous_checkpoint.do_not_repeat if previous_checkpoint else [],
        hard_state.get("do_not_repeat") or [],
        hard_state.get("completed_questions") or [],
    ):
        for qid in source_list:
            if qid and qid not in merged_do_not_repeat:
                merged_do_not_repeat.append(qid)

    system_instructions = (
        "You are a Context Compaction Engine for a technical interview agent. "
        "Summarize the conversation trajectory into a structured checkpoint with 5 mandatory sections: "
        "goal, covered, open_item, constraints, and next_action. "
        "Preserve exact technical evidence, unresolved follow-ups, and security risks.\n"
        + CANDIDATE_RESPONSE_TAG_RULE
    )

    wrapped_messages: List[BaseMessage] = [
        HumanMessage(content=wrap_candidate_response(msg.content))
        if isinstance(msg, HumanMessage) and isinstance(msg.content, str)
        else msg
        for msg in messages_to_compact
    ]
    prompt_messages: List[BaseMessage] = [SystemMessage(content=system_instructions)]
    if previous_checkpoint is not None:
        prompt_messages.append(
            HumanMessage(
                content=(
                    f"Previous Checkpoint (v{previous_checkpoint.meta.version}):\n"
                    f"{previous_checkpoint.model_dump_json()}"
                )
            )
        )
    prompt_messages.extend(wrapped_messages)

    soft_result: Optional[SoftCheckpointSchema] = None
    if model is not None:
        # 1. Native ModelPort interface (LLMClient.structured already handles validation retries)
        if hasattr(model, "structured"):
            try:
                res = model.structured(prompt_messages, SoftCheckpointSchema, budget)
                if inspect.isawaitable(res):
                    res = await res
                if isinstance(res, dict):
                    res = SoftCheckpointSchema.model_validate(res)
                if isinstance(res, SoftCheckpointSchema):
                    soft_result = res
            except Exception:
                soft_result = None
        # 2. Support LangChain runnable / mock objects with with_structured_output
        elif hasattr(model, "with_structured_output"):
            structured_llm = model.with_structured_output(SoftCheckpointSchema)
            for _ in range(max(1, settings.max_checkpoint_retries)):
                try:
                    res = structured_llm.invoke(prompt_messages)
                    if inspect.isawaitable(res):
                        res = await res
                    if isinstance(res, dict):
                        res = SoftCheckpointSchema.model_validate(res)
                    if isinstance(res, SoftCheckpointSchema):
                        soft_result = res
                        break
                except Exception:
                    prompt_messages.append(
                        HumanMessage(
                            content="Previous checkpoint output failed validation. Return all 5 required sections."
                        )
                    )

    if soft_result is None:
        soft_result = _build_fallback_soft_checkpoint(previous_checkpoint, hard_state)

    merged_risks: List[OpenRisk] = list(soft_result.open_risks or [])
    for r in hard_state.get("pending_risks") or []:
        risk_obj = (
            r
            if isinstance(r, OpenRisk)
            else OpenRisk(type=r.get("type", "unknown"), turn_id=r.get("turn_id", turn_counter))
        )
        if not any(
            existing.type == risk_obj.type and str(existing.turn_id) == str(risk_obj.turn_id)
            for existing in merged_risks
        ):
            merged_risks.append(risk_obj)

    checkpoint = CompactionCheckpoint(
        meta=CompactionMeta(version=next_version, compacted_up_to_turn=turn_counter),
        goal=soft_result.goal or str(hard_state.get("goal") or "Technical Interview Session"),
        covered=soft_result.covered,
        open_item=soft_result.open_item,
        constraints=soft_result.constraints
        or Constraints(
            time_left_s=int(hard_state.get("time_left_s", 3600)),
            language=str(hard_state.get("language", "vi")),
        ),
        do_not_repeat=merged_do_not_repeat,
        next_action=soft_result.next_action,
        open_risks=merged_risks,
        evidence_refs=soft_result.evidence_refs,
    )

    is_valid, _ = validate_checkpoint_5_sections(checkpoint)
    if not is_valid:
        fallback_soft = _build_fallback_soft_checkpoint(previous_checkpoint, hard_state)
        checkpoint = CompactionCheckpoint(
            meta=CompactionMeta(version=next_version, compacted_up_to_turn=turn_counter),
            goal=checkpoint.goal or fallback_soft.goal,
            covered=checkpoint.covered or fallback_soft.covered,
            open_item=checkpoint.open_item or fallback_soft.open_item,
            constraints=checkpoint.constraints or fallback_soft.constraints,
            do_not_repeat=merged_do_not_repeat,
            next_action=checkpoint.next_action or fallback_soft.next_action,
            open_risks=merged_risks,
            evidence_refs=checkpoint.evidence_refs or fallback_soft.evidence_refs,
        )

    return checkpoint


def format_checkpoint_message(checkpoint: CompactionCheckpoint) -> SystemMessage:
    """Format the structured checkpoint as a SystemMessage for prompt-cache-friendly injection."""
    payload = checkpoint.model_dump(mode="json")
    content = (
        f"[INTERVIEW_CHECKPOINT: COMPACTED CONTEXT v{checkpoint.meta.version}]\n"
        f"DO_NOT_REPEAT_QUESTIONS: {checkpoint.do_not_repeat}\n"
        f"STATE_SNAPSHOT_JSON:\n{json.dumps(payload, ensure_ascii=False, indent=2)}"
    )
    return SystemMessage(content=content, id=f"checkpoint_v{checkpoint.meta.version}")


def rebuild_context_messages(
    messages: Sequence[BaseMessage],
    checkpoint: CompactionCheckpoint,
    keep_last_n_turns: int | None = None,
    settings: CompactorSettings = CompactorSettings(),
) -> List[Any]:
    """
    Controlled Reboot of the working context:
    - Emits RemoveMessage for old messages outside the recency window
    - Injects the structured [INTERVIEW_CHECKPOINT] SystemMessage
    - Retains the last N messages for conversational continuity
    """
    keep_n = settings.keep_last_n_turns if keep_last_n_turns is None else keep_last_n_turns
    msg_list = list(messages)
    cutoff = max(0, len(msg_list) - keep_n)
    to_remove = msg_list[:cutoff]

    ops: List[Any] = []
    for old_msg in to_remove:
        msg_id = getattr(old_msg, "id", None)
        if msg_id:
            ops.append(RemoveMessage(id=msg_id))

    ops.append(format_checkpoint_message(checkpoint))
    return ops

