import json
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.base import utc_now_iso
from app.models.workflow import WorkflowCheckpoint


def save_checkpoint(
    session: Session,
    *,
    workflow_id: str,
    step_number: int,
    node_name: str,
    state: dict[str, Any],
) -> WorkflowCheckpoint:
    cp = WorkflowCheckpoint(
        id=str(uuid.uuid4()),
        workflow_id=workflow_id,
        step_number=step_number,
        node_name=node_name,
        state_json=json.dumps(state),
        created_at=utc_now_iso(),
    )
    session.add(cp)
    session.flush()
    return cp


def load_latest_checkpoint(session: Session, workflow_id: str) -> WorkflowCheckpoint | None:
    return (
        session.execute(
            select(WorkflowCheckpoint)
            .where(WorkflowCheckpoint.workflow_id == workflow_id)
            .order_by(WorkflowCheckpoint.step_number.desc(), WorkflowCheckpoint.created_at.desc())
        )
        .scalars()
        .first()
    )
