import re
import pdfplumber
import pypdf
import spacy
import structlog

logger = structlog.get_logger()
nlp = spacy.load("en_core_web_sm")


def extract_text(file_path: str) -> str:
    """
    Extract raw text from PDF or TXT file.
    Uses pdfplumber for PDFs, with pypdf fallback if pdfplumber extracts empty/short text.
    """
    lower_path = file_path.lower()
    if lower_path.endswith(".pdf"):
        text = ""
        image_count = 0
        page_count = 0

        try:
            with pdfplumber.open(file_path) as pdf:
                page_count = len(pdf.pages)
                pages_text = []
                for page in pdf.pages:
                    image_count += len(page.images or [])
                    pages_text.append(page.extract_text() or "")
                text = "\n".join(pages_text)
        except Exception as exc:
            logger.warning("pdfplumber_extract_failed", file_path=file_path, error=str(exc))

        if len(text.strip()) < 20:
            try:
                reader = pypdf.PdfReader(file_path)
                page_count = page_count or len(reader.pages)
                fallback_text = "\n".join((page.extract_text() or "") for page in reader.pages)
                if len(fallback_text.strip()) > len(text.strip()):
                    text = fallback_text
                    logger.info("pypdf_fallback_used", file_path=file_path, chars=len(text.strip()))
            except Exception as exc:
                logger.warning("pypdf_extract_failed", file_path=file_path, error=str(exc))

        if len(text.strip()) < 20:
            if image_count > 0:
                raise ValueError(
                    f"No extractable text found in PDF ({page_count} page(s), {image_count} embedded image(s)). "
                    "This appears to be a scanned/image-only PDF and OCR is not enabled."
                )
            raise ValueError(
                f"No extractable text found in PDF ({page_count} page(s)). "
                "The file may be scanned, encrypted, or use unsupported font encoding."
            )

        return text

    elif lower_path.endswith(".txt"):
        with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
            text = f.read()
        if len(text.strip()) < 20:
            raise ValueError("Uploaded text file is empty or too short to index.")
        return text
    else:
        raise ValueError(f"Unsupported file type: {file_path}")


def clean_text(text: str) -> str:
    """Normalize whitespace while preserving line structure for headings and bullet points."""
    text = re.sub(r"[^\x20-\x7E\n\t]", " ", text or "")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    cleaned_lines = [line for line in lines if line]
    return "\n".join(cleaned_lines).strip()


def _split_oversized_block(block: str, chunk_size: int, overlap: int = 120) -> list[str]:
    """Split a long block without sentence punctuation into bounded character chunks."""
    if len(block) <= chunk_size:
        return [block]
    parts = []
    start = 0
    step = max(1, chunk_size - overlap)
    while start < len(block):
        end = min(len(block), start + chunk_size)
        if end < len(block):
            space_idx = block.rfind(" ", start + int(chunk_size * 0.6), end)
            if space_idx > start:
                end = space_idx
        part = block[start:end].strip()
        if len(part) >= 20:
            parts.append(part)
        if end >= len(block):
            break
        start = max(start + 1, end - overlap)
    return parts


def chunk_text(text: str, chunk_size: int = 1000) -> list[str]:
    """
    Split text into bounded chunks (~1000 chars) respecting line and sentence boundaries.
    Ensures structured resumes/lists are split cleanly without creating giant single chunks.
    """
    if not text or not text.strip():
        return []

    units: list[str] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if len(line) <= chunk_size:
            sentences = re.split(r"(?<=[.!?])\s+", line)
            for s in sentences:
                s = s.strip()
                if s:
                    units.extend(_split_oversized_block(s, chunk_size))
        else:
            sentences = re.split(r"(?<=[.!?])\s+", line)
            for s in sentences:
                s = s.strip()
                if s:
                    units.extend(_split_oversized_block(s, chunk_size))

    chunks: list[str] = []
    current = ""
    for unit in units:
        candidate = f"{current}\n{unit}".strip() if current else unit
        if len(candidate) <= chunk_size:
            current = candidate
        else:
            if len(current.strip()) >= 30:
                chunks.append(current.strip())
            current = unit

    if len(current.strip()) >= 30:
        chunks.append(current.strip())

    # Fallback: if the whole document was < 30 chars? Already guarded by >= 20 in extract_text,
    # handle 20-29 char docs gracefully as a single chunk.
    if not chunks and len(text.strip()) >= 20:
        chunks.append(text.strip()[:chunk_size])

    return chunks


def extract_nlp_metadata(chunk: str) -> dict:
    """
    Run spaCy on a chunk. Returns keywords and named entities.
    Used to enrich chunk metadata — not sent to LLM directly.
    """
    doc = nlp(chunk[:5000])  # cap for performance
    keywords = list(set(
        token.lemma_.lower()
        for token in doc
        if token.is_alpha and not token.is_stop and len(token.text) > 2
    ))
    entities = list(set(
        f"{ent.text} ({ent.label_})"
        for ent in doc.ents
    ))
    return {"keywords": keywords[:20], "entities": entities[:10]}
