"""Catalog retrieval contract, including provider failures and empty results."""
import asyncio
import json
import re
from collections import Counter, defaultdict
from unittest.mock import Mock

import pytest

from interview_app.adapters.grading.competency_rubrics import CompetencyRubrics
from interview_app.adapters.grading.rubric import QuestionGuidance
from interview_app.adapters.rag.question_bank import VectorKnowledgePort
from interview_app.features.knowledge.catalog import (
    CATALOG_DIR_ENV,
    DEFAULT_DIR,
    FRAMEWORKS_FILE,
    QUESTIONS_FILE,
    load_catalog,
    read_bank,
)
from interview_core.errors import CoreError
from interview_core.language import has_vietnamese_diacritics, too_long_to_hear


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
         'text': f'Synthetic {cid} question {i}.', 'role': 'Backend Engineer',
         'expected_signals': ['One.', 'Two.'], 'follow_up_hints': ['Why?']}
        for cid, count in (('BEJ-API', 20), ('BEJ-DATA', 15)) for i in range(1, count + 1)
    ]
    questions[0]['text_vi'] = 'Câu hỏi tổng hợp về API.'
    root.mkdir(parents=True, exist_ok=True)
    (root / FRAMEWORKS_FILE).write_text(json.dumps({'version': 'test-v1', 'competencies': competencies}),
                                        encoding='utf-8')
    (root / QUESTIONS_FILE).write_text(json.dumps({'version': 'test-v1', 'questions': questions}, ensure_ascii=False),
                                       encoding='utf-8')
    return root


@pytest.fixture
def catalog(tmp_path):
    return load_catalog(_write_catalog(tmp_path / 'catalog'))


def test_a_question_comes_in_each_language_it_has(tmp_path, monkeypatch):
    monkeypatch.setenv(CATALOG_DIR_ENV, str(_write_catalog(tmp_path / 'other')))
    loaded, guidance = load_catalog(), QuestionGuidance.from_env()
    assert loaded.version == 'test-v1' and len(loaded.competencies) == 2 and len(loaded.questions) == 36
    english, vietnamese = loaded.questions['BEJ-API-001'], loaded.questions['BEJ-API-001-VI']
    assert vietnamese == english.model_copy(update={
        'question_id': 'BEJ-API-001-VI', 'language': 'vi', 'text': 'Câu hỏi tổng hợp về API.'})
    assert guidance('BEJ-API-001-VI') == guidance('BEJ-API-001') == '- One.\n- Two.'


def test_missing_or_broken_catalog_fails_loudly(tmp_path, monkeypatch):
    monkeypatch.setenv(CATALOG_DIR_ENV, str(tmp_path / 'missing'))
    for load in (load_catalog, QuestionGuidance.from_env, lambda: VectorKnowledgePort(MemoryVectorStore())):
        with pytest.raises(ValueError):
            load()

    root = _write_catalog(tmp_path / 'broken')
    for name, content in [(QUESTIONS_FILE, '{'), (QUESTIONS_FILE, '[]'),
                          (QUESTIONS_FILE, '{"version": "test-v1", "questions": [{"question_id": "x"}]}'),
                          (FRAMEWORKS_FILE, '{"competencies": []}')]:
        _write_catalog(root)
        (root / name).write_text(content, encoding='utf-8')
        with pytest.raises(ValueError):
            load_catalog(root)


# -- the bank the application asks from -----------------------------------------------------------

BANK = [row for row in read_bank(DEFAULT_DIR / QUESTIONS_FILE)[1] if row['type'] != 'behavioral']
CATALOG = load_catalog(DEFAULT_DIR)


def names(rows):
    return sorted(row['question_id'] for row in rows)


def test_every_role_has_several_topics_at_each_level():
    topics = Counter((c.role, c.level) for c in CATALOG.competencies.values())
    assert len(topics) == 9 * 4 and [key for key, count in topics.items() if count < 3] == []
    rubrics = CompetencyRubrics.load(DEFAULT_DIR / 'rubrics')
    assert [key for key in CATALOG.competencies if not rubrics.grader_view(key)] == []


def test_every_topic_has_enough_questions_in_both_languages():
    count = Counter((row['competency_id'], row['language']) for row in BANK)
    assert {key: found for key in CATALOG.competencies for language in ('vi', 'en')
            if (found := count[key, language]) < 6} == {}


def test_every_question_can_be_asked_in_vietnamese():
    asked = {row['question_id'] for row in BANK if row['language'] == 'vi'}
    assert [name for name in names(BANK) if not {name, name.removesuffix('-EN') + '-VI'} & asked] == []
    english = {row['question_id'].removesuffix('-EN'): row['text'] for row in BANK if row['language'] == 'en'}
    for row in BANK:
        if row['language'] == 'vi':
            assert has_vietnamese_diacritics(row['text']), row['question_id']
            # Names and code stay as they are: only the sentence around them is translated.
            source = english.get(row['question_id'].removesuffix('-VI'), '')
            assert all(code in row['text'] for code in re.findall(r'`[^`]+`', source)), row['question_id']


def test_every_question_can_be_kept_in_mind_and_is_asked_once():
    assert names(row for row in BANK if too_long_to_hear(row['text'])) == []
    same = defaultdict(list)
    for row in BANK:
        same[row['role'], row['level'], ' '.join(row['text'].casefold().split())].append(row['question_id'])
    assert [ids for ids in same.values() if len(ids) > 1] == []


def test_graders_know_what_a_good_answer_to_each_question_says():
    assert names(row for row in BANK if not 2 <= len(row['expected_signals']) <= 5) == []
    assert names(row for row in BANK if not row['follow_up_hints']) == []
    scored = json.loads((DEFAULT_DIR.parents[1] / 'evals/grading/answers.json').read_text(encoding='utf-8'))['answers']
    assert {item['question_id'] for item in scored} <= {row['question_id'] for row in BANK}
    assert {item['competency_id'] for item in scored} <= set(CATALOG.competencies)


def test_every_competency_has_a_name_in_both_languages():
    for item in CATALOG.competencies.values():
        assert len(item.name('vi')) < 60 and len(item.name('en')) < 60, item
        assert not has_vietnamese_diacritics(item.name('en')), item
        # "DevSecOps" and "Pipeline" stay, the words around them do not.
        assert has_vietnamese_diacritics(item.name('vi')), item


def test_catalog_retrieval_and_reload():
    store = MemoryVectorStore()
    port = VectorKnowledgePort(store, CATALOG)

    async def run():
        fw = await port.get_competencies(None, "Backend Developer", "junior")
        assert {c.competency_id for c in fw.competencies} == {"BEJ-API", "BEJ-DATA", "BEJ-QUALITY", "BEJ-SYSTEM",
                                                              "BEJ-GIT"}
        before = store.writes
        await VectorKnowledgePort(store, CATALOG).ensure_index()
        assert store.writes == before
        rows = await port.search_questions(None, ["BEJ-API", "BEJ-DATA"], "junior", "en", 4, question_type="technical")
        assert [r.competency_id for r in rows] == ["BEJ-API", "BEJ-DATA"] * 2
        assert all(r.language == "en" and r.type == "technical" and r.bank_version == CATALOG.version for r in rows)
        # What a good answer says never reaches the collection the interviewer searches.
        assert all(not {'expected_signals', 'follow_up_hints'}.intersection(d.metadata) for d in store.docs.values())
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


def _guidance_file(path, rows):
    path.write_text(json.dumps({'version': 'test-v1', 'questions': [
        {'question_id': key, **row} for key, row in rows.items()]}), encoding='utf-8')
    return path


def test_guidance_gives_graders_the_expected_signals(tmp_path):
    guidance = QuestionGuidance.load(_guidance_file(tmp_path / 'bank.json', {
        'BEJ-API-001': {'expected_signals': ['Validate the schema.', '  Return 201 on create. '],
                        'follow_up_hints': ['What if a field is missing?']},
        'BEJ-API-002': {'expected_signals': [], 'follow_up_hints': []}}))
    assert guidance('BEJ-API-001') == '- Validate the schema.\n- Return 201 on create.'
    assert guidance('BEJ-API-002') is None and guidance('unknown') is None and guidance(None) is None
    with pytest.raises(ValueError):
        QuestionGuidance.load(_guidance_file(tmp_path / 'bad.json', {'BEJ-API-001': {'expected_signals': 'text'}}))


def test_council_reads_the_reference_answer_from_the_bank():
    from interview_app.main import build_grader
    from interview_core.config import CoreSettings

    council = build_grader(Mock(), CoreSettings())
    assert council.reference_answers('Q_00113') == council.reference_answers('Q_00113-VI') != ''


def test_question_signals_store_with_uc02_v2_and_public_vector_store(tmp_path, catalog):
    from interview_app.features.knowledge.signals import QuestionSignalsStore

    store = MemoryVectorStore()
    port = VectorKnowledgePort(store, catalog=catalog)
    asyncio.run(port.ensure_index())
    en_api_qid = next(
        qid for qid, q in port.catalog.questions.items()
        if q.competency_id == "BEJ-API" and q.language == "en"
    )
    guidance_file = _guidance_file(tmp_path / "bank.json", {
        "BEJ-API-V01": {
            "expected_signals": [
                "Kiểm tra schema, kiểu và ràng buộc đầu vào. Trả 201 khi tạo thành công và 4xx khi yêu cầu không hợp lệ."
            ]
        },
        en_api_qid: {
            "expected_signals": ["Define clear resource URIs, HTTP methods, and status codes."]
        },
    })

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

    fallback = QuestionSignalsStore(vector_store=None).get_signals(
        "Q-MISSING-1",
        competency_id="custom_comp",
        competency_description="Distributed caching",
        language="en",
    )
    assert len(fallback) == 3 and "Distributed caching" in fallback[0]


def test_catalog_search_adds_the_focus_text_to_the_competency_query():
    from interview_app.adapters.rag.question_bank import VectorKnowledgePort
    from interview_app.features.knowledge.catalog import (
        CatalogCompetency,
        CatalogQuestion,
        KnowledgeCatalog,
    )

    catalog = KnowledgeCatalog("test-v1", [CatalogCompetency(
        competency_id="BEJ-API", level="junior", title="API design", description="Design and validate REST APIs.",
        role="Backend Engineer")], [CatalogQuestion(
            question_id=f"BEJ-API-{i}", competency_id="BEJ-API", level="junior", language="en",
            text=f"Synthetic API question {i}.", bank_version="test-v1",
            role="Backend Engineer", difficulty="easy") for i in range(1, 5)])

    class _Store:
        collection_name = "test"

        def __init__(self):
            self.docs, self.queries = {}, []

        def get_by_ids(self, ids):
            return [self.docs[i] for i in ids if i in self.docs]

        def add_documents(self, docs, ids):
            self.docs.update(zip(ids, docs))

        def similarity_search(self, query, *, k, filter):
            self.queries.append(query)
            allowed = filter["question_id"]["$in"]
            return [d for d in self.docs.values()
                    if d.metadata.get("question_id") in allowed and d.metadata["language"] == filter["language"]][:k]

    store = _Store()
    port = VectorKnowledgePort(store, catalog)
    focus = "Backend Engineer junior Thiết kế REST API cho hệ thống đặt vé"
    rows = asyncio.run(port.search_questions(None, ["BEJ-API"], "junior", "en", 3, focus={"BEJ-API": focus}))
    assert len(rows) == 3 and store.queries[-1].endswith(focus)
    asyncio.run(port.search_questions(None, ["BEJ-API"], "junior", "en", 3))
    assert focus not in store.queries[-1]
