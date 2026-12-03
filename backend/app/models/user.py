from datetime import datetime

from sqlalchemy import DateTime, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class User(Base):
    """An account. Owns folders, teams and Pokémon instances; deleting it
    deletes them (ON DELETE CASCADE)."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)  # sign-in name
    hashed_password: Mapped[str] = mapped_column(String(255))  # never the plain password (core/security.py)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    folders: Mapped[list["TeamFolder"]] = relationship(  # noqa: F821
        "TeamFolder", back_populates="user", cascade="all, delete-orphan"
    )
