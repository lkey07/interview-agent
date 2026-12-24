import sys
from pathlib import Path

BACKEND_SRC = Path(__file__).resolve().parent.parent / "src"
if str(BACKEND_SRC) not in sys.path:
    sys.path.insert(0, str(BACKEND_SRC))

from interview_core.config import CoreSettings
from interview_core.contracts import (
    Question,
    Scenario,
    Section,
    SessionConfig,
    SessionState,
    SourceRef,
    SourceScope,
    SourceVersion,
)
from interview_core.service import CoreDependencies, CoreService


class _Clock:
    def now(self):
        return 0.0


SERVICE = CoreService(CoreSettings(), CoreDependencies(store=None, privacy=None, clock=_Clock()))


def _state(**overrides):
    config = SessionConfig(cv_id='cv1', jd_id='jd1', role='Backend Engineer', level='junior',
                            language='vi', duration_min=20, question_count=1, consent_ref='c1')
    scenario = Scenario(role='Backend Engineer', level='junior', duration_min=20, sections=[
        Section(competency_id='comp1', time_budget_min=20, questions=[
            Question(question_id='q1', competency_id='comp1', text='Bạn hãy kể về dự án X?',
                     type='technical', source='generated', based_on='bank1',
                     source_refs=[SourceRef(source_id='jd1', version='v1', chunk_id='c0',
                                             quote='Yêu cầu 2 năm kinh nghiệm Python')])
        ])
    ])
    defaults = dict(
        session_id='s1', owner_id='o1', config=config, status='ACTIVE',
        scenario=scenario, question_index=0, pending_question=scenario.questions[0].text,
        source_scope=SourceScope(sources=[
            SourceVersion(source_id='cv1', version='v1', kind='cv'),
            SourceVersion(source_id='jd1', version='v1', kind='jd'),
        ]),
    )
    defaults.update(overrides)
    return SessionState(**defaults)


def test_view_exposes_current_question_citations():
    view = SERVICE.view(_state())
    assert [c.model_dump() for c in view.citations] == [
        {'kind': 'jd', 'quote': 'Yêu cầu 2 năm kinh nghiệm Python', 'label': None, 'url': None, 'code': None}
    ]


def test_view_has_no_citations_without_a_current_question():
    view = SERVICE.view(_state(question_index=-1))
    assert view.citations == []
