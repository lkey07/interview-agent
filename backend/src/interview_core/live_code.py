"""A live-coding interview: one problem at a time, solved in code while talking.

The steps follow the coding rounds of large companies: understand the problem, agree on an approach, write the
code, test it, answer follow-up questions. One small call reads what the candidate said; the application decides
what to do with it, so the order of the steps, the hints and the facts of the problem never depend on a model.
While the code is being written the candidate thinks aloud: that is kept, and answered only when it is meant
for the interviewer.
"""

import re
import time
from dataclasses import replace
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field

from .contracts import (
    LiveState,
    LiveStep,
    LiveTask,
    LiveTests,
    LiveView,
    Turn,
    TurnDecision,
)
from .decisions import time_expired_decision
from .errors import CoreError
from .language import has_vietnamese_diacritics, has_vietnamese_prose, too_long_to_hear
from .live_problems import PROBLEM_BY_ID, LiveProblem
from .privacy import Redactor
from .prompt_guard import blocked_user_message, wrap_candidate_response
from .prompting import structured
from .sessions import elapsed, stop_clock
from .telemetry import record_event
from .turn_loop import GuardBlockResult

# How long each step may take in 45 minutes for one problem; other lengths are in proportion.
STEP_MINUTES: dict[LiveStep, int] = {'clarify': 7, 'approach': 8, 'code': 20, 'test': 5, 'follow_up': 5}
STEPS: tuple[LiveStep, ...] = tuple(STEP_MINUTES)
# After the reminder that the time for the code is over.
EXTRA_CODE_SECONDS = 120
MAX_NUDGES = 2
MAX_EDGES_ASKED = 2
MAX_FOLLOW_UPS = 2
MAX_CODE_HINTS = 3
RECENT_TURNS = 8
# Somebody waits in a call for these answers, which normally take 1-3 s: a model that hangs is left for another
# one soon, and after this long our own words are used, or the candidate is asked to say it again.
REQUEST_S = 6
READ_S = 15
QUESTION_S = 8

_SAY = {
    'vi': {
        'open': 'Bạn đọc đề trên màn hình rồi nói cho mình nghe bạn hiểu đề thế nào nhé.',
        'next': 'Mình sang bài tiếp theo nhé.',
        'assume': 'Điều đó bạn cứ tự chọn, miễn là nói rõ bạn đang giả định gì.',
        'take_time': 'Bạn cứ từ từ nhé.',
        'how': 'Vậy bạn định giải bài này thế nào? Bắt đầu từ cách đơn giản nhất cũng được.',
        'explain_first': 'Khoan viết code đã, bạn nói cho mình nghe hướng làm trước nhé.',
        'explain': 'Bạn nói rõ hơn được không: với ví dụ trong đề thì cách đó chạy từng bước thế nào?',
        'faster': 'Cách đó cho kết quả đúng. Nhưng khi dữ liệu rất lớn thì có cách nào nhanh hơn không?',
        'cost': 'Được đó. Cách này tốn bao nhiêu thời gian và bộ nhớ theo độ dài dữ liệu?',
        'cost_again': 'Bạn thử tính lại xem: mỗi phần tử được xử lý mấy lần?',
        'before': 'Trước khi viết, lưu ý thêm:',
        'write': 'Bạn viết code đi nhé, vừa viết vừa nói bạn đang nghĩ gì. Khi nào xong thì báo mình.',
        'go_on': 'Ừ, bạn cứ làm tiếp nhé.',
        'stuck': 'Bạn đang vướng ở đâu? Cứ nói ra, mình cùng gỡ.',
        'nudge': 'Bạn vừa viết vừa nói giúp mình bạn đang làm gì nhé.',
        'time': 'Sắp hết giờ viết code rồi. Bạn chốt lại phần chính rồi chạy thử nhé.',
        'no_code': 'Mình chưa thấy code của bạn. Bạn viết thử cách vừa nói nhé, chưa trọn vẹn cũng được.',
        'test': 'Rồi, giờ mình kiểm tra lại. Bạn sẽ thử những đầu vào nào, và vì sao?',
        'example': 'Bạn chạy thử với ví dụ trong đề xem kết quả có đúng không?',
        'run': 'Bạn chạy thử đúng trường hợp đó xem kết quả thế nào nhé.',
        'code_help': 'Bạn thử lấy ví dụ trong đề, in giá trị sau từng bước ra xem nó bắt đầu sai ở đâu.',
        'never_mind': 'Không sao, mình sang câu khác nhé.',
        'bye': 'Vậy là xong phần live code. Cảm ơn bạn, mình sẽ gửi nhận xét ngay sau đây.',
    },
    'en': {
        'open': 'Read the problem on the screen and tell me how you understand it.',
        'next': 'Let us move on to the next problem.',
        'assume': 'You can decide that yourself, as long as you say what you assume.',
        'take_time': 'Take your time.',
        'how': 'So how would you solve it? Starting with the simplest way is fine.',
        'explain_first': 'Hold off on the code for a moment and tell me your approach first.',
        'explain': 'Can you be more specific: how would that work step by step on the example?',
        'faster': 'That gives the right result. But with a lot of data, is there a faster way?',
        'cost': 'That works. How much time and memory does it take for the size of the input?',
        'cost_again': 'Think about it once more: how many times is each item handled?',
        'before': 'Before you start, note this:',
        'write': 'Go ahead and write the code, and tell me what you are thinking as you go. Let me know when you are done.',
        'go_on': 'Sure, go on.',
        'stuck': 'Where are you stuck? Say it out loud and we will work it out.',
        'nudge': 'Please tell me what you are doing while you write.',
        'time': 'The time for writing the code is almost over. Finish the main part and try it out.',
        'no_code': 'I do not see your code yet. Write down what you just described, even if it is not complete.',
        'test': 'Good, now let us check it. Which inputs would you try, and why?',
        'example': 'Can you run it with the example from the problem and see whether the result is right?',
        'run': 'Run exactly that case and see what comes out.',
        'code_help': 'Take the example, print the values after every step and see where it starts to go wrong.',
        'never_mind': 'No problem, let us try another question.',
        'bye': 'That is the end of the live coding. Thank you, I will send you my feedback in a moment.',
    },
}

# While the candidate writes code, only words like these can be meant for the interviewer. The model then tells
# a real question from one they ask themselves; anything else is thinking aloud and costs no call.
_ADDRESSED = re.compile(
    r"\?|\b(?:cho\s+(?:em|mình|tôi)\s+hỏi|(?:anh|chị|bạn|thầy|cô)\s+ơi|được\s+(?:không|chứ)|(?:đúng|phải)\s+không|"
    r"gợi\s+ý|giúp|bí|kẹt|vướng|(?:không|chưa|chẳng|chả|ko)\s+(?:biết|hiểu|rõ|nghĩ\s+ra|nhớ)|chịu|xong|hoàn\s+thành|kiểm\s+tra\s+giúp|"
    r"hint|help|stuck|lost|no\s+idea|(?:not|\w+n['’]t)\s+(?:know|sure|understand|remember|get\s+(?:it|this))|done|finished|i\s+have\s+a\s+question|can\s+(?:i|you)|could\s+(?:i|you)|may\s+i|should\s+i|"
    r"is\s+(?:it|that)\s+(?:ok|okay|fine|right))\b", re.IGNORECASE)
_CODE_LIKE = re.compile(r'`|\w\(|==|!=|\+=|:=|\w\[|\bdef\s|\breturn\s+\w+\s*[+\-*/]')


class LiveReading(BaseModel):
    intent: Literal['question', 'repeat', 'approach', 'ready', 'start_coding', 'done', 'stuck', 'thinking', 'other']
    facts_asked: list[str] = Field(description='fact_id of every listed fact the candidate asks about now.')
    approach: str | None = Field(description='approach_id of what they describe, "other", or null.')
    cost: Literal['right', 'wrong'] | None = Field(description='Their statement about time and memory, or null.')
    edges_named: list[str] = Field(description='edge_id of every listed edge case they bring up themselves.')
    say: str | None = Field(description='What the interviewer says next, or null.')


class _OwnQuestion(BaseModel):
    question: str = Field(min_length=1)


def problem_of(task: LiveTask) -> LiveProblem:
    return PROBLEM_BY_ID[task.problem_id]


def numbered(code: str) -> str:
    return '\n'.join(f'{number}: {line}' for number, line in enumerate(code.split('\n'), 1))


def has_code(task: LiveTask, language: str) -> bool:
    """Whether anything was written beyond what the editor opened with."""
    def words(text: str) -> str:
        return ' '.join(text.split())
    return bool(task.code.strip()) and words(task.code) != words(problem_of(task).starter(language))


def task_seconds(state) -> float:
    return state.config.duration_min * 60 / len(state.live.tasks)


def step_seconds(state, *steps: LiveStep) -> float:
    return task_seconds(state) * sum(STEP_MINUTES[step] for step in steps) / sum(STEP_MINUTES.values())


def count_time(state, now: float) -> None:
    """Add the time since the last count to the step it was spent on."""
    live, spent = state.live, elapsed(state, now)
    seconds = live.task.seconds
    seconds[live.task.step] = seconds.get(live.task.step, 0) + max(0, spent - live.counted_seconds)
    live.counted_seconds = spent


def code_seconds_left(state, now: float) -> float | None:
    """A quick start leaves more time for the code; a slow one does not take it away from the tests."""
    task = state.live.task
    if task.step != 'code':
        return None
    spent = sum(task.seconds.values()) + max(0, elapsed(state, now) - state.live.counted_seconds)
    allowed = step_seconds(state, 'clarify', 'approach', 'code')
    return max(0, allowed + (EXTRA_CODE_SECONDS if 'time' in task.prompts else 0) - spent)


def live_view(state, now: float) -> LiveView | None:
    live = state.live
    if live is None or state.status not in ('ACTIVE', 'PAUSED'):
        return None
    task, language = live.task, state.config.language
    problem = problem_of(task)
    known = {*task.facts_asked, *task.facts_told}
    return LiveView(
        number=live.index + 1, total=len(live.tasks), problem_id=problem.problem_id, title=problem.title[language],
        statement=problem.statement[language], example=f'{problem.function}({problem.example})', result=problem.result,
        starter=problem.starter(language), code=task.code or problem.starter(language), step=task.step,
        facts=[fact.answer[language] for fact in problem.facts if fact.fact_id in known],
        hints=[hint[language] for hint in problem.hints[:task.hint_level]],
        code_seconds_left=code_seconds_left(state, now), output=live.output)


def new_live_state(problems: list[LiveProblem]) -> LiveState:
    return LiveState(tasks=[LiveTask(problem_id=problem.problem_id) for problem in problems])


def opening(problem: LiveProblem, language: str) -> str:
    return f"{problem.spoken[language]} {_SAY[language]['open']}"


def judged_tests(result: dict | None, code: str) -> LiveTests | None:
    """The judge's verdicts by group; None when the sandbox could not run the program."""
    if not result or result.get('verdict') == 'Judge Error' or not result.get('tests'):
        return None
    groups: dict[str, tuple[int, int]] = {}
    for test in result['tests']:
        passed, total = groups.get(test['group'], (0, 0))
        groups[test['group']] = (passed + (test['verdict'] == 'Accepted'), total + 1)
    return LiveTests(code=code, groups=groups)


class LiveCodeTurn:
    """Handles one event of a live-coding interview and says something, or stays silent."""

    def __init__(self, settings, dependencies, state, body, text: str, ctx, budget):
        self.settings, self.d, self.state, self.ctx, self.budget = settings, dependencies, state, ctx, budget
        self.body, self.text = body, text
        self.live, self.task = state.live, state.live.task
        self.problem = problem_of(self.task)
        self.language = state.config.language
        self.say = _SAY[self.language]

    async def run(self) -> GuardBlockResult | None:
        now = self.d.clock.now()
        count_time(self.state, now)
        same_problem = self.body.problem_id == self.task.problem_id
        if same_problem:
            self.task.code = self.body.code
        if elapsed(self.state, now) >= self.state.config.duration_min * 60:
            self.hear('answer')
            self.end(time_expired_decision(self.state))
            return None
        if self.body.event == 'say':
            if not self.text.strip():
                return None
            writing = self.task.step == 'code' and not self.body.asked
            blocked = await self.blocked()
            if blocked:
                return None if writing else blocked
            if writing and not _ADDRESSED.search(self.text):
                self.hear('thinking')
                return None
            try:
                # Thoughts wait in line behind each other, so an unanswered one is not worth a second model.
                reading = await self.read(self.text, seconds=REQUEST_S if writing else READ_S)
            except CoreError:
                if writing:
                    reading = None  # Nobody asked for sure, so an unread sentence is no reason to stop them.
                elif self.task.step == 'follow_up' or self.task.edges_asked:
                    # The next question is known without the answer, and the grade reads the answer itself.
                    reading = LiveReading(intent='other', facts_asked=[], approach=None, cost=None, edges_named=[], say=None)
                else:
                    raise
            if writing and (reading is None or reading.intent == 'thinking'):
                self.hear('thinking')
                return None
            self.hear('answer')
            self.note(reading)
            reply = await getattr(self, f'in_{self.task.step}')(reading)
        else:
            reply = await getattr(self, f'on_{self.body.event}')() if same_problem else None
        if reply:
            self.reply(reply)
        return None

    # --- What was said

    async def blocked(self) -> GuardBlockResult | None:
        guard = getattr(self.d, 'prompt_guard', None)
        verdict = await guard.check(self.text) if guard is not None else None
        if verdict is None or not verdict.blocked:
            return None
        reason = verdict.reason or 'prompt_injection'
        await record_event('step', 'guard', session_id=self.ctx.session_id, run_id=self.ctx.run_id,
                           details={'blocked': True, 'reason': reason, 'answer': self.text}, sink=self.d.trace)
        return GuardBlockResult(blocked=True, reason=reason, message=blocked_user_message(reason, self.language))

    def hear(self, kind: Literal['answer', 'thinking']) -> None:
        if self.body.event == 'say' and self.text.strip():
            self.state.transcript.append(Turn(
                turn_id=self.body.client_turn_id, role='user', question_id=self.task.problem_id,
                text=self.text.strip(), kind=kind, input_mode='voice'))

    def reply(self, text: str) -> None:
        self.state.pending_question = text
        self.state.transcript.append(Turn(turn_id=str(uuid4()), role='assistant',
                                          question_id=self.live.task.problem_id, text=text))

    def within(self, seconds: float):
        """A budget for one call that somebody is waiting for."""
        return replace(self.budget, timeout=min(seconds, self.budget.remaining), started=time.monotonic(),
                       request_timeout=REQUEST_S)

    async def read(self, text: str, *, wants_help: bool = False, seconds: float = READ_S) -> LiveReading:
        problem, task = self.problem, self.task
        said = [t for t in self.state.transcript if t.question_id == task.problem_id][-RECENT_TURNS:]
        data = {
            'language': self.language, 'level': self.state.config.level, 'step': task.step,
            'problem': {'statement': problem.statement[self.language],
                        'example': f'{problem.function}({problem.example}) -> {problem.result}'},
            'facts': [{'fact_id': fact.fact_id, 'about': fact.about,
                       'told': fact.fact_id in (*task.facts_asked, *task.facts_told)} for fact in problem.facts],
            'approaches': [{'approach_id': item.approach_id, 'about': item.about, 'cost': item.cost}
                           for item in problem.approaches],
            'edge_cases': [{'edge_id': edge.edge_id, 'about': edge.about} for edge in problem.edges],
            'said_before': [{'who': 'interviewer' if t.role == 'assistant' else 'candidate',
                             'text': t.text if t.role == 'assistant' else wrap_candidate_response(t.text)} for t in said],
            'code': numbered(task.code) if has_code(task, self.language) else '',
            'program_output': (self.live.output or '')[:600],
            'candidate_says': wrap_candidate_response(text) if text else '',
            'certainly_to_you': self.body.asked or task.step != 'code',
            'asks_for_help_with_the_code': wants_help,
        }
        reading = await structured(self.d.model, 'live_turn', data, LiveReading, self.settings, self.within(seconds),
                                   Redactor(self.d.privacy))
        await record_event('step', 'live_reading', session_id=self.ctx.session_id, run_id=self.ctx.run_id,
                           details={'step': task.step, **reading.model_dump()}, sink=self.d.trace)
        return reading

    def note(self, reading: LiveReading) -> None:
        """Keep what the grade is based on."""
        task, problem = self.task, self.problem
        for fact in problem.facts:
            if fact.fact_id in reading.facts_asked and fact.fact_id not in (*task.facts_asked, *task.facts_told):
                task.facts_asked.append(fact.fact_id)
        order = ('none', 'other', 'simple', 'good')
        found = next(('good' if item.good else 'simple' for item in problem.approaches
                      if item.approach_id == reading.approach), 'other' if reading.approach else 'none')
        if order.index(found) > order.index(task.approach):
            task.approach = found
            task.cost = 'unknown'
        if reading.cost and task.cost != 'right':
            task.cost = reading.cost
        for edge in problem.edges:
            if edge.edge_id in reading.edges_named and edge.edge_id not in (*task.edges_named, *task.edges_asked):
                task.edges_named.append(edge.edge_id)

    # --- What to say

    def usable(self, text: str | None) -> str | None:
        """The model's sentence, unless it cannot be read aloud or gives code away."""
        text = ' '.join((text or '').split())
        wrong_language = (not has_vietnamese_diacritics(text) if self.language == 'vi' else has_vietnamese_prose(text))
        return None if not text or wrong_language or too_long_to_hear(text) or _CODE_LIKE.search(text) else text

    def once(self, prompt: str) -> bool:
        """True the first time the interviewer wants to say this about the problem."""
        if prompt in self.task.prompts:
            return False
        self.task.prompts.append(prompt)
        return True

    def over(self, step: LiveStep) -> bool:
        return self.task.seconds.get(step, 0) >= step_seconds(self.state, step)

    def answer(self, reading: LiveReading) -> str | None:
        """What the candidate asked about the problem, answered from what we know about it."""
        facts = [fact.answer[self.language] for fact in self.problem.facts if fact.fact_id in reading.facts_asked]
        if facts:
            return ' '.join(facts)
        if reading.intent == 'repeat':
            return self.problem.spoken[self.language]
        if reading.intent == 'question':
            return self.usable(reading.say) or self.say['assume']
        return None

    async def in_clarify(self, reading: LiveReading) -> str:
        answer, over = self.answer(reading), self.over('clarify')
        if reading.approach or reading.intent in ('approach', 'start_coding', 'stuck'):
            self.task.step = 'approach'
            return await self.in_approach(reading)
        if not over:
            if answer:
                return answer
            if reading.intent == 'thinking':
                return self.say['take_time']
        self.task.step = 'approach'
        return ' '.join(part for part in (answer, self.say['how']) if part)

    async def in_approach(self, reading: LiveReading) -> str:
        task, answer = self.task, self.answer(reading)
        if self.over('approach'):
            told = self.hint(3) if task.approach in ('none', 'other') else None
            return ' '.join(part for part in (answer, told, self.to_code()) if part)
        if answer:
            return answer
        if reading.intent == 'thinking':
            return self.say['take_time']
        if reading.intent == 'stuck':
            return await self.help(reading)
        if task.approach in ('none', 'other'):
            if reading.intent == 'start_coding':
                return self.say['explain_first'] if self.once('explain') else self.to_code()
            return self.usable(reading.say) or self.say['explain']
        if task.approach == 'simple':
            if self.once('faster'):
                return self.say['faster']
            return self.to_code() if reading.intent == 'start_coding' else await self.help(reading)
        if task.cost == 'unknown' and reading.intent != 'start_coding' and self.once('cost'):
            return self.say['cost']
        if task.cost == 'wrong' and self.once('cost_again'):
            return self.say['cost_again']
        return self.to_code()

    def to_code(self) -> str:
        """What a wrong guess would spoil is said now; asking for it earlier would have counted."""
        task = self.task
        task.step = 'code'
        missing = [fact for fact in self.problem.facts if fact.needed and fact.fact_id not in task.facts_asked]
        task.facts_told = [fact.fact_id for fact in missing]
        notes = [self.say['before'], *(fact.answer[self.language] for fact in missing)] if missing else []
        return ' '.join([*notes, self.say['write']])

    async def in_code(self, reading: LiveReading) -> str:
        if reading.intent == 'done':
            return await self.to_test()
        if answer := self.answer(reading):
            return answer
        if reading.intent == 'stuck':
            return await self.help(reading)
        return self.usable(reading.say) or self.say['go_on']

    def hint(self, level: int) -> str:
        self.task.hint_level = max(self.task.hint_level, level)
        return self.problem.hints[level - 1][self.language]

    async def help(self, reading: LiveReading | None = None) -> str:
        """The next hint about the approach, or help with the code once the approach is known."""
        task = self.task
        needs_approach = task.approach != 'good' if task.step in ('clarify', 'approach') else task.approach in ('none', 'other')
        if needs_approach and task.hint_level < 3:
            text = self.hint(task.hint_level + 1)
            if task.hint_level == 3 and task.step in ('clarify', 'approach'):
                text = f'{text} {self.to_code()}'
            return text
        if task.step in ('clarify', 'approach'):
            return self.to_code()
        task.code_hints += 1
        if reading is None and self.d.model:
            try:
                reading = await self.read('', wants_help=True, seconds=QUESTION_S)
            except CoreError:
                pass  # Our own advice is below.
        return self.usable(reading.say if reading else None) or self.say['code_help']

    async def to_test(self) -> str:
        if not has_code(self.task, self.language):
            return self.say['no_code']
        self.task.step = 'test'
        await self.start_tests()
        return self.say['test']

    async def in_test(self, reading: LiveReading) -> str:
        task = self.task
        if answer := self.answer(reading):
            return answer
        await self.collect_tests()
        groups = task.tests.groups if task.tests and task.tests.code == task.code else {}
        failing = {group for group, (passed, total) in groups.items() if passed < total}
        if not self.over('test') and reading.intent != 'done':
            if 'basic' in failing and self.once('example'):
                return self.say['example']
            if task.edges_asked and task.edges_asked[-1] in failing and self.once('run'):
                return self.say['run']
            if len(task.edges_asked) < MAX_EDGES_ASKED:
                left = [edge for edge in self.problem.edges if edge.edge_id not in task.edges_asked]
                wrong = [edge for edge in left if edge.edge_id in failing]
                new = [edge for edge in left if edge.edge_id not in task.edges_named]
                if wrong or new:
                    edge = (wrong or new)[0]
                    task.edges_asked.append(edge.edge_id)
                    return edge.ask[self.language]
        return await self.to_follow_up()

    async def to_follow_up(self) -> str:
        self.task.step = 'follow_up'
        question = await self.own_question() or self.problem.follow_ups[0][self.language]
        self.task.follow_ups.append(question)
        return question

    async def own_question(self) -> str | None:
        """A question about the candidate's own lines; the authored ones are there when it does not hold."""
        try:
            written = await structured(self.d.model, 'live_question', {
                'language': self.language, 'level': self.state.config.level,
                'problem': self.problem.statement[self.language], 'code': numbered(self.task.code),
                'already_asked': [t.text for t in self.state.transcript
                                  if t.role == 'assistant' and t.question_id == self.task.problem_id],
            }, _OwnQuestion, self.settings, self.within(QUESTION_S), Redactor(self.d.privacy))
        except CoreError:
            return None
        return self.usable(written.question)

    async def in_follow_up(self, reading: LiveReading) -> str | None:
        task, spent = self.task, sum(self.task.seconds.values())
        answer = self.answer(reading)
        if spent < task_seconds(self.state):
            if answer:
                return answer
            left = [text[self.language] for text in self.problem.follow_ups if text[self.language] not in task.follow_ups]
            if len(task.follow_ups) < MAX_FOLLOW_UPS and left:
                task.follow_ups.append(left[0])
                return f"{self.say['never_mind']} {left[0]}" if reading.intent == 'stuck' else left[0]
        return self.next_task()

    def next_task(self) -> str | None:
        if self.live.index + 1 < len(self.live.tasks):
            self.live.index += 1
            self.live.output = None
            self.state.question_index = self.live.index
            return f"{self.say['next']} {opening(problem_of(self.live.task), self.language)}"
        self.end(TurnDecision(action='end', reason='Interview complete', utterance=self.say['bye']))
        return None

    def end(self, decision: TurnDecision) -> None:
        self.reply(decision.utterance)
        self.state.last_decision, self.state.pending_question = decision, None
        stop_clock(self.state, self.d.clock.now())
        self.state.status = 'FINISHING'

    # --- Hidden tests: started when the code is ready, read at the next turn, so nobody waits for them

    async def start_tests(self) -> None:
        sandbox = getattr(self.d, 'coding_sandbox', None)
        if sandbox is not None:
            self.task.judge_code = self.task.code
            self.task.judge_job = await sandbox.start_judging(self.ctx, self.task.problem_id, self.task.code)

    async def collect_tests(self) -> None:
        task = self.task
        if task.judge_job:
            result = await self.d.coding_sandbox.judged(self.ctx, task.judge_job)
            if result is None:
                return
            task.judge_job, task.tests = None, judged_tests(result, task.judge_code)
        if task.judge_code != task.code:
            await self.start_tests()

    # --- Things that happen without speech

    async def on_save(self) -> None:
        return None

    async def on_done(self) -> str | None:
        if self.task.step in ('test', 'follow_up'):
            return None
        return await self.to_test()

    async def on_hint(self) -> str:
        if self.state.config.mode != 'practice' or self.task.step in ('test', 'follow_up'):
            raise CoreError('INVALID_TRANSITION', status=409)
        if self.task.code_hints >= MAX_CODE_HINTS:
            raise CoreError('HINT_LIMIT_REACHED', status=429)
        return await self.help()

    async def on_idle(self) -> str | None:
        if self.task.step != 'code':
            return None
        if self.once('stuck'):
            return self.say['stuck']
        return await self.help() if self.task.code_hints < MAX_CODE_HINTS else None

    async def on_silent(self) -> str | None:
        if self.task.step != 'code' or self.live.nudges >= MAX_NUDGES:
            return None
        self.live.nudges += 1
        return self.say['nudge']

    async def on_time(self) -> str | None:
        if self.task.step != 'code' or code_seconds_left(self.state, self.d.clock.now()) > 5:
            return None
        if self.once('time'):
            return self.say['time']
        if has_code(self.task, self.language):
            return await self.to_test()
        return self.next_task()
