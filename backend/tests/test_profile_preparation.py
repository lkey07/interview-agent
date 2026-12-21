import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

from interview_core.config import CoreSettings
from interview_core.contracts import (
    CallContext,
    CompetencyProfile,
    Scenario,
    ScenarioReview,
    SessionConfig,
)
from interview_core.llm import Budget
from interview_core.planning import PreparationWorkflow


def test_preparation_uses_valid_cv_evidence_and_keeps_warnings():
    def reference(kind, quote):
        return dict(source_id=kind, version='1', chunk_id=kind, quote=quote)

    cv = reference('cv', 'Built REST APIs. Familiar with SQL. Project dates: 2023 and 2024.')
    jd = reference('jd', 'Build APIs, write SQL, and test services.')
    fabricated = reference('cv', 'Optimized production SQL.')
    profile = dict(
        role='Backend', target_level='junior',
        required_competencies=[
            dict(competency_id=name, weight=1, source_ref=jd)
            for name in ('api', 'sql', 'testing')
        ],
        evidence_in_cv=[
            dict(competency_id='api', strength='weak', source_ref=cv),
            dict(competency_id='api', strength='strong', source_ref=cv),
            dict(competency_id='sql', strength='weak', source_ref=cv),
            dict(competency_id='sql', strength='strong', source_ref=fabricated),
        ],
        gaps_to_probe=['api', 'unknown'],
        red_flags=['Clarify project dates.', 'Clarify SQL claim.', 'Unmatched flag.'],
        red_flag_refs=[[cv], [fabricated]],
    )

    profile_calls = 0

    async def model_output(messages, schema, budget):
        nonlocal profile_calls
        data = json.loads(messages[-1].content)['untrusted_data']
        if schema is ScenarioReview:
            assert data['gaps_to_probe'] == ['sql', 'testing']
            return schema.model_validate(dict(questions=[
                dict(question_id=q['question_id'], competency_ok=True, level_ok=True,
                     anchor_ok=True, evidence_ok=True, protected_attribute_question=False,
                     gap_probe_ok=q['competency_id'] in data['gaps_to_probe'], duplicate_of=None, reason='OK')
                for section in data['scenario']['sections'] for q in section['questions']
            ]))
        if schema is not Scenario:
            profile_calls += 1
            json_schema = schema.model_json_schema()
            evidence_ref = json_schema['properties']['evidence_in_cv']['items']['$ref']
            assert 'strength' in json_schema['$defs'][evidence_ref.rsplit('/', 1)[-1]]['required']
            if profile_calls == 1:
                first, *remaining = profile['required_competencies']
                return schema.model_validate(dict(profile, required_competencies=[
                    dict(first, source_ref=reference('jd', 'Fabricated JD quote.')), *remaining,
                ]))
            assert data['validation_error'] == 'INVALID_PROFILE_EVIDENCE'
            return schema.model_validate(profile)
        planner_profile = data['profile']
        assert planner_profile['gaps_to_probe'] == ['sql', 'testing']
        assert [item['strength'] for item in planner_profile['evidence_in_cv']] == [
            'weak', 'strong', 'weak',
        ]
        assert planner_profile['red_flags'] == ['Clarify project dates.']
        assert planner_profile['red_flag_refs'] == [[cv]]
        # A compliant planner grounds each slot in the source that source_plan asks for.
        plan = data['source_plan']
        return Scenario.model_validate(dict(
            role='Backend', level='junior', duration_min=30,
            sections=[
                dict(competency_id=item['competency_id'], time_budget_min=item['time_budget_min'], questions=[
                    dict(question_id=f'{item["competency_id"]}-{i}', competency_id=item['competency_id'],
                         text=f'Explain {item["competency_id"]} use case {i}.', source='generated',
                         source_refs=[cv if plan[item['competency_id']][i] == 'cv' else jd])
                    for i in range(item['question_count'])
                ])
                for item in data['allocation']
            ],
        ))

    dependencies = SimpleNamespace(
        privacy=SimpleNamespace(redact_text=AsyncMock(side_effect=lambda text: text)),
        trace=None,
        source=SimpleNamespace(load_sources=AsyncMock(return_value=dict(
            status='ready',
            documents=[
                dict(source=dict(source_id=kind, version='1', kind=kind),
                     chunks=[dict(ref=ref, text=ref['quote'])], complete=True, redacted=True)
                for kind, ref in [('cv', cv), ('jd', jd)]
            ],
        ))),
        knowledge=SimpleNamespace(
            get_competencies=AsyncMock(return_value=dict(
                version='1', competencies=[
                    dict(competency_id=name, level='junior', description=name)
                    for name in ('api', 'sql', 'testing')
                ],
            )),
            search_questions=AsyncMock(return_value=[]),
        ),
        model=SimpleNamespace(count_tokens=AsyncMock(return_value=1), structured=model_output),
    )
    state = SimpleNamespace(config=SessionConfig(
        role='Backend', level='junior', language='en', duration_min=30,
        cv_id='cv', jd_id='jd', consent_ref='consent',
    ), warnings=['SOURCE_PENDING'])
    context = CallContext(owner_id='owner', session_id='session', run_id='run', operation_id='prepare')

    assert asyncio.run(PreparationWorkflow(CoreSettings(), dependencies).prepare(
        # One extra search adds rows in the other language when the session language is thin.
        state, context, Budget(max_tools=7),
    )) == 'ready'
    assert profile_calls == 2
    assert state.status == 'READY'
    assert state.warnings == ['PROFILE_EVIDENCE_DROPPED:sql', 'PROFILE_RED_FLAG_DROPPED',
                              'QUESTION_BANK_MISSING:api', 'QUESTION_BANK_MISSING:sql',
                              'QUESTION_BANK_MISSING:testing']
    assert type(state.profile) is CompetencyProfile


def test_legacy_profile_can_load_without_new_fields():
    ref = dict(source_id='doc', version='1', chunk_id='chunk', quote='text')
    profile = CompetencyProfile.model_validate(dict(
        role='Backend', target_level='junior',
        required_competencies=[dict(competency_id='api', weight=1, source_ref=ref)],
        evidence_in_cv=[dict(competency_id='api', source_ref=ref)],
    ))
    assert profile.evidence_in_cv[0].strength == 'weak'
    assert profile.red_flags == profile.red_flag_refs == []
