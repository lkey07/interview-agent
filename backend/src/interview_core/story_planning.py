"""Preparing a behavioural interview: which topics to ask about, and in whose words.

The application chooses the topics and asks its own questions; the model only reads the documents. It
matches the job description's soft-skill lines to topics and writes questions about activities in the CV.
Both are improvements: when a call fails or its output does not hold, the interview uses more of our own
questions, so there is always one to give.
"""

import asyncio
import hashlib
from collections.abc import Collection

from pydantic import BaseModel, Field

from .contracts import (
    CompetencyProfile,
    OtherRequirement,
    Question,
    Requirement,
    Scenario,
    Section,
    SourceRef,
)
from .errors import CoreError
from .memory_guard import WEAK_SCORE_THRESHOLD
from .prompting import structured
from .sources import clean_other_requirements, locate, question_problem
from .story_topics import INTRO, STORY_TOPICS, TOPIC_BY_ID, StoryTopic
from .telemetry import record_error

# A story with its follow-ups takes longer than a technical answer.
MINUTES_PER_STORY = 6


class RequirementLine(BaseModel):
    quote: str = Field(min_length=1, description='The requirement, copied literally from a job description passage.')
    topic_id: str | None = Field(description='The topic this requirement belongs to; null for any other requirement.')


class RequirementLines(BaseModel):
    lines: list[RequirementLine]


class _CvQuestion(BaseModel):
    topic_id: str
    cv_quote: str = Field(min_length=1, description='The words of the CV that name the activity, copied literally.')
    question: str = Field(min_length=1)


class _CvQuestions(BaseModel):
    questions: list[_CvQuestion]


def requirement_profile(lines: list[RequirementLine], jd_chunks, known: set[str], config) -> CompetencyProfile:
    """The job description split into the topics of the interview and all its other requirements."""
    required: dict[str, Requirement] = {}
    others = []
    for line in lines:
        topic_id = line.topic_id if line.topic_id in known else None
        ref = locate(line.quote, jd_chunks) if topic_id and topic_id not in required else None
        if ref:
            required[topic_id] = Requirement(competency_id=topic_id, weight=1, source_ref=ref)
        else:
            others.append(OtherRequirement(quote=line.quote, competency_id=topic_id))
    profile = CompetencyProfile(role=config.role, target_level=config.level,
                                required_competencies=list(required.values()), other_requirements=others)
    profile.other_requirements = clean_other_requirements(profile, jd_chunks)
    return profile


def choose_topics(topics: list[StoryTopic], count: int, *, required: set[str], weak: set[str],
                  scores: dict[str, int]) -> list[StoryTopic]:
    """What to ask about: what is weak, then what the job wants and nobody has seen yet, then anything new."""
    def rank(topic: StoryTopic) -> int:
        key = topic.topic_id
        proven = scores.get(key, 0) > WEAK_SCORE_THRESHOLD
        return 0 if key in weak else (3 if proven else 1) if key in required else (4 if proven else 2)
    return sorted(topics, key=rank)[:count]


def story_questions(chosen: list[StoryTopic], personal: dict[str, tuple[str, SourceRef]], *, language: str,
                    seed: str, earlier: Collection[str] = ()) -> list[Question]:
    """One question per topic. The first is one of our own to warm up; then every other comes from the CV."""
    questions = []
    from_cv = 0
    for index, topic in enumerate(chosen):
        found = personal.get(topic.topic_id) if index and from_cv < (index + 1) // 2 else None
        if found:
            from_cv += 1
            text, refs = found[0], [found[1]]
        else:
            own = [text for text in topic.questions[language] if text not in earlier] or topic.questions[language]
            # Different sessions get different questions, the same session always the same one.
            pick = int(hashlib.sha256(f'{seed}/{topic.topic_id}'.encode()).hexdigest(), 16) % len(own)
            text, refs = own[pick], []
        questions.append(Question(question_id=f'STORY-{index + 1}', competency_id=topic.topic_id,
                                  type='situational' if topic is INTRO else 'behavioral',
                                  source='generated', source_refs=refs, text=text))
    return questions


async def plan_stories(state, bundle, memory, budget, settings, dependencies, redactor, earlier) -> list[str]:
    """Fill the profile and scenario of a behavioural session; returns the warnings."""
    config = state.config
    language = config.language
    asked = [question.text for question in earlier]
    topics = [topic for topic in STORY_TOPICS if config.level in topic.levels]
    chunks = {kind: [c for d in bundle.documents if d.source.kind == kind for c in d.chunks] for kind in ('cv', 'jd')}
    passages = {kind: [chunk.text for chunk in found] for kind, found in chunks.items()}
    note = memory.candidate_note if memory is not None and (
        memory.target_role.strip().casefold() == config.role.strip().casefold()) else ''
    about = [{'topic_id': topic.topic_id, 'title': topic.titles[language], 'covers': topic.covers} for topic in topics]

    async def ask(phase, data, schema):
        try:
            return await structured(dependencies.model, phase, data, schema, settings, budget, redactor)
        except CoreError as exc:
            if exc.code == 'DEADLINE_EXCEEDED':
                raise
            record_error(phase, exc)
            return None

    requirements, written = await asyncio.gather(
        ask('story_requirements', {'topics': about, 'job_description': passages['jd']}, RequirementLines),
        ask('story_questions', {
            'language': language, 'role': config.role, 'level': config.level, 'cv': passages['cv'],
            'topics': [{**item, 'general_questions': TOPIC_BY_ID[item['topic_id']].questions[language]} for item in about],
            **({'candidate_note': note} if note else {}), **({'already_asked': asked} if asked else {}),
            **({'told_before': [note.text for note in memory.told]} if memory is not None and memory.told else {}),
        }, _CvQuestions))

    state.profile = requirement_profile(requirements.lines if requirements else [], chunks['jd'],
                                        {topic.topic_id for topic in topics}, config)
    personal: dict[str, tuple[str, SourceRef]] = {}
    for item in written.questions if written else []:
        ref = locate(item.cv_quote, chunks['cv'])
        text = item.question.strip()
        if ref and not question_problem(text, language, quote=item.cv_quote):
            personal.setdefault(item.topic_id, (text, ref))

    scores = {key: score for session in (memory.sessions if memory else []) for key, score in session.scores.items()}
    weak = set(memory.weak_competencies) if memory else set()
    count = max(1, min(len(topics), config.duration_min // MINUTES_PER_STORY))
    opening = [INTRO] if count > 1 else []
    chosen = opening + choose_topics(topics, count - len(opening), weak=weak, scores=scores, required={
        item.competency_id for item in state.profile.required_competencies})
    questions = story_questions(chosen, personal, language=language, seed=state.session_id, earlier=asked)
    state.scenario = Scenario(role=config.role, level=config.level, duration_min=config.duration_min, sections=[
        Section(competency_id=topic.topic_id, title=topic.titles[language],
                time_budget_min=config.duration_min / len(chosen), questions=[question])
        for topic, question in zip(chosen, questions, strict=True)])
    state.scenario_topics = {topic.topic_id: topic.titles[language] for topic in (*opening, *topics)}
    state.memory_weak_competencies = [topic.topic_id for topic in chosen if topic.topic_id in weak]
    # Without the job description's lines the readiness map cannot show them after this interview.
    return [] if requirements else ['JOB_REQUIREMENTS_UNREAD']
