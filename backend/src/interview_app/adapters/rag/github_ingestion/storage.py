"""Canonical PostgreSQL storage and session-scoped README lookup."""

import bisect
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import text

from .fetch import FetchedReadme
from .markdown import ReadmeChunk, citation_url


@dataclass(frozen=True)
class StoredChunk:
    chunk_id: str
    source_id: str
    commit_sha: str
    original_text: str
    embedding_text: str | None
    content_type: str
    source_url: str
    line_start: int
    line_end: int
    heading_path: tuple[str, ...] = ()
    repo_url: str = ""


class ReadmeRepository:
    def __init__(self, engine, session_store):
        self.engine = engine
        self.session_store = session_store

    def ensure_schema(self) -> None:
        statements = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8").split(";")
        with self.engine.begin() as connection:
            for statement in statements:
                if statement.strip():
                    connection.execute(text(statement))

    def existing_source(self, owner_id: str, cv_id: str, repo_url: str):
        with self.engine.connect() as connection:
            return connection.execute(text("""
                SELECT source_id, status, error_code, error_message
                FROM github_readme_sources
                WHERE owner_id=:owner_id AND cv_id=:cv_id AND repo_url=:repo_url
            """), {"owner_id": owner_id, "cv_id": cv_id, "repo_url": repo_url}).mappings().first()

    def list_repositories(self, owner_id: str, cv_id: str) -> list[tuple[str, str]]:
        """(source_id, repo_url) of every repository recorded for the CV, with or without a README."""
        with self.engine.connect() as connection:
            return [tuple(row) for row in connection.execute(text("""
                SELECT source_id, repo_url FROM github_readme_sources
                WHERE owner_id=:owner_id AND cv_id=:cv_id ORDER BY created_at, source_id
            """), {"owner_id": owner_id, "cv_id": cv_id})]

    def _source_id(self, owner_id: str, cv_id: str, repo_url: str) -> str:
        key = json.dumps([owner_id, cv_id, repo_url.lower()], ensure_ascii=False)
        return "readme-" + hashlib.sha256(key.encode("utf-8")).hexdigest()

    def save_failure(self, owner_id: str, cv_id: str, repo_url: str, code: str, message: str) -> str:
        source_id = self._source_id(owner_id, cv_id, repo_url)
        with self.engine.begin() as connection:
            connection.execute(text("""
                INSERT INTO github_readme_sources
                    (source_id, owner_id, cv_id, repo_url, status, error_code, error_message)
                VALUES (:source_id, :owner_id, :cv_id, :repo_url, 'failed', :code, :message)
                ON CONFLICT (owner_id, cv_id, repo_url) DO UPDATE SET
                    status='failed', error_code=EXCLUDED.error_code,
                    error_message=EXCLUDED.error_message, readme_path=NULL,
                    commit_sha=NULL, content_sha256=NULL, raw_markdown=NULL
            """), {"source_id": source_id, "owner_id": owner_id, "cv_id": cv_id,
                   "repo_url": repo_url, "code": code, "message": message})
            connection.execute(text("DELETE FROM github_readme_chunks WHERE source_id=:source_id"),
                               {"source_id": source_id})
        return source_id

    def save_pending(self, owner_id: str, cv_id: str, readme: FetchedReadme,
                     chunks: list[ReadmeChunk]) -> tuple[str, list[str]]:
        source_id = self._source_id(owner_id, cv_id, readme.repo.url)
        content_hash = hashlib.sha256(readme.markdown.encode("utf-8")).hexdigest()
        ids = [str(uuid5(NAMESPACE_URL,
                         f"{source_id}:{readme.commit_sha}:{chunk.start_offset}:{chunk.end_offset}"))
               for chunk in chunks]
        with self.engine.begin() as connection:
            connection.execute(text("""
                INSERT INTO github_readme_sources
                    (source_id, owner_id, cv_id, repo_url, readme_path, commit_sha,
                     content_sha256, raw_markdown, status, error_code, error_message)
                VALUES (:source_id, :owner_id, :cv_id, :repo_url, :path, :commit_sha,
                        :content_hash, :markdown, 'pending', NULL, NULL)
                ON CONFLICT (owner_id, cv_id, repo_url) DO UPDATE SET
                    readme_path=EXCLUDED.readme_path, commit_sha=EXCLUDED.commit_sha,
                    content_sha256=EXCLUDED.content_sha256, raw_markdown=EXCLUDED.raw_markdown,
                    status='pending', error_code=NULL, error_message=NULL
            """), {"source_id": source_id, "owner_id": owner_id, "cv_id": cv_id,
                   "repo_url": readme.repo.url, "path": readme.path,
                   "commit_sha": readme.commit_sha, "content_hash": content_hash,
                   "markdown": readme.markdown})
            connection.execute(text("DELETE FROM github_readme_chunks WHERE source_id=:source_id"),
                               {"source_id": source_id})
            for index, (chunk_id, chunk) in enumerate(zip(ids, chunks)):
                connection.execute(text("""
                    INSERT INTO github_readme_chunks
                        (chunk_id, source_id, chunk_index, content_type, original_text,
                         embedding_text, heading_path, start_offset, end_offset, line_start,
                         line_end, block_line_start, block_line_end, source_url)
                    VALUES (:chunk_id, :source_id, :chunk_index, :content_type, :original_text,
                            :embedding_text, CAST(:heading_path AS jsonb), :start_offset, :end_offset,
                            :line_start, :line_end, :block_line_start, :block_line_end, :source_url)
                """), {"chunk_id": chunk_id, "source_id": source_id, "chunk_index": index,
                       "content_type": chunk.content_type, "original_text": chunk.original_text,
                       "embedding_text": chunk.embedding_text,
                       "heading_path": json.dumps(chunk.heading_path, ensure_ascii=False),
                       "start_offset": chunk.start_offset, "end_offset": chunk.end_offset,
                       "line_start": chunk.line_start, "line_end": chunk.line_end,
                       "block_line_start": chunk.block_line_start, "block_line_end": chunk.block_line_end,
                       "source_url": citation_url(readme.repo.url, readme.commit_sha, readme.path, chunk)})
        return source_id, ids

    def set_status(self, source_id: str, status: str, code: str | None = None,
                   message: str | None = None) -> None:
        if status not in {"ready", "failed"}:
            raise ValueError("Invalid README status")
        with self.engine.begin() as connection:
            connection.execute(text("""
                UPDATE github_readme_sources
                SET status=:status, error_code=:code, error_message=:message
                WHERE source_id=:source_id
            """), {"source_id": source_id, "status": status, "code": code, "message": message})

    def list_chunks_for_source(self, source_id: str) -> list[StoredChunk]:
        with self.engine.connect() as connection:
            rows = connection.execute(text("""
                SELECT c.chunk_id, c.source_id, s.commit_sha, c.original_text,
                       c.embedding_text, c.content_type, c.source_url,
                       c.line_start, c.line_end
                FROM github_readme_chunks c
                JOIN github_readme_sources s ON s.source_id=c.source_id
                WHERE c.source_id=:source_id ORDER BY c.chunk_index
            """), {"source_id": source_id}).mappings().all()
        return [StoredChunk(**row) for row in rows]

    async def bind_session(self, owner_id: str, session_id: str) -> int:
        state = await self.session_store.get_owned(session_id, owner_id)
        with self.engine.begin() as connection:
            result = connection.execute(text("""
                INSERT INTO github_readme_session_sources (owner_id, session_id, source_id)
                SELECT :owner_id, :session_id, source_id FROM github_readme_sources
                WHERE owner_id=:owner_id AND cv_id=:cv_id AND status='ready'
                ON CONFLICT DO NOTHING
            """), {"owner_id": owner_id, "session_id": session_id, "cv_id": state.config.cv_id})
            return result.rowcount

    async def list_session_chunks(self, owner_id: str, session_id: str) -> list[StoredChunk]:
        await self.bind_session(owner_id, session_id)
        state = await self.session_store.get_owned(session_id, owner_id)
        with self.engine.connect() as connection:
            sources = connection.execute(text("""
                SELECT s.source_id, s.commit_sha, s.raw_markdown, s.content_sha256,
                       s.repo_url, s.readme_path
                FROM github_readme_sources s
                JOIN github_readme_session_sources m ON m.source_id=s.source_id
                WHERE m.owner_id=:owner_id AND m.session_id=:session_id
                  AND s.owner_id=:owner_id AND s.cv_id=:cv_id AND s.status='ready'
                ORDER BY s.source_id
            """), {"owner_id": owner_id, "session_id": session_id,
                   "cv_id": state.config.cv_id}).mappings().all()
            chunks = []
            for source in sources:
                raw = source["raw_markdown"]
                if (not isinstance(raw, str)
                        or hashlib.sha256(raw.encode("utf-8")).hexdigest() != source["content_sha256"]):
                    raise ValueError("README_SOURCE_MISMATCH")
                offsets = [0]
                for line in raw.splitlines(keepends=True):
                    offsets.append(offsets[-1] + len(line))
                rows = connection.execute(text("""
                    SELECT chunk_id, source_id, original_text, embedding_text,
                           content_type, source_url, line_start, line_end,
                           start_offset, end_offset, heading_path
                    FROM github_readme_chunks WHERE source_id=:source_id
                    ORDER BY chunk_index
                """), {"source_id": source["source_id"]}).mappings().all()
                for row in rows:
                    source_url = (f"{source['repo_url']}/blob/{source['commit_sha']}/"
                                  f"{quote(source['readme_path'], safe='/')}?plain=1"
                                  f"#L{row['line_start']}-L{row['line_end']}")
                    if (raw[row["start_offset"]:row["end_offset"]] != row["original_text"]
                            or bisect.bisect_right(offsets, row["start_offset"]) != row["line_start"]
                            or bisect.bisect_right(offsets, row["end_offset"] - 1) != row["line_end"]
                            or source_url != row["source_url"]):
                        raise ValueError("README_SOURCE_MISMATCH")
                    values = {field: row[field] for field in StoredChunk.__dataclass_fields__
                              if field not in {"commit_sha", "heading_path", "repo_url"}}
                    heading = row["heading_path"]
                    if isinstance(heading, str):
                        heading = json.loads(heading)
                    chunks.append(StoredChunk(
                        commit_sha=source["commit_sha"], repo_url=source["repo_url"],
                        heading_path=tuple(str(item) for item in heading or ()), **values))
        return chunks

    def load_cv_text(self, owner_id: str, cv_id: str) -> str:
        """Read the owner's indexed CV; only the redacted canonical CV is eligible."""
        with self.engine.connect() as connection:
            rows = connection.execute(text("""
                SELECT document, cmetadata FROM langchain_pg_embedding
                WHERE cmetadata->>'owner_id'=:owner_id
                  AND cmetadata->>'source_id'=:cv_id
                  AND cmetadata->>'document_type'='cv'
            """), {"owner_id": owner_id, "cv_id": cv_id}).mappings().all()
        if not rows:
            raise ValueError("CV_NOT_FOUND_OR_NOT_OWNED")
        versions = set()
        counts = set()
        ordered = {}
        for row in rows:
            metadata = row["cmetadata"]
            if isinstance(metadata, str):
                metadata = json.loads(metadata)
            if not isinstance(metadata, dict) or metadata.get("redacted") is not True:
                raise ValueError("CV_INCOMPLETE")
            index, count = metadata.get("chunk_index"), metadata.get("chunk_count")
            version = metadata.get("version")
            if (not isinstance(index, int) or isinstance(index, bool) or index < 0
                    or not isinstance(count, int) or isinstance(count, bool) or count < 1
                    or not isinstance(version, str) or not version
                    or metadata.get("source_sha256") != version
                    or not isinstance(row["document"], str) or not row["document"].strip()
                    or index in ordered):
                raise ValueError("CV_INCOMPLETE")
            ordered[index] = row["document"]
            versions.add(version)
            counts.add(count)
        if len(versions) != 1 or len(counts) != 1 or set(ordered) != set(range(next(iter(counts)))):
            raise ValueError("CV_INCOMPLETE")
        return "\n".join(ordered[index] for index in sorted(ordered))
