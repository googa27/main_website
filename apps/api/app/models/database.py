from sqlalchemy import Boolean, Column, ForeignKey, Integer, String, Text
from sqlalchemy.orm import declarative_base, relationship

from app.core.time import UTCDateTime, utc_now

Base = declarative_base()


class Project(Base):
    """Database model for projects"""

    __tablename__ = "projects"

    id = Column(Integer, primary_key=True, index=True)
    github_id = Column(Integer, unique=True, index=True)
    name = Column(String(255), nullable=False)
    description = Column(Text)
    language = Column(String(100))
    url = Column(String(500), nullable=False)
    stars = Column(Integer, default=0)
    forks = Column(Integer, default=0)
    topics = Column(Text)  # JSON string of topics
    is_featured = Column(Boolean, default=False)
    # Both dates describe the repository, so storing a row must not change them.
    created_at = Column(UTCDateTime(), default=utc_now)
    updated_at = Column(UTCDateTime(), default=utc_now)


class Contact(Base):
    """Database model for contact form submissions"""

    __tablename__ = "contacts"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False)
    email = Column(String(255), nullable=False)
    message = Column(Text, nullable=False)
    ip_address = Column(String(45))  # IPv6 compatible
    user_agent = Column(Text)
    created_at = Column(UTCDateTime(), default=utc_now)
    is_read = Column(Boolean, default=False)


class ChatSession(Base):
    """Database model for AI chat sessions"""

    __tablename__ = "chat_sessions"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(String(255), unique=True, index=True)
    ip_address = Column(String(45))
    user_agent = Column(Text)
    created_at = Column(UTCDateTime(), default=utc_now)
    last_activity = Column(UTCDateTime(), default=utc_now, onupdate=utc_now)

    # Relationship to messages
    messages = relationship("ChatMessage", back_populates="session")


class ChatMessage(Base):
    """Database model for AI chat messages"""

    __tablename__ = "chat_messages"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(Integer, ForeignKey("chat_sessions.id"))
    role = Column(String(50), nullable=False)  # 'user' or 'assistant'
    content = Column(Text, nullable=False)
    timestamp = Column(UTCDateTime(), default=utc_now)

    # Relationship to session
    session = relationship("ChatSession", back_populates="messages")


class CVDownload(Base):
    """Database model for tracking CV downloads"""

    __tablename__ = "cv_downloads"

    id = Column(Integer, primary_key=True, index=True)
    ip_address = Column(String(45))
    user_agent = Column(Text)
    download_date = Column(UTCDateTime(), default=utc_now)
    referrer = Column(String(500))  # Where they came from
