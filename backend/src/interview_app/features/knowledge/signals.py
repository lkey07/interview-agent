"""Confidential expected_signals store backed by QuestionGuidance (INTERVIEW_QUESTION_GUIDANCE_PATH)."""

from __future__ import annotations

import re
from pathlib import Path

from interview_app.adapters.grading.rubric import QuestionGuidance


_VI_DIACRITIC_RE = re.compile(
    r"[àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ]",
    re.IGNORECASE,
)


def _split_expected_answer(expected_answer: str) -> list[str]:
    """Split an expected_answer string into atomic checkable signal phrases."""
    raw = " ".join((expected_answer or "").split()).strip()
    if not raw:
        return []
    parts = [
        part.strip(" .;-:")
        for part in re.split(r"(?<=[.;])\s+|\n+", raw)
        if part and part.strip(" .;-:")
    ]
    if len(parts) <= 1 and "," in raw:
        comma_parts = [
            re.sub(r"^(?:and|or|và|hoặc)\s+", "", p.strip(" .;-:"), flags=re.IGNORECASE).strip()
            for p in raw.split(",")
        ]
        comma_parts = [p for p in comma_parts if len(p) >= 10]
        if len(comma_parts) >= 2:
            parts = comma_parts
    return parts[:5] if parts else [raw]


class QuestionSignalsStore:
    """Resolve expected_signals from confidential QuestionGuidance (INTERVIEW_QUESTION_GUIDANCE_PATH).

    Never expose this store to the interviewer or scenario planner.
    """

    def __init__(
        self,
        *,
        vector_store=None,
        guidance_path: Path | None = None,
        engine=None,
        collection: str | None = None,
    ) -> None:
        self.vector_store = vector_store
        self.guidance_path = guidance_path
        self.engine = engine
        self.collection = collection
        self._guidance: dict[str, list[str]] | None = None

    def _load_guidance(self) -> dict[str, list[str]]:
        if self._guidance is None:
            if self.guidance_path is not None:
                self._guidance = QuestionGuidance.load(self.guidance_path).as_dict()
            else:
                self._guidance = QuestionGuidance.from_env().as_dict()
        return self._guidance

    def _lookup_vector_signals(
        self,
        query_text: str,
        guidance: dict[str, list[str]],
        *,
        competency_id: str = "",
        language: str = "",
    ) -> list[str]:
        if self.vector_store is None or not query_text.strip():
            return []

        base_filter: dict[str, str] = {"kind": "question"}
        if competency_id:
            base_filter["competency_id"] = competency_id
        if language:
            base_filter["language"] = language

        candidates = []
        try:
            candidates.append(self.vector_store.similarity_search(query_text, k=3, filter=base_filter))
        except TypeError:
            candidates.append(self.vector_store.similarity_search(query_text, k=3))
        except (OSError, RuntimeError, ValueError, KeyError):
            return []

        if not candidates[0] and len(base_filter) > 1:
            try:
                candidates.append(
                    self.vector_store.similarity_search(query_text, k=3, filter={"kind": "question"})
                )
            except (OSError, RuntimeError, ValueError, TypeError, KeyError):
                pass

        for matches in candidates:
            for doc in matches or ():
                qid = (doc.metadata or {}).get("question_id")
                if isinstance(qid, str) and qid in guidance:
                    return list(guidance[qid])
        return []

    def get_signals(
        self,
        question_id: str,
        *,
        bank_question_id: str | None = None,
        based_on: str | None = None,
        question_text: str = "",
        competency_id: str = "",
        question_type: str = "technical",
        competency_description: str = "",
        language: str = "vi",
    ) -> list[str]:
        guidance = self._load_guidance()
        keys = (question_id, bank_question_id, based_on)

        # 1. Exact lookup from confidential QuestionGuidance
        for key in keys:
            if key and key in guidance:
                return list(guidance[key])

        # 2. Semantic lookup on public question vector store -> map question_id to private guidance
        query = question_text.strip() or competency_description.strip()
        vec_signals = self._lookup_vector_signals(
            query,
            guidance,
            competency_id=competency_id,
            language=language,
        )
        if vec_signals:
            return vec_signals

        # 3. Deterministic fallback for unbanked/behavioral questions
        if question_type == "behavioral":
            if language == "vi":
                return [
                    "Nêu rõ bối cảnh cụ thể và vai trò/nhiệm vụ của bản thân (Situation & Task)",
                    "Trình bày các bước hành động cụ thể đã trực tiếp thực hiện và lý do lựa chọn (Action)",
                    "Nêu kết quả đo lường được và bài học rút ra sau tình huống (Result)",
                ]
            return [
                "Describe the specific context and your personal responsibility (Situation & Task)",
                "Explain the concrete actions you took and why (Action)",
                "Share measurable results and key takeaways (Result)",
            ]

        desc = competency_description.strip()
        desc_is_vietnamese = bool(_VI_DIACRITIC_RE.search(desc))
        if language == "vi" and desc and not desc_is_vietnamese:
            # Avoid mixing raw English catalog descriptions into Vietnamese expected_signals
            label = competency_id or "năng lực mục tiêu"
            return [
                f"Giải thích đúng khái niệm cốt lõi và nguyên lý của năng lực {label}",
                f"Trình bày cách triển khai thực tế hoặc ví dụ cụ thể cho năng lực {label}",
                "Phân tích trade-off, trường hợp biên hoặc rủi ro thường gặp",
            ]

        desc_parts = _split_expected_answer(desc)
        if len(desc_parts) >= 2:
            return desc_parts

        topic = desc or competency_id or "chủ đề câu hỏi"
        if language == "vi":
            return [
                f"Giải thích đúng khái niệm cốt lõi liên quan đến {topic}",
                f"Trình bày cách triển khai hoặc xử lý thực tế cho {topic}",
                "Phân tích trade-off, trường hợp biên hoặc rủi ro thường gặp",
            ]
        return [
            f"Explain the core concept accurately for {topic}",
            f"Describe concrete implementation or practical steps for {topic}",
            "Discuss trade-offs, edge cases, or failure modes",
        ]
