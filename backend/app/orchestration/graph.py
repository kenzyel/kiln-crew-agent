import asyncio
from dataclasses import replace
from app.orchestration import team, webapp
import subprocess
import json
import re
import uuid
from typing import TYPE_CHECKING, Any

from langgraph.graph import END, START, StateGraph
from sqlalchemy import select

from app.agents.runtime import load_enabled_agent
from app.core.errors import AppError
from app.database.base import utc_now_iso
from app.models.agent import Agent
from app.models.conversation import Conversation
from app.models.message import Message
from app.models.workflow import AgentMessage, Task, TaskDependency, Workflow
from app.orchestration.checkpoint import save_checkpoint
from app.orchestration.state import ManagerPlanSchema, PlannedTaskSchema, WorkflowGraphState

if TYPE_CHECKING:
    from app.orchestration.orchestrator import WorkflowOrchestrator, WorkflowRunHandle

_JSON_BLOCK_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)


def _extract_json_object(raw_text: str) -> dict[str, Any]:
    text = raw_text.strip()
    match = _JSON_BLOCK_RE.search(text)
    if match:
        text = match.group(1).strip()
    else:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1 and end > start:
            text = text[start : end + 1]
    parsed = json.loads(text)
    if not isinstance(parsed, dict):
        raise ValueError("Expected JSON object for Manager plan.")
    return parsed


def _parse_manager_plan(
    raw_text: str, enabled_slugs: set[str], fallback_slug: str
) -> ManagerPlanSchema:
    raw = _extract_json_object(raw_text)
    tasks_raw = raw.get("tasks")
    if isinstance(tasks_raw, list):
        for item in tasks_raw:
            if isinstance(item, dict):
                slug = str(item.get("assigned_agent_slug") or "").strip().lower()
                item["assigned_agent_slug"] = slug if slug in enabled_slugs else fallback_slug
    return ManagerPlanSchema.model_validate(raw)


def _record_agent_message(
    orchestrator: "WorkflowOrchestrator",
    *,
    workflow_id: str,
    conversation_id: str,
    task_id: str | None,
    sender_agent_id: str | None,
    sender_agent_name: str | None,
    sender_run_id: str | None,
    recipient_agent_id: str | None,
    recipient_label: str,
    recipient_type: str,
    message_type: str,
    payload: dict[str, Any],
) -> None:
    msg_id = str(uuid.uuid4())
    now = utc_now_iso()
    with orchestrator.db.session() as session:
        session.add(
            AgentMessage(
                id=msg_id,
                workflow_id=workflow_id,
                conversation_id=conversation_id,
                task_id=task_id,
                sender_agent_id=sender_agent_id,
                sender_run_id=sender_run_id,
                recipient_agent_id=recipient_agent_id,
                recipient_type=recipient_type,
                message_type=message_type,
                payload_json=json.dumps(payload),
                created_at=now,
            )
        )
        session.commit()
    orchestrator.publish(
        workflow_id,
        "agent_message",
        {
            "id": msg_id,
            "workflow_id": workflow_id,
            "task_id": task_id,
            "sender_agent_id": sender_agent_id,
            "sender_agent_name": sender_agent_name,
            "recipient_agent_id": recipient_agent_id,
            "recipient_label": recipient_label,
            "recipient_type": recipient_type,
            "message_type": message_type,
            "payload": payload,
            "created_at": now,
        },
    )


def build_workflow_graph(
    orchestrator: "WorkflowOrchestrator",
    handle: "WorkflowRunHandle",
):
    def output_dir(wid):
        return orchestrator.db.db_path.parent / "artifacts" / str(uuid.UUID(wid))

    def group_run(wid):
        with orchestrator.db.session() as session:
            wf=session.get(Workflow,wid)
            return bool(wf and len(wf.member_snapshot or [])>1 and wf.manager_agent_id in wf.member_snapshot)

    def announce(wid,cid,content):
        with orchestrator.db.session() as session:
            wf=session.get(Workflow,wid)
            if not wf or handle.cancel_event.is_set():return
            session.add(Message(id=str(uuid.uuid4()),conversation_id=cid,sender_type="assistant",
                sender_id=wf.manager_agent_id,content=content,message_type="text",status="completed",
                metadata_json=json.dumps({"workflow_id":wid,"agent_name":"Manager","team_notice":True}),
                created_at=utc_now_iso()))
            session.commit()

    def route_entry(state: WorkflowGraphState) -> str:
        wf_id = state["workflow_id"]
        if handle.cancel_event.is_set() or handle.pause_event.is_set():
            return "end"
        with orchestrator.db.session() as session:
            wf = session.get(Workflow, wf_id)
            if wf is None or wf.status in {"completed", "failed", "cancelled"}:
                return "end"
            tasks = list(session.execute(select(Task).where(Task.workflow_id == wf_id)).scalars())
            if not tasks:
                if wf.current_step >= 1:
                    return "plan"
                return "intake"
            non_terminal = [
                t for t in tasks if t.status not in {"completed", "failed", "cancelled", "blocked"}
            ]
            if non_terminal and wf.current_step < wf.max_steps:
                return "dispatch_ready_tasks"
            return "finalize_report"

    async def intake_node(state: WorkflowGraphState) -> WorkflowGraphState:
        wf_id = state["workflow_id"]
        if handle.cancel_event.is_set() or handle.pause_event.is_set():
            return {**state, "last_node": "intake"}
        step = max(state.get("current_step", 0), 1)
        now = utc_now_iso()
        with orchestrator.db.session() as session:
            wf = session.get(Workflow, wf_id)
            if wf is not None:
                wf.status = "planning"
                wf.current_step = step
                if not wf.started_at:
                    wf.started_at = now
                wf.updated_at = now
                save_checkpoint(
                    session,
                    workflow_id=wf_id,
                    step_number=step,
                    node_name="intake",
                    state={"current_step": step, "node": "intake"},
                )
                session.commit()
        orchestrator.publish(
            wf_id,
            "checkpoint_saved",
            {"workflow_id": wf_id, "step_number": step, "node_name": "intake"},
        )
        return {**state, "current_step": step, "status": "planning", "last_node": "intake"}

    async def plan_node(state: WorkflowGraphState) -> WorkflowGraphState:
        wf_id = state["workflow_id"]
        conv_id = state["conversation_id"]
        project_id = state.get("project_id")
        mode = state["mode"]
        goal = state["goal"]
        hint_agent_ids = list(state.get("hint_agent_ids") or [])
        model_override = state.get("model_override")

        if handle.cancel_event.is_set() or handle.pause_event.is_set():
            return {**state, "last_node": "plan"}

        with orchestrator.db.session() as session:
            enabled_agents = list(
                session.execute(
                    select(Agent).where(Agent.enabled.is_(True)).order_by(Agent.display_name.asc())
                ).scalars()
            )
            conversation = session.get(Conversation, state["conversation_id"])
            if conversation and conversation.conversation_type == "group":
                enabled_agents = [a for a in enabled_agents if a.id in (conversation.member_ids or [])]
            policy = conversation.policy if conversation else {}
            if "agent_limit" in policy:
                enabled_agents.sort(key=lambda a: (a.name != "manager", a.id not in hint_agent_ids))
                enabled_agents = enabled_agents[:policy["agent_limit"]]
            by_slug = {a.name: a for a in enabled_agents}
            by_id = {a.id: a for a in enabled_agents}
            manager_agent = by_slug.get("manager")

        plan: ManagerPlanSchema
        plan_run_id: str | None = None
        app_job = False

        if group_run(wf_id) and manager_agent and len(enabled_agents)>1:
            catalog="\n".join(f"{a.name}: {a.role}" for a in enabled_agents if a.name!="manager")
            suggested=[]
            app_job=not hint_agent_ids and webapp.requested(goal,by_slug)
            if not app_job and not hint_agent_ids and "@all" not in goal.lower():
                selection=await orchestrator.run_agent_inference(
                    handle=handle,stage_key="plan",agent_id=manager_agent.id,conversation_id=conv_id,
                    task_id=None,run_type="workflow_plan",model_override=model_override,
                    stream_tokens_task_meta=None,messages=[{"role":"user","content":
                    "Pilih maksimal tiga spesialis relevan. Hanya tulis slug dipisah koma, tanpa penjelasan.\n"
                    +catalog+"\nPesanan klien: "+goal}])
                if handle.cancel_event.is_set() or handle.pause_event.is_set():return {**state,"last_node":"plan"}
                plan_run_id=selection.run_id
                suggested=[k for k in by_slug if k in selection.content.lower()][:3]
            plan=webapp.plan(by_slug) if app_job else team.plan(goal,enabled_agents,suggested,hint_agent_ids if mode=="direct_mentions" else [])
            announce(wf_id,conv_id,"Saya bagi pekerjaan berikut. Setiap agen meneruskan hasil ke rekan berikutnya.\n"+
                     "\n".join(f"@{t.title} — {t.description}" for t in plan.tasks))
        elif mode == "direct_mentions":
            planned_tasks: list[PlannedTaskSchema] = []
            for idx, aid in enumerate(hint_agent_ids[:8], start=1):
                agent = by_id.get(aid)
                if agent is None:
                    continue
                planned_tasks.append(
                    PlannedTaskSchema(
                        task_key=f"t{idx}",
                        title=f"{agent.display_name}: Address request",
                        description=goal[:4000],
                        assigned_agent_slug=agent.name,
                        acceptance_criteria=[
                            f"Provide a clear response from {agent.display_name} "
                            "addressing the user prompt."
                        ],
                        depends_on=[],
                        priority=idx * 10,
                    )
                )
            if not planned_tasks:
                raise AppError("AGENT_DISABLED", "No enabled mentioned agents available.", 409)
            plan = ManagerPlanSchema(
                title=goal[:80].strip() or "Directed Multi-Agent Request",
                summary="Direct multi-agent execution for mentioned agents.",
                tasks=planned_tasks,
            )
        else:
            if manager_agent is None:
                raise AppError(
                    "AGENT_DISABLED",
                    "Manager agent is disabled and cannot plan '@all' workflows.",
                    409,
                )
            catalog_lines = [
                f"- {a.name} ({a.display_name}, {a.role}): {a.description or a.role}"
                for a in enabled_agents
                if a.name != "manager"
            ]
            hint_slugs = [by_id[aid].name for aid in hint_agent_ids if aid in by_id]
            hint_text = (
                f"\nUser explicitly mentioned these preferred agents: {', '.join(hint_slugs)}."
                if hint_slugs
                else ""
            )
            plan_prompt = (
                "Analyze the user goal and produce a concise JSON execution plan.\n"
                "Select ONLY relevant enabled agents from the catalog below "
                "(1 to 4 tasks typical, max 8).\n"
                "Return ONLY valid JSON with schema:\n"
                '{"title": "...", "summary": "...", "tasks": ['
                '{"task_key": "t1", "title": "...", "description": "...", '
                '"assigned_agent_slug": "<slug>", "acceptance_criteria": ["..."], '
                '"depends_on": [], "priority": 10}]}\n'
                f"Enabled agents:\n{chr(10).join(catalog_lines)}{hint_text}\n\n"
                f"User goal:\n{goal}"
            )

            fallback_slug = (
                hint_slugs[0]
                if hint_slugs
                else (
                    "fullstack-developer"
                    if "fullstack-developer" in by_slug
                    else manager_agent.name
                )
            )
            parsed_plan: ManagerPlanSchema | None = None
            last_err: str | None = None
            for attempt in range(1 + policy.get("revisions", 1)):
                if handle.cancel_event.is_set() or handle.pause_event.is_set():
                    return {**state, "last_node": "plan"}
                prompt_text = (
                    plan_prompt
                    if attempt == 0
                    else (
                        f"{plan_prompt}\n\nPrevious response was invalid JSON ({last_err}). "
                        "Reply ONLY with a single raw JSON object."
                    )
                )
                inf = await orchestrator.run_agent_inference(
                    handle=handle,
                    stage_key="plan",
                    agent_id=manager_agent.id,
                    conversation_id=conv_id,
                    task_id=None,
                    run_type="workflow_plan",
                    messages=[{"role": "user", "content": prompt_text}],
                    model_override=model_override,
                    stream_tokens_task_meta=None,
                )
                plan_run_id = inf.run_id
                if inf.status == "cancelled":
                    return {**state, "last_node": "plan"}
                if inf.status == "completed":
                    try:
                        parsed_plan = _parse_manager_plan(
                            inf.content, set(by_slug.keys()), fallback_slug
                        )
                        break
                    except Exception as exc:
                        last_err = str(exc)
                else:
                    last_err = inf.error or "Manager planning call failed."

            if parsed_plan is None:
                parsed_plan = ManagerPlanSchema(
                    title=goal[:80].strip() or "Orchestrated Request",
                    summary=f"Fallback single-task plan (Manager JSON parse failed: {last_err}).",
                    tasks=[
                        PlannedTaskSchema(
                            task_key="t1",
                            title="Execute user request",
                            description=goal[:4000],
                            assigned_agent_slug=fallback_slug,
                            acceptance_criteria=["Address the user request completely."],
                            depends_on=[],
                            priority=10,
                        )
                    ],
                )
            plan = parsed_plan

        step = state.get("current_step", 1) + 1
        now = utc_now_iso()
        created_tasks_out: list[dict[str, Any]] = []
        with orchestrator.db.session() as session:
            wf = session.get(Workflow, wf_id)
            if wf is None:
                return {**state, "last_node": "plan"}
            wf.title = plan.title
            wf.plan_json = plan.model_dump_json()
            wf.status = "running"
            wf.current_step = step
            wf.updated_at = now

            key_to_task: dict[str, Task] = {}
            for pt in plan.tasks:
                agent = by_slug.get(pt.assigned_agent_slug)
                initial_status = "waiting_dependency" if pt.depends_on else "ready"
                t = Task(
                    id=str(uuid.uuid4()),
                    workflow_id=wf_id,
                    project_id=project_id,
                    retry_limit=policy.get("retries", 1) + (
                        policy.get("revisions", 1) if app_job and pt.task_key == "revision" else 0
                    ),
                    timeout_sec=policy.get("timeout", 120),
                    task_key=pt.task_key,
                    title=pt.title,
                    description=pt.description,
                    acceptance_criteria_json=json.dumps(pt.acceptance_criteria),
                    assigned_agent_id=agent.id if agent else None,
                    status=initial_status,
                    priority=pt.priority,
                    created_at=now,
                    updated_at=now,
                )
                session.add(t)
                key_to_task[pt.task_key] = t
            session.flush()

            for pt in plan.tasks:
                t = key_to_task[pt.task_key]
                for dep_key in pt.depends_on:
                    dep_task = key_to_task[dep_key]
                    session.add(
                        TaskDependency(
                            id=str(uuid.uuid4()),
                            workflow_id=wf_id,
                            task_id=t.id,
                            depends_on_task_id=dep_task.id,
                            created_at=now,
                        )
                    )
            save_checkpoint(
                session,
                workflow_id=wf_id,
                step_number=step,
                node_name="plan",
                state={"current_step": step, "node": "plan", "task_count": len(plan.tasks)},
            )
            session.commit()
            for pt in plan.tasks:
                t = key_to_task[pt.task_key]
                ag = by_slug.get(pt.assigned_agent_slug)
                created_tasks_out.append(
                    {
                        "id": t.id,
                        "task_key": t.task_key,
                        "title": t.title,
                        "status": t.status,
                        "assigned_agent_id": t.assigned_agent_id,
                        "assigned_agent_name": ag.display_name if ag else None,
                    }
                )

        _record_agent_message(
            orchestrator,
            workflow_id=wf_id,
            conversation_id=conv_id,
            task_id=None,
            sender_agent_id=manager_agent.id if manager_agent else None,
            sender_agent_name=manager_agent.display_name if manager_agent else "Orchestrator",
            sender_run_id=plan_run_id,
            recipient_agent_id=None,
            recipient_label="Team",
            recipient_type="group",
            message_type="plan",
            payload={
                "title": plan.title,
                "summary": plan.summary,
                "task_keys": [t.task_key for t in plan.tasks],
            },
        )
        orchestrator.publish(
            wf_id,
            "plan_created",
            {"workflow_id": wf_id, "title": plan.title, "tasks": created_tasks_out},
        )
        orchestrator.publish(
            wf_id,
            "workflow_status",
            {"workflow_id": wf_id, "status": "running", "current_step": step},
        )
        orchestrator.publish(
            wf_id,
            "checkpoint_saved",
            {"workflow_id": wf_id, "step_number": step, "node_name": "plan"},
        )
        return {**state, "current_step": step, "status": "running", "last_node": "plan"}

    async def _execute_single_task(
        wf_id: str,
        conv_id: str,
        goal: str,
        task_id: str,
        model_override: str | None,
    ) -> None:
        task_cancel = handle.get_task_cancel_event(task_id)
        if handle.cancel_event.is_set() or task_cancel.is_set() or handle.pause_event.is_set():
            return

        with orchestrator.db.session() as session:
            task = session.get(Task, task_id)
            if task is None or task.status != "ready":
                return
            if not task.assigned_agent_id:
                task.status = "failed"
                task.error_json = json.dumps({"message": "No agent assigned to task."})
                task.finished_at = utc_now_iso()
                task.updated_at = utc_now_iso()
                session.commit()
                return
            try:
                agent = load_enabled_agent(session, task.assigned_agent_id)
            except AppError as exc:
                task.status = "failed"
                task.error_json = json.dumps({"code": exc.code, "message": exc.message})
                task.finished_at = utc_now_iso()
                task.updated_at = utc_now_iso()
                session.commit()
                orchestrator.publish(
                    wf_id,
                    "task_updated",
                    {
                        "workflow_id": wf_id,
                        "task_id": task_id,
                        "status": "failed",
                        "error": exc.message,
                    },
                )
                return

            # Gather completed dependency outputs as handoff context
            dep_rows = list(
                session.execute(
                    select(TaskDependency).where(TaskDependency.task_id == task_id)
                ).scalars()
            )
            dep_context_parts: list[str] = []
            for dep in dep_rows:
                dep_task = session.get(Task, dep.depends_on_task_id)
                if dep_task and dep_task.output_summary:
                    dep_context_parts.append(
                        f"[{dep_task.task_key}: {dep_task.title}]\n{dep_task.output_summary}"
                    )

            criteria = json.loads(task.acceptance_criteria_json or "[]")
            task_key = task.task_key
            task_title = task.title
            task_desc = task.description
            app_step=any(task_key==key and agent.name==slug and task_desc==desc for key,slug,desc in webapp.STEPS)
            retry_limit = task.retry_limit
            timeout_sec = task.timeout_sec
            task.status = "queued"
            task.updated_at = utc_now_iso()
            session.commit()

        orchestrator.publish(
            wf_id,
            "task_updated",
            {
                "workflow_id": wf_id,
                "task_id": task_id,
                "status": "queued",
                "assigned_agent_id": agent.id,
                "assigned_agent_name": agent.display_name,
            },
        )

        criteria_block = (
            "\nAcceptance criteria:\n" + "\n".join(f"- {c}" for c in criteria) if criteria else ""
        )
        deps_block = (
            "\nUpstream task outputs:\n" + "\n\n".join(dep_context_parts)
            if dep_context_parts
            else ""
        )
        task_prompt = (
            f"Workflow goal: {goal}\n"
            f"Task [{task_key}]: {task_title}\n"
            f"Instructions:\n{task_desc}{criteria_block}{deps_block}\n\n"
            "Provide a clear, structured technical deliverable."
        )

        managed=group_run(wf_id)
        if managed:
            task_prompt=team.prompt(agent.display_name,task_desc,goal,deps_block,agent.name)
        evidence={}
        if managed and app_step:
            if task_key=="revision":
                announce(wf_id,conv_id,f"@{agent.display_name}, perbaiki aplikasi sesuai hasil uji dan ulasan. Pertahankan fungsi yang sudah lulus. Saya akan menguji ulang.")
            task_prompt=webapp.prompt(task_key,goal,output_dir(wf_id))
        attempt = 0
        final_inf = None
        while attempt <= retry_limit:
            if handle.cancel_event.is_set() or task_cancel.is_set() or handle.pause_event.is_set():
                break

            def _on_started() -> None:
                now_s = utc_now_iso()
                with orchestrator.db.session() as s:
                    t_row = s.get(Task, task_id)
                    if t_row is not None and t_row.status == "queued":
                        t_row.status = "running"
                        if not t_row.started_at:
                            t_row.started_at = now_s
                        t_row.updated_at = now_s
                        s.commit()
                orchestrator.publish(
                    wf_id,
                    "task_updated",
                    {
                        "workflow_id": wf_id,
                        "task_id": task_id,
                        "status": "running",
                        "assigned_agent_id": agent.id,
                        "assigned_agent_name": agent.display_name,
                    },
                )

            def _on_cancelled_queued() -> None:
                # Pause resets queued task back to ready; Cancel marks it cancelled
                target_status = (
                    "ready"
                    if handle.pause_event.is_set()
                    and not handle.cancel_event.is_set()
                    and not task_cancel.is_set()
                    else "cancelled"
                )
                now_c = utc_now_iso()
                with orchestrator.db.session() as s:
                    t_row = s.get(Task, task_id)
                    if t_row is not None and t_row.status == "queued":
                        t_row.status = target_status
                        if target_status == "cancelled":
                            t_row.finished_at = now_c
                        t_row.updated_at = now_c
                        s.commit()
                orchestrator.publish(
                    wf_id,
                    "task_updated",
                    {
                        "workflow_id": wf_id,
                        "task_id": task_id,
                        "status": target_status,
                        "assigned_agent_id": agent.id,
                        "assigned_agent_name": agent.display_name,
                    },
                )

            try:
                inf = await orchestrator.run_agent_inference(
                    handle=handle,
                    stage_key=task_id,
                    agent_id=agent.id,
                    conversation_id=conv_id,
                    task_id=task_id,
                    run_type="workflow_task",
                    messages=[{"role": "user", "content": task_prompt}],
                    response_schema=webapp.schema(task_key,goal) if managed and app_step else None,
                    model_override=model_override,
                    timeout_sec=timeout_sec,
                    on_started=_on_started,
                    on_cancelled_queued=_on_cancelled_queued,
                    stream_tokens_task_meta={
                        "workflow_id": wf_id,
                        "task_id": task_id,
                        "task_key": task_key,
                        "task_title": task_title,
                        "agent_id": agent.id,
                        "agent_name": agent.display_name,
                        "agent_role": agent.role,
                        "agent_avatar": agent.avatar_key,
                    },
                )
            except AppError as exc:
                now_err = utc_now_iso()
                with orchestrator.db.session() as s:
                    t_row = s.get(Task, task_id)
                    if t_row is not None and t_row.status != "cancelled":
                        t_row.status = "failed"
                        t_row.error_json = json.dumps({"code": exc.code, "message": exc.message})
                        t_row.finished_at = now_err
                        t_row.updated_at = now_err
                        s.commit()
                orchestrator.publish(
                    wf_id,
                    "task_updated",
                    {
                        "workflow_id": wf_id,
                        "task_id": task_id,
                        "status": "failed",
                        "error": exc.message,
                    },
                )
                return

            if managed and inf.status=="completed":
                issue=""
                if app_step:
                    try:
                        result,evidence=await asyncio.to_thread(webapp.verify,output_dir(wf_id),task_key,inf.content,goal)
                        inf=replace(inf,content=result)
                        if evidence:
                            evidence["cases"]={k:v is True for k,v in evidence["cases"].items()}
                            announce(wf_id,conv_id,"Saya menjalankan uji Edge. "+result.split("Edge: ")[-1])
                    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
                        issue=str(exc)[:300]
                else:
                    issue=team.check(agent.name,inf.content,goal,deps_block)
                if issue:
                    inf=replace(inf,status="failed",error=issue)
                    if attempt<retry_limit:
                        announce(wf_id,conv_id,f"@{agent.display_name}, mohon revisi. {issue}")
                        if managed and app_step and task_key=="revision":
                            task_prompt=webapp.prompt(task_key,goal,output_dir(wf_id),retry=True)
                        task_prompt+="\nKoreksi Manager: "+issue
            final_inf = inf
            if inf.status in {"completed", "cancelled"}:
                break
            attempt += 1
            if attempt <= retry_limit:
                with orchestrator.db.session() as s:
                    t_row = s.get(Task, task_id)
                    if t_row is not None and t_row.status != "cancelled":
                        t_row.retry_count = attempt
                        t_row.status = "queued"
                        t_row.updated_at = utc_now_iso()
                        s.commit()
                orchestrator.publish(
                    wf_id,
                    "task_updated",
                    {
                        "workflow_id": wf_id,
                        "task_id": task_id,
                        "status": "queued",
                        "assigned_agent_id": agent.id,
                        "assigned_agent_name": agent.display_name,
                        "retry_count": attempt,
                    },
                )

        if final_inf is None:
            return

        now_end = utc_now_iso()
        if final_inf.status == "cancelled":
            # If paused while queued, _on_cancelled_queued already reset status to "ready"
            if (
                handle.pause_event.is_set()
                and not handle.cancel_event.is_set()
                and not task_cancel.is_set()
            ):
                return
            with orchestrator.db.session() as session:
                t_row = session.get(Task, task_id)
                if t_row is not None and t_row.status not in {"completed", "failed", "cancelled"}:
                    t_row.status = "cancelled"
                    t_row.finished_at = now_end
                    t_row.updated_at = now_end
                    session.commit()
            orchestrator.publish(
                wf_id,
                "task_updated",
                {
                    "workflow_id": wf_id,
                    "task_id": task_id,
                    "status": "cancelled",
                    "assigned_agent_id": agent.id,
                    "assigned_agent_name": agent.display_name,
                },
            )
            return

        if final_inf.status == "completed":
            if task_cancel.is_set() or handle.cancel_event.is_set():
                return
            summary = final_inf.content.strip()
            msg_id = str(uuid.uuid4())
            artifact = {
                "summary": summary[:500],
                "browser_evidence":evidence,
                "verification_status": ("browser_passed" if all(evidence["cases"].values()) else "browser_failed") if evidence else "unverified_text_only",
                "task_key": task_key,
                "agent_name": agent.display_name,
            }
            msg_meta = {
                "model_name": final_inf.model_name,
                "provider": "ollama",
                "agent_name": agent.display_name,
                "agent_role": agent.role,
                "agent_avatar": agent.avatar_key,
                "workflow_id": wf_id,
                "task_id": task_id,
                "task_key": task_key,
                "task_title": task_title,
                "verification_status": ("browser_passed" if all(evidence["cases"].values()) else "browser_failed") if evidence else "unverified_text_only",
            }
            with orchestrator.db.session() as session:
                t_row = session.get(Task, task_id)
                if t_row is None or t_row.status == "cancelled":
                    return
                session.add(
                    Message(
                        id=msg_id,
                        conversation_id=conv_id,
                        sender_type="assistant",
                        sender_id=agent.id,
                        content=summary,
                        message_type="text",
                        status="completed",
                        metadata_json=json.dumps(msg_meta),
                        created_at=now_end,
                    )
                )
                session.flush()
                t_row.status = "completed"
                t_row.output_summary = summary
                t_row.output_message_id = msg_id
                t_row.output_artifact_json = json.dumps(artifact)
                t_row.finished_at = now_end
                t_row.updated_at = now_end
                session.commit()

            _record_agent_message(
                orchestrator,
                workflow_id=wf_id,
                conversation_id=conv_id,
                task_id=task_id,
                sender_agent_id=agent.id,
                sender_agent_name=agent.display_name,
                sender_run_id=final_inf.run_id,
                recipient_agent_id=None,
                recipient_label="Team",
                recipient_type="group",
                message_type="result",
                payload={"task_key": task_key, "summary": summary[:300]},
            )
            orchestrator.publish(
                wf_id,
                "task_updated",
                {
                    "workflow_id": wf_id,
                    "task_id": task_id,
                    "status": "completed",
                    "assigned_agent_id": agent.id,
                    "assigned_agent_name": agent.display_name,
                    "output_summary": summary[:300],
                    "output_message_id": msg_id,
                },
            )
            return

        # Failed after retries
        err_text = final_inf.error or "Task inference failed."
        with orchestrator.db.session() as session:
            t_row = session.get(Task, task_id)
            if t_row is None or t_row.status == "cancelled":
                return
            t_row.status = "failed"
            t_row.error_json = json.dumps({"message": err_text})
            t_row.finished_at = now_end
            t_row.updated_at = now_end
            session.commit()
        _record_agent_message(
            orchestrator,
            workflow_id=wf_id,
            conversation_id=conv_id,
            task_id=task_id,
            sender_agent_id=agent.id,
            sender_agent_name=agent.display_name,
            sender_run_id=final_inf.run_id,
            recipient_agent_id=None,
            recipient_label="Manager",
            recipient_type="group",
            message_type="error",
            payload={"task_key": task_key, "error": err_text},
        )
        orchestrator.publish(
            wf_id,
            "task_updated",
            {
                "workflow_id": wf_id,
                "task_id": task_id,
                "status": "failed",
                "assigned_agent_id": agent.id,
                "assigned_agent_name": agent.display_name,
                "error": err_text,
            },
        )

    def _reconcile_task_graph(wf_id: str) -> list[str]:
        now = utc_now_iso()
        ready_ids: list[str] = []
        newly_blocked: list[str] = []
        with orchestrator.db.session() as session:
            tasks = list(
                session.execute(
                    select(Task)
                    .where(Task.workflow_id == wf_id)
                    .order_by(Task.priority.asc(), Task.task_key.asc())
                ).scalars()
            )
            deps = list(
                session.execute(
                    select(TaskDependency).where(TaskDependency.workflow_id == wf_id)
                ).scalars()
            )
            status_by_id = {t.id: t.status for t in tasks}
            deps_by_task: dict[str, list[str]] = {t.id: [] for t in tasks}
            for d in deps:
                deps_by_task.setdefault(d.task_id, []).append(d.depends_on_task_id)

            changed = True
            while changed:
                changed = False
                for t in tasks:
                    if t.status in {"draft", "waiting_dependency"}:
                        dep_statuses = [
                            status_by_id.get(did, "failed") for did in deps_by_task[t.id]
                        ]
                        if any(st in {"failed", "cancelled", "blocked"} for st in dep_statuses):
                            t.status = "blocked"
                            t.updated_at = now
                            status_by_id[t.id] = "blocked"
                            newly_blocked.append(t.id)
                            changed = True
                        elif all(st == "completed" for st in dep_statuses):
                            t.status = "ready"
                            t.updated_at = now
                            status_by_id[t.id] = "ready"
                            changed = True

            ready_ids = [t.id for t in tasks if t.status == "ready"]
            session.commit()

        for bid in newly_blocked:
            orchestrator.publish(
                wf_id,
                "task_updated",
                {"workflow_id": wf_id, "task_id": bid, "status": "blocked"},
            )
        return ready_ids

    async def dispatch_ready_tasks_node(state: WorkflowGraphState) -> WorkflowGraphState:
        wf_id = state["workflow_id"]
        conv_id = state["conversation_id"]
        goal = state["goal"]
        model_override = state.get("model_override")

        if handle.cancel_event.is_set() or handle.pause_event.is_set():
            return {**state, "last_node": "dispatch_ready_tasks"}

        ready_ids = _reconcile_task_graph(wf_id)
        if not ready_ids:
            return {**state, "last_node": "dispatch_ready_tasks"}

        await asyncio.gather(
            *(_execute_single_task(wf_id, conv_id, goal, tid, model_override) for tid in ready_ids)
        )
        # Reconcile any newly blocked downstream tasks right away
        _reconcile_task_graph(wf_id)

        step = state.get("current_step", 1) + 1
        now = utc_now_iso()
        with orchestrator.db.session() as session:
            wf = session.get(Workflow, wf_id)
            if wf is not None:
                wf.current_step = step
                wf.updated_at = now
                save_checkpoint(
                    session,
                    workflow_id=wf_id,
                    step_number=step,
                    node_name="dispatch_ready_tasks",
                    state={"current_step": step, "node": "dispatch_ready_tasks"},
                )
                session.commit()
        orchestrator.publish(
            wf_id,
            "checkpoint_saved",
            {"workflow_id": wf_id, "step_number": step, "node_name": "dispatch_ready_tasks"},
        )
        return {**state, "current_step": step, "last_node": "dispatch_ready_tasks"}

    def route_after_dispatch(state: WorkflowGraphState) -> str:
        wf_id = state["workflow_id"]
        if handle.cancel_event.is_set() or handle.pause_event.is_set():
            return "end"
        ready_ids = _reconcile_task_graph(wf_id)
        if ready_ids and state.get("current_step", 0) < state.get("max_steps", 12):
            return "dispatch_ready_tasks"
        return "finalize_report"

    async def finalize_report_node(state: WorkflowGraphState) -> WorkflowGraphState:
        wf_id = state["workflow_id"]
        conv_id = state["conversation_id"]
        goal = state["goal"]
        model_override = state.get("model_override")

        if handle.cancel_event.is_set() or handle.pause_event.is_set():
            return {**state, "last_node": "finalize_report"}

        with orchestrator.db.session() as session:
            tasks = list(
                session.execute(
                    select(Task)
                    .where(Task.workflow_id == wf_id)
                    .order_by(Task.priority.asc(), Task.task_key.asc())
                ).scalars()
            )
            manager = session.execute(
                select(Agent).where(Agent.name == "manager")
            ).scalar_one_or_none()
            manager_enabled = manager is not None and manager.enabled
            manager_id = manager.id if manager_enabled and manager is not None else None
            manager_name = (
                manager.display_name if manager_enabled and manager is not None else "Manager"
            )
            manager_role = (
                manager.role if manager_enabled and manager is not None else "Orchestrator"
            )
            manager_avatar = manager.avatar_key if manager_enabled and manager is not None else "MG"

        completed_tasks = [t for t in tasks if t.status == "completed"]
        failed_tasks = [t for t in tasks if t.status in {"failed", "blocked", "cancelled"}]
        lines = [
            f"- [{t.task_key}] {t.title} ({t.status}): "
            f"{(t.output_summary or t.error_json or '')[:240]}"
            for t in tasks
        ]

        report_content = ""
        report_run_id: str | None = None
        report_model_name: str | None = None

        managed=group_run(wf_id)
        app_job=managed and [t.task_key for t in tasks]==[step[0] for step in webapp.STEPS] and all(t.description==s[2] for t,s in zip(tasks,webapp.STEPS))
        verified=False
        if not app_job and manager_id is not None and completed_tasks:
            synth_prompt = (
                f"Synthesize a concise final report for goal: {goal}\n"
                "Task outcomes:\n"
                + "\n".join(lines)
                + "\n\nNote clearly that outputs are unverified text deliverables "
                "(no automated tests or filesystem tools ran in Phase 4)."
            )
            if managed:
                synth_prompt=("Tulis ringkasan untuk klien dalam bahasa Indonesia, 2 kalimat tanpa JSON atau ID tugas. "
                    "Sebutkan keputusan konkret dan kekurangan. Jangan mengklaim hasil sudah dijalankan.\n"
                    +goal[-900:]+"\n"+"\n".join(lines))
            inf = await orchestrator.run_agent_inference(
                handle=handle,
                stage_key="finalize",
                agent_id=manager_id,
                conversation_id=conv_id,
                task_id=None,
                run_type="workflow_report",
                messages=[{"role": "user", "content": synth_prompt}],
                model_override=model_override,
                stream_tokens_task_meta=None,
            )
            report_run_id = inf.run_id
            report_model_name = inf.model_name
            if inf.status == "cancelled":
                return {**state, "last_node": "finalize_report"}
            if inf.status == "completed" and inf.content.strip():
                report_content = inf.content.strip()

        if app_job:
            if len(completed_tasks)==len(tasks):
                try:
                    report_content=webapp.report(output_dir(wf_id),tasks)
                    verified=True
                except (OSError,ValueError) as exc:
                    report_content="Laporan Manager · Verifikasi gagal. "+str(exc)
            else:
                report_content="Laporan Manager · Aplikasi belum lolos uji.\n"+"\n".join(
                    t.title+" — "+(json.loads(t.error_json or "{}").get("message") or t.status) for t in tasks)
        elif managed:
            report_content=team.report(tasks,report_content,goal)
        if not report_content:
            report_content = (
                f"Workflow summary for: {goal}\n\n"
                f"Completed: {len(completed_tasks)}/{len(tasks)} tasks.\n"
                + "\n".join(lines)
                + "\n\nVerification status: unverified_text_only (Phase 4 text deliverables)."
            )

        final_status = "failed" if (tasks and not completed_tasks and failed_tasks) else "completed"
        if managed and (not tasks or len(completed_tasks)!=len(tasks) or (app_job and not verified)):
            final_status="failed"
        now = utc_now_iso()
        report_msg_id = str(uuid.uuid4())
        step = state.get("current_step", 1) + 1
        msg_meta = {
            "model_name": report_model_name,
            "provider": "ollama",
            "agent_name": manager_name,
            "agent_role": manager_role,
            "agent_avatar": manager_avatar,
            "workflow_id": wf_id,
            "task_key": "report",
            "task_title": "Manager Final Report",
            "verification_status": "browser_passed" if verified else "unverified_text_only",
        }
        with orchestrator.db.session() as session:
            session.add(
                Message(
                    id=report_msg_id,
                    conversation_id=conv_id,
                    sender_type="assistant",
                    sender_id=manager_id,
                    content=report_content,
                    message_type="text",
                    status="completed",
                    metadata_json=json.dumps(msg_meta),
                    created_at=now,
                )
            )
            session.flush()
            wf = session.get(Workflow, wf_id)
            if wf is not None:
                wf.status = final_status
                wf.error_json = (
                    next((t.error_json for t in failed_tasks if t.error_json),
                         json.dumps({"message": "No workflow task completed."}))
                    if final_status == "failed" else None
                )
                wf.final_report_message_id = report_msg_id
                wf.current_step = step
                wf.finished_at = now
                wf.updated_at = now
                save_checkpoint(
                    session,
                    workflow_id=wf_id,
                    step_number=step,
                    node_name="finalize_report",
                    state={"current_step": step, "node": "finalize_report", "status": final_status},
                )
            session.commit()

        _record_agent_message(
            orchestrator,
            workflow_id=wf_id,
            conversation_id=conv_id,
            task_id=None,
            sender_agent_id=manager_id,
            sender_agent_name=manager_name,
            sender_run_id=report_run_id,
            recipient_agent_id=None,
            recipient_label="User",
            recipient_type="group",
            message_type="final_report",
            payload={
                "status": final_status,
                "completed_tasks": len(completed_tasks),
                "total_tasks": len(tasks),
            },
        )
        orchestrator.publish(
            wf_id,
            "workflow_completed" if final_status == "completed" else "workflow_failed",
            {
                "workflow_id": wf_id,
                "status": final_status,
                "final_report_message_id": report_msg_id,
            },
        )
        return {
            **state,
            "current_step": step,
            "status": final_status,
            "last_node": "finalize_report",
        }

    builder: StateGraph = StateGraph(WorkflowGraphState)
    builder.add_node("intake", intake_node)
    builder.add_node("plan", plan_node)
    builder.add_node("dispatch_ready_tasks", dispatch_ready_tasks_node)
    builder.add_node("finalize_report", finalize_report_node)

    builder.add_conditional_edges(
        START,
        route_entry,
        {
            "intake": "intake",
            "plan": "plan",
            "dispatch_ready_tasks": "dispatch_ready_tasks",
            "finalize_report": "finalize_report",
            "end": END,
        },
    )
    builder.add_edge("intake", "plan")
    builder.add_edge("plan", "dispatch_ready_tasks")
    builder.add_conditional_edges(
        "dispatch_ready_tasks",
        route_after_dispatch,
        {
            "dispatch_ready_tasks": "dispatch_ready_tasks",
            "finalize_report": "finalize_report",
            "end": END,
        },
    )
    builder.add_edge("finalize_report", END)
    return builder.compile()
