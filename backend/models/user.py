from sqlalchemy import Column, Integer, String, Boolean
from database import Base

class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, unique=True, index=True)
    hashed_password = Column(String, nullable=True)
    is_active = Column(Boolean, default=True)
    refresh_token = Column(String, nullable=True)
    auth_provider = Column(String, default="local", nullable=True)
    google_sub = Column(String, nullable=True)
