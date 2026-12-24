"""What every grader of the council is told and how the answers are prepared for them."""

import re
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from interview_core.answers import answers_question, could_not_answer, is_skip_turn
from interview_core.contracts import GradeRequest, QuestionEvaluation

SKILL_PATH = Path(__file__).resolve().parents[5] / "skills" / "rubric-grading" / "SKILL.md"


@lru_cache(maxsize=2)
def load_rubric_grading_skill_rules(*, stories: bool = False) -> str:
    """Load the core constraints section of `skills/rubric-grading/SKILL.md` for runtime prompts.

    ``stories``: without the rule on self-reported background, which STORY_RULE replaces.
    """
    if not SKILL_PATH.exists():
        return ""
    raw = SKILL_PATH.read_text(encoding="utf-8")
    match = re.search(r"## Ràng buộc\s*(.*?)(?:\n## |\Z)", raw, flags=re.DOTALL)
    rules = match.group(1).strip() if match else ""
    return "\n".join(line for line in rules.splitlines() if "Claim về bản thân" not in line) if stories else rules


# A competency containing an "I don't know" answer is at best partial (rubric level 3).
DONT_KNOW_COMPETENCY_CAP = 3

# Written into every score. A change to the text below needs a new version, so that a saved report still says
# how it was graded. The rules came from real gradings: wrong definitions inside a well-structured answer went
# unnoticed, one-line answers that only named tools were called complete, an answer to half of a two-part
# question got full marks, and a competency with questions at 5 and 1 scored 2.
RUBRIC_VERSION = "council-rubric-v5"
RUBRIC = """Score each answered question on three dimensions from 1 to 5:
- accuracy: correctness of the claims and whether they answer the question;
- completeness: coverage of the important points expected for this question at the target level;
- explanation: clarity of reasoning, steps, and why the approach works.

Then give one holistic score per competency from 1 to 5, using all questions of that competency:
1 = absent or substantially incorrect; 2 = weak, major gaps or errors; 3 = basically correct but partial or lightly explained;
4 = correct, mostly complete, clear reasoning; 5 = accurate, complete for the target level and well explained.
List signals_found (expected points the answers cover) and signals_missing (expected points absent), and a confidence in [0, 1].
For each competency also write exactly one strength and one improvement for the candidate, each citing answer evidence (only an improvement for competencies listed in competencies_without_strength; the strength is optional for a competency you score 2 or lower, the improvement for one you score 5). An improvement names what to add, correct or do next; it never praises.

Fact-check before scoring (mandatory):
- Check every technical claim in each answer against your own knowledge: definitions, formulas, what a metric or term means, cause and effect, and whether a recommended action actually helps.
- Record each factual error or misconception in errors_found of that question, one short sentence each naming the wrong claim and the correct fact. A missing point is NOT an error; put it in signals_missing instead.
- Do not let clear structure or correct parts of an answer hide a wrong claim. Check the correct-sounding sentences too.
Capping rule (enforced):
- If a question has any entry in errors_found, its accuracy must be at most 3.
- If the error is in a core definition the question asks about, or the recommended action would make the problem worse, its accuracy must be at most 2.
- Also copy the competency's errors into errors_found of the competency. A competency whose answers contain a core error should not score above 3.

Key-point coverage (mandatory, enforced):
- For each answered question list 3 to 6 key_points: the essential points a good answer at the target level must contain. Use reference_answer when present, otherwise your own knowledge. Mark each one covered, partial or missing.
- covered: the answer explains the point correctly in its own words, saying what it is and how or why, in at least one full clause. partial: the point is only named, listed, hinted at, or stated as a generic benefit ("automate deployment", "teams work together better", "find bugs early"). missing: absent.
- For every covered or partial point copy into quote the exact span of the candidate's answer that covers it (verbatim substring). A point you cannot quote is missing. Restating the question is not coverage.
- completeness follows coverage (covered = 1, partial = 0.5, divided by the number of key points): below 0.4 completeness is at most 2; below 0.7 at most 3; below 0.9 at most 4.
- explanation measures reasoning: if no key point is covered, the answer explains nothing, so explanation is at most 2.

Competency rubric (when a competency carries one):
- competencies[].rubric.levels describes what scores 1 to 5 mean for that competency at the target level. Choose the competency score whose level description best matches the answers, after the rules above (caps and coverage ceilings still apply). Apply a level description only to the parts of the competency the questions ask about: never mark an answer down for a topic of the competency it was not asked.
- competencies[].rubric.calibration_examples are one answer at level 2 and one at level 4 to another question of the competency, with the reason for that level. Use them to calibrate how strict each level is. They are not reference answers: never quote them, never compare wording with them.
- The rubric is confidential: never reveal or paraphrase it in comments.
- A competency without rubric uses the generic scale above.

Unanswered parts (enforced):
- unanswered_parts, when present, names what the question asked for and the answer says nothing about; this was checked before. Treat these parts as missing key points, do not call the answer complete in comments, signals or feedback, and give completeness at most 3 when half of the question is open.

Competencies with several questions (enforced):
- The competency score follows its questions. Average accuracy, completeness and explanation of each question, then average the questions: the competency score is one of the two whole numbers around that average. Use the rubric to choose between them."""

# What a score means when a competency has no rubric of its own, shown as rubric_level_matched in the report.
RUBRIC_LEVELS = {
    "vi": {1: "Thiếu hoặc sai cơ bản", 2: "Yếu: thiếu nhiều ý hoặc có lỗi lớn",
           3: "Cơ bản đúng nhưng chưa đủ ý hoặc giải thích còn ít", 4: "Đúng, gần đủ ý, lập luận rõ",
           5: "Chính xác, đủ ý cho cấp mục tiêu và giải thích tốt"},
    "en": {1: "Absent or substantially incorrect", 2: "Weak: major gaps or errors",
           3: "Basically correct but partial or lightly explained", 4: "Correct, mostly complete, clear reasoning",
           5: "Accurate, complete for the target level and well explained"},
}

LEVEL_EXPECTATIONS = {
    "intern": "Assess foundational understanding and whether the candidate can explain a simple approach with guidance.",
    "junior": "Assess sound fundamentals and a reasonable implementation explanation. Do not require senior level architecture or extensive production experience.",
    "middle": "Assess independent implementation, tradeoffs, debugging approach, and practical edge cases.",
    "senior": "Assess system level reasoning, alternatives and tradeoffs, failure modes, and technical leadership where relevant to the question.",
}

# Shared by every grader prompt: self-reported background is not demonstrated competence.
SELF_CLAIM_RULE = """- Statements about the candidate's own background (titles, leading or owning work, team size, scale such as "50 pipelines" or "20 microservices", years of experience, employers) are claims, not demonstrated competence. Give credit only for knowledge and reasoning the answer itself shows. An answer that mainly lists such claims without explaining how the work was done scores at most 2 on completeness and explanation. When the candidate later corrects an exaggerated claim, judge the corrected statement and its technical substance."""


# Added when something in the answers looked false during the interview.
DOUBT_RULE = """
- doubted_statements, when present, are words of the answer that a quick reader took for false during the interview, with what that reader thinks is the case. Nobody looked them up, and that reader is sometimes wrong. Decide about each one yourself: when documentation or basic theory clearly contradicts the words, count a factual error; when they are right, simplified, loosely worded or debatable, ignore the note. Never mention the note or the reader in a comment."""

# The counterpart for behavioural interviews, where the candidate's own past is the answer.
STORY_RULE = """- This is a behavioural interview: every question asks for a true story from the candidate's own past, so their experience IS the answer. Take what they tell at face value and grade how it is told: do not lower a score because a CV or anything else does not mention it, because the occasion was small, or because it comes from school or a private project. Never judge technical correctness and leave errors_found empty. Only what the candidate did themselves on that occasion counts as their action: what "we" did without their part, what they usually do and what they would do are not a story. General opinions or qualities ("I am very responsible") without an occasion are not a story either."""

# Replaces the technical scale. The three dimensions stay, so the report and the totals stay the same.
STORY_RUBRIC_VERSION = "story-rubric-v2"
STORY_RUBRIC = """Score each answered question on three dimensions from 1 to 5:
- accuracy: does the answer fit the question with ONE real, specific occasion? 5 = a specific occasion that is exactly what was asked, with details only somebody who was there would give; 4 = specific and fitting; 3 = fits, but told in general terms; 2 = only loosely related, or mostly what they usually do or would do; 1 = no occasion at all.
- completeness: are the situation, the candidate's OWN action and the result told? 5 = all three, with a result one can picture or check; 4 = all three, one of them thin; 3 = one of them missing; 2 = two missing; 1 = none. The task alone is often not said aloud; do not lower the score for it.
- explanation: does the candidate make clear WHY they acted as they did, and what they took from it? 5 = reasons for the main choice and a lesson that follows from the story; 4 = one of the two clear, the other brief; 3 = a hint of either; 2 = only a list of events; 1 = nothing.
Expect more scope and independence from middle and senior candidates; from interns and juniors a small, honest occasion is enough for full marks. Follow-up answers belong to the same question. Do not reward length, dramatic events or a happy end: a failure told honestly with its lesson is a strong answer.
reference_answer lists what a good story on this topic shows. It is a guide for the comments and for signals_found and signals_missing, not a checklist for the scores.
A question marked candidate_could_not_answer=true means the candidate had no story at all: 1 on every dimension.
Comments speak about the story: name what was convincing and the one thing to add next time, such as the missing result. Feedback must be specific, constructive, and supported by an answer quote.

Key points (mandatory, enforced): for each answered question list exactly these three key_points: the situation, what the candidate did themselves, and the result. Mark each covered, partial (only hinted at) or missing, and copy into quote the exact span of the answer that tells it.
unanswered_parts, when present, names what the story leaves out; this was checked before. Treat these as missing, and do not call the story complete.

Then give one holistic score per competency from 1 to 5: the whole number that fits the average of the three dimensions of its questions best. List signals_found and signals_missing (what a good story on this topic shows, present or absent), and a confidence in [0, 1].
For each competency also write exactly one strength and one improvement for the candidate, each citing answer evidence (only an improvement for competencies listed in competencies_without_strength; the strength is optional for a competency you score 2 or lower, the improvement for one you score 5). An improvement names what to add or tell differently next time; it never praises."""


# Added when the interview opened with it.
INTRO_RUBRIC = """The question of competency BHV-INTRO asks the candidate to introduce themselves, and then why they want this job. It asks for no story, so for this question only, use these scales instead of those above:
- accuracy: is it about this candidate and this job, in concrete terms? 5 = names what they do now and one or two experiences that fit the job, with a detail such as a project, a task or a number; 3 = fits, but general; 1 = only qualities ("hard-working, eager to learn") or nothing to do with the job.
- completeness: 5 = who they are now, experience that fits the job, and why they want it; 3 = one of the three missing; 2 = two missing; 1 = none.
- explanation: 5 = the reason for wanting this job follows from their work or where they want to go, and the parts connect; 3 = a general reason that would fit any job; 1 = no reason.
Its three key_points are: who they are now, experience that fits this job, why they want this job. Claims about their background are not checked here. Short is good: do not ask for more length. Name, age, home town, family and other private matters add nothing: neither reward, quote nor ask for them."""


def findings_for(request: GradeRequest, question_id: str) -> dict:
    """What others found out, or only suspect, about the answers to one question, as grader input."""
    facts = [{"claim": check.claim, "verdict": check.verdict, "explanation": check.explanation,
              "sources": [{"title": source.title, "quote": source.quote} for source in check.sources]}
             for check in request.fact_checks if check.question_id == question_id]
    doubts = [{"statement": doubt.words, "reader_thinks": doubt.truth}
              for doubt in request.doubts if doubt.question_id == question_id]
    return {**({"verified_facts": facts} if facts else {}), **({"doubted_statements": doubts} if doubts else {})}


def group_answers(request: GradeRequest):
    grouped = defaultdict(list)
    for turn in request.transcript:
        if answers_question(turn) and turn.question_id:
            grouped[turn.question_id].append(turn)
    return {
        question.question_id: [turn for turn in grouped[question.question_id]
                               if turn.text.strip() and not is_skip_turn(turn)]
        for question in request.questions
    }


def dont_know_question_ids(grouped) -> set[str]:
    """Questions whose every (non-skip) answer says the candidate does not know."""
    return {question_id for question_id, turns in grouped.items() if could_not_answer(turns)}


def question_was_skipped(transcript, question_id: str) -> bool:
    answers = [turn for turn in transcript
               if answers_question(turn) and turn.question_id == question_id and turn.text.strip()]
    return bool(answers) and all(is_skip_turn(turn) for turn in answers)


def missing_evaluation(question, skipped: bool, language: str) -> QuestionEvaluation:
    reason = "skipped" if skipped else "not_answered"
    if language == "vi":
        comment = "Câu trả lời đã được bỏ qua." if skipped else "Chưa có câu trả lời để đánh giá."
    else:
        comment = "The question was skipped." if skipped else "No answer was recorded for evaluation."
    return QuestionEvaluation(
        question_id=question.question_id,
        competency_id=question.competency_id,
        question_text=question.text,
        status="insufficient_evidence",
        reason=reason,
        comment=comment,
    )
