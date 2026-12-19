"""Run the ``interview-kb`` MCP server on its own.

    python -m interview_app.features.interview_kb --transport http --host 0.0.0.0 --port 8765
    INTERVIEW_KB_TOKEN=<token> python -m interview_app.features.interview_kb --transport stdio

HTTP: every request needs ``Authorization: Bearer <token>``; the token decides the scopes.
stdio: the process serves the one identity of ``INTERVIEW_KB_TOKEN`` (for desktop MCP clients
such as Claude Desktop or MCP Inspector, which start the server as a subprocess).

Search uses pgvector when ``DATABASE_URL`` is set and ``INTERVIEW_KB_SEARCH=vector`` (default
when the database is set); otherwise it ranks the catalog by word overlap.
"""
from __future__ import annotations

import argparse
import logging
import os
import sys


def _knowledge(catalog):
    from .catalog_search import CatalogKnowledgePort

    mode = os.getenv("INTERVIEW_KB_SEARCH", "vector" if os.getenv("DATABASE_URL") else "catalog").strip()
    if mode != "vector":
        return CatalogKnowledgePort(catalog)
    from sqlalchemy import create_engine

    from interview_app.adapters.rag.question_bank import VectorKnowledgePort
    from interview_app.utils.db_connect import create_vector_store

    engine = create_engine(os.environ["DATABASE_URL"], pool_size=3, max_overflow=5)
    store = create_vector_store(engine, os.getenv("INTERVIEW_KNOWLEDGE_COLLECTION", "interview_knowledge_v2"))
    return VectorKnowledgePort(store, catalog)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="interview-kb", description=__doc__.splitlines()[0])
    parser.add_argument("--transport", choices=["http", "stdio"], default="http")
    parser.add_argument("--host", default=os.getenv("INTERVIEW_KB_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.getenv("INTERVIEW_KB_PORT", "8765")))
    parser.add_argument("--describe", action="store_true", help="print tool/resource schemas as JSON and exit")
    args = parser.parse_args(argv)
    if args.describe:
        import asyncio
        import json

        from .server import describe

        print(json.dumps(asyncio.run(describe()), indent=2, ensure_ascii=False))
        return 0
    # stdout belongs to the protocol on stdio.
    logging.basicConfig(stream=sys.stderr, level=logging.INFO)

    from interview_app.database import upgrade
    from interview_app.features.knowledge.catalog import load_catalog
    from interview_core.telemetry import JsonlTraceSink, set_active_sink

    from .scopes import TokenRegistry
    from .server import build_kb_server, http_app
    from .wiring import build_service, default_engine

    set_active_sink(JsonlTraceSink(os.getenv("INTERVIEW_KB_TRACE_PATH", "logs/interview_kb_traces.jsonl")))
    catalog = load_catalog()
    engine = default_engine()
    if engine.dialect.name == "postgresql":
        upgrade(engine)
    service, audit, _ = build_service(catalog=catalog, knowledge=_knowledge(catalog), engine=engine)
    registry, _ = TokenRegistry.from_env()

    if args.transport == "stdio":
        token = os.getenv("INTERVIEW_KB_TOKEN", "").strip()
        identity = registry.resolve(token)
        if identity is None:
            print("INTERVIEW_KB_TOKEN is missing or not a known client token", file=sys.stderr)
            return 2
        build_kb_server(service, audit, bound=identity, transport="stdio").run("stdio")
        return 0

    if not len(registry):
        print("No client tokens configured (INTERVIEW_KB_*_TOKEN or INTERVIEW_KB_CLIENTS_FILE)", file=sys.stderr)
        return 2
    import uvicorn

    allowed = [h.strip() for h in os.getenv("INTERVIEW_KB_ALLOWED_HOSTS", "").split(",") if h.strip()]
    server = build_kb_server(service, audit, registry=registry, transport="http",
                             issuer_url=os.getenv("INTERVIEW_KB_ISSUER_URL", f"http://localhost:{args.port}"))
    uvicorn.run(http_app(server, audit=audit, allowed_hosts=allowed), host=args.host, port=args.port,
                log_level="info")
    return 0


if __name__ == "__main__":
    sys.exit(main())
