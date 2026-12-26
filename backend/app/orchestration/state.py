from collections import deque
from typing import Literal, TypedDict

from pydantic import BaseModel, Field, model_validator

MAX_TASKS_PER_WORKFLOW = 8


class PlannedTaskSchema(BaseModel):
    task_key: str = Field(..., min_length=1, max_length=32, pattern=r"^[a-zA-Z0-9_-]+$")
    title: str = Field(..., min_length=1, max_length=160)
    description: str = Field(..., min_length=1, max_length=4000)
    assigned_agent_slug: str = Field(..., min_length=1, max_length=120)
    acceptance_criteria: list[str] = Field(default_factory=list, max_length=10)
    depends_on: list[str] = Field(default_factory=list, max_length=8)
    priority: int = Field(default=100, ge=1, le=1000)


class ManagerPlanSchema(BaseModel):
    title: str = Field(..., min_length=1, max_length=160)
    summary: str = Field(default="", max_length=2000)
    tasks: list[PlannedTaskSchema] = Field(..., min_length=1, max_length=MAX_TASKS_PER_WORKFLOW)

    @model_validator(mode="after")
    def validate_dag(self) -> "ManagerPlanSchema":
        keys = [t.task_key for t in self.tasks]
        if len(keys) != len(set(keys)):
            raise ValueError("Duplicate task_key values in Manager plan.")

        key_set = set(keys)
        in_degree: dict[str, int] = {k: 0 for k in keys}
        dependents: dict[str, list[str]] = {k: [] for k in keys}

        for task in self.tasks:
            deduped: list[str] = []
            seen_deps: set[str] = set()
            for dep in task.depends_on:
                if dep in seen_deps:
                    continue
                seen_deps.add(dep)
                if dep == task.task_key:
                    raise ValueError(f"Task '{task.task_key}' cannot depend on itself.")
                if dep not in key_set:
                    raise ValueError(
                        f"Task '{task.task_key}' depends on unknown task_key '{dep}'."
                    )
                deduped.append(dep)
                dependents[dep].append(task.task_key)
                in_degree[task.task_key] += 1
            task.depends_on = deduped

        queue: deque[str] = deque(k for k, deg in in_degree.items() if deg == 0)
        visited = 0
        while queue:
            cur = queue.popleft()
            visited += 1
            for nxt in dependents[cur]:
                in_degree[nxt] -= 1
                if in_degree[nxt] == 0:
                    queue.append(nxt)

        if visited != len(keys):
            raise ValueError("Dependency cycle detected in Manager plan.")
        return self


class WorkflowGraphState(TypedDict, total=False):
    workflow_id: str
    conversation_id: str
    project_id: str | None
    mode: Literal["manager_orchestrated", "direct_mentions"]
    goal: str
    hint_agent_ids: list[str]
    model_override: str | None
    current_step: int
    max_steps: int
    status: str
    last_node: str | None
    error: str | None
