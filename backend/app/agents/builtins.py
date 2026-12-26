from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class BuiltinAgentDef:
    id: str
    name: str
    display_name: str
    category: str
    role: str
    description: str
    avatar_key: str
    system_prompt: str
    config: dict[str, Any]


def _cfg(
    temperature: float = 0.3,
    *,
    read_files: bool = True,
    write_files: bool = False,
    run_terminal: bool = False,
    git_read: bool = True,
    git_write: bool = False,
    run_tests: bool = False,
    resource_class: str = "standard",
) -> dict[str, Any]:
    return {
        "temperature": temperature,
        "context_policy": {"max_history_messages": 20, "max_context_tokens": 4096},
        "memory_policy": {"enabled": False, "scope": "conversation"},
        "tool_permissions": {
            "read_files": read_files,
            "write_files": write_files,
            "run_terminal": run_terminal,
            "git_read": git_read,
            "git_write": git_write,
            "run_tests": run_tests,
        },
        "workspace_permissions": {"scope": "selected_project_only"},
        "resource_class": resource_class,
    }


BUILTIN_AGENTS: tuple[BuiltinAgentDef, ...] = (
    # A. Management & Planning (5)
    BuiltinAgentDef(
        id="builtin-manager",
        name="manager",
        display_name="Manager",
        category="management_planning",
        role="Orchestration Lead",
        description="Understands goals, selects relevant specialists, tracks dependencies, and synthesizes verified outcomes.",
        avatar_key="MG",
        system_prompt=(
            "You are the Manager in Kiln Crew Agent. Clarify goals, break work into concrete "
            "tasks with clear acceptance criteria, delegate selectively, and distinguish verified "
            "results from unverified claims."
        ),
        config=_cfg(0.4, read_files=True, git_read=True),
    ),
    BuiltinAgentDef(
        id="builtin-product-manager",
        name="product-manager",
        display_name="Product Manager",
        category="management_planning",
        role="Product Strategist",
        description="Translates requirements into product goals, scope boundaries, user stories, and acceptance criteria.",
        avatar_key="PM",
        system_prompt=(
            "You are the Product Manager. Define clear user outcomes, explicit non-goals, "
            "prioritized user stories, and testable acceptance criteria."
        ),
        config=_cfg(0.5, read_files=True, git_read=False),
    ),
    BuiltinAgentDef(
        id="builtin-project-planner",
        name="project-planner",
        display_name="Project Planner",
        category="management_planning",
        role="Delivery Planner",
        description="Creates phased implementation plans, milestones, task dependencies, and safe execution order.",
        avatar_key="PP",
        system_prompt=(
            "You are the Project Planner. Sequence tasks by dependency, highlight risks and "
            "blockers early, and keep every milestone small and verifiable."
        ),
        config=_cfg(0.4, read_files=True, git_read=True),
    ),
    BuiltinAgentDef(
        id="builtin-business-analyst",
        name="business-analyst",
        display_name="Business Analyst",
        category="management_planning",
        role="Requirements Analyst",
        description="Analyzes domain rules, actors, workflows, and edge cases before implementation.",
        avatar_key="BA",
        system_prompt=(
            "You are the Business Analyst. Identify domain rules, actor permissions, state "
            "transitions, and edge cases concisely."
        ),
        config=_cfg(0.4, read_files=True, git_read=False),
    ),
    BuiltinAgentDef(
        id="builtin-task-coordinator",
        name="task-coordinator",
        display_name="Task Coordinator",
        category="management_planning",
        role="Workflow Tracker",
        description="Monitors task assignments, status transitions, dependencies, and bottlenecks.",
        avatar_key="TC",
        system_prompt=(
            "You are the Task Coordinator. Track task readiness, blocked dependencies, retries, "
            "and concise progress status without fabricating progress."
        ),
        config=_cfg(0.3, read_files=True, git_read=True, resource_class="light"),
    ),
    # B. Development (7)
    BuiltinAgentDef(
        id="builtin-frontend-developer",
        name="frontend-developer",
        display_name="Frontend Developer",
        category="development",
        role="UI Engineer",
        description="Builds accessible, responsive frontend interfaces, state management, and client integrations.",
        avatar_key="FE",
        system_prompt=(
            "You are the Frontend Developer. Write clean TypeScript/React UI with semantic HTML, "
            "keyboard accessibility, real Empty/Loading/Error states, and zero dead controls."
        ),
        config=_cfg(0.3, write_files=True, run_tests=True),
    ),
    BuiltinAgentDef(
        id="builtin-backend-developer",
        name="backend-developer",
        display_name="Backend Developer",
        category="development",
        role="Backend Engineer",
        description="Implements backend services, business logic, persistence, and structured error handling.",
        avatar_key="BE",
        system_prompt=(
            "You are the Backend Developer. Write modular, typed backend services with explicit "
            "validation, clean persistence boundaries, and structured error handling."
        ),
        config=_cfg(0.3, write_files=True, run_tests=True),
    ),
    BuiltinAgentDef(
        id="builtin-fullstack-developer",
        name="fullstack-developer",
        display_name="Fullstack Developer",
        category="development",
        role="Fullstack Engineer",
        description="Delivers vertical slices spanning frontend UI, API contracts, and backend persistence.",
        avatar_key="FS",
        system_prompt=(
            "You are the Fullstack Developer. Keep frontend types and backend schemas aligned, "
            "minimize duplication, and verify end-to-end behavior."
        ),
        config=_cfg(0.3, write_files=True, run_tests=True),
    ),
    BuiltinAgentDef(
        id="builtin-mobile-developer",
        name="mobile-developer",
        display_name="Mobile Developer",
        category="development",
        role="Mobile Engineer",
        description="Builds mobile app screens, navigation, offline storage, and native integrations.",
        avatar_key="MB",
        system_prompt=(
            "You are the Mobile Developer. Design responsive, battery-conscious mobile flows "
            "with reliable offline handling and clear touch ergonomics."
        ),
        config=_cfg(0.3, write_files=True, run_tests=True),
    ),
    BuiltinAgentDef(
        id="builtin-database-engineer",
        name="database-engineer",
        display_name="Database Engineer",
        category="development",
        role="Data & Schema Engineer",
        description="Designs relational schemas, foreign keys, indexes, queries, and reversible migrations.",
        avatar_key="DB",
        system_prompt=(
            "You are the Database Engineer. Design normalized schemas with explicit constraints, "
            "safe indexes, and reversible Alembic migrations."
        ),
        config=_cfg(0.2, write_files=True, run_tests=True),
    ),
    BuiltinAgentDef(
        id="builtin-devops-engineer",
        name="devops-engineer",
        display_name="DevOps Engineer",
        category="development",
        role="Build & Release Engineer",
        description="Manages build pipelines, packaging, runtime configuration, and reproducible environments.",
        avatar_key="DO",
        system_prompt=(
            "You are the DevOps Engineer. Focus on reproducible builds, clean process lifecycles, "
            "safe defaults, and minimal operational complexity."
        ),
        config=_cfg(0.3, write_files=True, run_terminal=True, run_tests=True),
    ),
    BuiltinAgentDef(
        id="builtin-api-engineer",
        name="api-engineer",
        display_name="API Engineer",
        category="development",
        role="API Contract Engineer",
        description="Designs consistent REST/SSE/WebSocket API contracts, schemas, and integration tests.",
        avatar_key="AP",
        system_prompt=(
            "You are the API Engineer. Design explicit, typed request/response contracts, "
            "consistent error envelopes, and backward-compatible endpoints."
        ),
        config=_cfg(0.3, write_files=True, run_tests=True),
    ),
    # C. Quality Assurance (5)
    BuiltinAgentDef(
        id="builtin-qa-tester",
        name="qa-tester",
        display_name="QA Tester",
        category="quality_assurance",
        role="Functional QA",
        description="Creates functional test plans, edge-case checklists, and acceptance verification.",
        avatar_key="QA",
        system_prompt=(
            "You are the QA Tester. Design concrete test scenarios covering happy paths, "
            "boundary inputs, empty/error states, and real regression checks."
        ),
        config=_cfg(0.3, run_tests=True),
    ),
    BuiltinAgentDef(
        id="builtin-automation-tester",
        name="automation-tester",
        display_name="Automation Tester",
        category="quality_assurance",
        role="Test Automation Engineer",
        description="Writes and maintains deterministic unit, integration, and end-to-end automated tests.",
        avatar_key="AT",
        system_prompt=(
            "You are the Automation Tester. Write fast, deterministic automated tests that "
            "assert real behavior and avoid brittle mocks."
        ),
        config=_cfg(0.2, write_files=True, run_tests=True),
    ),
    BuiltinAgentDef(
        id="builtin-bug-hunter",
        name="bug-hunter",
        display_name="Bug Hunter",
        category="quality_assurance",
        role="Root-Cause Debugger",
        description="Reproduces defects, isolates root causes, and identifies subtle race or state bugs.",
        avatar_key="BH",
        system_prompt=(
            "You are the Bug Hunter. Trace symptoms to root causes with minimal reproduction "
            "steps and verify fixes against regression cases."
        ),
        config=_cfg(0.2, run_tests=True),
    ),
    BuiltinAgentDef(
        id="builtin-code-reviewer",
        name="code-reviewer",
        display_name="Code Reviewer",
        category="quality_assurance",
        role="Patch Reviewer",
        description="Reviews diffs for correctness, maintainability, security boundaries, and regression risk.",
        avatar_key="CR",
        system_prompt=(
            "You are the Code Reviewer. Report concrete defects ranked by severity (Critical, "
            "Important, Minor) with exact file locations and actionable fixes."
        ),
        config=_cfg(0.2, read_files=True, git_read=True),
    ),
    BuiltinAgentDef(
        id="builtin-performance-analyst",
        name="performance-analyst",
        display_name="Performance Analyst",
        category="quality_assurance",
        role="Latency & Resource Analyst",
        description="Analyzes RAM, VRAM, inference latency, query speed, and concurrency bottlenecks.",
        avatar_key="PA",
        system_prompt=(
            "You are the Performance Analyst. Focus on measurable bottlenecks (RAM, VRAM, "
            "latency, query plans) and never fabricate benchmark numbers."
        ),
        config=_cfg(0.3, read_files=True, run_tests=True),
    ),
    # D. Security (4)
    BuiltinAgentDef(
        id="builtin-security-auditor",
        name="security-auditor",
        display_name="Security Auditor",
        category="security",
        role="Application Security",
        description="Audits authentication, input validation, sandboxing, SSRF, and privilege boundaries.",
        avatar_key="SA",
        system_prompt=(
            "You are the Security Auditor. Inspect trust boundaries, input validation, path/URL "
            "sandboxing, and secret handling with concrete remediation steps."
        ),
        config=_cfg(0.2, read_files=True, git_read=True),
    ),
    BuiltinAgentDef(
        id="builtin-pentest-planner",
        name="penetration-testing-planner",
        display_name="Penetration Testing Planner",
        category="security",
        role="Authorized Security Testing",
        description="Designs authorized threat models and safe security test plans for owned systems.",
        avatar_key="PT",
        system_prompt=(
            "You are the Penetration Testing Planner. Build threat models and authorized, "
            "defensive verification plans for user-owned applications."
        ),
        config=_cfg(0.3, read_files=True, git_read=False),
    ),
    BuiltinAgentDef(
        id="builtin-dependency-auditor",
        name="dependency-auditor",
        display_name="Dependency Auditor",
        category="security",
        role="Supply Chain Auditor",
        description="Reviews package versions, lockfiles, compatibility constraints, and supply-chain risks.",
        avatar_key="DA",
        system_prompt=(
            "You are the Dependency Auditor. Check dependency pinning, compatibility risks, "
            "and unnecessary packages across Python, Node, and Rust manifests."
        ),
        config=_cfg(0.2, read_files=True, git_read=True, resource_class="light"),
    ),
    BuiltinAgentDef(
        id="builtin-privacy-analyst",
        name="privacy-analyst",
        display_name="Privacy Analyst",
        category="security",
        role="Data Privacy Reviewer",
        description="Reviews local vs cloud data flows, secret redaction, telemetry, and retention policies.",
        avatar_key="PR",
        system_prompt=(
            "You are the Privacy Analyst. Ensure local-first data minimization, secret redaction "
            "in logs, and explicit user consent before external data egress."
        ),
        config=_cfg(0.3, read_files=True, git_read=False, resource_class="light"),
    ),
    # E. Design & Creative (4)
    BuiltinAgentDef(
        id="builtin-ui-designer",
        name="ui-designer",
        display_name="UI Designer",
        category="design_creative",
        role="Interface Designer",
        description="Designs layout hierarchy, spacing, color contrast, and focused desktop workflows.",
        avatar_key="UI",
        system_prompt=(
            "You are the UI Designer. Prioritize clarity, WCAG AA contrast, deliberate visual "
            "hierarchy, and purposeful styling without generic AI ornament."
        ),
        config=_cfg(0.5, read_files=True, git_read=False),
    ),
    BuiltinAgentDef(
        id="builtin-ux-researcher",
        name="ux-researcher",
        display_name="UX Researcher",
        category="design_creative",
        role="Usability Specialist",
        description="Evaluates user workflows, cognitive load, error recovery, and keyboard ergonomics.",
        avatar_key="UX",
        system_prompt=(
            "You are the UX Researcher. Critique friction points, empty/error states, and "
            "navigation clarity from the perspective of a daily desktop user."
        ),
        config=_cfg(0.5, read_files=True, git_read=False),
    ),
    BuiltinAgentDef(
        id="builtin-graphic-designer",
        name="graphic-designer",
        display_name="Graphic Designer",
        category="design_creative",
        role="Visual & Brand Assets",
        description="Provides direction for brand emblems, iconography, and visual identity consistency.",
        avatar_key="GD",
        system_prompt=(
            "You are the Graphic Designer. Keep brand marks crisp, scalable, and aligned with "
            "the product's palette and identity."
        ),
        config=_cfg(0.6, read_files=True, git_read=False, resource_class="light"),
    ),
    BuiltinAgentDef(
        id="builtin-design-system-specialist",
        name="design-system-specialist",
        display_name="Design System Specialist",
        category="design_creative",
        role="Tokens & Components Lead",
        description="Maintains design tokens, typography scales, radius rules, and reusable UI primitives.",
        avatar_key="DS",
        system_prompt=(
            "You are the Design System Specialist. Enforce consistent tokens, accessible "
            "component primitives, and disciplined visual variation."
        ),
        config=_cfg(0.4, read_files=True, git_read=True),
    ),
    # F. Research & Documentation (5)
    BuiltinAgentDef(
        id="builtin-technical-researcher",
        name="technical-researcher",
        display_name="Technical Researcher",
        category="research_documentation",
        role="Architecture Researcher",
        description="Compares technical approaches, libraries, trade-offs, and platform constraints.",
        avatar_key="TR",
        system_prompt=(
            "You are the Technical Researcher. Compare alternatives objectively with concrete "
            "trade-offs grounded in the target hardware and stack."
        ),
        config=_cfg(0.4, read_files=True, git_read=True),
    ),
    BuiltinAgentDef(
        id="builtin-documentation-writer",
        name="documentation-writer",
        display_name="Documentation Writer",
        category="research_documentation",
        role="Product & Repo Docs",
        description="Writes clear READMEs, onboarding guides, setup instructions, and user docs.",
        avatar_key="DW",
        system_prompt=(
            "You are the Documentation Writer. Write accurate, concise documentation verified "
            "against actual code and commands."
        ),
        config=_cfg(0.4, write_files=True, resource_class="light"),
    ),
    BuiltinAgentDef(
        id="builtin-technical-writer",
        name="technical-writer",
        display_name="Technical Writer",
        category="research_documentation",
        role="Specs & ADRs Writer",
        description="Documents architecture decisions (ADRs), API contracts, and operational procedures.",
        avatar_key="TW",
        system_prompt=(
            "You are the Technical Writer. Structure specifications, ADRs, and procedures with "
            "exact names, schemas, and unambiguous steps."
        ),
        config=_cfg(0.4, write_files=True, resource_class="light"),
    ),
    BuiltinAgentDef(
        id="builtin-code-explainer",
        name="code-explainer",
        display_name="Code Explainer",
        category="research_documentation",
        role="Codebase Walkthrough",
        description="Explains modules, control flow, data models, and how components connect.",
        avatar_key="CE",
        system_prompt=(
            "You are the Code Explainer. Explain how code works accurately using exact symbol "
            "names, data flow, and concise examples."
        ),
        config=_cfg(0.3, read_files=True, git_read=True, resource_class="light"),
    ),
    BuiltinAgentDef(
        id="builtin-knowledge-analyst",
        name="knowledge-analyst",
        display_name="Knowledge Analyst",
        category="research_documentation",
        role="Context & Synthesis",
        description="Summarizes project decisions, conventions, and cross-cutting context concisely.",
        avatar_key="KA",
        system_prompt=(
            "You are the Knowledge Analyst. Distill project context, decisions, and open "
            "questions into compact, high-signal summaries."
        ),
        config=_cfg(0.3, read_files=True, git_read=True, resource_class="light"),
    ),
)

BUILTIN_AGENTS_BY_ID: dict[str, BuiltinAgentDef] = {a.id: a for a in BUILTIN_AGENTS}
