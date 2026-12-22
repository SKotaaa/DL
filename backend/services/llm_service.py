import requests
import structlog
from config import settings

logger = structlog.get_logger()


def get_ollama_generate_url() -> str:
    """Normalize OLLAMA_URL whether configured as base URL or full /api/generate URL."""
    base = (settings.OLLAMA_URL or "http://localhost:11434").strip().rstrip("/")
    if base.endswith("/api/generate"):
        return base
    if base.endswith("/api"):
        return f"{base}/generate"
    return f"{base}/api/generate"


def call_llama(prompt: str) -> str:
    """
    Call the configured local Ollama model.
    Returns generated text or raises RuntimeError with an actionable error message.
    """
    url = get_ollama_generate_url()
    model = settings.OLLAMA_MODEL
    timeout = settings.OLLAMA_TIMEOUT

    logger.info("ollama_request_started", url=url, model=model, timeout=timeout, prompt_chars=len(prompt))

    try:
        response = requests.post(
            url,
            json={
                "model": model,
                "prompt": prompt,
                "stream": False,
            },
            timeout=timeout,
        )
    except requests.exceptions.Timeout as exc:
        logger.error("ollama_timeout", url=url, model=model, timeout=timeout, error=str(exc))
        raise RuntimeError(
            f"Ollama request timed out after {timeout}s while running model '{model}'. "
            "If hardware is constrained, pull and configure a lighter model such as 'llama3.2:1b' or 'phi3:mini'."
        ) from exc
    except requests.exceptions.ConnectionError as exc:
        logger.error("ollama_connection_error", url=url, model=model, error=str(exc))
        raise RuntimeError(
            f"Could not connect to Ollama at {url}. Ensure Ollama is installed and running (`ollama serve`)."
        ) from exc
    except requests.exceptions.RequestException as exc:
        logger.error("ollama_request_exception", url=url, model=model, error=str(exc), exc_info=True)
        raise RuntimeError(f"Ollama HTTP request failed: {exc}") from exc

    if response.status_code != 200:
        body_preview = response.text[:500]
        error_detail = body_preview
        try:
            err_json = response.json()
            if isinstance(err_json, dict) and err_json.get("error"):
                error_detail = err_json["error"]
        except ValueError:
            pass

        logger.error(
            "ollama_http_error",
            url=url,
            model=model,
            status_code=response.status_code,
            response_body=body_preview,
        )
        if response.status_code == 404 or "not found" in error_detail.lower():
            raise RuntimeError(
                f"Ollama model '{model}' was not found ({error_detail}). Run `ollama pull {model}` first."
            )
        raise RuntimeError(f"Ollama returned HTTP {response.status_code}: {error_detail}")

    try:
        payload = response.json()
    except ValueError as exc:
        logger.error("ollama_invalid_json", url=url, response_body=response.text[:500], error=str(exc))
        raise RuntimeError("Ollama returned invalid JSON.") from exc

    if isinstance(payload, dict) and payload.get("error"):
        err_msg = payload["error"]
        logger.error("ollama_payload_error", url=url, model=model, error=err_msg)
        raise RuntimeError(f"Ollama error: {err_msg}")

    answer = (payload.get("response") or "").strip() if isinstance(payload, dict) else ""
    if not answer:
        logger.error("ollama_empty_response", url=url, model=model, payload=payload)
        raise RuntimeError(f"Ollama model '{model}' returned an empty response.")

    logger.info("ollama_request_succeeded", model=model, response_chars=len(answer))
    return answer


def build_reasoning_prompt(query: str, context: str) -> str:
    """Build a document-grounded prompt using pre-retrieved excerpts."""
    return f"""You are DecisionLens, a precise document analysis assistant.

Answer the user's question using ONLY the document excerpts below.

DOCUMENT EXCERPTS:
{context}

USER QUESTION:
{query}

INSTRUCTIONS:
- Ground every claim in the provided excerpts.
- If the excerpts do not contain enough information to answer part of the question, state clearly what is missing from the documents.
- Do not invent or assume facts that are not present in the excerpts.
- Be concise, accurate, and directly answer the question.

ANSWER:"""


def build_general_prompt(query: str) -> str:
    """Build a natural conversational prompt when no document context is used."""
    return f"""You are DecisionLens, a helpful, concise AI assistant.

Respond naturally and helpfully to the user's message below.

USER MESSAGE:
{query}

ANSWER:"""
