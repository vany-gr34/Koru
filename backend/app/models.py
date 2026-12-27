"""Database tables.

Calendar times are the user's local wall-clock time: a date plus minutes since midnight.
A 09:00 class stays at 09:00 even if the user's timezone changes its rules.
"""

import uuid
from datetime import date, datetime, timezone

from sqlalchemy import JSON, CheckConstraint, DateTime, ForeignKey, Index, String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def new_id() -> str:
    return str(uuid.uuid4())


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Account(Base):
    __tablename__ = "accounts"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str]
    name: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    # Goes up on every change, so a draft made from older data is never applied blindly.
    version: Mapped[int] = mapped_column(default=0)

    timezone: Mapped[str] = mapped_column(String(64), default="Africa/Casablanca")
    day_start: Mapped[int] = mapped_column(default=8 * 60)
    day_end: Mapped[int] = mapped_column(default=21 * 60)
    max_day_minutes: Mapped[int] = mapped_column(default=8 * 60)
    focus_minutes: Mapped[int] = mapped_column(default=90)
    break_minutes: Mapped[int] = mapped_column(default=15)


class Login(Base):
    __tablename__ = "logins"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Task(Base):
    __tablename__ = "tasks"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    minutes: Mapped[int]
    deadline: Mapped[date | None]
    priority: Mapped[int] = mapped_column(default=3)
    done: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Event(Base):
    """Fixed time: a commitment (class, work) or rest (meals, family, time off).

    One-off events have a date; weekly ones have weekdays (0 = Monday).
    """
    __tablename__ = "events"
    __table_args__ = (CheckConstraint("start_min < end_min", name="event_order"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(12))  # commitment | rest
    date: Mapped[date | None]
    weekdays: Mapped[list[int]] = mapped_column(JSON, default=list)
    start_min: Mapped[int]
    end_min: Mapped[int]


class Habit(Base):
    __tablename__ = "habits"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    minutes: Mapped[int]
    per_week: Mapped[int]
    window: Mapped[str] = mapped_column(String(10), default="any")  # any|morning|afternoon|evening


class Session(Base):
    """Planned time for one task or one habit."""
    __tablename__ = "sessions"
    __table_args__ = (
        CheckConstraint("(task_id IS NULL) <> (habit_id IS NULL)", name="session_owner"),
        Index("ix_sessions_account_date", "account_id", "date"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    task_id: Mapped[str | None] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"), index=True)
    habit_id: Mapped[str | None] = mapped_column(ForeignKey("habits.id", ondelete="CASCADE"), index=True)
    date: Mapped[date]
    start_min: Mapped[int]
    minutes: Mapped[int]
    done: Mapped[bool] = mapped_column(default=False)
    actual_minutes: Mapped[int | None]
