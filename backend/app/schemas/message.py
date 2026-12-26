from typing import Any

from pydantic import BaseModel, ConfigDict


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    conversation_id: str
    sender_type: str
    sender_id: str | None
    content: str
    message_type: str
    status: str
    metadata: dict[str, Any]
    created_at: str
