import asyncio
import json
import math
import unicodedata
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest

from interview_app.main import create_application
from interview_core.config import CoreSettings
from interview_core.contracts import (BankQuestion, CallContext, CompetencyProfile, CompetencyProfileDraft,
                                      EvidenceChunk, OpeningTranslations, Question, Scenario, ScenarioReview,
                                      Section, SectionAllocation, SessionConfig, SourceBundle, SourceDocument,
                                      SourceRef, SourceVersion)
from interview_core.errors import CoreError
from interview_core.llm import Budget
from interview_core.planning import PreparationWorkflow, allocate_scenario, plan_bank_openers
from interview_core.sources import validate_scenario, validate_scenario_review
from interview_core.telemetry import MemoryTraceSink


def make_profile(weights, gaps=()):
    return CompetencyProfile.model_validate({
        'role': 'Backend',
        'target_level': 'junior',
        'required_competencies': [
            {'competency_id': f'c{i}', 'weight': weight,
             'source_ref': {'source_id': 'jd', 'version': '1', 'chunk_id': 'jd', 'quote': 'Build APIs.'}}
            for i, weight in enumerate(weights)
        ],
        'gaps_to_probe': list(gaps),
    })


@pytest.mark.parametrize('weights,gaps,duration,expected', [
    ([1, 1, 1], [], 30, [2, 2, 2]),
    ([2, 1], ['c1'], 30, [3, 3]),
    ([2, 2], ['c1'], 30, [2, 4]),
    ([0.3, 0.3, 0.4], ['c2'], 60, [3, 3, 6]),
    ([7], [], 30, [6]),
    ([1] * 8, [], 10, [1] * 8),
    ([1] * 13, [], 60, 'SCENARIO_COMPETENCY_LIMIT'),
    ([math.inf], [], 30, 'INVALID_SCENARIO_WEIGHT'),
])
def test_allocate_scenario(weights, gaps, duration, expected):
    profile = make_profile(weights, gaps)
    if isinstance(expected, str):
        with pytest.raises(CoreError, match=expected):
            allocate_scenario(profile, duration)
        return
    allocation = allocate_scenario(profile, duration)
    assert allocation == allocate_scenario(profile, duration)
    assert [section.competency_id for section in allocation] == [f'c{i}' for i in range(len(weights))]
    assert [section.question_count for section in allocation] == expected
    seconds = [section.time_budget_min * 60 for section in allocation]
    assert all(value > 0 and value == pytest.approx(round(value)) for value in seconds)
    assert sum(seconds) == pytest.approx(duration * 60)
    assert all(expected[i] >= expected[j] for i, a in enumerate(weights)
               for j, b in enumerate(weights) if a > b)


def test_allocation_leaves_time_to_probe_when_bank_is_small():
    allocation = allocate_scenario(make_profile([2, 1]), 60, question_limits={'c0': 3})

    assert [section.question_count for section in allocation] == [3, 3]
    assert sum(section.time_budget_min for section in allocation) == 60

    single = allocate_scenario(make_profile([1]), 60, question_limits={'c0': 3})
    assert [(s.question_count, s.time_budget_min) for s in single] == [(3, 60)]


def preparation(*, bank_rows, change_question=None, change_review=None, tool_limit=15,
                request_limit=12, cv_text='Built REST services.'):
    config = SessionConfig(role='Backend', level='junior', language='en', duration_min=10,
                           cv_id='cv', jd_id='jd', consent_ref='consent')
    state = SimpleNamespace(config=config, status='PREPARING', scenario=None)
    cv = dict(source_id='cv', version='1', chunk_id='cv', quote=cv_text)
    jd = dict(source_id='jd', version='1', chunk_id='jd', quote='Build APIs.')
    anchor = dict(question_id='bank-api', competency_id='c0', type='technical', level='junior',
                  language='en', bank_version='1', text='How would you design an API?')
    profile = make_profile([2, 1]).model_dump()
    profile['evidence_in_cv'] = [dict(competency_id='c0', strength='strong', source_ref=cv),
                                 dict(competency_id='c1', strength='weak', source_ref=dict(cv, quote='Invented.'))]
    payloads = []
    reviews = []

    async def model_output(messages, schema, budget):
        budget.model_request()
        data = json.loads(messages[-1].content)['untrusted_data']
        if schema is CompetencyProfileDraft:
            return schema.model_validate(profile)
        if schema is ScenarioReview:
            reviews.append(data)
            checks = [
                dict(question_id=q['question_id'], competency_ok=True, level_ok=True,
                     anchor_ok=True, evidence_ok=True, protected_attribute_question=False,
                     gap_probe_ok=q['competency_id'] == 'c1', duplicate_of=None, reason='OK')
                for section in data['scenario']['sections'] for q in section['questions']
            ]
            # The review sees the whole scenario: opening bank questions and personalized ones.
            assert [a['competency_id'] for a in data['allocation']] == ['c0', 'c1']
            assert data['gaps_to_probe'][0] == 'c1'
            assert all(q['text'] for q in data['questions'])
            assert {c['ref']['source_id'] for c in data['chunks']} == {'cv'}
            if change_review:
                change_review(checks, len(reviews))
            return schema.model_validate(dict(questions=checks))
        if schema is OpeningTranslations:
            # Opening bank rows in another language are translated before planning.
            return schema.model_validate(dict(items=[
                dict(question_id=q['question_id'], text='Bạn sẽ thiết kế API như thế nào?')
                for q in data['questions']]))
        assert schema is Scenario
        payloads.append(data)
        questions = [
            dict(question_id='q1', competency_id='c0', source='bank-api', text=anchor['text']),
            dict(question_id='q2', competency_id='c1', source='generated', based_on=None,
                 source_refs=[cv], text='How would you test a REST service?'),
        ]
        if change_question:
            change_question(data, questions, anchor)
        # The planner writes only the personalized slots in its allocation; the application adds
        # the opening bank questions (here c0's 'bank-api') itself.
        planned = {item['competency_id']: item for item in data['allocation']}
        sections = [
            dict(competency_id=q['competency_id'], time_budget_min=planned[q['competency_id']]['time_budget_min'],
                 questions=[q])
            for q in questions if q['competency_id'] in planned
        ]
        return schema.model_validate(dict(role='Backend', level='junior', duration_min=10,
                                          sections=sections))

    async def search(ctx, ids, level, language, limit, **_options):
        return await bank_rows(ids, anchor)

    dependencies = SimpleNamespace(
        privacy=SimpleNamespace(redact_text=AsyncMock(side_effect=lambda text: text)),
        trace=None,
        source=SimpleNamespace(load_sources=AsyncMock(return_value=dict(status='ready', documents=[
            dict(source=dict(source_id=kind, version='1', kind=kind),
                 chunks=[dict(ref=ref, text=ref['quote'])], complete=True, redacted=True)
            for kind, ref in [('cv', cv), ('jd', jd)]
        ]))),
        knowledge=SimpleNamespace(
            get_competencies=AsyncMock(return_value=dict(version='1', competencies=[
                dict(competency_id='c0', level='junior', description='API design'),
                dict(competency_id='c1', level='junior', description='Service testing'),
            ])),
            search_questions=AsyncMock(side_effect=search),
        ),
        model=SimpleNamespace(count_tokens=AsyncMock(return_value=1), structured=model_output),
    )
    context = CallContext(owner_id='owner', session_id='session', run_id='run', operation_id='prepare')
    workflow = PreparationWorkflow(CoreSettings(require_grounded_questions=True), dependencies)
    return state, payloads, dependencies, workflow.prepare(state, context, Budget(
        max_tools=tool_limit, max_requests=request_limit,
    ))


def service_test_anchor(anchor):
    return dict(anchor, competency_id='c1', question_id='bank-test',
                text='How do you test that an API rejects invalid input?')


@pytest.mark.parametrize('case', ['mixed', 'wrong_source', 'wrong_type', 'missing', 'timeout', 'budget', 'metadata'])
def test_retrieval_and_question_sources(case):
    async def rows(ids, anchor):
        if ids == ['c0', 'c1']:
            return [anchor]
        assert ids == ['c1']
        if case == 'timeout':
            raise TimeoutError
        if case == 'metadata':
            return [anchor]
        if case == 'missing':
            return []
        return [service_test_anchor(anchor)]

    def change(data, questions, anchor):
        if case == 'missing':
            return
        questions[1]['based_on'] = 'bank-test'
        if case == 'wrong_source' and 'validation_error' not in data:
            questions[1].update(based_on='invented', type='behavioral', text='Tell me about a team.')
        elif case == 'wrong_type':
            questions[1].update(type='behavioral')  # Corrected from the anchor, without another model call.
        elif case == 'wrong_source':
            assert data['validation_error'] == 'INVALID_QUESTION_SOURCE'
            rejected = data['rejected_scenario']['sections'][0]['questions'][0]
            assert rejected['based_on'] == 'invented'
            assert rejected['type'] == 'behavioral'
            assert data['validation_detail']['question_id'] == 'q2'
            assert data['validation_detail']['valid_bank_questions'] == [service_test_anchor(anchor)]

    state, payloads, dependencies, run = preparation(bank_rows=rows, change_question=change,
                                                      tool_limit=3 if case == 'budget' else 15)
    search = dependencies.knowledge.search_questions
    errors = {'timeout': 'DEPENDENCY_UNAVAILABLE', 'budget': 'TOOL_BUDGET_EXCEEDED',
              'metadata': 'QUESTION_BANK_METADATA_MISMATCH'}
    if case in errors:
        with pytest.raises(CoreError, match=errors[case]):
            asyncio.run(run)
        assert state.status == 'PREPARING' and state.scenario is None
        assert not payloads
        # session language, other-language rows for thin competencies, then the missing one alone
        assert search.await_count == (1 if case == 'budget' else 3)
        return
    assert asyncio.run(run) == 'ready'
    assert [(call.args[1], call.args[3]) for call in search.await_args_list] == [
        (['c0', 'c1'], 'en'), (['c0', 'c1'], 'vi'), (['c1'], 'en')]
    bank, generated = state.scenario.questions
    assert bank.source == 'bank-api' and bank.based_on is None and not bank.source_refs
    assert generated.based_on == (None if case == 'missing' else 'bank-test')
    assert generated.source_refs[0].source_id == 'cv'
    assert state.warnings == ['PROFILE_EVIDENCE_DROPPED:c1'] + (
        ['QUESTION_BANK_MISSING:c1'] if case == 'missing' else []
    )
    if case == 'wrong_type':
        assert len(payloads) == 1 and generated.type == 'technical'
    if case == 'wrong_source':
        assert len(payloads) == 2 and payloads[0]['allocation'] == payloads[1]['allocation']


def test_canonicalize_nfd_citation_from_legacy_chunk():
    original = unicodedata.normalize('NFD', 'Đã xây dựng  REST API.')

    async def rows(ids, anchor):
        return [anchor, service_test_anchor(anchor)]

    def change(data, questions, anchor):
        questions[1]['based_on'] = 'bank-test'
        questions[1]['source_refs'][0].update(quote='Đã xây dựng REST API', chunk_id='wrong')

    state, _, _, run = preparation(bank_rows=rows, change_question=change, cv_text=original)
    assert asyncio.run(run) == 'ready'
    ref = state.scenario.questions[1].source_refs[0]
    assert ref.quote == original.rstrip('.')
    assert ref.chunk_id == 'cv' and ref.version == '1'


@pytest.mark.parametrize('case', [
    'competency_ok', 'level_ok', 'anchor_ok', 'evidence_ok', 'protected_attribute_question',
    'duplicate_of', 'missing_id', 'extra_id', 'invalid_duplicate', 'gap_probe_ok', 'repair', 'budget', 'no_bank_question',
])
def test_review_controls_ready(case):
    async def rows(ids, anchor):
        found = [anchor, *([service_test_anchor(anchor)] if case != 'no_bank_question' else [])]
        return [row for row in found if row['competency_id'] in ids]

    def change(data, questions, anchor):
        questions[1]['based_on'] = 'bank-test' if case != 'no_bank_question' else None
        if case in {'evidence_ok', 'repair', 'budget'} and 'validation_error' not in data:
            questions[1]['text'] = 'How did you use Cypress to test your REST services?'
        if 'validation_error' in data:
            assert data['validation_error'] == 'INVALID_SCENARIO_REVIEW'
            assert data['validation_detail']
            if case == 'repair':
                assert data['rejected_scenario']['sections'][0]['questions'][0]['text'].startswith('How did')

    def review(checks, attempt):
        if case == 'repair' and attempt > 1:
            return
        if case == 'missing_id':
            checks.pop()
        elif case == 'extra_id':
            checks.append(dict(checks[1], question_id='absent'))
        elif case in {'duplicate_of', 'invalid_duplicate'}:
            checks[1]['duplicate_of'] = 'opening-1' if case == 'duplicate_of' else 'q2'
        elif case == 'protected_attribute_question':
            checks[1][case] = True
        else:
            checks[1]['evidence_ok' if case in {'repair', 'budget', 'no_bank_question'} else case] = False
            checks[1]['reason'] = 'Question failed semantic review.'

    state, payloads, _, run = preparation(
        bank_rows=rows, change_question=change, change_review=review,
        request_limit=3 if case == 'budget' else 12,
    )
    if case == 'repair':
        assert asyncio.run(run) == 'ready'
        assert state.status == 'READY' and state.scenario.questions[1].question_id == 'q2'
        assert len(payloads) == 2
    elif case not in {'missing_id', 'extra_id', 'budget', 'no_bank_question'}:
        # Rejected twice: the bank question of the competency is asked as written, instead of failing.
        assert asyncio.run(run) == 'ready'
        question = state.scenario.questions[1]
        assert (question.competency_id, question.source, question.source_refs) == ('c1', 'bank-test', [])
        assert 'SCENARIO_BANK_FALLBACK:c1' in state.warnings and len(payloads) == 2
    else:
        code = 'MODEL_BUDGET_EXCEEDED' if case == 'budget' else 'INVALID_SCENARIO_REVIEW'
        with pytest.raises(CoreError, match=code):
            asyncio.run(run)
        assert state.status == 'PREPARING' and state.scenario is None
        assert len(payloads) == (1 if case == 'budget' else 4)


def test_session_api_keeps_citations_with_current_question(memory_store):
    async def rows(ids, anchor):
        return [anchor] if 'c0' in ids else []

    state, _, dependencies, unused_run = preparation(bank_rows=rows)
    unused_run.close()
    app = create_application(
        store=memory_store,
        source=dependencies.source, knowledge=dependencies.knowledge, model=dependencies.model,
        settings=CoreSettings(mode='demo', require_grounded_questions=True, max_tools=15),
    )

    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
            issued = (await client.post('/api/v1/consent', json={'accepted': True})).json()
            auth = {'Authorization': f"Bearer {issued['token']}"}
            created = await client.post(
                '/core/v1/sessions', headers=dict(auth, **{'Idempotency-Key': 'create'}),
                json=state.config.model_copy(update={'consent_ref': issued['consent_ref']}).model_dump(),
            )
            assert created.status_code == 201, created.json()
            url = f"/core/v1/sessions/{created.json()['session_id']}"

            async def post(action, revision, **body):
                return await client.post(
                    f'{url}/{action}', headers=dict(auth, **{'Idempotency-Key': f'{action}-{revision}'}),
                    json=dict(expected_revision=revision, **body),
                )

            assert (await post('start', 0)).status_code == 409
            prepared = await post('prepare', 0)
            assert prepared.status_code == 200, prepared.json()
            ready = prepared.json()
            assert ready['status'] == 'READY'
            assert 'QUESTION_BANK_MISSING:c1' in ready['warnings']
            assert ready['scenario_preview']['language'] == 'en'
            assert [row['competency_id'] for row in ready['scenario_preview']['sections']] == ['c0', 'c1']
            started = (await post('start', ready['revision'],
                                  scenario_digest=ready['scenario_preview']['scenario_digest'])).json()
            assert started['question_id'] == 'opening-1' and started['citations'] == []
            assert started['bank_question_id'] == 'bank-api'
            answered = await post('turns', started['revision'], answer='skip',
                                  answer_to_question_id='opening-1', client_turn_id='answer')
            assert answered.status_code == 200, answered.json()
            advanced = answered.json()
            assert advanced['question_id'] == 'q2'
            expected = [{'kind': 'cv', 'quote': 'Built REST services.', 'label': None, 'url': None, 'code': None}]
            assert advanced['citations'] == expected
            paused = (await post('pause', advanced['revision'])).json()
            resumed = (await post('resume', paused['revision'])).json()
            reloaded = (await client.get(url, headers=auth)).json()
            for view in (paused, resumed, reloaded):
                assert view['question_id'] == 'q2' and view['citations'] == expected

    asyncio.run(run())


def test_recovers_explicit_bank_anchor_for_vietnamese_translation():
    async def rows(ids, anchor):
        return [anchor, service_test_anchor(anchor)]

    def change(data, questions, anchor):
        questions[0]['text'] = 'Bạn sẽ thiết kế API như thế nào?'
        questions[1].update(based_on='bank-test', text='Bạn sẽ kiểm tra dữ liệu đầu vào sai như thế nào?')

    state, payloads, _, run = preparation(bank_rows=rows, change_question=change)
    state.config.language = 'vi'
    assert asyncio.run(run) == 'ready'
    assert len(payloads) == 1
    # The English opening row is translated by the application, not copied by the planner.
    translation = state.scenario.questions[0]
    assert translation.source == 'generated' and translation.based_on == 'bank-api'
    assert translation.source_refs == [] and translation.text == 'Bạn sẽ thiết kế API như thế nào?'
    assert all(a['competency_id'] != 'c0' for a in payloads[0]['allocation'])


def test_requests_correction_for_unverified_vietnamese_citation():
    async def rows(ids, anchor):
        return [anchor, service_test_anchor(anchor)]

    def change(data, questions, anchor):
        questions[0]['text'] = 'Bạn sẽ thiết kế API như thế nào?'
        questions[1].update(based_on='bank-test', text='Bạn sẽ kiểm tra dữ liệu đầu vào sai như thế nào?')
        if 'validation_error' not in data:
            questions[1]['source_refs'] = [dict(questions[1]['source_refs'][0], quote='Unverified Kubernetes experience.')]
        else:
            assert data['validation_error'] == 'INVALID_QUESTION_SOURCE'
            assert data['validation_detail']['reason'] == 'invalid_document_citation'

    state, payloads, _, run = preparation(bank_rows=rows, change_question=change)
    state.config.language = 'vi'
    assert asyncio.run(run) == 'ready'
    assert len(payloads) == 2
    assert state.scenario.questions[1].source_refs[0].quote == 'Built REST services.'


def test_short_session_with_weak_competency_caps_question_explosion():
    profile = make_profile([1, 1, 1, 1, 1], gaps=['c0'])
    allocation = allocate_scenario(profile, 10, weak_competencies=['c0'])
    assert sum(section.question_count for section in allocation) == 5
    assert all(section.question_count == 1 for section in allocation)


def test_plan_bank_openers_preserves_personalized_slot_for_gaps_and_review_does_not_deadlock():
    allocation = [
        SectionAllocation(competency_id='c0', question_count=1, time_budget_min=5),
        SectionAllocation(competency_id='c1', question_count=1, time_budget_min=5),
    ]
    planned = plan_bank_openers(
        allocation,
        {'c0': 2.0, 'c1': 1.0},
        {'c0': 3, 'c1': 3},
        gaps={'c0'},
    )
    assert [item.bank_question_count for item in planned] == [0, 1]

    scenario = Scenario(
        role='Backend',
        level='junior',
        duration_min=10,
        sections=[
            Section(
                competency_id='c0',
                time_budget_min=5,
                questions=[
                    Question(
                        question_id='opening-1',
                        competency_id='c0',
                        source='bank-api',
                        text='How would you design an API?',
                    )
                ],
            ),
            Section(
                competency_id='c1',
                time_budget_min=5,
                questions=[
                    Question(
                        question_id='q2',
                        competency_id='c1',
                        source='generated',
                        based_on='bank-test',
                        text='How do you test invalid input?',
                    )
                ],
            ),
        ],
    )
    review = ScenarioReview(questions=[
        dict(question_id='opening-1', competency_ok=True, level_ok=True, anchor_ok=True,
             evidence_ok=True, protected_attribute_question=False, gap_probe_ok=False,
             duplicate_of=None, reason='Generic bank question.'),
        dict(question_id='q2', competency_ok=True, level_ok=True, anchor_ok=True,
             evidence_ok=True, protected_attribute_question=False, gap_probe_ok=True,
             duplicate_of=None, reason='OK'),
    ])
    # c0 only has immutable verbatim opener opening-1, so review must not deadlock on unprobed c0.
    validate_scenario_review(scenario, review, ['c0'], {'opening-1'})


def test_translated_opener_rejected_by_review_is_demoted_and_traced():
    config = SessionConfig(role='Backend', level='junior', language='vi', duration_min=10,
                           cv_id='cv', jd_id='jd', consent_ref='consent')
    state = SimpleNamespace(config=config, status='PREPARING', scenario=None)
    cv = dict(source_id='cv', version='1', chunk_id='cv', quote='Built REST services.')
    jd = dict(source_id='jd', version='1', chunk_id='jd', quote='Build APIs.')
    anchor_c0 = dict(question_id='bank-api', competency_id='c0', type='technical', level='junior',
                     language='en', bank_version='1', text='How would you design an API?')
    anchor_c1 = dict(question_id='bank-test', competency_id='c1', type='technical', level='junior',
                     language='en', bank_version='1', text='How do you test invalid input?')
    profile = make_profile([2, 1], gaps=['c1']).model_dump()
    profile['evidence_in_cv'] = [dict(competency_id='c0', strength='strong', source_ref=cv)]

    planner_calls = []
    review_calls = 0

    async def model_output(messages, schema, budget):
        nonlocal review_calls
        budget.model_request()
        data = json.loads(messages[-1].content)['untrusted_data']
        if schema is CompetencyProfileDraft:
            return schema.model_validate(profile)
        if schema is OpeningTranslations:
            return schema.model_validate(dict(items=[
                dict(question_id=q['question_id'], text='Bạn thiết kế API như thế nào?')
                for q in data['questions']
            ]))
        if schema is ScenarioReview:
            review_calls += 1
            checks = []
            for section in data['scenario']['sections']:
                for q in section['questions']:
                    bad_opener = review_calls == 1 and q['question_id'] == 'opening-1'
                    checks.append(dict(
                        question_id=q['question_id'],
                        competency_ok=True,
                        level_ok=True,
                        anchor_ok=not bad_opener,
                        evidence_ok=True,
                        protected_attribute_question=False,
                        gap_probe_ok=q['competency_id'] == 'c1',
                        duplicate_of=None,
                        reason='Bad translation' if bad_opener else 'OK',
                    ))
            return schema.model_validate(dict(questions=checks))
        assert schema is Scenario
        planner_calls.append(data)
        planned = {item['competency_id']: item for item in data['allocation']}
        sections = []
        if 'c0' in planned:
            sections.append(dict(
                competency_id='c0',
                time_budget_min=planned['c0']['time_budget_min'],
                questions=[dict(
                    question_id='q1-personalized',
                    competency_id='c0',
                    source='generated',
                    based_on='bank-api',
                    source_refs=[cv],
                    text='Từ dịch vụ REST bạn đã làm, bạn thiết kế API và mã lỗi như thế nào?',
                )],
            ))
        if 'c1' in planned:
            sections.append(dict(
                competency_id='c1',
                time_budget_min=planned['c1']['time_budget_min'],
                questions=[dict(
                    question_id='q2',
                    competency_id='c1',
                    source='generated',
                    based_on='bank-test',
                    source_refs=[jd],
                    text='Bạn kiểm tra đầu vào không hợp lệ khi xây dựng API ra sao?',
                )],
            ))
        return schema.model_validate(dict(role='Backend', level='junior', duration_min=10, sections=sections))

    trace_sink = MemoryTraceSink()
    dependencies = SimpleNamespace(
        privacy=SimpleNamespace(redact_text=AsyncMock(side_effect=lambda text: text)),
        trace=trace_sink,
        source=SimpleNamespace(load_sources=AsyncMock(return_value=dict(status='ready', documents=[
            dict(source=dict(source_id=kind, version='1', kind=kind),
                 chunks=[dict(ref=ref, text=ref['quote'])], complete=True, redacted=True)
            for kind, ref in [('cv', cv), ('jd', jd)]
        ]))),
        knowledge=SimpleNamespace(
            get_competencies=AsyncMock(return_value=dict(version='1', competencies=[
                dict(competency_id='c0', level='junior', title=None, description='API design and validation'),
                dict(competency_id='c1', level='junior', title='Kiểm thử dịch vụ', description='Service testing'),
            ])),
            search_questions=AsyncMock(return_value=[anchor_c0, anchor_c1]),
        ),
        model=SimpleNamespace(count_tokens=AsyncMock(return_value=1), structured=model_output),
    )
    context = CallContext(owner_id='owner', session_id='session', run_id='run', operation_id='prepare')
    workflow = PreparationWorkflow(CoreSettings(require_grounded_questions=True), dependencies)
    assert asyncio.run(workflow.prepare(state, context, Budget(max_tools=15, max_requests=12))) == 'ready'
    assert len(planner_calls) == 2
    assert 'c0' not in {item['competency_id'] for item in planner_calls[0]['allocation']}
    assert 'c0' in {item['competency_id'] for item in planner_calls[1]['allocation']}
    assert state.scenario.questions[0].question_id == 'q1-personalized'
    assert any(ev.node == 'scenario_validation' and ev.status == 'error' for ev in trace_sink.events)


def test_validate_scenario_rejects_cited_verbatim_when_bank_question_count_is_zero():
    ref = SourceRef(source_id='jd', version='1', chunk_id='jd-1', quote='Build APIs.')
    config = SessionConfig(role='Backend', level='junior', language='en', duration_min=10,
                           cv_id='cv', jd_id='jd', consent_ref='consent')
    profile = make_profile([1])
    bank = [BankQuestion(question_id='bank-api', competency_id='c0', level='junior',
                         language='en', text='How would you design an API?', bank_version='1')]
    bundle = SourceBundle(status='ready', documents=[
        SourceDocument(source=SourceVersion(kind='jd', source_id='jd', version='1'),
                       chunks=[EvidenceChunk(ref=ref, text='Build APIs.')], complete=True, redacted=True),
    ])
    allocation = [SectionAllocation(competency_id='c0', question_count=1, time_budget_min=10, bank_question_count=0)]
    scenario = Scenario(
        role='Backend', level='junior', duration_min=10,
        sections=[Section(
            competency_id='c0', time_budget_min=10,
            questions=[Question(question_id='q1', competency_id='c0', source='bank-api',
                                source_refs=[ref], text='How would you design an API?')],
        )],
    )
    with pytest.raises(CoreError, match='INVALID_SCENARIO_PHASES'):
        validate_scenario(scenario, profile, bank, bundle, config, allocation=allocation)


def test_vietnamese_section_title_fallback_does_not_use_long_description():
    config = SessionConfig(role='Backend', level='junior', language='vi', duration_min=10,
                           cv_id='cv', jd_id='jd', consent_ref='consent')
    state = SimpleNamespace(config=config, status='PREPARING', scenario=None)
    cv = dict(source_id='cv', version='1', chunk_id='cv', quote='Built REST services.')
    jd = dict(source_id='jd', version='1', chunk_id='jd', quote='Build APIs.')
    anchor = dict(question_id='bank-api', competency_id='c0', type='technical', level='junior',
                  language='vi', bank_version='1', text='Bạn thiết kế API như thế nào?')
    profile = make_profile([1]).model_dump()
    long_desc = 'Mô tả năng lực rất dài bằng tiếng Việt để kiểm tra không bị ghi đè làm tiêu đề.'

    async def model_output(messages, schema, budget):
        budget.model_request()
        data = json.loads(messages[-1].content)['untrusted_data']
        if schema is CompetencyProfileDraft:
            return schema.model_validate(profile)
        if schema is ScenarioReview:
            return schema.model_validate(dict(questions=[
                dict(question_id=q['question_id'], competency_ok=True, level_ok=True, anchor_ok=True,
                     evidence_ok=True, protected_attribute_question=False, gap_probe_ok=True,
                     duplicate_of=None, reason='OK')
                for section in data['scenario']['sections'] for q in section['questions']
            ]))
        assert schema is Scenario
        return schema.model_validate(dict(
            role='Backend', level='junior', duration_min=10,
            sections=[dict(
                competency_id='c0',
                title='API Design',
                time_budget_min=data['allocation'][0]['time_budget_min'],
                questions=[dict(
                    question_id='q1', competency_id='c0', source='generated', based_on='bank-api',
                    source_refs=[jd], text='Bạn xử lý xác thực và mã lỗi REST API như thế nào?',
                )],
            )],
        ))

    dependencies = SimpleNamespace(
        privacy=SimpleNamespace(redact_text=AsyncMock(side_effect=lambda text: text)),
        trace=None,
        source=SimpleNamespace(load_sources=AsyncMock(return_value=dict(status='ready', documents=[
            dict(source=dict(source_id=kind, version='1', kind=kind),
                 chunks=[dict(ref=ref, text=ref['quote'])], complete=True, redacted=True)
            for kind, ref in [('cv', cv), ('jd', jd)]
        ]))),
        knowledge=SimpleNamespace(
            get_competencies=AsyncMock(return_value=dict(version='1', competencies=[
                dict(competency_id='c0', level='junior', title=None, description=long_desc),
            ])),
            search_questions=AsyncMock(return_value=[anchor]),
        ),
        model=SimpleNamespace(count_tokens=AsyncMock(return_value=1), structured=model_output),
    )
    context = CallContext(owner_id='owner', session_id='session', run_id='run', operation_id='prepare')
    assert asyncio.run(
        PreparationWorkflow(CoreSettings(require_grounded_questions=True), dependencies).prepare(
            state, context, Budget(max_tools=15, max_requests=12),
        )
    ) == 'ready'
    assert state.scenario.sections[0].title == 'API Design'


def test_a_question_too_long_to_listen_to_is_written_again():
    async def rows(ids, anchor):
        return [anchor, service_test_anchor(anchor)]

    long = 'How would you test a REST service ' + 'and its many separate parts ' * 8 + '?'

    def change(data, questions, anchor):
        questions[1]['based_on'] = 'bank-test'
        if 'validation_error' not in data:
            questions[1]['text'] = long
        else:
            assert data['validation_error'] == 'SCENARIO_QUESTION_TOO_LONG'
            assert data['validation_detail']['words'] == {'q2': len(long.split())}

    state, payloads, _, run = preparation(bank_rows=rows, change_question=change)
    assert asyncio.run(run) == 'ready'
    assert len(payloads) == 2 and state.scenario.questions[1].text == 'How would you test a REST service?'


def test_length_is_judged_by_the_language_of_the_question():
    from interview_core.planning import long_questions

    def planned(text):
        return SimpleNamespace(questions=[SimpleNamespace(question_id='q', text=text)])

    assert long_questions(None) is None
    assert long_questions(planned('một ' * 40)) is None and long_questions(planned('một ' * 41))
    assert long_questions(planned('one ' * 32)) is None and long_questions(planned('one ' * 33))
