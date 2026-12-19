# CV/JD source adapter for session preparation

`IngestedSourcePort` reads the redacted pgvector rows created by Tài's
`IngestionPipeline`. To make an upload available to a session, call
`ingest_document(path, "cv", owner_id=principal.owner_id, source_id=cv_id)` and
likewise for `"jd"`/`jd_id`. Use distinct, opaque IDs per upload and pass the
same IDs in `SessionConfig`. The pipeline stores owner ID, source ID, a SHA-256
version, chunk count, and redacted text with each vector row. Existing calls
without owner/source IDs remain possible for offline ingestion, but those rows
are not exposed to sessions.

Install the adapter dependencies with `python -m pip install -e "./backend[rag]"`.

Create the adapter with `IngestedSourcePort(engine)` and inject it as the
`source` dependency of `CoreDependencies` (or `create_application` after the
Backend shell is merged). It returns a ready `SourceBundle` only when both CV
and JD belong to the caller and each has a complete, single-version set of
redacted chunks. Missing, foreign, or incomplete sources return `unavailable`.

The Backend intake route and its choice of IDs are owned by the Backend team;
that route must pass the authenticated `owner_id` during ingestion. The model,
database, and embedding services must be configured to run a full session.
