"""Run with DATABASE_URL set. Uses one isolated, randomly named PostgreSQL schema."""
import asyncio
import json
import os
from uuid import uuid4

import httpx
from sqlalchemy import create_engine, text

from interview_app.adapters.storage.postgres import PostgresSessionStore
from interview_app.database import upgrade
from interview_app.features.coding.api import assigned
from interview_app.features.coding.review import make_review
from interview_app.main import create_application
from interview_core.contracts import FeedbackReport, SessionConfig, SessionState


class Clock:
    seconds = 1000.0

    def now(self):
        return self.seconds


async def verify(store):
    clock = Clock()
    class ReviewModel:
        question_calls = 0
        calls = 0

        async def structured(self, messages, schema, budget):
            assert "SECRET-EVAL-CASE" not in str(messages)
            assert "return len(x)" in messages[-1].content
            expected_requests = 2 if schema.__name__ == "CodingQuestionDraft" else 3
            assert budget.max_requests == expected_requests, (schema.__name__, budget.max_requests)
            if schema.__name__ == "CodingQuestionDraft":
                self.question_calls += 1
                return schema(
                    line=3,
                    category="complexity",
                    quality="Trả về độ dài của đối tượng đầu vào x.",
                    question="Phép gọi len(x) tốn độ phức tạp thời gian bao nhiêu và trường hợp biên nào cần chú ý?",
                )
            self.calls += 1
            return schema(rating="partial", evidence_id=1, reason="Bạn nhận ra phép lấy độ dài nhưng chưa minh họa giá trị với đầu vào cụ thể.", suggestion="Nêu kết quả khi x rỗng.")

    model = ReviewModel()
    app = create_application(store=store, clock=clock, model=model)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        identity = (await client.post("/api/v1/consent", json={"accepted": True})).json()
        headers = {"Authorization": f"Bearer {identity['token']}"}
        config = SessionConfig(
            cv_id="clock-test", jd_id="clock-test", role="QA", level="senior",
            duration_min=45, consent_ref=identity["consent_ref"],
        )
        create = await client.post("/core/v1/sessions", headers={
            **headers, "Idempotency-Key": str(uuid4()),
        }, json=config.model_dump())
        assert create.status_code == 201, create.text
        sid = create.json()["session_id"]
        session = "/core/v1/sessions/" + sid
        coding = "/api/v1/coding/" + sid

        async def post(path, revision, key=None):
            return await client.post(session + "/" + path, headers={
                **headers, "Idempotency-Key": key or str(uuid4()),
            }, json={"expected_revision": revision})

        async def load():
            result = await client.get(session, headers=headers)
            assert result.status_code == 200, result.text
            return result.json()

        assert (await post("start_coding", 0)).status_code == 409
        # Simulate a finished interview in a private test schema without calling an LLM.
        with store.engine.begin() as db:
            data = db.scalar(text("SELECT state FROM interview_sessions WHERE id = :id"), {"id": sid})
            state = SessionState.model_validate(data)
            state.status = "COMPLETED"
            state.elapsed_seconds = 300
            state.report = FeedbackReport(summary="", competencies=[])
            db.execute(text("UPDATE interview_sessions SET state = CAST(:state AS jsonb) WHERE id = :sid"),
                       {"sid": sid, "state": state.model_dump_json()})
        old = await load()
        assert old["coding_remaining_seconds"] is None
        assert old["remaining_seconds"] == 2400
        assert (await client.get(coding, headers=headers)).json()["code"] == "CODING_NOT_STARTED"

        key = str(uuid4())
        start = await post("start_coding", 0, key)
        assert start.status_code == 200, start.text
        assert start.json()["coding_remaining_seconds"] == 3000  # medium + hard
        revision = start.json()["revision"]
        exercises = await client.get(coding, headers=headers)
        assert [p["difficulty"] for p in exercises.json()["problems"]] == ["medium", "hard"]
        clock.seconds += 7
        assert (await post("start_coding", 0, key)).status_code == 200
        assert (await load())["coding_remaining_seconds"] == 2993
        second_start = await post("start_coding", revision)
        assert second_start.json()["coding_remaining_seconds"] == 2993
        revision = second_start.json()["revision"]

        pause = await post("pause", revision)
        assert pause.json()["coding_remaining_seconds"] == 2993
        clock.seconds += 300
        assert (await load())["coding_remaining_seconds"] == 2993
        assert (await client.get(coding, headers=headers)).json()["code"] == "CODING_PAUSED"
        resume = await post("resume", pause.json()["revision"])
        assert resume.json()["coding_remaining_seconds"] == 2993
        clock.seconds += 2992

        problem, other_problem = assigned(sid, config.level, config.duration_min, config.role)
        attempt = {"id": str(uuid4()), "problem_id": problem["id"], "source": "class Solution:\n    def solve(self, x):\n        return len(x)", "mode": "submit"}
        trial = dict(attempt, id=str(uuid4()), mode="run",
                     custom_cases=[problem["public"][0]["input"]])
        response = await client.post(coding, json=trial, headers=headers)
        assert response.status_code == 202
        with store.engine.begin() as db:
            db.execute(text("UPDATE coding_submissions SET result=CAST(:r AS jsonb) WHERE id=:id"),
                       {"r":json.dumps({"verdict":"Accepted"}), "id":trial["id"]})
        trials = (await client.get(coding, headers=headers)).json()
        assert not trials["submissions"] and trials["history"][0]["review"] is None
        # Drive independent ASGI clients on separate threads, as with two browser tabs.
        async def submit_from_tab(payload):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                         base_url="http://test") as tab:
                return await tab.post(coding, json=payload, headers=headers)
        attempts = [attempt, dict(attempt, id=str(uuid4()))]
        responses = await asyncio.gather(*(
            asyncio.to_thread(asyncio.run, submit_from_tab(payload)) for payload in attempts
        ))
        assert sorted(response.status_code for response in responses) == [202, 409]
        attempt = attempts[next(i for i,response in enumerate(responses) if response.status_code == 202)]
        assert (await client.get(session + "/report", headers=headers)).status_code == 202
        assert (await client.post(coding,json=attempt,headers=headers)).json()["id"] == attempt["id"]
        for duplicate in (dict(attempt, id=str(uuid4())), dict(attempt, source="different")):
            assert (await client.post(coding,json=duplicate,headers=headers)).status_code == 409
        pending = (await client.get(coding,headers=headers)).json()["submissions"][problem["id"]]
        assert pending["source"] == attempt["source"] and pending["review"] is None
        marker = "SECRET-EVAL-CASE"
        legacy = {"verdict": "Runtime Error", "passed": 3, "total": 28, "error": marker,
                  "failed_case": {"is_public": False, "index": 4, "input": marker,
                                  "expected": marker, "output": marker, "stdout": marker}}
        attempt_url = coding + "/" + attempt["id"]
        def set_result(result):
            with store.engine.begin() as db:
                db.execute(text("UPDATE coding_submissions SET result=CAST(:r AS jsonb) WHERE id=:id"),
                           {"r": json.dumps(result) if result is not None else None, "id": attempt["id"]})
        set_result(legacy)
        with store.engine.begin() as db:
            db.execute(text("UPDATE coding_submissions SET review=CAST(:r AS jsonb) WHERE id=:id"),
                       {"id":attempt["id"], "r":json.dumps(make_review(attempt["source"], legacy["verdict"]))})
        transcript = []
        for path in (coding, attempt_url):
            response = await client.get(path, headers=headers)
            assert response.status_code == 200
            transcript.append(response.text)
        explanation_url = attempt_url + "/explanation"
        for answer in ("Test ẩn là gì?", "len(x) trả về độ dài trong O(1); trường hợp biên là danh sách rỗng."):
            response = await client.post(explanation_url, headers=headers, json={"answer": answer})
            assert response.status_code == 200, response.text
            review = response.json()
            assert review["quote"] == attempt["source"].splitlines()[review["line"]-1].strip()
            assert review["question"]
            if answer == "Test ẩn là gì?":
                assert review["help"] and "answer" not in review
            else:
                assert review["feedback"] and review["answer"] == answer
            transcript.append(response.text)
        assert model.question_calls == 1 and model.calls == 1 and "Đúng một phần" in review["feedback"]
        repeated = await client.post(explanation_url, headers=headers, json={"answer": answer})
        assert repeated.json() == review and model.calls == 1 and model.question_calls == 1
        stranger = (await client.post("/api/v1/consent", json={"accepted": True})).json()
        denied = await client.post(explanation_url, headers={"Authorization": "Bearer " + stranger["token"]},
                                   json={"answer": "private"})
        assert denied.status_code == 404
        assert marker not in "".join(transcript)
        set_result(None)
        clock.seconds += 1
        assert (await load())["coding_remaining_seconds"] == 0
        assert (await client.get(session + "/report", headers=headers)).status_code == 202
        for mode in ("run", "submit"):
            response = await client.post(coding, json=dict(attempt, id=str(uuid4()), mode=mode), headers=headers)
            assert response.status_code == 409 and response.json()["code"] == "CODING_TIME_EXPIRED"

        with store.engine.begin() as db:
            db.execute(text("""
                UPDATE coding_submissions
                SET result = CAST(:result AS jsonb)
                WHERE id=:id
            """), {"id": attempt["id"], "result": json.dumps({"verdict": "Wrong Answer", "passed": 6, "total": 28})})
            for problem_id, mode, passed, age in (
                (problem["id"], "submit", 19, 40),
                *((problem["id"], "submit", 12, i) for i in range(32)),
                (other_problem["id"], "run", 28, 1),
            ):
                db.execute(text("""
                    INSERT INTO coding_submissions(id, session_id, problem_id, version, mode, result, created_at)
                    SELECT :id, session_id, :problem, version, :mode, CAST(:result AS jsonb),
                           now() - make_interval(secs => :age)
                    FROM coding_submissions WHERE id=:pending_id
                """), {
                    "id": str(uuid4()), "problem": problem_id, "mode": mode, "age": age,
                    "result": json.dumps({"verdict": "Accepted" if passed == 28 else "Wrong Answer", "passed": passed, "total": 28}),
                    "pending_id": attempt["id"],
                })
        report = await client.get(session + "/report", headers=headers)
        assert report.status_code == 200, report.text
        assert [{k: row[k] for k in ("problem_id","title","tests_passed","tests_total","submitted")}
                for row in report.json()["coding"]] == [
            {"problem_id": problem["id"], "title": problem["title"], "tests_passed": 19, "tests_total": 28, "submitted": True},
            {"problem_id": other_problem["id"], "title": other_problem["title"], "tests_passed": 0, "tests_total": 28, "submitted": False},
        ]

        with store.engine.begin() as db:
            db.execute(text("UPDATE coding_submissions SET review=review - 'answer' - 'feedback' WHERE id=:id"),
                       {"id":attempt["id"]})
        assert (await client.post(explanation_url, headers=headers, json={"answer":answer})).status_code == 200
        assert (await client.post(explanation_url, headers=headers, json={"answer":"change"})).status_code == 409
        with store.engine.begin() as db:
            db.execute(text("UPDATE coding_submissions SET mode='submit', result=CAST(:r AS jsonb) "
                            "WHERE problem_id=:id"), {"r": json.dumps({"verdict":"Judge Error"}), "id": other_problem["id"]})
        excluded = (await client.get(session + "/report", headers=headers)).json()["coding"]
        assert excluded[1]["system_error"] and excluded[1]["tests_total"] == 0
        assert excluded[0]["tests_passed"] == 19
        # All-Accepted sessions still get the same full report before the deadline.
        with store.engine.begin() as db:
            db.execute(text("""
                UPDATE interview_sessions
                SET state = jsonb_set(state, '{coding_deadline}', CAST(:deadline AS jsonb))
                WHERE id = :id
            """), {"deadline": str(clock.seconds + 10), "id": sid})
            db.execute(text("""
                UPDATE coding_submissions SET mode = 'submit', result = CAST(:result AS jsonb)
                WHERE problem_id=:problem OR id=:id
            """), {"problem": other_problem["id"], "id": attempt["id"],
                   "result": json.dumps({"verdict": "Accepted", "passed": 28, "total": 28})})
        with store.engine.begin() as db:
            db.execute(text("UPDATE coding_submissions SET result=CAST(:r AS jsonb) WHERE problem_id=:id AND mode='submit'"),
                       {"r": json.dumps({"verdict":"Wrong Answer","passed":8}), "id":other_problem["id"]})
        partial = await client.get(session + "/report", headers=headers)
        assert partial.status_code == 200 and partial.json()["coding"][1]["tests_passed"] == 8
        final = await client.get(session + "/report", headers=headers)
        assert final.status_code == 200, final.text
        assert final.json()["coding"][0]["tests_passed"] == 28
        assert marker not in final.text
        assert final.json()["coding"][0]["review"]["answer"] == answer
        print("Authenticated transcript, reviews, ownership, system-error exclusion and timed report passed on PostgreSQL: pending submissions, best older submission, run exclusions, zero for missing submission, early full report.")



database = os.environ["DATABASE_URL"]
schema = "qa_clock_" + uuid4().hex
base = create_engine(database)
with base.begin() as db:
    db.execute(text(f"CREATE SCHEMA {schema}"))
engine = create_engine(database, connect_args={"options": "-c search_path=" + schema})
try:
    upgrade(engine)
    asyncio.run(verify(PostgresSessionStore(engine)))
finally:
    engine.dispose()
    with base.begin() as db:
        db.execute(text(f"DROP SCHEMA {schema} CASCADE"))
    base.dispose()
