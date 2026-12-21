"""The candidate's own note for the next interview: kept apart from the AI's plan, never rewritten by it."""

from interview_core.contracts import CandidateMemory, MemorySessionRecord
from interview_core.memory_guard import merge_session_into_memory, sanitize_memory


def memory(note="Ask me more about transactions."):
    return CandidateMemory(candidate_id="c", target_role="Backend Engineer", improvement_plan="AI plan",
                           candidate_note=note, updated_at="2026-12-01T00:00:00Z", expires_at="2027-03-01T00:00:00Z")


def after(existing, role="Backend Engineer"):
    session = MemorySessionRecord(session_id="s", date="2026-12-21T00:00:00Z", role=role, scores={"DB": 2})
    return merge_session_into_memory(existing, candidate_id="c", session=session,
                                     improvement_plan_text="New AI plan", now_ts=1_800_000_000)


def test_an_interview_rewrites_the_plan_but_not_the_note():
    merged = after(memory())
    assert (merged.improvement_plan, merged.candidate_note) == ("New AI plan", "Ask me more about transactions.")


def test_the_note_belongs_to_its_role():
    assert after(memory(), role="Data Engineer").candidate_note == ""


def test_personal_details_in_the_note_are_removed():
    cleaned, categories = sanitize_memory(memory("Call me on 0912345678 about indexes."))
    assert "0912345678" not in cleaned.candidate_note and categories
