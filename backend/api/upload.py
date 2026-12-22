import os
from fastapi import APIRouter, Depends, UploadFile, File, HTTPException, BackgroundTasks
from sqlalchemy.orm import Session
from database import get_db
from models.document import Document
from services.auth_service import get_current_user
from services.document_service import document_service
from utils.file_handler import save_upload_file
from config import settings

router = APIRouter(prefix="/upload", tags=["Upload"])


@router.post("/")
async def upload_file(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    # 1. Validate file size
    file.file.seek(0, os.SEEK_END)
    file_size = file.file.tell()
    file.file.seek(0)

    if file_size > settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024:
        raise HTTPException(status_code=400, detail=f"File size exceeds {settings.MAX_UPLOAD_SIZE_MB}MB limit")

    # 2. Validate file type
    original_filename = os.path.basename(file.filename or "")
    extension = os.path.splitext(original_filename)[1].lower()
    if extension not in [".pdf", ".txt"]:
        raise HTTPException(status_code=400, detail="Only PDF and TXT files are allowed")

    # 3. Save file locally
    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
    safe_filename = f"{current_user.id}_{original_filename}"
    file_path = os.path.join(settings.UPLOAD_DIR, safe_filename)
    save_upload_file(file, file_path)

    # 4. Create document record in DB
    new_doc = Document(
        filename=original_filename,
        file_path=file_path,
        user_id=current_user.id,
        file_type=extension,
        status="processing",
        error_message=None,
    )
    db.add(new_doc)
    db.commit()
    db.refresh(new_doc)

    # 5. Process and index document in background via shared DocumentService
    background_tasks.add_task(
        document_service.process_document,
        file_path,
        {"doc_id": new_doc.id, "user_id": current_user.id, "filename": original_filename},
    )

    return {
        "id": new_doc.id,
        "filename": new_doc.filename,
        "status": "processing",
    }
