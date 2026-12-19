from pathlib import Path

from docling.document_converter import DocumentConverter

from interview_app.utils.logging_config import get_logger

logger = get_logger(__name__)

converter = DocumentConverter()

def is_file(path):
    if not path.is_file():
        raise FileNotFoundError(f"Document not found: {path}")

    else:
        logger.info("Starting document conversion")

def load_document(file_path: str | Path):
    path = Path(file_path)

    # raise error if the inputed path is not a file
    is_file(path)

    # Convert document into DoclingDocument type 
    try:
        result = converter.convert(str(path))
        logger.info("Document conversion completed")
        return result.document
        
    except Exception:
        logger.exception("Document conversion failed")
        raise


def load_markdown(file_path: str | Path) -> str:
    """The document as Markdown: unlike docling's chunks, it keeps headings with the text below them."""
    return load_document(file_path).export_to_markdown(escape_html=False, escape_underscores=False)
