"""What a candidate tells about their own work, kept so that the next interview can go on from there.

One small call after the grading. A note counts only with the words of an answer behind it, and one that
still carries personal details is dropped."""

from pydantic import BaseModel, Field

from .answers import answers_question, is_dont_know_turn, is_skip_turn
from .llm import Budget
from .memory_guard import sanitize_memory_text
from .privacy import Redactor
from .prompt_guard import wrap_candidate_response
from .prompting import structured
from .quotes import locate_quote
from .telemetry import record_error

MAX_NOTES = 4
MAX_NOTE_CHARS = 240
TIMEOUT_S = 20


class _Note(BaseModel):
    quote: str = Field(description='The words of the answer that say it, copied exactly.')
    text: str = Field(description='The note: one sentence, at most 30 words.')


class _Notes(BaseModel):
    notes: list[_Note]


async def what_was_told(state, known: list[str], settings, dependencies, budget) -> list[tuple[str, str]]:
    """New notes, each with the topic it was told about, from the answers of this interview. Optional: a failure only means that nothing is added."""
    if state.config.kind not in ('technical', 'behavioral'):
        return []  # The others are about a given problem, not about the candidate.
    if budget.remaining < 2 * TIMEOUT_S:
        return []  # The report is graded already and must not be lost to the time limit.
    asked = {question.question_id: question for question in state.questions}
    said = [turn for turn in state.transcript if answers_question(turn) and turn.question_id in asked
            and turn.text.strip() and not is_skip_turn(turn) and not is_dont_know_turn(turn)]
    if not said:
        return []
    try:
        found = await structured(dependencies.model, 'told', {
            'language': state.config.language, 'known': known,
            'answers': [{'question': asked[turn.question_id].text, 'answer': wrap_candidate_response(turn.text)} for turn in said],
        }, _Notes, settings, Budget(max_requests=4, timeout=TIMEOUT_S, request_timeout=8), Redactor(dependencies.privacy))
    except Exception as exc:
        record_error('note_what_was_told', exc)
        return []
    notes: dict[str, str] = {}
    for note in found.notes:
        text, personal = sanitize_memory_text(' '.join(note.text.split()))
        source = next((turn for turn in said if locate_quote(note.quote, turn.text)), None)
        if text and source and not personal and len(text) <= MAX_NOTE_CHARS and text not in (*known, *notes):
            notes[text] = asked[source.question_id].competency_id
    return [(topic, text) for text, topic in notes.items()][:MAX_NOTES]
