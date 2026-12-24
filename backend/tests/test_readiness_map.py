"""Readiness map: every requirement of each job description practised for is shown as proven, weak or
not asked yet, with the real interview date the candidate set for that posting."""

import asyncio
from datetime import date
from types import SimpleNamespace

import httpx
from council_fakes import GOOD_ANSWERS, NoopPrivacy, ScriptedModerator, make_state
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from test_answer_again import graders

from interview_app.adapters.grading.council import GradingCouncil
from interview_app.adapters.rag.redaction import redact_pii
from interview_app.adapters.storage.memory_store import InMemoryCandidateMemoryStore
from interview_app.api.memory import register_memory_routes
from interview_core.assessment import AssessmentService
from interview_core.contracts import (
    CallContext,
    CompetencyProfile,
    EvidenceChunk,
    JobRequirement,
    JobTarget,
    MemorySessionRecord,
    OtherRequirement,
    Requirement,
    SourceRef,
)
from interview_core.errors import CoreError
from interview_core.job_lines import job_line_id
from interview_core.llm import Budget
from interview_core.memory_guard import (
    MAX_JOB_TARGETS,
    audit_memory_pii,
    build_progress_dashboard,
    merge_session_into_memory,
)
from interview_core.sources import clean_other_requirements, whole_words


def target(jd_id="jd-a", *requirements, role="Backend Developer"):
    return JobTarget(jd_id=jd_id, role=role, last_practiced="2026-12-20T00:00:00Z", requirements=[
        JobRequirement(competency_id=cid, weight=weight, quote=quote) for cid, weight, quote in requirements
    ] or [JobRequirement(competency_id="DATABASE", weight=1, quote="SQL")])


def merged(existing, scores, job_target=None, sid="s", date="2026-12-21T00:00:00Z", role="Backend Developer"):
    session = MemorySessionRecord(session_id=sid, date=date, role=role, scores=scores)
    return merge_session_into_memory(existing, candidate_id="c", session=session, improvement_plan_text="",
                                     now_ts=1_800_000_000, job_target=job_target)


def statuses(memory, jd_id="jd-a"):
    board = build_progress_dashboard(memory, "c")
    readiness = next(item for item in board.readiness if item.jd_id == jd_id)
    return [(item.competency_id, item.status, item.latest_score) for item in readiness.items]


def test_each_requirement_is_proven_weak_or_not_asked_with_what_needs_work_first():
    jd = target("jd-a", ("DATABASE", 0.5, "Tối ưu truy vấn PostgreSQL"), ("API", 0.3, "REST"), ("CACHE", 0.2, "Redis"))
    memory = merged(None, {"DATABASE": 4, "API": 2}, jd)
    assert statuses(memory) == [("API", "weak", 2), ("CACHE", "not_asked", None), ("DATABASE", "proven", 4)]
    # The latest score decides, whichever posting it was practised for.
    memory = merged(memory, {"API": 5}, target("jd-b", ("API", 1, "API")), sid="s2", date="2026-12-22T00:00:00Z")
    assert statuses(memory)[-1] == ("API", "proven", 5)
    assert statuses(memory)[0] == ("CACHE", "not_asked", None)


def test_lines_without_a_topic_are_shown_as_not_asked_and_more_lines_stay_with_their_topic():
    jd = target("jd-a", ("DATABASE", 1, "SQL")).model_copy(update={"uncovered": ["Application security"]})
    jd.requirements[0].more_quotes = ["Caching"]
    [job] = build_progress_dashboard(merged(None, {"DATABASE": 5}, jd), "c").readiness
    assert [(item.competency_id, item.quotes, item.status) for item in job.items] == [
        (None, ["Application security"], "not_asked"), ("DATABASE", ["SQL", "Caching"], "proven")]


def test_lines_asked_as_topics_of_their_own_stay_on_the_map():
    kafka, vault = job_line_id("Vận hành Kafka"), job_line_id("Biết Vault")
    first = target("jd-a", ("DATABASE", 1, "SQL"), (kafka, 1, "Vận hành Kafka")).model_copy(
        update={"uncovered": ["Biết Vault", "Rust"]})
    second = target("jd-a", ("DATABASE", 1, "SQL"), (vault, 1, "Biết Vault")).model_copy(
        update={"uncovered": ["- Vận hành Kafka", "Rust"]})
    memory = merged(None, {"DATABASE": 4, kafka: 2}, first)
    memory = merged(memory, {"DATABASE": 4, vault: 5}, second, sid="s2", date="2026-12-22T00:00:00Z")
    board = build_progress_dashboard(memory, "c")
    [job] = board.readiness
    assert sorted((item.quotes, item.status, item.latest_score, item.competency_id) for item in job.items) == [
        (["Biết Vault"], "proven", 5, None), (["Rust"], "not_asked", None, None), (["SQL"], "proven", 4, "DATABASE"),
        (["Vận hành Kafka"], "weak", 2, None)]
    # The chart over time is about the topics of the app.
    assert [trend.competency_id for trend in board.competency_trends] == ["DATABASE"]


def test_a_weak_line_stays_weak_as_long_as_its_job_description_is_remembered():
    kafka = job_line_id("Vận hành Kafka")
    memory = merged(None, {"DATABASE": 2, kafka: 2}, target("jd-a", (kafka, 1, "Vận hành Kafka")))
    memory = merged(memory, {"SQL": 4}, target("jd-b", role="Data Engineer"), sid="s2", role="Data Engineer")
    assert memory.weak_competencies == [kafka]
    for index in range(MAX_JOB_TARGETS):
        memory = merged(memory, {"SQL": 4}, target(f"jd-{index}"), sid=f"x{index}", role="Data Engineer")
    assert memory.weak_competencies == []


def test_topics_that_only_mean_something_in_their_posting_do_not_count_for_another():
    memory = None
    for jd_id, score in (("jd-a", 5), ("jd-b", 2)):
        session = MemorySessionRecord(session_id=jd_id, date=f"2026-12-2{score}T00:00:00Z", role="Data Analyst",
                                      scores={"jd_knowledge": score}, jd_id=jd_id)
        memory = merge_session_into_memory(memory, candidate_id="c", session=session, improvement_plan_text="",
                                           now_ts=1_800_000_000, job_target=target(jd_id, ("jd_knowledge", 1, "SQL")))
    assert statuses(memory, "jd-a") == [("jd_knowledge", "proven", 5)]
    assert statuses(memory, "jd-b") == [("jd_knowledge", "weak", 2)]


def test_only_real_and_new_lines_of_the_job_description_are_kept():
    ref = SourceRef(source_id="jd", version="1", chunk_id="jd-1", quote="Solid experience in SQL.")
    chunk = EvidenceChunk(ref=ref, text="Requirements:\n- Solid experience in SQL.\n- Caching with\n  Redis\n- Security")
    profile = CompetencyProfile(
        role="Backend", target_level="junior",
        required_competencies=[Requirement(competency_id="DATABASE", weight=1, source_ref=ref)],
        other_requirements=[OtherRequirement(quote=quote, competency_id=cid) for quote, cid in (
            ("SQL", "DATABASE"), ("Caching with Redis", "DATABASE"), ("Security", "MADE_UP"),
            ("Kubernetes", None), ("security", None), ("", None))])
    kept = clean_other_requirements(profile, [chunk])
    assert [(" ".join(item.quote.split()), item.competency_id) for item in kept] == [
        ("Caching with Redis", "DATABASE"), ("Security", None)]


def test_a_posting_with_its_interview_ahead_is_not_the_one_forgotten():
    memory = merged(None, {"DATABASE": 4}, target("soon"))
    memory.job_targets[0].interview_date = date(2027, 1, 20)  # merged() runs on 2027-01-15
    memory = merged(memory, {"DATABASE": 4}, target("over"))
    memory.job_targets[0].interview_date = date(2027, 1, 10)
    for index in range(MAX_JOB_TARGETS - 1):
        memory = merged(memory, {"DATABASE": 4}, target(f"jd-{index}"))
    kept = [item.jd_id for item in memory.job_targets]
    assert len(kept) == MAX_JOB_TARGETS and kept[-1] == "soon" and "over" not in kept


def test_a_quote_cut_inside_a_word_is_completed():
    text = "Own CI/CD pipelines (GitHub Actions). Tối ưu truy vấn"
    assert whole_words("CI/CD pip", text) == "CI/CD pipelines"
    assert whole_words("ưu truy v", text) == "ưu truy vấn"
    assert whole_words("CI/CD pipelines", text) == "CI/CD pipelines"
    assert whole_words("Kafka", text) == "Kafka"


def test_postings_are_kept_newest_first_with_their_interview_date_and_survive_a_role_change():
    memory = merged(None, {"DATABASE": 3}, target("jd-a"))
    memory = memory.model_copy(update={"job_targets": [
        memory.job_targets[0].model_copy(update={"interview_date": date(2027, 1, 5)}),
    ]})
    memory = merged(memory, {"DATABASE": 4}, target("jd-b", role="Data Engineer"), sid="s2", role="Data Engineer")
    memory = merged(memory, {"DATABASE": 4}, target("jd-a"), sid="s3")
    assert [item.jd_id for item in memory.job_targets] == ["jd-a", "jd-b"]
    assert str(memory.job_targets[0].interview_date) == "2027-01-05"
    for index in range(MAX_JOB_TARGETS + 2):
        memory = merged(memory, {"DATABASE": 4}, target(f"jd-{index}"), sid=f"x{index}")
    assert len(memory.job_targets) == MAX_JOB_TARGETS
    assert memory.job_targets[0].jd_id == f"jd-{MAX_JOB_TARGETS + 1}"


def test_a_line_with_a_recruiters_contact_is_not_kept():
    jd = target("jd-a", ("DATABASE", 1, "Gửi CV tới hr@example.com hoặc 0912345678"), ("API", 1, "Thiết kế REST API"))
    memory = merged(None, {"DATABASE": 4}, jd)
    assert [item.quote for item in memory.job_targets[0].requirements] == ["", "Thiết kế REST API"]
    assert audit_memory_pii(memory) == []
    # Uploaded documents reach the model with contacts already replaced.
    redacted = redact_pii("Gửi CV tới hr@example.com hoặc 0912345678").text
    jd = target("jd-b").model_copy(update={"uncovered": [redacted, "Email: [EMAIL]", "Docker"]})
    assert merged(memory, {"DATABASE": 4}, jd).job_targets[0].uncovered == ["Docker"]


def test_grading_saves_the_requirements_of_the_sessions_job_description():
    async def run():
        state = make_state({"q-db-1": GOOD_ANSWERS["q-db-1"], "q-api-1": GOOD_ANSWERS["q-api-1"]})
        ref = SourceRef(source_id="jd", version="1", chunk_id="jd-1", quote="Hiểu về chỉ mục và SQL")
        state.profile = CompetencyProfile(role="Backend Developer", target_level="junior", required_competencies=[
            Requirement(competency_id="DATABASE", weight=0.6, source_ref=ref),
            Requirement(competency_id="QUALITY", weight=0.4, source_ref=ref.model_copy(update={"quote": "Viết unit test"})),
            Requirement(competency_id=job_line_id("Vận hành Kafka"), weight=0.4,
                        source_ref=ref.model_copy(update={"quote": "Vận hành Kafka"})),
        ], other_requirements=[OtherRequirement(quote="Tối ưu truy vấn", competency_id="DATABASE"),
                               OtherRequirement(quote="Biết Docker")])
        state.scenario_topics[job_line_id("Vận hành Kafka")] = "Consumer bị trễ"
        memories = InMemoryCandidateMemoryStore()
        council = GradingCouncil(ScriptedModerator(), SimpleNamespace(timeout=30), models=graders())
        deps = SimpleNamespace(grader=council, privacy=NoopPrivacy(),
                               memory=memories, clock=SimpleNamespace(now=lambda: 1_800_000_000))
        ctx = CallContext(owner_id=state.owner_id, session_id=state.session_id, run_id="run", operation_id="op")
        await AssessmentService(SimpleNamespace(), deps).finish(state, ctx, Budget(max_tools=4, timeout=60))
        return await memories.memory_read(state.owner_id)

    memory = asyncio.run(run())
    [saved] = memory.job_targets
    assert (saved.jd_id, [(item.competency_id, item.title, item.quote) for item in saved.requirements]) == ("jd", [
        ("DATABASE", "", "Hiểu về chỉ mục và SQL"), ("QUALITY", "", "Viết unit test"),
        (job_line_id("Vận hành Kafka"), "Consumer bị trễ", "Vận hành Kafka")])
    assert statuses(memory, "jd") == [("QUALITY", "not_asked", None), (None, "not_asked", None),
                                      (None, "not_asked", None), ("DATABASE", "proven", 4)]
    assert (saved.requirements[0].more_quotes, saved.uncovered) == (["Tối ưu truy vấn"], ["Biết Docker"])
    assert memory.sessions[0].jd_id == "jd"


def api(memories):
    app = FastAPI()

    async def resolve(token):
        return SimpleNamespace(owner_id=token, role="candidate")

    @app.exception_handler(CoreError)
    async def core_error(_request, exc):
        return JSONResponse(exc.public(), status_code=exc.status)

    register_memory_routes(app, memory_store=memories, identity=SimpleNamespace(resolve=resolve),
                           clock=SimpleNamespace(now=lambda: 1_800_000_000), catalog=SimpleNamespace(competencies={}))
    return httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://test",
                             headers={"Authorization": "Bearer c"})


def test_the_interview_date_is_set_per_posting_and_kept_when_the_memory_is_edited():
    async def run():
        memories = InMemoryCandidateMemoryStore()
        await memories.memory_write("c", merged(None, {"DATABASE": 4}, target("jd-a")))
        async with api(memories) as client:
            board = (await client.put("/api/v1/memory/job-targets/jd-a", json={"interview_date": "2027-01-05"})).json()
            assert board["readiness"][0]["interview_date"] == "2027-01-05"
            assert (await client.put("/api/v1/memory/job-targets/jd-x", json={"interview_date": None})).status_code == 404
            assert (await client.put("/api/v1/memory/job-targets/jd-a", json={"interview_date": "soon"})).status_code == 422
            edited = (await client.put("/api/v1/memory", json={"candidate_note": "Hỏi thêm về index"})).json()
            assert edited["dashboard"]["readiness"][0]["interview_date"] == "2027-01-05"
            cleared = (await client.put("/api/v1/memory/job-targets/jd-a", json={"interview_date": None})).json()
            assert cleared["readiness"][0]["interview_date"] is None

    asyncio.run(run())


def test_a_job_description_can_be_taken_off_the_map():
    line = job_line_id("Đọc hiểu tài liệu tiếng Anh")

    async def run():
        memories = InMemoryCandidateMemoryStore()
        memory = merged(None, {"DATABASE": 2}, target("jd-a"))
        memory = merged(memory, {line: 1}, target("jd-b", (line, 0.2, "Đọc hiểu tài liệu tiếng Anh")), sid="s2")
        assert set(memory.weak_competencies) == {"DATABASE", line}
        await memories.memory_write("c", memory)
        async with api(memories) as client:
            left = (await client.delete("/api/v1/memory/job-targets/jd-b")).json()
            assert [job["jd_id"] for job in left["readiness"]] == ["jd-a"] and left["total_sessions"] == 2
            assert (await client.delete("/api/v1/memory/job-targets/jd-b")).status_code == 404
        # Its own line is no longer a topic to ask about.
        assert (await memories.memory_read("c")).weak_competencies == ["DATABASE"]

    asyncio.run(run())


def test_another_target_role_keeps_what_every_role_shares():
    line = job_line_id("Đọc hiểu tài liệu tiếng Anh")

    async def run():
        memories = InMemoryCandidateMemoryStore()
        memory = merged(None, {"DATABASE": 1, "BHV-TEAMWORK": 2, line: 1}, target("jd-a", (line, 0.2, "Tiếng Anh")))
        await memories.memory_write("c", memory)
        async with api(memories) as client:
            await client.put("/api/v1/memory", json={"target_role": "Data Engineer"})
        assert set((await memories.memory_read("c")).weak_competencies) == {"BHV-TEAMWORK", line}

    asyncio.run(run())
