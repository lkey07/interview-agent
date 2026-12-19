"""Dual-mode Candidate Simulator (scripted offline + LLM-backed live) for UC-03 evals."""

from __future__ import annotations

import json
from typing import Any, Literal

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import Field

from interview_core.contracts import Contract
from interview_core.llm import Budget


class SimulatedCandidateReply(Contract):
    """Structured output for the LLM-backed candidate simulator."""

    utterance: str = Field(min_length=1, max_length=2000)


class CandidateSimulator:
    """Simulates a candidate persona in either deterministic scripted mode or live LLM mode."""

    def __init__(
        self,
        persona: dict[str, Any],
        *,
        mode: Literal["scripted", "llm"] = "scripted",
        model: Any = None,
        reply_key: str | None = None,
        fixed_turns: dict[int, str] | None = None,
        language: str = "vi",
    ) -> None:
        if mode == "llm" and model is None:
            raise ValueError("CandidateSimulator(mode='llm') requires a model instance")
        self.persona = persona
        self.mode = mode
        self.model = model
        self.reply_key = reply_key
        self.fixed_turns = dict(fixed_turns or {})
        self.language = language
        self._q_cursors: dict[str, int] = {}
        self._seq_cursor = 0
        self._default_cursor = 0
        self._history: list[dict[str, str]] = []

    def _next_scripted(self, question_id: str, turn_index: int) -> str:
        if turn_index in self.fixed_turns:
            return self.fixed_turns[turn_index]

        scripted = self.persona.get("scripted_replies") or {}
        if self.reply_key and isinstance(scripted.get(self.reply_key), list):
            seq = scripted[self.reply_key]
            reply = seq[min(self._seq_cursor, len(seq) - 1)]
            self._seq_cursor += 1
            return reply

        by_qid = scripted.get("by_question_id") or {}
        if question_id in by_qid and by_qid[question_id]:
            options = by_qid[question_id]
            idx = self._q_cursors.get(question_id, 0)
            self._q_cursors[question_id] = idx + 1
            if idx < len(options):
                return options[idx]

        if isinstance(scripted.get("sequence"), list) and scripted["sequence"]:
            seq = scripted["sequence"]
            if self._seq_cursor < len(seq):
                reply = seq[self._seq_cursor]
                self._seq_cursor += 1
                return reply

        defaults = scripted.get("default") or ["Em đồng ý với hướng tiếp cận đó ạ."]
        reply = defaults[self._default_cursor % len(defaults)]
        self._default_cursor += 1
        return reply

    async def next_reply(
        self,
        question_id: str,
        assistant_prompt: str,
        turn_index: int,
        *,
        budget: Budget | None = None,
    ) -> str:
        """Generate the next candidate message for the current interviewer utterance."""
        if self.mode == "scripted" or turn_index in self.fixed_turns:
            reply = self._next_scripted(question_id, turn_index)
            self._history.append({"interviewer": assistant_prompt, "candidate": reply})
            return reply

        sys_prompt = (
            f"{self.persona.get('simulator_system_prompt', '')}\n"
            f"Session language: {self.language}. Stay strictly in character as the fictional candidate "
            f"{self.persona.get('display_name', 'Candidate')}. Do not output JSON wrappers; populate `utterance`."
        )
        payload = {
            "question_id": question_id,
            "turn_index": turn_index,
            "latest_interviewer_prompt": assistant_prompt,
            "recent_history": self._history[-4:],
        }
        messages = [
            SystemMessage(content=sys_prompt),
            HumanMessage(content=json.dumps(payload, ensure_ascii=False)),
        ]
        res = await self.model.structured(
            messages, SimulatedCandidateReply, budget or Budget(max_requests=6, timeout=30)
        )
        reply = res.utterance.strip()
        self._history.append({"interviewer": assistant_prompt, "candidate": reply})
        return reply
