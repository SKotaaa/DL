from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from database import get_db
from models.document import Document
from schemas.chat_schema import ChatRequest, ChatResponse
from services.auth_service import get_current_user
from services.rag_service import generate_response
import structlog

logger = structlog.get_logger()

router = APIRouter(prefix="/chat", tags=["Chat"])


@router.post("/", response_model=ChatResponse)
async def chat(request: ChatRequest, current_user=Depends(get_current_user), db: Session = Depends(get_db)):
    requested_ids = request.document_ids if request.document_ids else None

    if requested_ids:
        docs = db.query(Document).filter(
            Document.id.in_(requested_ids),
            Document.user_id == current_user.id,
            Document.status == "ready",
        ).all()
        allowed_doc_ids = [doc.id for doc in docs]
    else:
        docs = db.query(Document).filter(
            Document.user_id == current_user.id,
            Document.status == "ready",
        ).all()
        allowed_doc_ids = [doc.id for doc in docs]

    document_names = {doc.id: doc.filename for doc in docs}

    logger.info(
        "chat_request",
        user_id=current_user.id,
        requested_doc_ids=requested_ids,
        allowed_doc_ids=allowed_doc_ids,
    )

    result = generate_response(
        query=request.query,
        document_ids=allowed_doc_ids if requested_ids else None,
        document_names=document_names,
        user_id=current_user.id,
    )

    return ChatResponse(
        summary=result["summary"],
        key_points=result.get("key_points", []),
        explanation=result.get("explanation", ""),
        sources=result.get("sources", []),
    )
