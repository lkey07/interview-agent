"""A system design interview: one problem, designed by talking (or typing).

The steps follow the design rounds of large companies: make the requirements clear, sketch the whole, go into a
few parts, then see what a change or a failure does to it. One small call reads what the candidate said; the
application decides what to ask next, so the order, the facts and the questions never depend on a model.

There is nothing to draw with. The reading also says which parts the candidate added, dropped or connected, and
the application draws them: the candidate sees how they were understood and can put it right.
"""

import re
from typing import Literal

from pydantic import BaseModel, Field

from .answers import answer_kind, is_skip_answer
from .contracts import (
    DesignLink,
    DesignPart,
    DesignPartKind,
    DesignState,
    DesignStep,
    DesignView,
    TurnDecision,
)
from .design_problems import PROBLEM_BY_ID, Deep, DesignProblem
from .errors import CoreError
from .privacy import Redactor
from .prompt_guard import wrap_candidate_response
from .prompting import structured
from .quotes import locate_quote
from .sessions import elapsed
from .stories import speakable
from .telemetry import record_error

# How long each step may take in 45 minutes; other lengths are in proportion.
STEP_MINUTES: dict[DesignStep, int] = {'requirements': 7, 'design': 13, 'deep': 17, 'change': 8}
# What a design still leaves open is asked for so often; the rest is said in the report.
MAX_NEEDS_ASKED = 3
MAX_PARTS = 14
MAX_NAME = 40
RECENT_TURNS = 8

_SAY = {
    'vi': {
        'open': 'Trước khi thiết kế, bạn muốn hỏi mình điều gì?',
        'more': 'Còn điều gì bạn cần biết trước khi bắt đầu thiết kế không?',
        'assume': 'Chỗ đó bạn cứ tự chọn, miễn là nói rõ bạn đang giả định gì.',
        'take_time': 'Bạn cứ từ từ nhé.',
        'note': 'Mình cho thêm vài thông tin:',
        'sketch': 'Giờ bạn phác thảo hệ thống nhé: có những phần nào, và một yêu cầu đi qua các phần đó ra sao?',
        'anything_else': 'Bạn kể tiếp nhé: bản thiết kế còn cần phần nào mà bạn chưa nói tới không?',
        'start_small': 'Bạn thử bắt đầu từ một người dùng duy nhất: họ bấm nút thì chuyện gì xảy ra?',
        'deep': 'Phần tổng thể mình nắm được rồi. Giờ đi sâu hơn nhé.',
        'why': 'Vì sao bạn chọn cách đó, và nó có điểm yếu gì?',
        'never_mind': 'Không sao, mình sang phần khác nhé.',
        'change': 'Giờ thử một tình huống khác.',
        'weakest': 'Nhìn lại cả bản thiết kế, chỗ nào bạn thấy yếu nhất và bạn sẽ sửa nó thế nào?',
        'bye': 'Vậy là xong phần thiết kế hệ thống. Cảm ơn bạn, mình sẽ gửi nhận xét ngay sau đây.',
    },
    'en': {
        'open': 'Before you design anything, what would you like to ask me?',
        'more': 'Is there anything else you need to know before you start designing?',
        'assume': 'You can decide that yourself, as long as you say what you assume.',
        'take_time': 'Take your time.',
        'note': 'Let me add some information:',
        'sketch': 'Now sketch the system: which parts does it have, and how does a request go through them?',
        'anything_else': 'Go on: does the design need anything that you have not talked about yet?',
        'start_small': 'Try starting with a single user: what happens when they press the button?',
        'deep': 'I have the overall picture. Let us go deeper.',
        'why': 'Why did you choose that, and what is its weak point?',
        'never_mind': 'No problem, let us go on to something else.',
        'change': 'Now let us try another situation.',
        'weakest': 'Looking at the whole design, which part is the weakest, and how would you improve it?',
        'bye': 'That is the end of the system design. Thank you, I will send you my feedback in a moment.',
    },
}


class _Link(BaseModel):
    source: str
    target: str
    label: str = Field(description='What goes along it, in a few words; may be empty.')


class _Part(BaseModel):
    name: str
    kind: DesignPartKind


class _Settled(BaseModel):
    id: str
    words: str = Field(description='The words of candidate_says that settle it, copied literally.')


class DesignReading(BaseModel):
    intent: Literal['question', 'repeat', 'ready', 'design', 'answer', 'stuck', 'thinking']
    facts_asked: list[str] = Field(description='fact_id of every listed fact the candidate asks about now.')
    parts_added: list[_Part] = Field(description='Parts of the system they put into their design now.')
    parts_removed: list[str] = Field(description='Names from the sketch that they take out or replace.')
    links_added: list[_Link] = Field(description='What calls, sends to or reads from what, by name.')
    settled: list[_Settled] = Field(description='Every listed question or point that their words settle.')
    say: str | None = Field(description='What the interviewer says next, or null.')


NOTHING_READ = DesignReading(intent='answer', facts_asked=[], parts_added=[], parts_removed=[], links_added=[],
                             settled=[], say=None)


def problem_of(design: DesignState) -> DesignProblem:
    return PROBLEM_BY_ID[design.problem_id]


def opening(problem: DesignProblem, language: str) -> str:
    return f"{problem.spoken[language]} {_SAY[language]['open']}"


def step_seconds(state, step: DesignStep) -> float:
    return state.config.duration_min * 60 * STEP_MINUTES[step] / sum(STEP_MINUTES.values())


def design_view(state) -> DesignView | None:
    design = state.design
    if design is None or state.status not in ('ACTIVE', 'PAUSED'):
        return None
    problem, language = problem_of(design), state.config.language
    known = {*design.facts_asked, *design.facts_told}
    return DesignView(title=problem.title[language], statement=problem.statement[language], step=design.step,
                      facts=[fact.answer[language] for fact in problem.facts if fact.fact_id in known],
                      parts=design.parts, links=design.links)


def _same(name: str) -> str:
    return ' '.join(name.casefold().split())


def redraw(design: DesignState, reading: DesignReading) -> None:
    """Change the sketch by what the candidate just said."""
    gone = {_same(name) for name in reading.parts_removed}
    parts = [part for part in design.parts if _same(part.name) not in gone]
    names = {_same(part.name): part.name for part in parts}
    for part in reading.parts_added:
        name = ' '.join(part.name.split())
        if name and len(name) <= MAX_NAME and _same(name) not in names and len(parts) < MAX_PARTS:
            names[_same(name)] = name
            parts.append(DesignPart(name=name, kind=part.kind))
    links = {(link.source, link.target): link for link in design.links
             if _same(link.source) in names and _same(link.target) in names}
    for link in reading.links_added:
        source, target = names.get(_same(link.source)), names.get(_same(link.target))
        if source and target and source != target:
            label = ' '.join(link.label.split())
            links[source, target] = DesignLink(source=source, target=target, label=label if len(label) <= MAX_NAME else '')
    design.parts, design.links = parts, list(links.values())


async def read_design(state, answer: str, settings, budget, dependencies) -> DesignReading:
    design, language = state.design, state.config.language
    problem = problem_of(design)
    known = {*design.facts_asked, *design.facts_told}
    # The answer is already the last turn.
    before = state.transcript[:-1][-RECENT_TURNS:]
    return await structured(dependencies.model, 'design_turn', {
        'language': language, 'level': state.config.level, 'step': design.step,
        'problem': problem.statement[language],
        'facts': [{'fact_id': fact.fact_id, 'about': fact.about, 'told': fact.fact_id in known} for fact in problem.facts],
        'questions_to_settle': [{'id': need.need_id, 'question': need.ask['en'], 'about': need.what['en']}
                                for need in problem.needs if need.need_id not in design.settled],
        'points': [{'id': point_id, 'topic': deep.ask['en'], 'point': point['en']} for deep in problem.deeps
                   for point_id, point in zip(deep.point_ids(), deep.points, strict=True) if point_id not in design.settled],
        'sketch': {'parts': [part.model_dump() for part in design.parts], 'links': [link.model_dump() for link in design.links]},
        'said_before': [{'who': 'interviewer' if turn.role == 'assistant' else 'candidate',
                         'text': turn.text if turn.role == 'assistant' else wrap_candidate_response(turn.text)}
                        for turn in before],
        'you_just_asked': state.pending_question or '',
        'candidate_says': wrap_candidate_response(answer),
    }, DesignReading, settings, budget, Redactor(dependencies.privacy))


# "Exactly, ..." in front of a question tells the candidate that they were right.
_VERDICT = re.compile(r'^(?:(?:rất|quá|cực kỳ|very|that is|that\'s)\s+)?(?:tốt|hay|đúng|chuẩn|chính xác|hợp lý|tuyệt|ok(?:ay)?|good|great|'
                      r'nice|right|exactly|correct|perfect|excellent)'
                      r'(?:\s+(?:lắm|rồi|quá|đấy|ạ|bạn|point|idea|start|question|answer|approach))*[,.!]\s*', re.IGNORECASE)


def only_the_question(text: str | None) -> str:
    """What the model wants to ask, without the verdict on the last answer that it likes to put in front."""
    sentences = re.split(r'(?<=[.!?])\s+', (text or '').strip())
    asked = _VERDICT.sub('', ' '.join(sentence for sentence in sentences if sentence.endswith('?')))
    return asked[:1].upper() + asked[1:]


class _Reply:
    """What the interviewer says to one message; None ends the interview."""

    def __init__(self, state, reading: DesignReading):
        self.state, self.reading, self.design = state, reading, state.design
        self.problem = problem_of(state.design)
        self.language = state.config.language
        self.say = _SAY[self.language]

    def next(self) -> str | None:
        return getattr(self, f'in_{self.design.step}')()

    def over(self) -> bool:
        return self.design.seconds.get(self.design.step, 0) >= step_seconds(self.state, self.design.step)

    def once(self, prompt: str) -> bool:
        """True the first time the interviewer wants to say this."""
        if prompt in self.design.prompts:
            return False
        self.design.prompts.append(prompt)
        return True

    def to_their_question(self) -> str | None:
        """The answer to what the candidate asked, from what we know about the problem."""
        facts = [fact.answer[self.language] for fact in self.problem.facts if fact.fact_id in self.reading.facts_asked]
        if facts:
            return ' '.join(facts)
        if self.reading.intent == 'repeat':
            return (self.problem.spoken[self.language] if self.design.step == 'requirements'
                    else self.state.pending_question)
        if self.reading.intent == 'question':
            return self.reading.say.strip() if speakable(self.reading.say, self.state) else self.say['assume']
        return None

    def wait_or_answer(self) -> str | None:
        """What to say when the turn stays with the candidate in this step."""
        if self.over():
            return None
        return self.to_their_question() or (self.say['take_time'] if self.reading.intent == 'thinking' else None)

    def in_requirements(self) -> str:
        started = self.reading.intent in ('design', 'ready', 'stuck')
        if not started:
            if reply := self.wait_or_answer():
                return reply
            if not self.over() and self.once('more'):
                return self.say['more']
        answer = self.to_their_question()
        self.design.step = 'design'
        # What a wrong guess would spoil is said now; asking for it earlier would have counted.
        missing = [fact for fact in self.problem.facts if fact.needed and fact.fact_id not in self.design.facts_asked]
        self.design.facts_told = [fact.fact_id for fact in missing]
        notes = [self.say['note'], *(fact.answer[self.language] for fact in missing)] if missing else []
        goes_on = self.in_design() if self.reading.intent == 'design' else self.say['sketch']
        return ' '.join(part for part in (answer, *notes, goes_on) if part)

    def in_design(self) -> str:
        design = self.design
        # Facts asked for while describing the design were answered on the way here.
        if self.reading.intent != 'design' and (reply := self.wait_or_answer()):
            return reply
        left = [need for need in self.problem.needs if need.need_id not in (*design.settled, *design.needs_asked)]
        if left and not self.over() and len(design.needs_asked) < MAX_NEEDS_ASKED:
            if self.reading.intent == 'stuck' and self.once('start_small'):
                return self.say['start_small']
            # They may not have finished; what they add now nobody had to ask for.
            if design.parts and self.once('anything_else'):
                return self.say['anything_else']
            design.needs_asked.append(left[0].need_id)
            return left[0].ask[self.language]
        design.step = 'deep'
        return f"{self.say['deep']} {self.next_deep()}"

    def next_deep(self) -> str:
        """The part they said the least about; the first one of the problem when all are equal."""
        design = self.design
        left = [deep for deep in self.problem.deeps if deep.deep_id not in design.deeps_asked]
        if not left or (self.over() and design.deeps_asked):
            design.step = 'change'
            return f"{self.say['change']} {self.next_change()}"
        deep = min(left, key=lambda item: len(set(item.point_ids()) & set(design.settled)))
        design.deeps_asked.append(deep.deep_id)
        return deep.ask[self.language]

    def in_deep(self) -> str:
        if reply := self.wait_or_answer():
            return reply
        design, stuck = self.design, self.reading.intent == 'stuck'
        current: Deep = next(deep for deep in self.problem.deeps if deep.deep_id == design.deeps_asked[-1])
        open_points = set(current.point_ids()) - set(design.settled)
        if open_points and not stuck and not self.over() and self.once(f'more:{current.deep_id}'):
            asked = only_the_question(self.reading.say)
            return asked if speakable(asked, self.state) else self.say['why']
        return ' '.join(part for part in (self.say['never_mind'] if stuck else None, self.next_deep()) if part)

    def next_change(self) -> str | None:
        asks = [*(change[self.language] for change in self.problem.changes), self.say['weakest']]
        if self.design.changes_asked >= len(asks) or (self.over() and self.design.changes_asked):
            return None
        self.design.changes_asked += 1
        return asks[self.design.changes_asked - 1]

    def in_change(self) -> str | None:
        return self.wait_or_answer() or self.next_change()


async def next_design_step(state, answer: str, settings, budget, dependencies) -> tuple[TurnDecision, str]:
    """The interviewer's reaction to a message, and how that message counts (see answers.answer_kind).

    The message is already in the transcript.
    """
    design, question = state.design, state.current_question
    spent = elapsed(state, dependencies.clock.now())
    design.seconds[design.step] = design.seconds.get(design.step, 0) + max(0, spent - design.counted_seconds)
    design.counted_seconds = spent
    if is_skip_answer(answer):
        reading = NOTHING_READ.model_copy(update={'intent': 'stuck'})
    else:
        try:
            reading = await read_design(state, answer, settings, budget, dependencies)
        except CoreError as exc:
            if design.step == 'requirements':
                raise  # They may have asked something; nobody would answer it.
            # The next question is known without the answer, and the grade reads the answer itself.
            record_error('design_turn', exc)
            reading = NOTHING_READ
    note(state, answer, reading)
    utterance = _Reply(state, reading).next()
    kind = 'clarification_request' if reading.intent == 'repeat' else answer_kind(answer)
    if utterance is None:
        return TurnDecision(action='end', reason='Interview complete', utterance=_SAY[state.config.language]['bye']), kind
    return TurnDecision(action='follow_up', reason=f'Design step: {design.step}', utterance=utterance,
                        question_id=question.question_id, competency_id=question.competency_id), kind


def note(state, answer: str, reading: DesignReading) -> None:
    """Keep what the sketch, the next question and the grade are based on."""
    design, problem = state.design, problem_of(state.design)
    for fact in problem.facts:
        if fact.fact_id in reading.facts_asked and fact.fact_id not in (*design.facts_asked, *design.facts_told):
            design.facts_asked.append(fact.fact_id)
    known = [*(need.need_id for need in problem.needs), *(point for deep in problem.deeps for point in deep.point_ids())]
    settled = {item.id for item in reading.settled if locate_quote(item.words, answer)}
    design.settled += [item for item in known if item in settled and item not in design.settled]
    redraw(design, reading)
