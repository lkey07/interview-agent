import asyncio

import httpx

from interview_app.main import create_application


def test_shell_exposes_only_available_capabilities(memory_store):
    app = create_application(store=memory_store)
    async def run():
      async with httpx.AsyncClient(
          transport=httpx.ASGITransport(app=app), base_url="http://test"
      ) as client:
        assert (await client.get("/health")).json() == {"status": "ok"}
        capabilities = (await client.get("/api/v1/capabilities")).json()
        assert not any(capabilities[name] for name in ("intake", "prepare", "grading"))
        assert (await client.post("/api/v1/consent", json={"accepted": False})).status_code == 403

        issued = (await client.post("/api/v1/consent", json={"accepted": True})).json()
        auth = {"Authorization": f"Bearer {issued['token']}"}
        assert (await client.post("/api/v1/intake", headers=auth)).status_code == 501

        created = await client.post(
            "/core/v1/sessions",
            headers={**auth, "Idempotency-Key": "create-1"},
            json={
                "cv_id": "cv-from-future-adapter", "jd_id": "jd-from-future-adapter",
                "role": "Backend Engineer", "level": "junior",
                "consent_ref": issued["consent_ref"],
            },
        )
        assert created.status_code == 201
        session = created.json()
        assert session["status"] == "PREPARING"
        assert session["revision"] == 0
        sid = session["session_id"]
        replay = await client.post(
            "/core/v1/sessions",
            headers={**auth, "Idempotency-Key": "create-1"},
            json={
                "cv_id": "cv-from-future-adapter", "jd_id": "jd-from-future-adapter",
                "role": "Backend Engineer", "level": "junior",
                "consent_ref": issued["consent_ref"],
            },
        )
        assert replay.status_code == 201
        assert replay.json()["session_id"] == sid

        assert (await client.get(f"/core/v1/sessions/{sid}", headers=auth)).status_code == 200
        blocked = await client.post(
            f"/core/v1/sessions/{sid}/prepare",
            headers={**auth, "Idempotency-Key": "prepare-1"},
            json={"expected_revision": 0},
        )
        assert blocked.status_code == 503
        assert blocked.json()["code"] == "ADAPTER_UNAVAILABLE"

        other = (await client.post("/api/v1/consent", json={"accepted": True})).json()
        assert (await client.get(
            f"/core/v1/sessions/{sid}",
            headers={"Authorization": f"Bearer {other['token']}"},
        )).status_code == 404
    asyncio.run(run())
