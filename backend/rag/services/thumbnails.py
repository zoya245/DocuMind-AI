"""Card-preview generation for documents.

PDFs are rasterized to a small PNG of their first page (PyMuPDF is already a
project dependency). Plain-text formats get a short excerpt of the raw file
head instead, which the frontend renders as a live text snippet. Everything
here is best-effort: any failure is logged and leaves the fields empty so the
frontend can fall back to its generic placeholder.
"""

import logging
import uuid

from django.core.files.base import ContentFile

from rag.models import Document

logger = logging.getLogger(__name__)

# Cards render thumbnails at ~300 CSS px wide; 400 px covers 2x DPR without
# shipping full-resolution page rasters.
THUMBNAIL_MAX_WIDTH = 400
# Head of TXT/MD content shown inside the card snippet.
PREVIEW_TEXT_MAX_CHARS = 600

_TEXT_FILE_TYPES = {"txt", "md"}


def rasterize_pdf_first_page(file_path: str) -> bytes | None:
    """Render page 1 of ``file_path`` to PNG bytes (<= THUMBNAIL_MAX_WIDTH wide)."""
    import fitz

    pdf = fitz.open(file_path)
    try:
        if len(pdf) == 0:
            return None
        page = pdf[0]
        width = page.rect.width
        zoom = THUMBNAIL_MAX_WIDTH / width if width > 0 else 1.0
        pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
        return pix.tobytes("png")
    finally:
        pdf.close()


def extract_preview_text(file_path: str) -> str:
    """Return the head of a UTF-8 text file for the card snippet."""
    with open(file_path, "r", encoding="utf-8", errors="replace") as f:
        return f.read(PREVIEW_TEXT_MAX_CHARS)


def generate_thumbnail(document: Document) -> None:
    """Populate preview assets for ``document``. Never raises.

    Called early in ingestion so previews exist even when embedding later
    fails and the document ends up in the error state.
    """
    try:
        file_path = document.file.path
        if document.file_type == "pdf":
            png_bytes = rasterize_pdf_first_page(file_path)
            if not png_bytes:
                logger.warning(
                    "[THUMB] PDF %s has no pages; skipping thumbnail", document.id
                )
                return
            # Drop the previous asset so repeated ingestions don't accumulate
            # suffixed copies in storage.
            if document.thumbnail:
                document.thumbnail.delete(save=False)
            document.thumbnail.save(
                f"{uuid.uuid4().hex}.png",
                ContentFile(png_bytes),
                save=False,
            )
            document.save()
            logger.info("[THUMB] Thumbnail generated for document %s", document.id)
        elif document.file_type in _TEXT_FILE_TYPES:
            document.preview_text = extract_preview_text(file_path)
            document.save()
            logger.info(
                "[THUMB] Preview text stored for document %s", document.id
            )
        # Other types (e.g. docx) intentionally keep the placeholder fallback.
    except Exception:
        # A missing/corrupt source file must never break ingestion.
        logger.warning(
            "[THUMB] Thumbnail generation failed for document %s",
            getattr(document, "id", None),
            exc_info=True,
        )
