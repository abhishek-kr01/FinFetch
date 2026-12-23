from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from finfetch.db import Base


class Conversation(Base):
    __tablename__ = "ai_conversations"
    __table_args__ = (
        Index("ix_ai_conversations_owner_updated", "owner_id", "updated_at"),
        UniqueConstraint("id", "owner_id", name="uq_ai_conversations_id_owner"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    owner_id: Mapped[UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE")
    )
    title: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Message(Base):
    __tablename__ = "ai_messages"
    __table_args__ = (
        UniqueConstraint("conversation_id", "position", name="uq_ai_messages_position"),
        CheckConstraint(
            "role IN ('user', 'assistant') AND position > 0", name="role_position"
        ),
        CheckConstraint(
            "context_market IS NULL OR context_market IN ('US', 'IN')",
            name="context_market",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey("ai_conversations.id", ondelete="CASCADE")
    )
    parent_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("ai_messages.id", ondelete="CASCADE")
    )
    replaces_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("ai_messages.id", ondelete="SET NULL")
    )
    position: Mapped[int]
    role: Mapped[str] = mapped_column(String(9))
    content: Mapped[str] = mapped_column(Text)
    context_market: Mapped[str | None] = mapped_column(String(2))
    research_context: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB(none_as_null=True)
    )
    attachment_refs: Mapped[list[dict[str, Any]] | None] = mapped_column(
        JSONB(none_as_null=True)
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Attachment(Base):
    """Private, transactional storage for the isolated local fixture capability."""

    __tablename__ = "ai_attachments"
    __table_args__ = (
        Index("ix_ai_attachments_conversation", "conversation_id"),
        Index("ix_ai_attachments_expiry", "expires_at"),
        Index("ix_ai_attachments_owner", "owner_id"),
        CheckConstraint("size_bytes > 0 AND size_bytes <= 3145728", name="size"),
        CheckConstraint(
            "(scope = 'chat' AND conversation_id IS NOT NULL AND expires_at IS NOT NULL AND saved_at IS NULL) OR (scope = 'library' AND conversation_id IS NULL AND expires_at IS NULL AND saved_at IS NOT NULL)",
            name="scope",
        ),
        ForeignKeyConstraint(
            ["conversation_id", "owner_id"],
            ["ai_conversations.id", "ai_conversations.owner_id"],
            ondelete="CASCADE",
            name="fk_ai_attachments_conversation_owner",
        ),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    owner_id: Mapped[UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE")
    )
    conversation_id: Mapped[UUID | None]
    scope: Mapped[str] = mapped_column(String(7), server_default="chat")
    filename: Mapped[str] = mapped_column(String(120))
    label: Mapped[str | None] = mapped_column(String(120))
    format: Mapped[str] = mapped_column(String(4))
    size_bytes: Mapped[int]
    details: Mapped[dict[str, Any]] = mapped_column(JSONB)
    content: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    original_available: Mapped[bool] = mapped_column(server_default=text("true"))
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    saved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


ACTIVE_STATES = ("queued", "running")


class Run(Base):
    __tablename__ = "ai_runs"
    __table_args__ = (
        UniqueConstraint("owner_id", "request_key", name="uq_ai_runs_request"),
        UniqueConstraint("response_id", name="uq_ai_runs_response"),
        Index("ix_ai_runs_conversation", "conversation_id"),
        Index(
            "uq_ai_runs_active_owner",
            "owner_id",
            unique=True,
            postgresql_where=text("state IN ('queued', 'running')"),
        ),
        CheckConstraint(
            "state IN ('queued', 'running', 'completed', 'failed', 'cancelled')",
            name="state",
        ),
        CheckConstraint("reserved_tokens > 0 AND revision >= 0", name="budget"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    owner_id: Mapped[UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE")
    )
    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey("ai_conversations.id", ondelete="CASCADE")
    )
    prompt_id: Mapped[UUID] = mapped_column(
        ForeignKey("ai_messages.id", ondelete="CASCADE")
    )
    response_id: Mapped[UUID] = mapped_column(
        ForeignKey("ai_messages.id", ondelete="CASCADE")
    )
    request_key: Mapped[UUID]
    request_hash: Mapped[str] = mapped_column(String(64))
    state: Mapped[str] = mapped_column(String(9))
    failure_code: Mapped[str | None] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reserved_tokens: Mapped[int]
    revision: Mapped[int] = mapped_column(default=0)
    tool_result: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    saved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    saved_title: Mapped[str | None] = mapped_column(String(120))
    saved_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Usage(Base):
    """Fixed-window reservation counters, independent of conversation deletion."""

    __tablename__ = "ai_usage"
    __table_args__ = (
        CheckConstraint(
            "minute_requests >= 0 AND day_requests >= 0 AND minute_tokens >= 0 AND day_tokens >= 0",
            name="nonnegative",
        ),
        CheckConstraint(
            "(owner_id IS NULL AND scope IN ('fixture', 'gemini_probe')) OR (owner_id IS NOT NULL AND scope = CAST(owner_id AS text))",
            name="scope",
        ),
    )

    scope: Mapped[str] = mapped_column(String(36), primary_key=True)
    owner_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), unique=True
    )
    minute_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    day_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    minute_requests: Mapped[int]
    day_requests: Mapped[int]
    minute_tokens: Mapped[int]
    day_tokens: Mapped[int]
