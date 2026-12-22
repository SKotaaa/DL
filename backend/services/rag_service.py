import structlog
from config import settings
from services.retrieval_service import retrieval_service
from services.llm_service import call_llama, build_reasoning_prompt, build_general_prompt

logger = structlog.get_logger()


def generate_response(
    query: str,
    document_ids: list[int] | None,
    document_names: dict[int, str],
    user_id: int | None = None,
) -> dict:
    """
    Main chat & RAG pipeline called from chat.py.
    Supports both document-grounded RAG mode and general conversational mode.
    """
    logger.info("rag_generate_started", query=query[:100], document_ids=document_ids, user_id=user_id)

    has_candidate_docs = bool(document_ids) or bool(document_names)
    results = []

    if has_candidate_docs:
        search_ids = document_ids if document_ids else list(document_names.keys())
        results = retrieval_service.search(
            query=query,
            doc_ids=search_ids,
            user_id=user_id,
            top_k=5,
        )

    # --- DOCUMENT-GROUNDED RAG MODE ---
    if results:
        context = "\n\n---\n\n".join([r["chunk"] for r in results])
        used_doc_ids = list(dict.fromkeys(r["doc_id"] for r in results))
        source_names = [document_names.get(did, f"Document {did}") for did in used_doc_ids]
        sources = [
            {
                "filename": document_names.get(r["doc_id"], f"Document {r['doc_id']}"),
                "content": r["chunk"][:240] + ("..." if len(r["chunk"]) > 240 else ""),
            }
            for r in results
        ]

        try:
            prompt = build_reasoning_prompt(query, context)
            answer = call_llama(prompt)
            return {
                "summary": answer,
                "key_points": [
                    f"Matched {len(results)} relevant excerpt(s) across {len(source_names)} document(s): {', '.join(source_names)}."
                ],
                "explanation": f"Answered in document-grounded mode using {settings.OLLAMA_MODEL}.",
                "sources": sources,
            }
        except RuntimeError as exc:
            logger.error("rag_llm_failed", mode="document", error=str(exc))
            return {
                "summary": f"Error generating document answer: {exc}",
                "key_points": [
                    f"Ensure Ollama is running (`ollama serve`) and model `{settings.OLLAMA_MODEL}` is pulled (`ollama pull {settings.OLLAMA_MODEL}`).",
                    f"Retrieved {len(results)} relevant excerpt(s) from: {', '.join(source_names)}.",
                ],
                "explanation": (
                    f"Document retrieval succeeded, but local LLM inference failed ({settings.OLLAMA_MODEL} at {settings.OLLAMA_URL}).\n\n"
                    f"Top retrieved excerpt:\n{results[0]['chunk'][:500]}"
                ),
                "sources": sources,
            }

    # --- GENERAL CONVERSATIONAL MODE (no docs uploaded/selected, or no chunks matched) ---
    try:
        prompt = build_general_prompt(query)
        answer = call_llama(prompt)
        if document_ids:
            explanation = (
                f"No relevant excerpts met the match threshold in the selected document(s); "
                f"answered in general conversational mode using {settings.OLLAMA_MODEL}."
            )
        elif has_candidate_docs:
            explanation = (
                f"No document excerpts matched this query; answered in general conversational mode using {settings.OLLAMA_MODEL}."
            )
        else:
            explanation = f"Answered in general conversational mode using {settings.OLLAMA_MODEL} (no documents uploaded)."

        return {
            "summary": answer,
            "key_points": [],
            "explanation": explanation,
            "sources": [],
        }
    except RuntimeError as exc:
        logger.error("rag_llm_failed", mode="general", error=str(exc))
        return {
            "summary": f"Error generating response: {exc}",
            "key_points": [
                f"Verify Ollama is installed and running (`ollama serve`) at {settings.OLLAMA_URL}.",
                f"Verify model `{settings.OLLAMA_MODEL}` is pulled (`ollama pull {settings.OLLAMA_MODEL}`).",
            ],
            "explanation": f"LLM inference failed in general chat mode ({settings.OLLAMA_MODEL} at {settings.OLLAMA_URL}).",
            "sources": [],
        }
