import json

import pytest

from app.orchestration.graph import _parse_manager_plan


@pytest.mark.parametrize("raw,expected", [
    (" Manager ", "manager"), ("MANAGER", "manager"),
    ("qa-tester", "qa-tester"), ("disabled", "manager"),
])
def test_planner_returns_an_enabled_exact_agent_key(raw, expected):
    plan = _parse_manager_plan(json.dumps({
        "title": "Review",
        "tasks": [{"task_key": "review", "title": "Review", "description": "Review change",
                   "assigned_agent_slug": raw}],
    }), {"manager", "qa-tester"}, "manager")
    assert plan.tasks[0].assigned_agent_slug == expected

