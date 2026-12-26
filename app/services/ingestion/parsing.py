"""Extract document text locally, falling back to LlamaParse for sparse or unsupported files."""
import logging
from pathlib import Path

from langsmith import traceable

from app.config import get_settings

logger = logging.getLogger(__name__)


def _try_fast_local_extract(file_path: Path) -> list[str] | None:
    """Read plain text, PDF or DOCX content without a network call."""
    ext = file_path.suffix.lower()

    if ext in (".txt", ".md"):
        text = file_path.read_text(encoding="utf-8", errors="replace")
        return [text] if text.strip() else None

    if ext == ".pdf":
        try:
            import pymupdf
            pages = []
            with pymupdf.open(str(file_path)) as doc:
                for page in doc:
                    text = page.get_text()
                    if text and text.strip():
                        pages.append(text.strip())
            if pages:
                return pages
        except ImportError:
            logger.debug("[ingestion] PyMuPDF not installed, skipping local PDF extraction.")
        except Exception as exc:
            logger.warning("[ingestion] PyMuPDF local extraction error: %s", exc)

    if ext == ".docx":
        try:
            from docx import Document as DocxDocument
            docx = DocxDocument(str(file_path))
            full_text = "\n".join(p.text for p in docx.paragraphs if p.text.strip())
            return [full_text] if full_text.strip() else None
        except ImportError:
            logger.debug("[ingestion] python-docx not installed, skipping DOCX extraction.")
        except Exception as exc:
            logger.warning("[ingestion] python-docx extraction error: %s", exc)

    return None


def _llamaparse_extract(file_path: Path) -> list[str]:
    """Use LlamaParse with fast_mode=True to extract text from complex or scanned docs."""
    api_key = (get_settings().llama_cloud_api_key or "").strip()
    if not api_key or api_key.startswith("llx-...") or len(api_key) < 10:
        logger.warning("[ingestion] LLAMA_CLOUD_API_KEY is not configured or is a placeholder.")
        return []

    try:
        from llama_parse import LlamaParse
        parser = LlamaParse(
            api_key=api_key,
            result_type="markdown",
            fast_mode=True,
            verbose=False,
            num_workers=4,
        )
        documents = parser.load_data(str(file_path))
        return [doc.text.strip() for doc in documents if doc.text and doc.text.strip()]
    except Exception as exc:
        logger.error("[ingestion] LlamaParse cloud extraction failed: %s", exc)
        return []


@traceable(name="Parse Document", run_type="parser")
def parse_document(file_path: Path) -> list[str]:
    """Prefer substantial local text, then cloud text, then any partial local text."""
    local_pages = _try_fast_local_extract(file_path)
    if local_pages:
        total_chars = sum(len(p) for p in local_pages)
        if total_chars >= 50:
            logger.info("[ingestion] Fast local extraction succeeded (%d pages, %d chars).", len(local_pages), total_chars)
            return local_pages

    logger.info("[ingestion] Local extraction yielded minimal or no text — falling back to LlamaParse cloud parser.")
    cloud_pages = _llamaparse_extract(file_path)
    if cloud_pages:
        logger.info("[ingestion] LlamaParse extraction succeeded (%d pages).", len(cloud_pages))
        return cloud_pages

    if local_pages:
        logger.warning("[ingestion] LlamaParse unavailable or empty; falling back to %d locally extracted page(s).", len(local_pages))
        return local_pages

    raise ValueError(
        f"Could not extract readable text from '{file_path.name}'. "
        "If this is a scanned document or image-only PDF, please verify that LLAMA_CLOUD_API_KEY is configured and active."
    )
