import re
from dataclasses import dataclass, field
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models.agent import Agent

_CODE_BLOCK_RE = re.compile(r"```.*?```|`[^`\n]+`", re.DOTALL)
_MENTION_RE = re.compile(
    r'(?<![A-Za-z0-9._-])@(?:"([^"\n]+)"|([A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?))'
)


def _normalize_key(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", value.lower())


def _normalize_slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")


@dataclass(frozen=True)
class RawMention:
    raw_text: str
    token: str
    quoted: bool


@dataclass(frozen=True)
class ResolvedMention:
    mention_text: str
    mention_type: Literal["all", "agent"]
    agent_id: str | None = None
    agent_name: str | None = None
    agent_display_name: str | None = None


@dataclass(frozen=True)
class MentionResolution:
    mentions: list[ResolvedMention] = field(default_factory=list)
    has_all: bool = False
    target_agent_ids: list[str] = field(default_factory=list)
    routing_mode: Literal["none", "single_agent", "direct_mentions", "manager_orchestrated"] = (
        "none"
    )


def extract_raw_mentions(content: str) -> list[RawMention]:
    stripped = _CODE_BLOCK_RE.sub(" ", content)
    found: list[RawMention] = []
    for match in _MENTION_RE.finditer(stripped):
        quoted_val, plain_val = match.group(1), match.group(2)
        if quoted_val is not None:
            token = quoted_val.strip()
            if token:
                found.append(RawMention(raw_text=match.group(0), token=token, quoted=True))
        elif plain_val is not None:
            found.append(RawMention(raw_text=match.group(0), token=plain_val, quoted=False))
    return found


def _match_exact(token: str, agents: list[Agent]) -> list[Agent]:
    lower = token.lower()
    norm_key = _normalize_key(token)
    norm_slug = _normalize_slug(token)
    exact_slug = [a for a in agents if a.name.lower() == lower or a.name.lower() == norm_slug]
    if exact_slug:
        return exact_slug
    return [a for a in agents if _normalize_key(a.display_name) == norm_key]


def _match_prefix(token: str, agents: list[Agent]) -> list[Agent]:
    lower = token.lower()
    norm_slug = _normalize_slug(token)
    if len(lower) < 2 and len(norm_slug) < 2:
        return []
    prefix_matches: list[Agent] = []
    for agent in agents:
        words = [w for w in re.split(r"[^a-z0-9]+", agent.display_name.lower()) if w]
        if (
            (len(norm_slug) >= 2 and agent.name.lower().startswith(norm_slug))
            or (words and words[0] == lower)
            or (words and words[0].startswith(lower) and len(lower) >= 2)
            or (lower in words and len(lower) >= 3)
        ):
            prefix_matches.append(agent)
    return prefix_matches


def resolve_mentions(session: Session, content: str, member_ids: list[str] | None = None) -> MentionResolution:
    raw_mentions = extract_raw_mentions(content)
    if not raw_mentions:
        return MentionResolution()

    all_agents = list(session.execute(select(Agent).order_by(Agent.display_name.asc())).scalars())
    if member_ids is not None:
        all_agents = [a for a in all_agents if a.id in member_ids]
    enabled_agents = [a for a in all_agents if a.enabled]
    disabled_agents = [a for a in all_agents if not a.enabled]

    resolved: list[ResolvedMention] = []
    has_all = False
    target_agent_ids: list[str] = []
    seen_agent_ids: set[str] = set()

    for raw in raw_mentions:
        if not raw.quoted and raw.token.lower() in ("all","tagall"):
            has_all = True
            resolved.append(ResolvedMention(mention_text=raw.raw_text, mention_type="all"))
            continue

        # Check exact match across ALL agents first so an enabled prefix cannot hijack
        # an exact match on a disabled agent.
        exact_all = _match_exact(raw.token, all_agents)
        if exact_all:
            enabled_matches = [a for a in exact_all if a.enabled]
            disabled_matches = [a for a in exact_all if not a.enabled]
        else:
            enabled_matches = _match_prefix(raw.token, enabled_agents)
            disabled_matches = _match_prefix(raw.token, disabled_agents)

        if len(enabled_matches) == 1:
            agent = enabled_matches[0]
            resolved.append(
                ResolvedMention(
                    mention_text=raw.raw_text,
                    mention_type="agent",
                    agent_id=agent.id,
                    agent_name=agent.name,
                    agent_display_name=agent.display_name,
                )
            )
            if agent.id not in seen_agent_ids:
                seen_agent_ids.add(agent.id)
                target_agent_ids.append(agent.id)
            continue

        if len(enabled_matches) > 1:
            raise AppError(
                "MENTION_AMBIGUOUS",
                f"Mention '{raw.raw_text}' matches multiple enabled agents. Choose one.",
                409,
                details={
                    "mention_text": raw.raw_text,
                    "token": raw.token,
                    "candidates": [
                        {
                            "id": a.id,
                            "name": a.name,
                            "display_name": a.display_name,
                            "role": a.role,
                        }
                        for a in enabled_matches
                    ],
                },
            )

        if disabled_matches:
            names = ", ".join(a.display_name for a in disabled_matches[:3])
            raise AppError(
                "AGENT_DISABLED",
                f"Mentioned agent ({names}) is disabled and cannot be invoked.",
                409,
                details={"mention_text": raw.raw_text},
            )

        raise AppError(
            "MENTION_NOT_FOUND",
            f"Unknown agent mention '{raw.raw_text}'.",
            422,
            details={"mention_text": raw.raw_text, "token": raw.token},
        )

    if has_all:
        manager = next((a for a in all_agents if a.name == "manager"), None)
        if manager is None or not manager.enabled:
            raise AppError(
                "AGENT_DISABLED",
                "Manager agent is disabled and cannot orchestrate '@all' requests.",
                409,
                details={"mention_text": "@all"},
            )
        routing_mode: Literal[
            "none", "single_agent", "direct_mentions", "manager_orchestrated"
        ] = "manager_orchestrated"
    elif len(target_agent_ids) >= 2:
        routing_mode = "direct_mentions"
    elif len(target_agent_ids) == 1:
        routing_mode = "single_agent"
    else:
        routing_mode = "none"

    return MentionResolution(
        mentions=resolved,
        has_all=has_all,
        target_agent_ids=target_agent_ids,
        routing_mode=routing_mode,
    )
