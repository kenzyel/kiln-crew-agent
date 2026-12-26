import uuid

from sqlalchemy import JSON, Boolean, Integer, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, utc_now_iso


class Conversation(Base):
    __tablename__ = "conversations"
    __table_args__ = (
        Index("ix_conversations_project_updated", "project_id", "updated_at"),
    )

    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str | None] = mapped_column(
        String,
        ForeignKey("projects.id", ondelete="SET NULL"),
        nullable=True,
    )
    policy: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")
    memory_enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    context_limit: Mapped[int | None] = mapped_column(Integer, nullable=True)
    initials: Mapped[str] = mapped_column(String, default="", server_default="")
    description: Mapped[str] = mapped_column(String, default="", server_default="")
    group_memory: Mapped[str] = mapped_column(String, default="", server_default="")
    step_limit: Mapped[int] = mapped_column(Integer, default=12, server_default="12")
    pinned: Mapped[bool] = mapped_column(Boolean, default=False)
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    member_ids: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)

    def require_active(self) -> None:
        if self.archived:
            from app.core.errors import AppError
            raise AppError("ARCHIVED", "Pulihkan grup sebelum memulai proses.", 409)

    def require_member(self, agent_id: str | None) -> None:
        self.require_active()
        if self.conversation_type == "group" and agent_id not in (self.member_ids or []):
            from app.core.errors import AppError
            raise AppError("GROUP_MEMBER_REQUIRED", "Select an agent in this group.", 403)

    title: Mapped[str] = mapped_column(String, nullable=False, default="New Conversation")
    conversation_type: Mapped[str] = mapped_column(String, nullable=False, default="direct")
    default_model_provider: Mapped[str | None] = mapped_column(String, nullable=True)
    default_model_name: Mapped[str | None] = mapped_column(String, nullable=True)
    default_agent_id: Mapped[str | None] = mapped_column(
        String,
        ForeignKey("agents.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[str] = mapped_column(String, nullable=False, default=utc_now_iso)
    updated_at: Mapped[str] = mapped_column(String, nullable=False, default=utc_now_iso)
