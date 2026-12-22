import threading
import spacy
import structlog
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

logger = structlog.get_logger()

try:
    nlp = spacy.load("en_core_web_sm", disable=["parser", "ner"])
except OSError:
    import spacy.cli
    spacy.cli.download("en_core_web_sm")
    nlp = spacy.load("en_core_web_sm", disable=["parser", "ner"])

MIN_SIMILARITY_THRESHOLD = 0.04


def _normalize_text(text: str) -> str:
    """Normalize and append spaCy lemmas so both chunks and queries share normalized terms."""
    lowered = text.lower()
    doc = nlp(lowered[:10000])
    lemmas = [
        token.lemma_
        for token in doc
        if token.is_alpha and not token.is_punct and not token.is_stop and len(token.lemma_) > 1
    ]
    return f"{lowered} {' '.join(lemmas)}"


class RetrievalService:
    """
    In-memory TF-IDF index. One index per document (keyed by doc_id, tagged with user_id).
    Thread-safe for concurrent uploads.
    """

    def __init__(self):
        self._lock = threading.Lock()
        # { doc_id: { "user_id": int | None, "chunks": [...], "vectorizer": ..., "matrix": ... } }
        self._index: dict = {}

    def index_document(self, doc_id: int, chunks: list[str], user_id: int | None = None):
        """Fit TF-IDF vectorizer on lemmatized chunks and store in memory with user ownership."""
        if not chunks:
            logger.warning("retrieval_no_chunks", doc_id=doc_id, user_id=user_id)
            return

        normalized_chunks = [_normalize_text(chunk) for chunk in chunks]
        vectorizer = TfidfVectorizer(
            max_features=5000,
            stop_words="english",
            ngram_range=(1, 2),
            sublinear_tf=True,
        )
        matrix = vectorizer.fit_transform(normalized_chunks)

        with self._lock:
            self._index[doc_id] = {
                "user_id": user_id,
                "chunks": chunks,
                "vectorizer": vectorizer,
                "matrix": matrix,
            }

        logger.info("retrieval_indexed", doc_id=doc_id, user_id=user_id, chunk_count=len(chunks))

    def search(
        self,
        query: str,
        doc_ids: list[int] | None = None,
        user_id: int | None = None,
        top_k: int = 5,
    ) -> list[dict]:
        """
        Search across specified doc_ids (or all docs owned by user_id).
        Enforces user_id ownership whenever user_id is provided.
        """
        results = []
        expanded_query = _normalize_text(query)

        with self._lock:
            candidate_ids = list(doc_ids) if doc_ids is not None else list(self._index.keys())
            entries = []
            for did in candidate_ids:
                entry = self._index.get(did)
                if not entry:
                    continue
                if user_id is not None and entry.get("user_id") != user_id:
                    logger.warning(
                        "retrieval_ownership_blocked",
                        doc_id=did,
                        requester_user_id=user_id,
                        owner_user_id=entry.get("user_id"),
                    )
                    continue
                entries.append((did, entry))

        for doc_id, entry in entries:
            query_vec = entry["vectorizer"].transform([expanded_query])
            scores = cosine_similarity(query_vec, entry["matrix"])[0]

            for i, score in enumerate(scores):
                if score >= MIN_SIMILARITY_THRESHOLD:
                    results.append({
                        "doc_id": doc_id,
                        "chunk": entry["chunks"][i],
                        "score": float(score),
                    })

        results.sort(key=lambda x: x["score"], reverse=True)

        # Deduplicate highly overlapping chunks while preserving top diversity
        unique_results = []
        seen_texts = []
        for r in results:
            text = r["chunk"]
            words_r = set(text.lower().split())
            is_dup = any(
                len(words_r & set(seen.lower().split())) / max(len(words_r), 1) > 0.75
                for seen in seen_texts
            )
            if not is_dup:
                seen_texts.append(text)
                unique_results.append(r)
            if len(unique_results) == top_k:
                break

        logger.info(
            "retrieval_search_complete",
            query=query[:80],
            user_id=user_id,
            searched_docs=len(entries),
            returned_chunks=len(unique_results),
        )
        return unique_results

    def is_indexed(self, doc_id: int) -> bool:
        with self._lock:
            return doc_id in self._index

    def get_all_indexed_ids(self, user_id: int | None = None) -> list[int]:
        with self._lock:
            if user_id is None:
                return list(self._index.keys())
            return [did for did, entry in self._index.items() if entry.get("user_id") == user_id]

    def remove_document(self, doc_id: int):
        with self._lock:
            self._index.pop(doc_id, None)
        logger.info("retrieval_removed", doc_id=doc_id)


# Singleton — import this everywhere
retrieval_service = RetrievalService()
