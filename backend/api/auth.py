from datetime import timedelta
import structlog
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token as google_id_token
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session
from database import get_db
from models.user import User
from schemas.auth_schema import (
    GoogleAuthRequest,
    GoogleAuthResponse,
    GoogleUserInfo,
    Token,
    UserCreate,
    UserResponse,
)
from utils.security import create_access_token, decode_token, get_password_hash, verify_password
from config import settings

logger = structlog.get_logger()

router = APIRouter(prefix="/auth", tags=["Authentication"])


class RefreshRequest(BaseModel):
    refresh_token: str


def _issue_tokens_for_user(user: User, db: Session) -> tuple[str, str]:
    access_token_expires = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    access_token = create_access_token(
        data={"sub": user.email}, expires_delta=access_token_expires
    )
    refresh_token = create_access_token(
        data={"sub": user.email}, expires_delta=timedelta(days=30)
    )
    user.refresh_token = refresh_token
    db.commit()
    return access_token, refresh_token


@router.post("/register", response_model=UserResponse)
def register(user: UserCreate, db: Session = Depends(get_db)):
    normalized_email = user.email.strip().lower()
    db_user = db.query(User).filter(func.lower(User.email) == normalized_email).first()
    if db_user:
        raise HTTPException(status_code=400, detail="Email already registered")

    hashed_password = get_password_hash(user.password)
    new_user = User(email=normalized_email, hashed_password=hashed_password, auth_provider="local")
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    return new_user


@router.post("/login", response_model=Token)
def login(form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    normalized_email = form_data.username.strip().lower()
    user = db.query(User).filter(func.lower(User.email) == normalized_email).first()
    if user and not user.hashed_password:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="This account uses Google Sign-In. Please continue with Google.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user or not verify_password(form_data.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    access_token, refresh_token = _issue_tokens_for_user(user, db)
    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
    }


@router.post("/google", response_model=GoogleAuthResponse)
def google_auth(payload: GoogleAuthRequest, db: Session = Depends(get_db)):
    token = (payload.credential or payload.id_token or "").strip()
    if not token:
        raise HTTPException(status_code=400, detail="Google credential token is required")

    client_id = (settings.GOOGLE_CLIENT_ID or "").strip()
    if not client_id:
        logger.error("google_auth_not_configured")
        raise HTTPException(
            status_code=503,
            detail="Google Sign-In is not configured on the backend (set GOOGLE_CLIENT_ID in backend/.env).",
        )

    try:
        idinfo = google_id_token.verify_oauth2_token(
            token,
            google_requests.Request(),
            client_id,
        )
    except ValueError as exc:
        logger.warning("google_token_verification_failed", error=str(exc))
        raise HTTPException(status_code=401, detail=f"Invalid Google token: {exc}") from exc
    except Exception as exc:
        logger.error("google_token_verification_error", error=str(exc), exc_info=True)
        raise HTTPException(status_code=502, detail="Unable to verify Google token with Google servers.") from exc

    if idinfo.get("iss") not in ("accounts.google.com", "https://accounts.google.com"):
        raise HTTPException(status_code=401, detail="Invalid Google token issuer")

    if not idinfo.get("email_verified"):
        raise HTTPException(status_code=401, detail="Google account email is not verified")

    email = (idinfo.get("email") or "").strip().lower()
    sub = idinfo.get("sub")
    if not email or not sub:
        raise HTTPException(status_code=401, detail="Google token missing required identity claims")

    user = db.query(User).filter(func.lower(User.email) == email).first()
    if not user:
        user = User(
            email=email,
            hashed_password=None,
            is_active=True,
            auth_provider="google",
            google_sub=sub,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        logger.info("google_user_created", user_id=user.id, email=email)
    else:
        if not user.is_active:
            raise HTTPException(status_code=403, detail="User account is inactive")
        if not user.google_sub:
            user.google_sub = sub
        if not user.auth_provider:
            user.auth_provider = "google" if not user.hashed_password else "local"
        db.commit()

    access_token, refresh_token = _issue_tokens_for_user(user, db)
    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
        "user": GoogleUserInfo(
            id=user.id,
            email=user.email,
            name=idinfo.get("name"),
            picture=idinfo.get("picture"),
        ),
    }


@router.post("/refresh", response_model=Token)
def refresh_token_endpoint(body: RefreshRequest, db: Session = Depends(get_db)):
    email = decode_token(body.refresh_token)
    if not email:
        raise HTTPException(status_code=401, detail="Invalid refresh token")

    user = db.query(User).filter(func.lower(User.email) == email.strip().lower()).first()
    if not user or user.refresh_token != body.refresh_token:
        raise HTTPException(status_code=401, detail="Invalid or reused refresh token")

    access_token, new_refresh_token = _issue_tokens_for_user(user, db)
    return {
        "access_token": access_token,
        "refresh_token": new_refresh_token,
        "token_type": "bearer",
    }
