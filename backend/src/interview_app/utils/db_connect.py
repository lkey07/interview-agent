import os

from dotenv import load_dotenv
from langchain_google_genai import GoogleGenerativeAIEmbeddings
from langchain_postgres import PGVector
from sqlalchemy import create_engine

from interview_app.adapters.rag.local_test_embeddings import LocalTestEmbeddings
from interview_app.utils.logging_config import get_logger

load_dotenv()
logger = get_logger(__name__)


def _get_database_url() -> str:
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise ValueError(
            "DATABASE_URL is missing. Set it in the project .env file"
        )
    return database_url


def create_vector_store(engine, collection_name: str) -> PGVector:
    backend = os.getenv("INTERVIEW_EMBEDDING_BACKEND", "gemini")
    if backend == "local-test":
        embedding_model = LocalTestEmbeddings()
        collection_name += "_local_test_v1"
    elif backend == "gemini":
        api_key = os.getenv("GEMINI_EMBEDDING_API_KEY")
        if not api_key:
            raise ValueError("GEMINI_EMBEDDING_API_KEY is missing")
        embedding_model = GoogleGenerativeAIEmbeddings(
            model=os.getenv("GEMINI_EMBEDDING_MODEL", "gemini-embedding-001"),
            google_api_key=api_key,
        )
    else:
        raise ValueError(f"Unknown INTERVIEW_EMBEDDING_BACKEND: {backend}")

    logger.info("Creating PGVector connection")
    return PGVector(
        embeddings=embedding_model,
        collection_name=collection_name,
        connection=engine,
        use_jsonb=True,
    )


def create_db_engine():
    return create_engine(_get_database_url(), pool_size=5, max_overflow=10)
