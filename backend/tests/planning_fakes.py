"""A scripted model that prepares technical interviews."""

from interview_core.contracts import CompetencyProfileDraft, OpeningTranslations
from interview_core.question_writing import _Questions, _Verdicts


def planner_reply(schema, data: dict):
    """What a model answers that does as it is told; None for a call that is not part of the planning."""
    if schema is CompetencyProfileDraft:
        ids = [item["competency_id"] for item in data["framework"]["competencies"]]
        return schema.model_validate({
            "required_competencies": [{"competency_id": key, "weight": 1, "quote": data["job_description"][0]}
                                      for key in ids],
            "evidence_in_cv": [{"competency_id": ids[0], "strength": "strong", "quote": data["cv"][0]}]})
    if schema is OpeningTranslations:
        text = "Câu hỏi đã dịch {}?" if data["config"]["language"] == "vi" else "Translated question {}?"
        return schema.model_validate({"items": [
            {"question_id": row["question_id"], "text": text.format(row["question_id"])} for row in data["questions"]]})
    if schema is _Questions:
        text = "Bạn xử lý việc số {} thế nào?" if data["write_in"] == "Vietnamese" else "How do you handle task {}?"
        return schema.model_validate({"questions": [{
            "slot": slot["slot"], "quote": slot.get("evidence") or slot.get("code") or slot["requirements"][0],
            "question": ("Last time: " if slot["source"] == "told" else "") + text.format(slot["slot"]), "answer_points": ["Names the cause.", "Explains the choice."],
            "topic": f"Topic {slot['slot']}",
        } for slot in data["slots"]]})
    if schema is _Verdicts:
        return schema.model_validate({"questions": [
            {"slot": item["slot"], "problem": "none", "ok": True} for item in data["questions"]]})
    return None
