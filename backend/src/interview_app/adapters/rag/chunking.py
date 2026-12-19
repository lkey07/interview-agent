from textwrap import wrap

from docling.chunking import HierarchicalChunker
from docling_core.transforms.chunker import BaseChunk, DocChunk
from interview_app.utils.logging_config import get_logger

logger = get_logger(__name__)

chunker = HierarchicalChunker()

def chunk_document(document) -> list[BaseChunk]:
    logger.info("Starting document chunking")

    try: 
        chunks = [DocChunk(text=part, meta=chunk.meta)
                  for chunk in chunker.chunk(dl_doc=document)
                  for part in wrap(chunk.text, width=1200, break_long_words=True,
                                   break_on_hyphens=False)]
        logger.info("Document chunking completed")
        return chunks
    
    except Exception as e:
        logger.exception(f"Document chunking failed: {e}")
        raise
