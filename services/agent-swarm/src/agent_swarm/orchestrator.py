# omniscribe-studio/services/agent-swarm/src/agent_swarm/orchestrator.py
from __future__ import annotations

import asyncio
import re
import uuid
from datetime import UTC, datetime
from typing import Any

import litellm
import structlog
from shared_core.enterprise_database_service import AgentTraitModel, db_service
from shared_core.model_registry import runtime_settings

from agent_swarm.dynamic_prompt_builder import DynamicPromptBuilder
from agent_swarm.feedback_engine import feedback_engine
from agent_swarm.topic_router import topic_router
from agent_swarm.trait_engine import trait_engine

logger = structlog.get_logger(__name__)

MENTION_REGEX = re.compile(r"@([a-zA-Z0-9_]+)")


def style_synthesis_directive(style_mode: str) -> str:
    if style_mode == "none":
        return ""
    if style_mode == "structural_mimic":
        return (
            "\nSTYLE GUIDANCE (STRUCTURAL, ORIGINAL ONLY): Study sentence cadence, pacing, "
            "and sensory rhythm in the reference excerpts, but write 100% original prose, "
            "characters, dialogue, and plot details. Never copy sentences verbatim."
        )
    return (
        "\nSTYLE GUIDANCE (CREATIVE INSPIRATION ONLY): Draw loose atmospheric inspiration "
        "from reference excerpts when helpful, think independently, and invent original "
        "scenes and phrasing. Never copy or paraphrase reference passages directly."
    )


class SwarmOrchestrator:
    """
    Non-blocking parallel multi-agent message bus supporting zero-Docker local streaming,
    targeted censored/uncensored models, optional RAG reference lore, and RL Trait DNA.
    """

    def __init__(self) -> None:
        self._background_tasks: set[asyncio.Task[Any]] = set()

    async def submit_user_message(
        self,
        session_id: str,
        user_message: str,
        explicit_genre: str = "xianxia",
        lore_context: str = "",
        use_rag: bool = True,
        style_mode: str = "inspired",
        use_uncensored: bool = False,
    ) -> dict[str, Any]:
        if user_message.strip().startswith("/rate"):
            return await self._handle_explicit_rating_command(session_id, user_message)

        task_id = str(uuid.uuid4())
        primary_agent, cc_agents = await topic_router.route_query(user_message, explicit_genre)
        if use_uncensored:
            nyx = await trait_engine.get_agent_dna("nyx_unfiltered")
            if primary_agent.agent_id != "nyx_unfiltered":
                cc_agents = [a for a in cc_agents if a.agent_id != "nyx_unfiltered"]
                primary_agent = nyx

        task = asyncio.create_task(
            self._execute_parallel_agent_turn(
                task_id=task_id,
                session_id=session_id,
                user_message=user_message,
                primary_agent=primary_agent,
                cc_agents=cc_agents,
                genre_tag=explicit_genre,
                lore_context=lore_context if use_rag else "",
                style_mode=style_mode if use_rag else "none",
                use_uncensored=use_uncensored,
            )
        )
        self._background_tasks.add(task)
        task.add_done_callback(self._background_tasks.discard)

        return {
            "task_id": task_id,
            "status": "dispatched_non_blocking",
            "primary_agent": primary_agent.agent_id,
            "cc_agents": [a.agent_id for a in cc_agents],
            "use_rag": use_rag,
            "style_mode": style_mode,
            "timestamp": datetime.now(UTC).isoformat(),
        }

    async def _handle_explicit_rating_command(
        self, session_id: str, command_text: str
    ) -> dict[str, Any]:
        parts = command_text.strip().split(maxsplit=3)
        rating = parts[1] if len(parts) > 1 else "good"
        target_agent = parts[2] if len(parts) > 2 else "grandmaster_lin"
        comment = parts[3] if len(parts) > 3 else ""

        updated_traits = await feedback_engine.process_explicit_feedback(
            agent_id=target_agent, rating=rating, user_comment=comment
        )
        await self._broadcast_chat_event(
            session_id=session_id,
            sender_id="system_rl_engine",
            sender_name="Trait DNA Engine",
            content=f"Calibrated `{target_agent}` DNA via explicit `{rating}` feedback.",
            metadata={"updated_traits": updated_traits},
        )
        return {"status": "rating_applied", "agent_id": target_agent, "traits": updated_traits}

    async def _execute_parallel_agent_turn(
        self,
        task_id: str,
        session_id: str,
        user_message: str,
        primary_agent: AgentTraitModel,
        cc_agents: list[AgentTraitModel],
        genre_tag: str,
        lore_context: str,
        style_mode: str,
        use_uncensored: bool,
    ) -> None:
        await db_service.emit_live_telemetry(
            service="agent-swarm",
            event_type="agent_turn_start",
            message=f"{primary_agent.agent_name} is drafting response (CC: {[a.agent_id for a in cc_agents]})",
            progress=0.15,
            metadata={"task_id": task_id},
        )

        primary_reply = await self._call_agent_llm(
            agent=primary_agent,
            user_prompt=(
                f"{user_message}\n\n"
                "If combat choreography, dialogue polish, or continuity checks help, "
                "tag a peer at the end using @kael_blades, @lyra_voice, @nyx_unfiltered, or @pip_continuity."
            ),
            genre_tag=genre_tag,
            lore_context=lore_context,
            style_mode=style_mode,
            force_uncensored=use_uncensored,
        )

        await self._broadcast_chat_event(
            session_id=session_id,
            sender_id=primary_agent.agent_id,
            sender_name=primary_agent.agent_name,
            content=primary_reply,
            metadata={"task_id": task_id, "role": "primary"},
        )

        mentioned_ids = set(MENTION_REGEX.findall(primary_reply))
        collaborator_map: dict[str, AgentTraitModel] = {a.agent_id: a for a in cc_agents}
        for m_id in mentioned_ids:
            if m_id not in collaborator_map and m_id != primary_agent.agent_id:
                try:
                    collaborator_map[m_id] = await trait_engine.get_agent_dna(m_id)
                except Exception:
                    continue

        if collaborator_map:
            await asyncio.gather(
                *(
                    self._run_collaborator_followup(
                        task_id=task_id,
                        session_id=session_id,
                        collaborator=collab_agent,
                        primary_agent=primary_agent,
                        original_user_message=user_message,
                        primary_draft=primary_reply,
                        genre_tag=genre_tag,
                        lore_context=lore_context,
                        style_mode=style_mode,
                        force_uncensored=use_uncensored,
                    )
                    for collab_agent in collaborator_map.values()
                ),
                return_exceptions=True,
            )

        await db_service.emit_live_telemetry(
            service="agent-swarm",
            event_type="agent_turn_complete",
            message=f"Task {task_id[:8]} completed by council.",
            progress=1.0,
        )

    async def _run_collaborator_followup(
        self,
        task_id: str,
        session_id: str,
        collaborator: AgentTraitModel,
        primary_agent: AgentTraitModel,
        original_user_message: str,
        primary_draft: str,
        genre_tag: str,
        lore_context: str,
        style_mode: str,
        force_uncensored: bool,
    ) -> None:
        collab_prompt = (
            f"Original Author Request: {original_user_message}\n\n"
            f"Draft from @{primary_agent.agent_id}:\n{primary_draft}\n\n"
            f"As {collaborator.agent_name}, contribute your specialized refinement, critique, "
            f"or alternate option. Tag @{primary_agent.agent_id}."
        )
        reply = await self._call_agent_llm(
            agent=collaborator,
            user_prompt=collab_prompt,
            genre_tag=genre_tag,
            lore_context=lore_context,
            style_mode=style_mode,
            force_uncensored=force_uncensored,
        )

        await self._broadcast_chat_event(
            session_id=session_id,
            sender_id=collaborator.agent_id,
            sender_name=collaborator.agent_name,
            content=reply,
            metadata={
                "task_id": task_id,
                "role": "collaborator",
                "replying_to": primary_agent.agent_id,
            },
        )

        if collaborator.role_category in {"supervisor", "orchestrator"}:
            await feedback_engine.process_inter_agent_review(
                reviewer_agent_id=collaborator.agent_id,
                target_agent_id=primary_agent.agent_id,
                continuity_score=0.88,
                style_score=0.85,
                review_notes=f"Automated peer check on task {task_id[:8]}",
            )

    async def _call_agent_llm(
        self,
        agent: AgentTraitModel,
        user_prompt: str,
        genre_tag: str,
        lore_context: str,
        style_mode: str,
        force_uncensored: bool,
    ) -> str:
        picked = runtime_settings.auto_select_model(
            task="plot" if agent.role_category == "orchestrator" else ("audit" if agent.role_category == "supervisor" else "prose"),
            genre=genre_tag,
            use_uncensored=(force_uncensored or agent.role_category == "uncensored_specialist"),
        )
        model_id = picked["litellm_model"]
        system_prompt = DynamicPromptBuilder.build_system_prompt(
            agent=agent, genre_tag=genre_tag, lore_context=lore_context
        ) + style_synthesis_directive(style_mode)

        try:
            response = await litellm.acompletion(
                model=model_id,
                api_base=runtime_settings.openai_base_url,
                api_key=str(runtime_settings.get("llm_api_key", "ollama")),
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.8,
                max_tokens=1600,
                timeout=float(runtime_settings.get("request_timeout_seconds", 180.0)),
            )
            return response.choices[0].message.content or ""
        except Exception as exc:
            logger.warning("llm.offline_notice", agent=agent.agent_id, model=model_id, error=str(exc))
            return (
                f"[{agent.agent_name} — Model Offline ({model_id.removeprefix('openai/')})]: "
                f"Could not reach Ollama at {runtime_settings.ollama_url}. "
                "Open Home & Setup or Models & Connections to connect your local Ollama or custom API endpoint."
            )

    async def _broadcast_chat_event(
        self,
        session_id: str,
        sender_id: str,
        sender_name: str,
        content: str,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        event = {
            "session_id": session_id,
            "sender_id": sender_id,
            "sender_name": sender_name,
            "content": content,
            "timestamp": datetime.now(UTC).isoformat(),
            "metadata": metadata or {},
        }
        await db_service.publish_event("omniscribe:chat_stream", event)


swarm_orchestrator = SwarmOrchestrator()
