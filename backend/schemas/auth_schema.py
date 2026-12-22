from pydantic import BaseModel, EmailStr
from typing import Optional

class UserBase(BaseModel):
    email: EmailStr

class UserCreate(UserBase):
    password: str

class UserResponse(UserBase):
    id: int
    is_active: bool

    class Config:
        from_attributes = True

class Token(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str

class GoogleUserInfo(BaseModel):
    id: int
    email: str
    name: Optional[str] = None
    picture: Optional[str] = None

class GoogleAuthResponse(Token):
    user: GoogleUserInfo

class GoogleAuthRequest(BaseModel):
    credential: Optional[str] = None
    id_token: Optional[str] = None

class TokenData(BaseModel):
    email: Optional[str] = None
