import os
from pathlib import Path
import structlog
from config import settings
from services.document_processor import extract_text, clean_text, chunk_text
from services.retrieval_service import retrieval_service

logger = structlog.get_logger()
BACKEND_DIR = Path(__file__).resolve().parent.parent


def resolve_document_path(file_path: str) -> str | None:
    """Resolve stored document path whether relative to backend/, absolute, or in UPLOAD_DIR."""
    if not file_path:
        return None
    candidates = [
        Path(file_path),
        BACKEND_DIR / file_path,
        Path(settings.UPLOAD_DIR) / os.path.basename(file_path),
    ]
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return None


class DocumentService:
    """Handles text extraction, chunking, and TF-IDF indexing for uploaded documents."""

    def process_document(self, file_path: str, doc_metadata: dict) -> int:
        """
        Extract -> clean -> chunk -> index into retrieval_service.
        Updates the Document DB record status to 'ready' or 'error' with error_message.
        """
        doc_id = doc_metadata.get("doc_id")
        user_id = doc_metadata.get("user_id")
        logger.info("processing_document_started", doc_id=doc_id, user_id=user_id, file_path=file_path)

        from database import SessionLocal
        from models.document import Document

        db = SessionLocal()
        document = db.query(Document).filter(Document.id == doc_id).first()

        try:
            if document:
                document.status = "processing"
                document.error_message = None
                db.commit()

            resolved_path = resolve_document_path(file_path) or file_path
            raw_text = extract_text(resolved_path)
            cleaned_text = clean_text(raw_text)
            char_count = len(cleaned_text)

            if char_count < 20:
                raise ValueError(
                    f"Extracted text is too short ({char_count} chars) to index meaningfully."
                )

            chunks = chunk_text(cleaned_text, chunk_size=1000)
            if not chunks:
                raise ValueError("No indexable text chunks could be produced from this document.")

            effective_user_id = user_id if user_id is not None else (document.user_id if document else None)
            retrieval_service.index_document(doc_id, chunks, user_id=effective_user_id)

            if document:
                document.status = "ready"
                document.error_message = None
                db.commit()

            logger.info(
                "processing_document_finished",
                doc_id=doc_id,
                user_id=effective_user_id,
                extracted_chars=char_count,
                chunk_count=len(chunks),
                status="ready",
            )
            return len(chunks)

        except Exception as exc:
            err_msg = str(exc)
            try:
                db.rollback()
                document = db.query(Document).filter(Document.id == doc_id).first()
                if document:
                    document.status = "error"
                    document.error_message = err_msg[:500]
                    db.commit()
            except Exception:
                pass
            logger.error(
                "document_processing_failed",
                doc_id=doc_id,
                user_id=user_id,
                status="error",
                error=err_msg,
                exc_info=True,
            )
            return 0
        finally:
            db.close()

    def rebuild_index_from_db(self) -> int:
        """Rebuild the in-memory TF-IDF index from all 'ready' documents on disk at startup."""
        from database import SessionLocal
        from models.document import Document

        db = SessionLocal()
        rebuilt = 0
        skipped = 0
        try:
            ready_docs = db.query(Document).filter(Document.status == "ready").all()
            for doc in ready_docs:
                resolved = resolve_document_path(doc.file_path)
                if not resolved:
                    skipped += 1
                    logger.warning(
                        "startup_reindex_missing_file",
                        doc_id=doc.id,
                        filename=doc.filename,
                        file_path=doc.file_path,
                    )
                    continue
                try:
                    raw_text = extract_text(resolved)
                    cleaned = clean_text(raw_text)
                    chunks = chunk_text(cleaned, chunk_size=1000)
                    if not chunks:
                        skipped += 1
                        continue
                    retrieval_service.index_document(doc.id, chunks, user_id=doc.user_id)
                    rebuilt += 1
                except Exception as exc:
                    skipped += 1
                    logger.warning(
                        "startup_reindex_doc_failed",
                        doc_id=doc.id,
                        filename=doc.filename,
                        error=str(exc),
                    )
            logger.info("startup_reindex_complete", rebuilt_docs=rebuilt, skipped_docs=skipped)
            return rebuilt
        finally:
            db.close()


document_service = DocumentService()
