from datetime import date
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic.json_schema import SkipJsonSchema


class Contract(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class Principal(Contract):
    owner_id: str = Field(min_length=1)
    role: Literal['member', 'admin'] = 'member'


class CallContext(Contract):
    owner_id: str
    session_id: str
    run_id: str
    operation_id: str
    # Client-chosen id of the turn being processed; lets trace readers find a turn's events.
    turn_id: str | None = None


# 'readme': the README of a GitHub repository linked in the CV, at a pinned commit. It is the
# candidate's own description of that project, so planning treats it as part of the CV side.
# 'code': passages of such a repository that the investigator agent chose (interview_core.investigation).
SourceKind = Literal['cv', 'jd', 'readme', 'code']


class SourceVersion(Contract):
    source_id: str = Field(min_length=1)
    version: str = Field(min_length=1)
    kind: SourceKind


class SourceScope(Contract):
    sources: list[SourceVersion]


class SourceRef(Contract):
    source_id: str = Field(min_length=1)
    version: str = Field(min_length=1)
    chunk_id: str = Field(min_length=1)
    quote: str = Field(min_length=1)


class EvidenceChunk(Contract):
    # Code keeps the indentation of its first line.
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=False)

    ref: SourceRef
    text: str = Field(min_length=1)
    # Where the chunk sits (e.g. repository and README section). Context only: quotes must come
    # from text, so a citation never copies the label.
    label: str | None = None
    # A link to the exact passage (README lines at a pinned commit), shown with the citation.
    url: str | None = None

    def prompt_dump(self) -> dict:
        """The chunk as a model sees it: no link, and no empty label."""
        return self.model_dump(exclude_none=True, exclude={'url'})

    @model_validator(mode='after')
    def quote_exists(self):
        if self.ref.quote not in self.text:
            raise ValueError('quote absent from chunk')
        return self


class SourceDocument(Contract):
    source: SourceVersion
    chunks: list[EvidenceChunk]
    complete: bool
    redacted: bool
    redacted_fields: list[str] = Field(default_factory=list)
    injection_detected: bool = False


class SourceBundle(Contract):
    documents: list[SourceDocument]


class ReferencePassage(Contract):
    """A passage of official documentation."""
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=False)

    source: str
    title: str
    url: str
    text: str


class CodeFinding(Contract):
    """A passage of the candidate's repository the investigator found worth asking about."""
    repository: str
    path: str
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)
    competency_id: str
    observation: str = Field(min_length=1, max_length=600)
    question_angle: str = Field(min_length=1, max_length=400)


class ReadmeSelection(Contract):
    """README chunks chosen for one session; empty when the CV links no usable repository."""
    documents: list[SourceDocument] = Field(default_factory=list)


Level =Literal['intern', 'junior', 'middle', 'senior']
QuestionType = Literal['technical', 'behavioral', 'situational']
# What a whole session is about: the skills of the job, stories of the candidate's own past
# (interview_core.story_topics), solving a problem in code while talking (interview_core.live_code), or designing
# a system (interview_core.design). Their scores mean different things and are never averaged together.
SessionKind = Literal['technical', 'behavioral', 'live_code', 'system_design']


class CompetencyDefinition(Contract):
    competency_id: str
    level: Level
    description: str
    title: str | None = None
    titles: dict[Literal['vi', 'en'], str] = Field(default_factory=dict)

    def name(self, language: str) -> str:
        """What the candidate reads, in the language of the interview."""
        return self.titles.get(language) or self.title or self.description


class CompetencyFramework(Contract):
    version: str
    competencies: list[CompetencyDefinition]


class BankQuestion(Contract):
    question_id: str
    competency_id: str
    level: Level
    type: QuestionType = 'technical'
    language: Literal['vi', 'en']
    text: str
    bank_version: str


class Requirement(Contract):
    competency_id: str
    weight: float = Field(gt=0)
    source_ref: SourceRef


class ProfileEvidence(Contract):
    # None: work that has nothing to do with the required competencies.
    competency_id: str | None
    source_ref: SourceRef
    strength: Literal['weak', 'strong'] = 'weak'


class OtherRequirement(Contract):
    quote: str = Field(description='The requirement, copied literally from the JD.')
    competency_id: str | None = Field(default=None, description=(
        'The required competency whose description clearly covers this requirement, otherwise null.'
    ))
    importance: Literal['core', 'plus', 'none'] = Field(default='none', description=(
        'core: technical knowledge or skill that the main work of the job needs; plus: technical, but preferred, '
        'minor or only an example; none: nothing a technical question can test.'
    ))


class CompetencyProfile(Contract):
    role: str
    target_level: Level
    # Empty only in a behavioural session whose job description names no soft skill.
    required_competencies: list[Requirement]
    # The other skill and knowledge requirements of the job description.
    other_requirements: list[OtherRequirement] = Field(default_factory=list)
    evidence_in_cv: list[ProfileEvidence] = Field(default_factory=list)
    # Only in sessions prepared before 24 December 2026; nothing ever used them.
    gaps_to_probe: list[str] = Field(default_factory=list)
    red_flags: list[str] = Field(default_factory=list)
    red_flag_refs: list[list[SourceRef]] = Field(default_factory=list)
    # Set by the system from the CV screening done at ingestion, never by the model.
    redacted_fields: list[str] = Field(default_factory=list)
    injection_detected: bool = False


class RequirementDraft(Contract):
    competency_id: str
    weight: float = Field(gt=0)
    quote: str = Field(min_length=1, description='The words that ask for it, copied literally from the JD.')


class EvidenceDraft(Contract):
    # The quote comes first, so that the model goes by the lines of the CV and not by the competencies.
    quote: str = Field(min_length=1, description='What the candidate did, copied literally from one line of the CV.')
    competency_id: str | None = Field(description='The required competency this comes closest to, otherwise null.')
    strength: Literal['weak', 'strong']


class CompetencyProfileDraft(Contract):
    """What a model reads out of the documents; the application finds the quotes and adds the rest."""
    required_competencies: list[RequirementDraft] = Field(min_length=1)
    other_requirements: list[OtherRequirement] = Field(default_factory=list, description=(
        'Every skill or knowledge requirement of the JD that required_competencies does not quote.'
    ))
    evidence_in_cv: list[EvidenceDraft] = Field(default_factory=list)


class Question(Contract):
    question_id: str
    competency_id: str
    type: QuestionType = 'technical'
    # The question_id of the bank question whose words these are; 'generated' for any other wording.
    source: str
    # A generated question that is a translation of this bank question, or tests the same thing.
    based_on: str | None = None
    source_refs: list[SourceRef] = Field(default_factory=list)
    text: str = Field(min_length=1, max_length=2000)
    # focus_id of the coach's weak point this question checks again.
    recheck: str | None = None

    @property
    def bank_question_id(self) -> str | None:
        """The bank question this one is or is built on, if any."""
        return self.based_on if self.source == 'generated' else self.source

    @property
    def personalized(self) -> bool:
        """Written for this CV and job, with the passage it is about; otherwise asked as the bank wrote it."""
        return bool(self.source_refs)


class Section(Contract):
    competency_id: str
    title: str | None = None
    time_budget_min: float = Field(gt=0)
    questions: list[Question] = Field(min_length=1)


class Scenario(Contract):
    role: str
    level: Level
    duration_min: int
    sections: list[Section] = Field(min_length=1)
    version: str = '1'
    # 'bank_first' in sessions prepared before 24 December 2026: bank questions asked as written came first,
    # then the personalized ones.
    question_order: Literal['by_section', 'bank_first'] = 'by_section'

    @property
    def questions(self):
        ordered = [q for section in self.sections for q in section.questions]
        if self.question_order == 'bank_first':
            return [q for q in ordered if not q.personalized] + [q for q in ordered if q.personalized]
        return ordered


class OpeningTranslation(Contract):
    question_id: str
    text: str = Field(min_length=1, max_length=2000)


class OpeningTranslations(Contract):
    """Bank questions chosen to open the interview, translated into the session language."""
    items: list[OpeningTranslation]


class SessionConfig(Contract):
    cv_id: str = Field(min_length=1, max_length=200)
    jd_id: str = Field(min_length=1, max_length=200)
    role: str = Field(min_length=1, max_length=100)
    level: Level
    language: Literal['vi', 'en'] = 'vi'
    duration_min: int = Field(default=20, ge=5, le=60)
    # Accepted for older clients; the prepared scenario determines its own count.
    question_count: int | None = Field(default=None, ge=1, le=12)
    consent_ref: str = Field(min_length=1, max_length=200)
    # 'practice' offers hints (each costs a little of that question's score) and taking back the last answer.
    mode: Literal['exam', 'practice'] = 'exam'
    kind: SessionKind = 'technical'


class Turn(Contract):
    turn_id: str
    role: Literal['user', 'assistant']
    question_id: str
    text: str
    # How a user turn relates to its question. clarification_request asks what the question
    # means (not graded); skip asks to move on without answering (not graded); dont_know admits
    # the candidate cannot answer (graded as the lowest score). Older turns only carry 'answer',
    # so readers also apply the text detectors in interview_core.answers.
    # 'thinking': said while writing code in a live-coding interview, not to the interviewer.
    kind: Literal['answer', 'clarification_request', 'skip', 'dont_know', 'thinking'] = 'answer'
    # 'voice': the candidate spoke and the browser transcribed it (the text may carry
    # recognition errors). Assistant turns and older turns are 'text'.
    input_mode: Literal['text', 'voice'] = 'text'


class Hint(Contract):
    """A hint given in practice mode for the question being answered."""
    question_id: str
    text: str
    created_at: float


class SpeechTiming(Contract):
    """How a spoken answer went, measured by the browser from the loudness of the microphone."""
    # From the first word to the last, short pauses included.
    talk_ms: int = Field(ge=0, le=3_600_000)
    # Silence between the start of listening and the first word.
    wait_ms: int = Field(ge=0, le=3_600_000)
    # Silences of 2 s or more between words.
    pauses_ms: list[Annotated[int, Field(ge=0, le=3_600_000)]] = Field(default_factory=list, max_length=500)


class TurnInput(Contract):
    answer: str = Field(max_length=12000)
    client_turn_id: str = Field(min_length=1, max_length=128)
    answer_to_question_id: str = Field(min_length=1, max_length=200)
    expected_revision: int = Field(ge=0)
    input_mode: Literal['text', 'voice'] = 'text'
    timing: SpeechTiming | None = None


class ControlInput(Contract):
    expected_revision: int = Field(ge=0)


LiveStep = Literal['clarify', 'approach', 'code', 'test', 'follow_up']
MAX_CODE_CHARS = 20_000


class LiveInput(Contract):
    """What happens in a live-coding interview. Speech and typing go on at the same time, so there is no
    expected revision: every event says something new and is handled in the order it arrives."""
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=False)

    # say: the candidate spoke; done: finished the code; hint: asks for one (practice); idle: neither typed nor
    # spoke for a while; silent: types without a word; time: the time for writing the code, or for the whole
    # interview, is over; save: only keeps the code, before a break or an early end.
    event: Literal['say', 'done', 'hint', 'idle', 'silent', 'time', 'save']
    text: str = Field(default='', max_length=12000)
    # The problem on the screen when it happened: its code must not end up in the next one.
    problem_id: str = Field(min_length=1, max_length=200)
    code: str = Field(max_length=MAX_CODE_CHARS)
    client_turn_id: str = Field(min_length=1, max_length=128)
    # Pressed "Ask" before speaking, or answers a question of the interviewer: always answered, also while
    # writing code.
    asked: bool = False


class LiveRunInput(Contract):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=False)

    problem_id: str = Field(min_length=1, max_length=200)
    code: str = Field(min_length=1, max_length=MAX_CODE_CHARS)


class LiveTests(Contract):
    """The hidden tests a program passed: [passed, all] for each group."""
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=False)

    code: str
    groups: dict[str, tuple[int, int]]

    @property
    def passed(self) -> int:
        return sum(passed for passed, _ in self.groups.values())

    @property
    def total(self) -> int:
        return sum(total for _, total in self.groups.values())


class LiveTask(Contract):
    """One problem of a live-coding interview and how far the candidate got."""
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=False)

    problem_id: str
    step: LiveStep = 'clarify'
    seconds: dict[LiveStep, float] = Field(default_factory=dict)
    code: str = ''
    # Facts the statement leaves out: those the candidate asked for, and those told unasked before the coding.
    facts_asked: list[str] = Field(default_factory=list)
    facts_told: list[str] = Field(default_factory=list)
    # The best way of solving it that the candidate described.
    approach: Literal['none', 'other', 'simple', 'good'] = 'none'
    cost: Literal['unknown', 'wrong', 'right'] = 'unknown'
    # What the interviewer already asked for, so that it asks once: 'explain', 'faster', 'cost', 'cost_again',
    # 'stuck', 'example', 'run'.
    prompts: list[str] = Field(default_factory=list)
    # Hints about the approach, each telling more than the last, and help with the code itself.
    hint_level: int = Field(default=0, ge=0, le=3)
    code_hints: int = 0
    edges_named: list[str] = Field(default_factory=list)
    edges_asked: list[str] = Field(default_factory=list)
    follow_ups: list[str] = Field(default_factory=list)
    runs: int = 0
    judge_job: str | None = None
    judge_code: str = ''
    tests: LiveTests | None = None


class LiveState(Contract):
    tasks: list[LiveTask]
    index: int = 0
    # When the seconds of the steps were last added up, on the clock of the interview.
    counted_seconds: float = 0
    nudges: int = 0
    # The last run of the candidate's own code.
    output: str | None = None

    @property
    def task(self) -> LiveTask:
        return self.tasks[self.index]


class LiveView(Contract):
    """What the candidate may see of the problem they work on."""
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=False)

    number: int
    total: int
    problem_id: str
    title: str
    statement: str
    example: str
    result: str
    starter: str
    code: str
    step: LiveStep
    # Answers to what the statement leaves out, once the candidate heard them.
    facts: list[str] = Field(default_factory=list)
    hints: list[str] = Field(default_factory=list)
    # Seconds until the interviewer wants the code to be finished; None when it is not being written.
    code_seconds_left: float | None = None
    output: str | None = None


DesignStep = Literal['requirements', 'design', 'deep', 'change']
DesignPartKind = Literal['client', 'service', 'database', 'cache', 'queue', 'storage', 'external', 'other']


class DesignPart(Contract):
    """A part of the system the candidate described, as they named it."""
    name: str = Field(min_length=1)
    kind: DesignPartKind


class DesignLink(Contract):
    source: str
    target: str
    label: str = ''


class DesignState(Contract):
    """A system design interview and how far the candidate got."""
    problem_id: str
    step: DesignStep = 'requirements'
    seconds: dict[DesignStep, float] = Field(default_factory=dict)
    # When the seconds of the steps were last added up, on the clock of the interview.
    counted_seconds: float = 0
    # What the statement leaves out: asked for by the candidate, or told before the design started.
    facts_asked: list[str] = Field(default_factory=list)
    facts_told: list[str] = Field(default_factory=list)
    # Ids of the needs and points (interview_core.design_problems) that the candidate's words settled, and of the
    # needs and topics the interviewer had to ask about.
    settled: list[str] = Field(default_factory=list)
    needs_asked: list[str] = Field(default_factory=list)
    deeps_asked: list[str] = Field(default_factory=list)
    changes_asked: int = 0
    # What the interviewer says only once.
    prompts: list[str] = Field(default_factory=list)
    parts: list[DesignPart] = Field(default_factory=list)
    links: list[DesignLink] = Field(default_factory=list)


class DesignView(Contract):
    """What the candidate may see of the problem and of their own design."""
    title: str
    statement: str
    step: DesignStep
    facts: list[str] = Field(default_factory=list)
    parts: list[DesignPart] = Field(default_factory=list)
    links: list[DesignLink] = Field(default_factory=list)


class RetryInput(Contract):
    """A new answer to one question of a finished interview, for practice."""
    question_id: str = Field(min_length=1, max_length=200)
    answer: str = Field(min_length=1, max_length=12000)
    input_mode: Literal['text', 'voice'] = 'text'
    timing: SpeechTiming | None = None
    expected_revision: int = Field(ge=0)


class StartInput(ControlInput):
    scenario_digest: str | None = Field(default=None, pattern=r'^[0-9a-f]{64}$')


class AnswerAssessment(Contract):
    """The interviewer's working belief about one competency. Never shown to candidate or graders."""
    level: Literal['weak', 'partial', 'strong']
    confidence: Literal['low', 'medium', 'high']
    evidence: str = Field(description='One short sentence: what the candidate showed.')
    open_doubt: str | None = Field(default=None, description='What is still unproven, if anything.')


class PlanChange(Contract):
    """One change the interviewer made to the approved question plan."""
    after_question_id: str
    kind: Literal['add', 'drop', 'move']
    question_text: str
    reason: str


class TurnDecision(Contract):
    # First, because the model writes the fields in this order: it has to judge the answer before it acts.
    assessment: AnswerAssessment | None = Field(default=None, description=(
        'Your updated belief about the current competency after the latest answer. Write it before the action.'))
    action: Literal['follow_up', 'next_question', 'next_section', 'clarify', 'end']
    reason: str = Field(min_length=1, max_length=500)
    utterance: str = Field(max_length=3000, description=(
        'What the candidate hears. Leave it empty for next_question and next_section: the application asks the '
        'planned question in its own words.'))
    # Set by the application from the scenario (the next question, or the current one for follow_up and clarify),
    # so the model is not asked for them.
    question_id: SkipJsonSchema[str | None] = None
    competency_id: SkipJsonSchema[str | None] = None
    referenced_answer_span: str | None = None
    # The model's reading of the latest candidate message; the application accepts dont_know
    # or skip only when the text also carries an admission or skip phrase.
    answer_kind: Literal['answer', 'dont_know', 'skip'] = 'answer'

    @model_validator(mode='before')
    @classmethod
    def _forgive_small_slips(cls, data):
        """Small models write fields of the decision, such as the copied span, inside the assessment, add fields
        that nobody asked for, and leave out the words of an action that the application words itself. None of
        this is worth another call. Older sessions also carry the sources a decision once cited."""
        if not isinstance(data, dict):
            return data
        stray = {}
        if isinstance(belief := data.get('assessment'), dict):
            stray = {key: value for key, value in belief.items() if key not in AnswerAssessment.model_fields}
            data = {**data, 'assessment': {key: value for key, value in belief.items() if key not in stray}}
        return {'utterance': '', **{key: value for key, value in {**stray, **data}.items() if key in cls.model_fields}}

    @model_validator(mode='after')
    def _spoken_actions_have_words(self):
        if not self.utterance and not self.action.startswith('next_'):
            raise ValueError(f'utterance is required for {self.action}')
        return self


class Evidence(Contract):
    turn_id: str
    quote: str = Field(min_length=1)


class FactSource(Contract):
    """Where a fact check comes from: official documentation, the candidate's code or a script that ran."""
    kind: Literal['docs', 'code', 'run']
    title: str
    url: str | None = None
    quote: str = Field(min_length=1)


class FactCheck(Contract):
    """A technical statement from an answer that the fact checker settled with evidence."""
    question_id: str
    turn_id: str
    claim: str = Field(min_length=1)
    verdict: Literal['correct', 'incorrect']
    explanation: str = Field(min_length=1)
    sources: list[FactSource] = Field(min_length=1)


class AnswerDoubt(Contract):
    """Words of an answer that its quick check during the interview took for false. Nobody looked them up."""
    question_id: str
    turn_id: str
    words: str = Field(min_length=1)
    truth: str  # What the check thinks is the case.


class PartCoverage(Contract):
    """A question that asks for several things, and those the answer says nothing about."""
    question_id: str
    parts: int = Field(ge=2)
    unanswered: list[str]


StarPart = Literal['situation', 'task', 'action', 'result']


class StoryParts(Contract):
    """The STAR parts told about a behavioural question, after this many answers to it."""
    answers: int = Field(ge=1)
    told: list[StarPart] = Field(default_factory=list)


class GradeQuestion(Contract):
    question_id: str
    bank_question_id: str | None = Field(default=None, min_length=1)
    based_on: str | None
    competency_id: str
    text: str
    type: QuestionType = 'technical'
    # The candidate's own code shown with the question, so the answer can be judged against it.
    code: str | None = None
    expected_signals: list[str] = Field(default_factory=list)


class GradeRequest(Contract):
    questions: list[GradeQuestion]
    competency_ids: list[str]
    transcript: list[Turn]
    language: Literal['vi', 'en']
    kind: SessionKind = 'technical'
    role: str = 'Software role'
    level: Level = 'junior'
    competency_descriptions: dict[str, str] = Field(default_factory=dict)
    # Technical statements verified against documentation, code or a run.
    fact_checks: list[FactCheck] = Field(default_factory=list)
    # Statements that looked false in the interview and that no evidence settled.
    doubts: list[AnswerDoubt] = Field(default_factory=list)
    part_coverage: list[PartCoverage] = Field(default_factory=list)


class QuestionEvaluation(Contract):
    question_id: str
    competency_id: str
    question_text: str
    status: Literal['scored', 'insufficient_evidence', 'unavailable']
    accuracy: int | None = Field(default=None, strict=True, ge=1, le=5)
    completeness: int | None = Field(default=None, strict=True, ge=1, le=5)
    explanation: int | None = Field(default=None, strict=True, ge=1, le=5)
    comment: str | None = None
    reason: Literal['skipped', 'not_answered', 'grading_unavailable'] | None = None
    evidence: list[Evidence] = Field(default_factory=list)

    @model_validator(mode='after')
    def evaluation_consistency(self):
        scores = (self.accuracy, self.completeness, self.explanation)
        if self.status == 'scored' and (any(score is None for score in scores)
                                        or not self.evidence or self.reason is not None):
            raise ValueError('scored question requires dimension scores and answer evidence')
        if self.status != 'scored' and (any(score is not None for score in scores)
                                        or self.evidence or not self.reason):
            raise ValueError('unscored question must explain missing evidence and have no score')
        return self


class AnswerRetry(Contract):
    """An answer given again after the interview, and its grade. The interview's own score stays."""
    retry_id: str
    question_id: str
    answer: str
    input_mode: Literal['text', 'voice'] = 'text'
    created_at: float
    evaluation: QuestionEvaluation
    # How a spoken one was said (see delivery.question_delivery).
    delivery: dict | None = None

class CompetencyScore(Contract):
    competency_id: str
    status: Literal['scored', 'insufficient_evidence', 'unavailable']
    score: int | None = Field(default=None, strict=True, ge=1, le=5)
    evidence: list[Evidence] = Field(default_factory=list)
    rubric_version: str | None = None
    rubric_level_matched: str | None = None
    confidence: float = Field(default=0, ge=0, le=1)
    # Expected points the answers cover / leave out.
    signals_found: list[str] = Field(default_factory=list)
    signals_missing: list[str] = Field(default_factory=list)
    # Set by the grading council when graders still disagree by >= 2 after justification.
    needs_human_review: bool = False

    @model_validator(mode='after')
    def score_evidence(self):
        if self.status == 'scored' and (self.score is None or not self.evidence or not self.rubric_version):
            raise ValueError('scored requires score evidence version')
        if self.status != 'scored' and self.score is not None:
            raise ValueError('unscored must be null')
        return self


class PublicFeedbackItem(Contract):
    competency_id: str
    text: str
    evidence: list[Evidence]
    basis: Literal['answer_evidence', 'rubric_validated']
    kind: Literal['strength', 'improvement'] = 'strength'


class CouncilGraderInfo(Contract):
    """One member of the grading council."""
    grader_id: str
    role: str
    status: Literal['ok', 'invalid_output', 'unavailable']
    error_code: str | None = None
    corrections: int = Field(default=0, ge=0)
    model: str | None = None


class CouncilKeyPoint(Contract):
    """An essential point of a question and whether the answer covers it (rubric v3)."""
    question_id: str
    point: str
    coverage: Literal['covered', 'partial', 'missing']
    quote: str | None = None


class CouncilGraderScore(Contract):
    """A grader's score for one competency, before and after the justification round."""
    grader_id: str
    initial_score: int | None = Field(default=None, strict=True, ge=1, le=5)
    final_score: int | None = Field(default=None, strict=True, ge=1, le=5)
    insufficient_evidence: bool = False
    asked_to_justify: bool = False
    revised: bool = False
    rationale: str = ''
    justification: str | None = None
    evidence: list[Evidence] = Field(default_factory=list)
    signals_found: list[str] = Field(default_factory=list)
    signals_missing: list[str] = Field(default_factory=list)
    # Factual errors or misconceptions the grader found (rubric v2 fact-check).
    errors_found: list[str] = Field(default_factory=list)
    confidence: float = Field(default=0, ge=0, le=1)
    # How this grader judged key-point coverage per question, so a reviewer can audit completeness.
    key_points: list[CouncilKeyPoint] = Field(default_factory=list)


class CouncilCompetency(Contract):
    competency_id: str
    grader_scores: list[CouncilGraderScore]
    initial_spread: int | None = Field(default=None, ge=0, le=4)
    final_spread: int | None = Field(default=None, ge=0, le=4)
    justification_round: bool = False
    final_score: int | None = Field(default=None, strict=True, ge=1, le=5)
    method: Literal['median', 'insufficient_evidence', 'no_valid_grader']
    needs_human_review: bool = False
    review_reasons: list[str] = Field(default_factory=list)

    @model_validator(mode='before')
    @classmethod
    def _forget_the_note(cls, data):
        """Older reports carry a note of the moderator that nobody was shown."""
        return {k: v for k, v in data.items() if k != 'moderator_note'} if isinstance(data, dict) else data


class CouncilAgentUsage(Contract):
    agent_id: str
    model_calls: int = Field(default=0, ge=0)
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    latency_ms: float = Field(default=0, ge=0)


class CouncilTraceEntry(Contract):
    """One message exchanged between council agents (coordination trace)."""
    seq: int = Field(ge=0)
    # 'budget': the shared request budget refused a call (see GradingCouncil._call).
    round: Literal['independent', 'correction', 'justification', 'moderation', 'budget']
    sender: str
    recipient: str
    # 'evidence_relocated': quotes moved to the answer turn that contains them (detail "moved=N of M").
    kind: Literal['grade_request', 'grade_result', 'correction_request', 'justification_request',
                  'justification_result', 'moderation_request', 'moderation_result', 'error',
                  'evidence_relocated', 'request_budget_exceeded']
    competency_ids: list[str] = Field(default_factory=list)
    payload_digest: str = ''
    # True when the payload carries another grader's score; must be False in the independent round.
    contains_peer_scores: bool = False
    status: Literal['ok', 'error'] = 'ok'
    detail: str | None = None
    elapsed_ms: float = Field(default=0, ge=0)


class CouncilSummary(Contract):
    council_version: str
    rubric_version: str
    graders: list[CouncilGraderInfo]
    moderator_model: str | None = None
    competencies: list[CouncilCompetency]
    justification_rounds: int = Field(default=0, ge=0, le=1)
    disagreement_threshold: int = 2
    usage: list[CouncilAgentUsage] = Field(default_factory=list)
    total_model_calls: int = Field(default=0, ge=0)
    total_input_tokens: int = Field(default=0, ge=0)
    total_output_tokens: int = Field(default=0, ge=0)
    wall_time_ms: float = Field(default=0, ge=0)
    trace: list[CouncilTraceEntry] = Field(default_factory=list)


class GradingOutcome(Contract):
    status: Literal['ready', 'unavailable']
    scores: list[CompetencyScore] = Field(default_factory=list)
    question_evaluations: list[QuestionEvaluation] = Field(default_factory=list)
    code: str | None = None
    retryable: bool = False
    public_feedback: list[PublicFeedbackItem] = Field(default_factory=list)
    council: CouncilSummary | None = None


class PublicScore(Contract):
    competency_id: str
    status: Literal['scored', 'insufficient_evidence', 'unavailable']
    score: int | None
    evidence: list[Evidence]
    rubric_version: str | None = None
    rubric_level_matched: str | None = None
    confidence: float = Field(default=0.0, ge=0, le=1)
    signals_found: list[str] = Field(default_factory=list)
    signals_missing: list[str] = Field(default_factory=list)
    needs_human_review: bool = False


class FinalConclusion(Contract):
    status: Literal['scored', 'insufficient_evidence', 'unavailable']
    scored_count: int = Field(ge=0)
    total_count: int = Field(ge=0)
    insufficient_evidence_count: int = Field(ge=0)
    unavailable_count: int = Field(ge=0)
    average_score: float | None = Field(default=None, ge=1, le=5)
    strength: PublicFeedbackItem | None = None
    improvement: PublicFeedbackItem | None = None


class FeedbackStrength(Contract):
    point: str = Field(min_length=1, max_length=600)
    evidence: Evidence


class MissingSignalItem(Contract):
    expected_signal: str = Field(min_length=1, max_length=400)
    explanation: str = Field(min_length=1, max_length=600)


class StarSampleAnswer(Contract):
    situation: str = Field(min_length=1, max_length=600)
    task: str = Field(min_length=1, max_length=600)
    action: str = Field(min_length=1, max_length=1000)
    result: str = Field(min_length=1, max_length=600)


class QuestionFeedback(Contract):
    question_id: str = Field(min_length=1)
    competency_id: str = Field(min_length=1)
    question_type: QuestionType = 'technical'
    expected_signals: list[str] = Field(default_factory=list)
    strengths: list[FeedbackStrength] = Field(default_factory=list)
    missing_points: list[MissingSignalItem] = Field(default_factory=list)
    sample_answer: str = Field(default='', max_length=3000)
    star_sample_answer: StarSampleAnswer | None = None
    # Behavioural questions: the STAR parts the candidate's own answers told. None when unknown.
    star_parts: list[StarPart] | None = None


class ImprovementAction(Contract):
    competency_id: str = Field(min_length=1)
    goal: str = Field(min_length=1, max_length=400)
    concrete_actions: list[str] = Field(default_factory=list)
    practice_focus: str = Field(default='', max_length=400)


class ImprovementPlan(Contract):
    summary: str = Field(min_length=1, max_length=1200)
    priority_competencies: list[str] = Field(default_factory=list)
    action_items: list[ImprovementAction] = Field(default_factory=list)
    next_session_focus: str = Field(default='', max_length=600)


class PracticeFeedback(Contract):
    skill_name: str = 'interview-feedback'
    skill_version: str = '1.0.0'
    question_feedbacks: list[QuestionFeedback] = Field(default_factory=list)
    improvement_plan: ImprovementPlan


class FeedbackRequest(Contract):
    questions: list[GradeQuestion]
    transcript: list[Turn]
    scores: list[CompetencyScore]
    question_evaluations: list[QuestionEvaluation]
    language: Literal['vi', 'en']
    role: str = 'Software role'
    level: Level = 'junior'
    competency_descriptions: dict[str, str] = Field(default_factory=dict)


class LiveSide(Contract):
    """One of the four things a live-coding or a system design interview is graded on."""
    competency_id: str
    comment: str
    # Why the application lowered the score, if it did. Live coding: 'hints', 'not_asked', 'tests', 'not_tested',
    # 'silent'. System design: 'no_questions', 'prompted', 'mistakes', 'not_reached'.
    limit: str | None = None


class LiveTaskReport(Contract):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=False)

    problem_id: str
    title: str
    statement: str
    code: str
    tests_passed: int | None = None
    tests_total: int | None = None
    # Of the large inputs only: a correct but slow program fails these.
    large_passed: bool | None = None
    seconds: dict[LiveStep, float] = Field(default_factory=dict)
    facts_asked: list[str] = Field(default_factory=list)
    facts_missed: list[str] = Field(default_factory=list)
    hints: int = 0
    runs: int = 0
    better: str


class LiveReport(Contract):
    sides: list[LiveSide]
    tasks: list[LiveTaskReport]
    practise: str = ''


class DesignTopicReport(Contract):
    """One part that was gone into: what a good answer contains, and what of it was said."""
    question: str
    said: list[str] = Field(default_factory=list)
    missing: list[str] = Field(default_factory=list)


class DesignMistake(Contract):
    quote: str
    turn_id: str
    correction: str


class DesignReport(Contract):
    sides: list[LiveSide]
    title: str
    statement: str
    seconds: dict[DesignStep, float] = Field(default_factory=dict)
    facts_asked: list[str] = Field(default_factory=list)
    facts_missed: list[str] = Field(default_factory=list)
    # Questions any design has to answer that this one left open.
    open_needs: list[str] = Field(default_factory=list)
    topics: list[DesignTopicReport] = Field(default_factory=list)
    mistakes: list[DesignMistake] = Field(default_factory=list)
    parts: list[DesignPart] = Field(default_factory=list)
    links: list[DesignLink] = Field(default_factory=list)
    good: str
    practise: str = ''


class FeedbackReport(Contract):
    summary: str
    competencies: list[PublicScore]
    conclusion: FinalConclusion | None = None
    question_evaluations: list[QuestionEvaluation] = Field(default_factory=list)
    feedback: list[PublicFeedbackItem] = Field(default_factory=list)
    practice_feedback: PracticeFeedback | None = None
    warnings: list[str] = Field(default_factory=list)
    council: CouncilSummary | None = None
    # competency_id -> readable title, so the report never has to show raw IDs.
    competency_titles: dict[str, str] = Field(default_factory=dict)
    # Candidate turn IDs answered via speech recognition, so report UIs can mark ASR quotes.
    spoken_turn_ids: list[str] = Field(default_factory=list)
    fact_checks: list[FactCheck] = Field(default_factory=list)
    live_code: LiveReport | None = None
    design: DesignReport | None = None


class MemorySessionRecord(Contract):
    session_id: str = Field(min_length=1)
    date: str = Field(min_length=1)
    role: str = Field(min_length=1, max_length=100)
    level: Level = 'junior'
    scores: dict[str, int] = Field(default_factory=dict)
    average_score: float | None = Field(default=None, ge=1, le=5)
    mode: Literal['exam', 'practice'] = 'exam'
    kind: SessionKind = 'technical'
    # Empty in records from before the readiness map.
    jd_id: str = ''
    # Live coding and system design: the problems of the interview, so that the next one brings others.
    problems: list[str] = Field(default_factory=list)


class JobRequirement(Contract):
    competency_id: str = Field(min_length=1)
    weight: float = Field(gt=0)
    # A line of the job description asked as its own topic: what the interview called it.
    title: str = Field(default='', max_length=100)
    # The job description's own words for it, so the candidate sees which line this is.
    quote: str = Field(default='', max_length=300)
    # Further lines of the job description that belong to the same competency.
    more_quotes: list[str] = Field(default_factory=list)


class JobTarget(Contract):
    """A job description the candidate practised for; readiness is shown per posting."""

    jd_id: str = Field(min_length=1, max_length=200)
    role: str = Field(min_length=1, max_length=100)
    level: Level = 'junior'
    requirements: list[JobRequirement] = Field(default_factory=list)
    # Lines of the job description that no competency of the interview covers.
    uncovered: list[str] = Field(default_factory=list)
    last_practiced: str = Field(min_length=1)
    # The real interview, set by the candidate.
    interview_date: date | None = None


class ToldNote(Contract):
    """Something the candidate said about their own work in an interview (interview_core.told)."""
    note_id: str = Field(min_length=1)
    session_id: str = Field(min_length=1)
    date: str = Field(min_length=1)
    # The topic of the question it was told about.
    competency_id: str = Field(min_length=1)
    text: str = Field(min_length=1, max_length=300)


class CandidateMemory(Contract):
    candidate_id: str = Field(min_length=1)
    target_role: str = Field(default='', max_length=100)
    target_level: Level = 'junior'
    weak_competencies: list[str] = Field(default_factory=list)
    sessions: list[MemorySessionRecord] = Field(default_factory=list)
    improvement_plan: str = Field(default='', max_length=4000)
    # What the candidate asks for themselves; unlike improvement_plan no interview rewrites it.
    candidate_note: str = Field(default='', max_length=1000)
    # Newest first, at most MAX_JOB_TARGETS (memory_guard).
    job_targets: list[JobTarget] = Field(default_factory=list)
    # Newest first, at most MAX_TOLD (memory_guard).
    told: list[ToldNote] = Field(default_factory=list)
    retention_days: int = Field(default=90, ge=1, le=365)
    updated_at: str = Field(min_length=1)
    expires_at: str = Field(min_length=1)


class ToldNoteInput(Contract):
    note_id: str
    text: str = Field(max_length=300)


class MemoryUpdateInput(Contract):
    target_role: str | None = Field(default=None, max_length=100)
    target_level: Level | None = None
    weak_competencies: list[str] | None = None
    improvement_plan: str | None = Field(default=None, max_length=4000)
    candidate_note: str | None = Field(default=None, max_length=1000)
    # The notes to keep, with their wording; one that is missing or empty is forgotten.
    told: list[ToldNoteInput] | None = None
    retention_days: int | None = Field(default=None, ge=1, le=365)


class InterviewDateInput(Contract):
    interview_date: date | None = None


# How the coach can work on a weak point (interview_core.coaching.APPROACHES).
CoachApproach = Literal['foundations', 'worked_example', 'contrast', 'hands_on', 'scenario', 'teach_back']


class ExerciseAttempt(Contract):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=False)

    at: str
    answer: str
    passed: bool
    feedback: str = ''
    # A hint for each point the answer left out.
    missing: list[str] = Field(default_factory=list)


class CoachExercise(Contract):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=False)

    exercise_id: str
    kind: Literal['explain', 'code']
    task: str
    minutes: int
    solution: str
    # 'explain': what a good answer contains. 'code': tests that the solution passed in the sandbox.
    checklist: list[str] = Field(default_factory=list)
    starter_code: str = ''
    tests: str = ''
    attempts: list[ExerciseAttempt] = Field(default_factory=list)

    @property
    def passed(self) -> bool:
        return any(attempt.passed for attempt in self.attempts)


class ReadingLink(Contract):
    title: str
    url: str


class RecheckResult(Contract):
    """How the candidate did when a later interview asked about the weak point again."""
    session_id: str
    at: str
    question: str
    score: float
    outcome: Literal['solved', 'improved', 'stuck']
    approach: CoachApproach


class CoachFocus(Contract):
    """One weak point the candidate works on until an interview shows it is gone."""
    focus_id: str
    competency_id: str
    title: str
    weak_point: str
    # What the candidate said that shows it, and the graders' score of that answer.
    quote: str
    baseline: float
    approach: CoachApproach
    reason: str
    reading: list[ReadingLink] = Field(default_factory=list)
    exercises: list[CoachExercise]
    # Asked in the next interview; kept from the candidate until then.
    recheck_question: str
    recheck_points: list[str]
    rechecks: list[RecheckResult] = Field(default_factory=list)
    past_tasks: list[str] = Field(default_factory=list)
    status: Literal['active', 'solved', 'closed'] = 'active'


class QueuedTopic(Contract):
    competency_id: str
    title: str
    reason: str


class CoachPlan(Contract):
    """The coach's plan for one candidate, role and level."""
    role: str
    level: Level
    language: Literal['vi', 'en'] = 'vi'
    summary: str = ''
    focuses: list[CoachFocus] = Field(default_factory=list)
    queue: list[QueuedTopic] = Field(default_factory=list)
    next_interview_in_days: int | None = None
    # Interviews the coach has already learned from.
    reviewed: list[str] = Field(default_factory=list)
    updated_at: str = ''

    @property
    def active(self) -> list[CoachFocus]:
        return [focus for focus in self.focuses if focus.status == 'active']


class CompetencyProgressPoint(Contract):
    session_id: str
    date: str
    score: int


class CompetencyProgressTrend(Contract):
    competency_id: str
    latest_score: int
    previous_score: int | None = None
    delta: int | None = None
    average_score: float
    is_weak: bool = False
    history: list[CompetencyProgressPoint] = Field(default_factory=list)


class ReadinessItem(Contract):
    # None: a line of the job description itself, not one of the app's topics.
    competency_id: str | None
    quotes: list[str] = Field(default_factory=list)
    # proven: latest score above the weak threshold; weak: at or below it; not_asked: never scored.
    status: Literal['proven', 'weak', 'not_asked']
    latest_score: int | None = None


class JobReadiness(Contract):
    jd_id: str
    role: str
    level: Level = 'junior'
    last_practiced: str
    interview_date: date | None = None
    # The kinds of interview done for this posting: the other kind may still ask about what is open.
    kinds: list[SessionKind] = Field(default_factory=list)
    # What still needs work first, then by weight in the job description.
    items: list[ReadinessItem] = Field(default_factory=list)


class ProgressDashboard(Contract):
    candidate_id: str
    target_role: str = ''
    target_level: Level = 'junior'
    total_sessions: int = 0
    weak_competencies: list[str] = Field(default_factory=list)
    first_average: float | None = None
    latest_average: float | None = None
    average_delta: float | None = None
    sessions: list[MemorySessionRecord] = Field(default_factory=list)
    competency_trends: list[CompetencyProgressTrend] = Field(default_factory=list)
    readiness: list[JobReadiness] = Field(default_factory=list)


_REMOVED_FIELDS = frozenset({
    'coding_paused', 'coding_deadline', 'coding_paused_at', 'claim_checks', 'checkpoint', 'last_compacted_turn',
    'current_context_tokens', 'previous_competency_id', 'api_call_count', 'total_input_tokens', 'total_output_tokens',
    'api_logs', 'grading_job_id'})


class SessionState(Contract):
    session_id: str
    owner_id: str
    config: SessionConfig
    revision: int = 0
    status: Literal['PREPARING', 'READY', 'ACTIVE', 'PAUSED', 'FINISHING', 'COMPLETED'] = 'PREPARING'
    source_scope: SourceScope = Field(default_factory=lambda: SourceScope(sources=[]))
    chunks: list[EvidenceChunk] = Field(default_factory=list)
    profile: CompetencyProfile | None = None
    scenario: Scenario | None = None
    scenario_topics: dict[str, str] = Field(default_factory=dict)
    approved_scenario_digest: str | None = None
    transcript: list[Turn] = Field(default_factory=list)
    question_index: int = -1
    followup_count: int = 0
    clarifications: int = 0
    extra_prompts: int = 0
    active_since: float | None = None
    elapsed_seconds: float = 0
    section_started_seconds: float = 0
    pending_question: str | None = None
    warnings: list[str] = Field(default_factory=list)
    grading_operation_id: str | None = None
    report: FeedbackReport | None = None
    last_decision: TurnDecision | None = None
    memory_weak_competencies: list[str] = Field(default_factory=list)
    # The interviewer's live plan (interview_core.plan). Empty plan = the approved scenario order.
    plan: list[str] = Field(default_factory=list)
    added_questions: list[Question] = Field(default_factory=list)
    plan_changes: list[PlanChange] = Field(default_factory=list)
    # competency_id -> the interviewer's current belief.
    assessments: dict[str, AnswerAssessment] = Field(default_factory=dict)
    # chunk_id -> what the investigator noticed there. The code itself is in chunks.
    code_findings: dict[str, CodeFinding] = Field(default_factory=dict)
    # focus_id -> what a good answer to the coach's question contains. For the graders only.
    recheck_points: dict[str, list[str]] = Field(default_factory=dict)
    # question_id -> what a good answer to a question written for this interview contains. For the graders only.
    answer_points: dict[str, list[str]] = Field(default_factory=dict)
    # What looked false while the candidate answered, for the fact checker and the graders. Never shown.
    doubts: list[AnswerDoubt] = Field(default_factory=list)
    # None until the finished interview was checked, so a retried grading does not check again.
    fact_checks: list[FactCheck] | None = None
    part_coverage: list[PartCoverage] | None = None
    # Behavioural session: question_id -> the STAR parts told so far, and what the interviewer already
    # asked for about the current story ('other': a similar story instead).
    story_parts: dict[str, StoryParts] = Field(default_factory=dict)
    asked_story_parts: list[Literal['situation', 'action', 'result', 'lesson', 'other']] = Field(default_factory=list)
    # Answers given again after the interview; they never change its report.
    retries: list[AnswerRetry] = Field(default_factory=list)
    # turn_id -> how a spoken answer went. Kept apart from the turns, which prompts carry.
    speech_timings: dict[str, SpeechTiming] = Field(default_factory=dict)
    # Practice mode: the hints given, and the state before the last answer so that it can be taken back.
    hints: list[Hint] = Field(default_factory=list)
    redo_point: dict[str, Any] | None = None
    live: LiveState | None = None
    design: DesignState | None = None

    @property
    def questions(self) -> list[Question]:
        """Questions in the order the interviewer follows, including its own additions."""
        approved = self.scenario.questions if self.scenario else []
        if not self.plan:
            return approved
        by_id = {q.question_id: q for q in [*approved, *self.added_questions]}
        return [by_id[question_id] for question_id in self.plan]

    @property
    def current_question(self):
        questions = self.questions
        return questions[self.question_index] if 0 <= self.question_index < len(questions) else None

    @model_validator(mode='before')
    @classmethod
    def _forget_removed_fields(cls, data):
        """What older sessions still carry: the clock of a coding part, checks of claims against the CV, summaries
        of long conversations, a log of model calls and the number of a grading job."""
        if not isinstance(data, dict):
            return data
        return {key: value for key, value in data.items() if key not in _REMOVED_FIELDS}


class ScenarioPreviewSection(Contract):
    competency_id: str | None = None
    topic: str
    question_count: int


class ScenarioPreview(Contract):
    language: Literal["vi", "en"] = "vi"
    scenario_digest: str
    duration_min: int
    sections: list[ScenarioPreviewSection]
    focused_weak_competencies: list[str] = Field(default_factory=list)
    # Repositories whose code the investigator read and found something to ask about.
    code_repositories: list[str] = Field(default_factory=list)


class Citation(Contract):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=False)

    kind: SourceKind
    quote: str = Field(min_length=1)
    label: str | None = None
    url: str | None = None
    # The full passage when the question is about the candidate's code.
    code: str | None = None


class SessionView(Contract):
    session_id: str
    revision: int
    status: str
    # Session language, so the client can pick speech recognition and voices for it.
    language: Literal['vi', 'en'] = 'vi'
    remaining_seconds: float
    question_id: str | None
    # Code of the bank question being asked as written; personalized questions show citations instead.
    bank_question_id: str | None = None
    utterance: str | None
    progress: dict[str, int]
    warnings: list[str]
    action: str | None = None
    reason: str | None = None
    scenario_preview: ScenarioPreview | None = None
    citations: list[Citation] = Field(default_factory=list)
    transcript: list[Turn] = Field(default_factory=list)
    plan_change_count: int = 0
    # Filled once the interview is over: the reasons would hint at the assessment before that.
    plan_changes: list[PlanChange] = Field(default_factory=list)
    blocked: bool = False
    block_reason: str | None = None
    block_message: str | None = None
    mode: Literal['exam', 'practice'] = 'exam'
    kind: SessionKind = 'technical'
    # Practice mode: hints for the question being asked, how many more it may have, and whether
    # the last answer can be taken back.
    hints: list[str] = Field(default_factory=list)
    hints_left: int = 0
    can_redo: bool = False
    live: LiveView | None = None
    design: DesignView | None = None


class CommandResult(Contract):
    http_status: int = 200
    body: dict
