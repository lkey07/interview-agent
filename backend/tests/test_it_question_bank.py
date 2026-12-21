"""Catalog retrieval contract, including provider failures and empty results."""
import asyncio
import json
import os
import re
from collections import Counter
from pathlib import Path
from unittest.mock import Mock

import pytest

import interview_app.features.knowledge as knowledge_package
from interview_app.adapters.rag.question_bank import VectorKnowledgePort
from interview_app.features.knowledge.catalog import (
    CATALOG_DIR_ENV,
    FRAMEWORKS_FILE,
    QUESTIONS_FILE,
    load_catalog,
)
from interview_core.contracts import CompetencyDefinition
from interview_core.errors import CoreError
from interview_core.language import has_vietnamese_diacritics


class MemoryVectorStore:
    def __init__(self):
        self.docs = {}
        self.writes = 0

    def get_by_ids(self, ids):
        return [self.docs[i] for i in ids if i in self.docs]

    def add_documents(self, docs, ids):
        self.docs.update(zip(ids, docs, strict=True))
        self.writes += 1

    def similarity_search(self, query, *, k, filter):
        def matches(metadata):
            return all(metadata.get(key) in value['$in'] if isinstance(value, dict)
                       else metadata.get(key) == value for key, value in filter.items())

        return [d for d in self.docs.values() if matches(d.metadata)][:k]


# The real catalog is private (issue #39): tests that check its content run only where it is shared.
def _private_catalog_dir():
    configured = os.getenv(CATALOG_DIR_ENV)
    local = Path(__file__).resolve().parents[2] / 'private' / 'catalog'
    return Path(configured) if configured else local


needs_private_catalog = pytest.mark.skipif(
    not (_private_catalog_dir() / QUESTIONS_FILE).is_file(), reason='private question catalog not available')


@pytest.fixture
def private_catalog(monkeypatch):
    monkeypatch.setenv(CATALOG_DIR_ENV, str(_private_catalog_dir()))


def _write_catalog(root):
    """A synthetic catalog: 2 competencies, 35 English and 1 Vietnamese question (> one index batch)."""
    competencies = [
        {'competency_id': 'BEJ-API', 'title': 'API design', 'description': 'Design and validate REST APIs.',
         'role': 'Backend Engineer', 'level': 'junior'},
        {'competency_id': 'BEJ-DATA', 'title': 'Data access', 'description': 'Model and query relational data.',
         'role': 'Backend Engineer', 'level': 'junior'},
    ]
    questions = [
        {'question_id': f'{cid}-{i:03d}', 'competency_id': cid, 'level': 'junior', 'language': 'en',
         'type': 'technical' if i % 2 else 'situational', 'difficulty': ('easy', 'medium', 'hard')[i % 3],
         'text': f'Synthetic {cid} question {i}.', 'bank_version': 'test-v1', 'role': 'Backend Engineer',
         'origin_id': f'test-{cid}-{i}'}
        for cid, count in (('BEJ-API', 20), ('BEJ-DATA', 15)) for i in range(1, count + 1)
    ]
    questions.append({'question_id': 'BEJ-API-V01', 'competency_id': 'BEJ-API', 'level': 'junior',
                      'language': 'vi', 'type': 'technical', 'difficulty': 'easy',
                      'text': 'Câu hỏi tổng hợp về API.', 'bank_version': 'test-v1',
                      'role': 'Backend Engineer', 'origin_id': 'test-vi-1'})
    root.mkdir(parents=True, exist_ok=True)
    (root / FRAMEWORKS_FILE).write_text(json.dumps({'version': 'test-v1', 'competencies': competencies}),
                                        encoding='utf-8')
    (root / QUESTIONS_FILE).write_text(json.dumps(questions, ensure_ascii=False), encoding='utf-8')
    return root


@pytest.fixture
def catalog(tmp_path):
    return load_catalog(_write_catalog(tmp_path / 'catalog'))


def test_catalog_is_not_shipped_in_the_package():
    package = Path(knowledge_package.__file__).parent
    assert not any(package.rglob('*.json'))


def test_catalog_is_read_from_the_private_folder(tmp_path, monkeypatch):
    monkeypatch.setenv(CATALOG_DIR_ENV, str(_write_catalog(tmp_path / 'shared')))
    loaded = load_catalog()
    assert loaded.version == 'test-v1' and len(loaded.competencies) == 2 and len(loaded.questions) == 36


def test_missing_or_broken_catalog_fails_loudly(tmp_path, monkeypatch):
    monkeypatch.delenv(CATALOG_DIR_ENV, raising=False)
    with pytest.raises(ValueError, match=CATALOG_DIR_ENV):
        load_catalog()
    with pytest.raises(ValueError, match=CATALOG_DIR_ENV):
        VectorKnowledgePort(MemoryVectorStore())

    monkeypatch.setenv(CATALOG_DIR_ENV, str(tmp_path / 'missing'))
    with pytest.raises(ValueError):
        load_catalog()

    root = _write_catalog(tmp_path / 'broken')
    for name, content in [(QUESTIONS_FILE, '{'), (QUESTIONS_FILE, '[{"question_id": "x"}]'),
                          (FRAMEWORKS_FILE, '{"competencies": []}')]:
        _write_catalog(root)
        (root / name).write_text(content, encoding='utf-8')
        with pytest.raises(ValueError):
            load_catalog(root)


def test_every_competency_has_vietnamese_questions_that_match_their_english_version():
    bank = json.loads((Path(__file__).parents[2] / 'data/knowledge/question_bank.json').read_text(encoding='utf-8'))
    rows = {q['question_id']: q for q in bank['questions']}
    vietnamese = Counter(q['competency_id'] for q in rows.values() if q['language'] == 'vi')
    assert all(vietnamese[q['competency_id']] >= 3 for q in rows.values())
    pairs = [(rows[key.removesuffix('-VI')], row) for key, row in rows.items() if key.removesuffix('-VI') in rows.keys() - {key}]
    assert len(pairs) == 372
    for source, row in pairs:
        assert row['language'] == 'vi' and has_vietnamese_diacritics(row['text'])
        assert {**row, **{k: source[k] for k in ('question_id', 'language', 'text')}} == source
        # Names and code stay as they are: only the sentence around them is translated.
        assert all(code in row['text'] for code in re.findall(r'`[^`]+`', source['text'])), row['question_id']


def test_every_competency_has_a_name_in_both_languages():
    path = Path(__file__).parents[2] / 'data/knowledge/competency_frameworks.json'
    for item in json.loads(path.read_text(encoding='utf-8'))['competencies']:
        competency = CompetencyDefinition.model_validate({k: v for k, v in item.items() if k != 'role'})
        assert len(competency.name('vi')) < 60 and len(competency.name('en')) < 60, item
        assert not has_vietnamese_diacritics(competency.name('en')), item
        # "DevSecOps" and "Pipeline" stay, the words around them do not.
        assert has_vietnamese_diacritics(competency.name('vi')), item


@needs_private_catalog
def test_software_engineer_and_data_science_have_bilingual_questions_at_each_level(private_catalog):
    store = MemoryVectorStore()
    port = VectorKnowledgePort(store)
    assert port.catalog.version == "uc02-v2"
    assert len(port.catalog.competencies) == 86
    assert len(port.catalog.questions) == 1567
    # Grading guidance is private and separate: it never enters the catalog folder or the vector store.
    assert not any('guidance' in entry.name for entry in _private_catalog_dir().iterdir())

    async def run():
        for role in ('Software Engineer', 'Data Science'):
            for level in ('intern', 'junior', 'middle', 'senior'):
                framework = await port.get_competencies(None, role, level)
                assert len(framework.competencies) == 1
                competency = framework.competencies[0]
                assert competency.level == level and competency.description
                for language in ('vi', 'en'):
                    questions = await port.search_questions(None, [competency.competency_id], level, language, 10)
                    assert len(questions) == (3 if language == 'vi' else 10)
                    for question in questions:
                        assert (question.level, question.language) == (level, language)
        assert all(not {'expected_signals', 'follow_up_hints'}.intersection(doc.metadata) for doc in store.docs.values())

    asyncio.run(run())


@needs_private_catalog
def test_catalog_retrieval_and_reload(private_catalog):
    store = MemoryVectorStore()
    port = VectorKnowledgePort(store)
    async def run():
        fw = await port.get_competencies(None, "Backend Developer", "junior")
        assert {c.competency_id for c in fw.competencies} == {"BEJ-API", "BEJ-DATA", "BEJ-QUALITY", "BEJ-SYSTEM",
                                                              "BEJ-GIT"}
        before = store.writes
        await VectorKnowledgePort(store).ensure_index()
        assert store.writes == before
        rows = await port.search_questions(None, ["BEJ-API","BEJ-DATA"], "junior", "en", 4, question_type="technical")
        assert [r.competency_id for r in rows] == ["BEJ-API","BEJ-DATA"] * 2
        assert all(r.language == "en" and r.type == "technical" and r.bank_version == port.catalog.version for r in rows)
        assert await port.search_questions(None, ["BEJ-SYSTEM"], "junior", "vi", 10, question_type="behavioral") == []
        assert all("expected_answer" not in d.metadata for d in store.docs.values())
    asyncio.run(run())


def test_metadata_filters_and_empty_results(catalog):
    store = MemoryVectorStore()
    port = VectorKnowledgePort(store, catalog=catalog)

    async def run():
        fw = await port.get_competencies(None, "Backend Developer", "junior")
        assert {c.competency_id for c in fw.competencies} == {"BEJ-API", "BEJ-DATA"}
        rows = await port.search_questions(None, ["BEJ-API", "BEJ-DATA"], "junior", "en", 4, question_type="technical")
        assert [r.competency_id for r in rows] == ["BEJ-API", "BEJ-DATA"] * 2
        assert all(r.language == "en" and r.type == "technical" and r.bank_version == "test-v1" for r in rows)
        hard = await port.search_questions(None, ["BEJ-API"], "junior", "en", 10, difficulty="hard")
        assert hard and all(catalog.questions[r.question_id].difficulty == "hard" for r in hard)
        # A valid filter with no match is an empty result, not an error.
        assert await port.search_questions(None, ["BEJ-DATA"], "junior", "vi", 10) == []

    asyncio.run(run())


def test_retrieval_ignores_questions_removed_from_the_active_catalog(catalog):
    store = MemoryVectorStore()
    port = VectorKnowledgePort(store, catalog=catalog)
    active = next(doc for doc in port.documents.values()
                  if doc.metadata.get('competency_id') == 'BEJ-API' and doc.metadata.get('language') == 'en')
    stale = active.model_copy(update={
        'id': 'retired-vector', 'metadata': dict(active.metadata, question_id='retired-question'),
    })
    store.docs[stale.id] = stale

    rows = asyncio.run(port.search_questions(None, ['BEJ-API'], 'junior', 'en', 5))

    assert len(rows) == 5 and all(q.question_id != 'retired-question' for q in rows)


def test_unknown_framework_keeps_jd_planning(catalog):
    p = VectorKnowledgePort(Mock(), catalog=catalog)
    fw = asyncio.run(p.get_competencies(None, "Data Analyst", "senior"))
    assert fw.version == "unbanked-v1"
    assert asyncio.run(p.search_questions(None, [c.competency_id for c in fw.competencies], "senior", "en", 10)) == []


def test_index_failure_is_retryable_and_partial_writes_resume(catalog):
    store = MemoryVectorStore()
    p = VectorKnowledgePort(store, catalog=catalog)
    original = store.add_documents
    def stop_after_first(docs, ids):
        if store.writes:
            raise ConnectionError
        original(docs, ids)
    store.add_documents = stop_after_first
    with pytest.raises(CoreError, match="QUESTION_BANK_UNAVAILABLE"):
        asyncio.run(p.ensure_index())
    store.add_documents = original
    asyncio.run(p.ensure_index())
    assert set(store.docs) == set(p.documents)


def test_retrieval_error_is_distinct_from_no_question(catalog):
    store = MemoryVectorStore()
    p = VectorKnowledgePort(store, catalog=catalog)
    asyncio.run(p.ensure_index())
    store.similarity_search = Mock(side_effect=ConnectionError)
    with pytest.raises(CoreError, match="QUESTION_BANK_UNAVAILABLE"):
        asyncio.run(p.search_questions(None, ["BEJ-API"], "junior", "en", 5))
    wrong = next(d for d in store.docs.values() if d.metadata.get("language") == "vi")
    store.similarity_search = Mock(return_value=[wrong])
    with pytest.raises(CoreError, match="INVALID_QUESTION_BANK"):
        asyncio.run(p.search_questions(None, ["BEJ-API"], "junior", "en", 5))


def test_index_retries_on_rate_limit_and_completes(catalog):
    store = MemoryVectorStore()
    p = VectorKnowledgePort(store, catalog=catalog, rate_limit_wait=0)
    original = store.add_documents
    attempts = 0

    def rate_limit_twice(docs, ids):
        nonlocal attempts
        attempts += 1
        if attempts <= 2:
            raise RuntimeError("429 RESOURCE_EXHAUSTED")
        original(docs, ids)

    store.add_documents = rate_limit_twice
    asyncio.run(p.ensure_index())
    assert set(store.docs) == set(p.documents)
    assert attempts > 2


def test_guidance_gives_graders_the_expected_signals(tmp_path, monkeypatch):
    from interview_app.adapters.grading.rubric import (
        GUIDANCE_PATH_ENV,
        QuestionGuidance,
    )

    path = tmp_path / 'guidance.json'
    path.write_text(json.dumps({
        'BEJ-API-001': {'expected_signals': ['Validate the schema.', '  Return 201 on create. '],
                        'follow_up_hints': ['What if a field is missing?']},
        'BEJ-API-002': {'expected_signals': [], 'follow_up_hints': []},
    }), encoding='utf-8')
    monkeypatch.setenv(GUIDANCE_PATH_ENV, str(path))
    guidance = QuestionGuidance.from_env()
    assert guidance('BEJ-API-001') == '- Validate the schema.\n- Return 201 on create.'
    assert guidance('BEJ-API-002') is None and guidance('unknown') is None and guidance(None) is None


def test_guidance_is_optional_but_a_broken_file_fails_loudly(tmp_path, monkeypatch):
    from interview_app.adapters.grading.rubric import (
        GUIDANCE_PATH_ENV,
        QuestionGuidance,
    )

    monkeypatch.delenv(GUIDANCE_PATH_ENV, raising=False)
    assert QuestionGuidance.from_env()('BEJ-API-001') is None
    for name, content in [('missing.json', None), ('list.json', '[]'),
                          ('bad.json', '{"BEJ-API-001": {"expected_signals": "text"}}'), ('broken.json', '{')]:
        path = tmp_path / name
        if content is not None:
            path.write_text(content, encoding='utf-8')
        monkeypatch.setenv(GUIDANCE_PATH_ENV, str(path))
        with pytest.raises(ValueError):
            QuestionGuidance.from_env()


def test_council_reads_the_reference_answer_from_the_guidance(tmp_path, monkeypatch):
    from interview_app.adapters.grading.rubric import GUIDANCE_PATH_ENV
    from interview_app.main import build_grader
    from interview_core.config import CoreSettings

    path = tmp_path / 'guidance.json'
    path.write_text(json.dumps({'BEJ-API-001': {'expected_signals': ['Validate the schema.']}}), encoding='utf-8')
    monkeypatch.setenv(GUIDANCE_PATH_ENV, str(path))
    council = build_grader(Mock(), CoreSettings(), 'council')
    assert council.reference_answers('BEJ-API-001') == '- Validate the schema.'


def _private_guidance_path():
    configured = os.getenv('INTERVIEW_QUESTION_GUIDANCE_PATH')
    local = Path(__file__).resolve().parents[2] / 'private' / 'question_guidance.json'
    return Path(configured) if configured else local


@needs_private_catalog
@pytest.mark.skipif(not _private_guidance_path().is_file(), reason='private guidance file not available')
def test_private_guidance_covers_every_catalog_question(private_catalog):
    from interview_app.adapters.grading.rubric import QuestionGuidance

    raw = json.loads(_private_guidance_path().read_text(encoding='utf-8-sig'))
    guidance = QuestionGuidance.load(_private_guidance_path())
    catalog = load_catalog()
    assert set(raw) == set(catalog.questions)
    assert all(guidance(question_id) for question_id in catalog.questions)
    assert all(row.get('follow_up_hints') for row in raw.values())


def test_question_signals_store_with_uc02_v2_and_public_vector_store(tmp_path, monkeypatch, catalog):
    from interview_app.adapters.grading.rubric import GUIDANCE_PATH_ENV
    from interview_app.features.knowledge.signals import QuestionSignalsStore

    store = MemoryVectorStore()
    port = VectorKnowledgePort(store, catalog=catalog)
    asyncio.run(port.ensure_index())
    en_api_qid = next(
        qid for qid, q in port.catalog.questions.items()
        if q.competency_id == "BEJ-API" and q.language == "en"
    )
    guidance_file = tmp_path / "guidance.json"
    guidance_file.write_text(json.dumps({
        "BEJ-API-V01": {
            "expected_signals": [
                "Kiểm tra schema, kiểu và ràng buộc đầu vào. Trả 201 khi tạo thành công và 4xx khi yêu cầu không hợp lệ."
            ]
        },
        en_api_qid: {
            "expected_signals": ["Define clear resource URIs, HTTP methods, and status codes."]
        },
    }), encoding="utf-8")

    signals_store = QuestionSignalsStore(vector_store=store, guidance_path=guidance_file)

    exact = signals_store.get_signals("BEJ-API-V01")
    assert exact == [
        "Kiểm tra schema, kiểu và ràng buộc đầu vào. Trả 201 khi tạo thành công và 4xx khi yêu cầu không hợp lệ."
    ]

    variant = signals_store.get_signals("Q-GEN-1", based_on="BEJ-API-V01")
    assert variant == exact

    semantic = signals_store.get_signals(
        "Q-UNBANKED-1",
        question_text="How do you design an HTTP API?",
        competency_id="BEJ-API",
        language="en",
    )
    assert semantic == ["Define clear resource URIs, HTTP methods, and status codes."]

    monkeypatch.delenv(GUIDANCE_PATH_ENV, raising=False)
    fallback = QuestionSignalsStore(vector_store=None).get_signals(
        "Q-MISSING-1",
        competency_id="custom_comp",
        competency_description="Distributed caching",
        language="en",
    )
    assert len(fallback) == 3 and "Distributed caching" in fallback[0]
