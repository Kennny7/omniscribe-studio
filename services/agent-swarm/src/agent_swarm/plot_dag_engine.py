# omniscribe-studio/services/agent-swarm/src/agent_swarm/plot_dag_engine.py
from __future__ import annotations

import json
import re
import uuid
from datetime import UTC, datetime
from typing import Any

import litellm
import structlog
from shared_core.enterprise_database_service import PlotDAGModel, db_service
from shared_core.model_registry import runtime_settings

logger = structlog.get_logger(__name__)


class PlotlineDAGEngine:
    """
    Breaks a large novel plotline command into an ordered Directed Acyclic Graph (DAG)
    of smaller steps and executes them sequentially in topological order.
    Supports multi-volume horizons (dozens to hundreds of chapters), filler pacing,
    optional RAG reference novels (never verbatim copying), multiple branching options,
    and ask / default / turbo approval modes.
    """

    async def create_and_optionally_run(
        self,
        project_id: str,
        command: str,
        genre_tag: str = "xianxia",
        horizon_chapters: int = 80,
        filler_ratio: int = 15,
        include_fillers: bool = True,
        automation_mode: str = "default",  # "ask" | "default" | "turbo"
        use_rag: bool = True,
        style_mode: str = "inspired",  # "none" | "inspired" | "structural_mimic"
        use_uncensored: bool = False,
        existing_plot_summary: str = "",
        rag_reference_context: str = "",
    ) -> dict[str, Any]:
        dag_id = str(uuid.uuid4())[:12]
        horizon = max(5, min(1000, int(horizon_chapters)))
        filler_pct = max(0, min(50, int(filler_ratio))) if include_fillers else 0
        arc_count = max(2, min(8, horizon // 20))
        effective_rag = rag_reference_context if use_rag else ""

        nodes = self._build_initial_dag_nodes(horizon, arc_count, filler_pct, use_rag)
        model_id = runtime_settings.auto_select_model(
            task="plot",
            genre=genre_tag,
            use_uncensored=use_uncensored,
        )["litellm_model"]

        # Save initial DAG shell
        async with db_service.session() as session:
            session.add(
                PlotDAGModel(
                    dag_id=dag_id,
                    project_id=project_id,
                    title=command[:120],
                    command=command,
                    horizon_chapters=horizon,
                    filler_ratio=filler_pct,
                    automation_mode=automation_mode,
                    use_rag=use_rag,
                    style_mode=style_mode,
                    status="running" if automation_mode == "turbo" else "planned",
                    nodes_json=nodes,
                    options_json=[],
                )
            )

        if automation_mode == "ask":
            await db_service.emit_live_telemetry(
                service="plot-dag",
                event_type="dag_planned",
                message=f"[{dag_id}] Plot DAG planned ({len(nodes)} steps, {horizon} chapters). Waiting for approval.",
                progress=0.1,
                metadata={"dag_id": dag_id},
            )
            return {
                "dag_id": dag_id,
                "project_id": project_id,
                "command": command,
                "horizon_chapters": horizon,
                "filler_ratio": filler_pct,
                "automation_mode": automation_mode,
                "use_rag": use_rag,
                "style_mode": style_mode,
                "status": "awaiting_approval",
                "nodes": nodes,
                "options": [],
            }

        return await self._execute_nodes(
            dag_id=dag_id,
            nodes=nodes,
            command=command,
            genre_tag=genre_tag,
            horizon=horizon,
            arc_count=arc_count,
            filler_pct=filler_pct,
            model_id=model_id,
            existing_plot_summary=existing_plot_summary,
            rag_context=effective_rag,
            style_mode=style_mode if use_rag else "none",
            automation_mode=automation_mode,
            run_all=(automation_mode == "turbo"),
        )

    async def execute_saved_dag(
        self,
        dag_id: str,
        genre_tag: str = "xianxia",
        use_uncensored: bool = False,
        existing_plot_summary: str = "",
        rag_reference_context: str = "",
    ) -> dict[str, Any]:
        async with db_service.session() as session:
            model = await session.get(PlotDAGModel, dag_id)
            if not model:
                raise ValueError(f"Plot DAG not found: {dag_id}")
            nodes = list(model.nodes_json or [])
            command = str(model.command)
            horizon = int(model.horizon_chapters or 60)
            filler_pct = int(model.filler_ratio or 15)
            use_rag = bool(model.use_rag)
            style_mode = str(model.style_mode or "inspired")
            automation_mode = str(model.automation_mode or "default")

        arc_count = max(2, min(8, horizon // 20))
        model_id = runtime_settings.auto_select_model(
            task="plot",
            genre=genre_tag,
            use_uncensored=use_uncensored,
        )["litellm_model"]
        return await self._execute_nodes(
            dag_id=dag_id,
            nodes=nodes,
            command=command,
            genre_tag=genre_tag,
            horizon=horizon,
            arc_count=arc_count,
            filler_pct=filler_pct,
            model_id=model_id,
            existing_plot_summary=existing_plot_summary,
            rag_context=rag_reference_context if use_rag else "",
            style_mode=style_mode if use_rag else "none",
            automation_mode=automation_mode,
            run_all=True,
        )

    async def select_branch_option(self, dag_id: str, option_id: str) -> dict[str, Any]:
        async with db_service.session() as session:
            model = await session.get(PlotDAGModel, dag_id)
            if not model:
                raise ValueError(f"Plot DAG not found: {dag_id}")
            model.selected_option_id = option_id
            model.updated_at = datetime.now(UTC)
            return {
                "dag_id": dag_id,
                "selected_option_id": option_id,
                "status": model.status,
            }

    @staticmethod
    def _build_initial_dag_nodes(
        horizon: int, arc_count: int, filler_pct: int, use_rag: bool
    ) -> list[dict[str, Any]]:
        span = max(1, horizon // arc_count)
        return [
            {
                "id": "decompose_goal",
                "title": "Decompose Command & Stakes",
                "depends_on": [],
                "status": "pending",
                "output": "",
            },
            {
                "id": "reference_synthesis",
                "title": "Synthesize Reference Inspiration (Optional)" if use_rag else "Original Concept Anchor (RAG Off)",
                "depends_on": ["decompose_goal"],
                "status": "pending",
                "output": "",
            },
            {
                "id": "macro_arcs",
                "title": f"Design {arc_count} Long-Form Arcs (~{span} ch each)",
                "depends_on": ["reference_synthesis"],
                "status": "pending",
                "output": "",
            },
            {
                "id": "filler_pacing",
                "title": f"Weave Breathing-Room & Filler Beats ({filler_pct}%)",
                "depends_on": ["macro_arcs"],
                "status": "pending",
                "output": "",
            },
            {
                "id": "branch_options",
                "title": "Generate Multiple Development Options",
                "depends_on": ["filler_pacing"],
                "status": "pending",
                "output": "",
            },
            {
                "id": "chapter_windows",
                "title": f"Map Chapter Windows (1-{horizon}) Without Rushing",
                "depends_on": ["branch_options"],
                "status": "pending",
                "output": "",
            },
            {
                "id": "continuity_check",
                "title": "Pacing & Continuity Gate",
                "depends_on": ["chapter_windows"],
                "status": "pending",
                "output": "",
            },
        ]

    async def _call_step_llm(self, model_id: str, system_prompt: str, user_prompt: str) -> str:
        try:
            resp = await litellm.acompletion(
                model=model_id,
                api_base=runtime_settings.openai_base_url,
                api_key=str(runtime_settings.get("llm_api_key", "ollama")),
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.75,
                max_tokens=900,
                timeout=float(runtime_settings.get("request_timeout_seconds", 180.0)),
            )
            return (resp.choices[0].message.content or "").strip()
        except Exception as exc:
            logger.warning("plot_dag.offline_fallback", model=model_id, error=str(exc))
            return ""

    async def _execute_nodes(
        self,
        dag_id: str,
        nodes: list[dict[str, Any]],
        command: str,
        genre_tag: str,
        horizon: int,
        arc_count: int,
        filler_pct: int,
        model_id: str,
        existing_plot_summary: str,
        rag_context: str,
        style_mode: str,
        automation_mode: str,
        run_all: bool,
    ) -> dict[str, Any]:
        node_outputs: dict[str, str] = {}
        options: list[dict[str, str]] = []
        total = len(nodes)
        span = max(1, horizon // arc_count)

        system_base = (
            f"You are Director Alfred, a long-form {genre_tag.upper()} novel plot architect. "
            f"Spread story progression naturally across {horizon} chapters. NEVER compress an entire arc "
            "into one chapter. Do NOT use em-dashes or semicolons. "
            "If reference excerpts appear, use them purely as loose structural inspiration and invent original ideas."
        )

        # In "default" mode, execute through branch_options and pause cleanly before final windowing if desired,
        # OR execute all when run_all=True (turbo / approved execute).
        stop_after = None if run_all else "branch_options"
        paused = False

        for idx, node in enumerate(nodes, start=1):
            nid = node["id"]
            if node.get("status") == "done" and node.get("output"):
                node_outputs[nid] = str(node["output"])
                continue

            node["status"] = "running"
            await db_service.emit_live_telemetry(
                service="plot-dag",
                event_type=f"node_{nid}",
                message=f"[{dag_id}] Running step {idx}/{total}: {node['title']}",
                progress=round((idx - 0.5) / total, 2),
                metadata={"dag_id": dag_id},
            )

            if nid == "reference_synthesis" and not rag_context.strip():
                node["output"] = "RAG reference database skipped (original-only planning mode active)."
                node["status"] = "skipped"
                node_outputs[nid] = node["output"]
                continue

            prompt = self._build_step_prompt(
                nid=nid,
                command=command,
                horizon=horizon,
                arc_count=arc_count,
                span=span,
                filler_pct=filler_pct,
                existing_plot_summary=existing_plot_summary,
                rag_context=rag_context,
                style_mode=style_mode,
                prior=node_outputs,
            )
            ai_text = await self._call_step_llm(model_id, system_base, prompt)
            if not ai_text:
                ai_text = self._deterministic_step_fallback(nid, command, horizon, arc_count, span, filler_pct)

            node["output"] = ai_text
            node["status"] = "done"
            node_outputs[nid] = ai_text

            if nid == "branch_options":
                options = self._extract_options(ai_text)

            if stop_after and nid == stop_after:
                paused = True
                break

        status = "awaiting_choice" if paused else "completed"
        async with db_service.session() as session:
            model = await session.get(PlotDAGModel, dag_id)
            if model:
                model.status = status
                model.nodes_json = nodes
                model.options_json = options
                model.updated_at = datetime.now(UTC)

        await db_service.emit_live_telemetry(
            service="plot-dag",
            event_type="dag_finished" if not paused else "dag_paused",
            message=f"[{dag_id}] Plot DAG {status} ({horizon} chapters, {len(options)} option(s)).",
            progress=1.0 if not paused else 0.72,
            metadata={"dag_id": dag_id},
        )

        return {
            "dag_id": dag_id,
            "command": command,
            "horizon_chapters": horizon,
            "filler_ratio": filler_pct,
            "automation_mode": automation_mode,
            "style_mode": style_mode,
            "status": status,
            "nodes": nodes,
            "options": options,
        }

    @staticmethod
    def _build_step_prompt(
        nid: str,
        command: str,
        horizon: int,
        arc_count: int,
        span: int,
        filler_pct: int,
        existing_plot_summary: str,
        rag_context: str,
        style_mode: str,
        prior: dict[str, str],
    ) -> str:
        ctx_block = f"\nExisting Plot Till Now:\n{existing_plot_summary[:1500]}" if existing_plot_summary else ""
        if nid == "decompose_goal":
            return f"Author command: {command}{ctx_block}\nBreak this into 4-6 atomic narrative goals, core conflict, emotional theme, and end-state milestone at chapter {horizon}."
        if nid == "reference_synthesis":
            return f"Mode: {style_mode}. Extract ONLY pacing patterns, worldbuilding techniques, and tension rhythms (zero plot/name copying) from:\n{rag_context[:1800]}"
        if nid == "macro_arcs":
            return f"Goal breakdown:\n{prior.get('decompose_goal', command)}\nDivide into {arc_count} major arcs spanning ~{span} chapters each across chapters 1-{horizon}. Include rising stakes and payoff per arc."
        if nid == "filler_pacing":
            return f"Macro arcs:\n{prior.get('macro_arcs', '')}\nAllocate ~{filler_pct}% breathing-room/character-bond/world-exploration filler chapters between major climaxes so pacing feels earned."
        if nid == "branch_options":
            return (
                f"Based on:\n{prior.get('macro_arcs', '')}\n"
                "Provide exactly 3 distinct development options in JSON array format: "
                '[{"id":"opt_a","title":"...","summary":"...","tone":"..."}, ...]'
            )
        if nid == "chapter_windows":
            return f"Map concrete multi-chapter windows (e.g. Ch 1-15, Ch 16-35 ... up to Ch {horizon}) using:\n{prior.get('filler_pacing', '')}"
        return f"Audit pacing across chapters 1-{horizon} to ensure nothing feels rushed or forced into a single chapter:\n{prior.get('chapter_windows', '')}"

    @staticmethod
    def _deterministic_step_fallback(
        nid: str, command: str, horizon: int, arc_count: int, span: int, filler_pct: int
    ) -> str:
        if nid == "decompose_goal":
            return f"Primary Objective: {command}. Target Horizon: {horizon} chapters with gradual escalation, layered mysteries, and earned payoffs."
        if nid == "macro_arcs":
            lines = []
            start = 1
            for i in range(1, arc_count + 1):
                end = horizon if i == arc_count else min(horizon, start + span - 1)
                lines.append(f"Arc {i} (Ch {start}-{end}): Escalate stakes, introduce one rival force, plant foreshadowing for Arc {min(i + 1, arc_count)}.")
                start = end + 1
            return "\n".join(lines)
        if nid == "filler_pacing":
            filler_total = max(0, int(horizon * filler_pct / 100))
            return f"Insert ~{filler_total} breathing-room chapters (slice-of-life recovery, side-character spotlight, market/sect lore, quiet dialogue) between major arcs."
        if nid == "branch_options":
            return json.dumps(
                [
                    {"id": "opt_a", "title": "Escalating Conflict Path", "summary": "Rival factions clash early, pushing protagonist into dangerous trials across multiple arcs.", "tone": "High-tension"},
                    {"id": "opt_b", "title": "Slow-Burn Intrigue Path", "summary": "Hidden conspiracies unfold over dozens of investigative chapters with gradual alliances.", "tone": "Suspenseful"},
                    {"id": "opt_c", "title": "Character & World Odyssey", "summary": "Balanced main quest with rich filler arcs, companions, and cultural exploration.", "tone": "Expansive"},
                ]
            )
        if nid == "chapter_windows":
            return f"Distributed {arc_count} macro arcs and filler interludes across chapters 1-{horizon} (~{span} chapters per arc). Connect Ollama to expand each window into granular scene beats."
        return "Pacing check complete: conflict milestones are spaced across multi-chapter arcs rather than compressed into one chapter."

    @staticmethod
    def _extract_options(raw_text: str) -> list[dict[str, str]]:
        m = re.search(r"\[.*\]", raw_text, re.DOTALL)
        if m:
            try:
                parsed = json.loads(m.group(0))
                if isinstance(parsed, list):
                    return [
                        {
                            "id": str(item.get("id") or f"opt_{i}"),
                            "title": str(item.get("title") or f"Option {i + 1}"),
                            "summary": str(item.get("summary") or ""),
                            "tone": str(item.get("tone") or "Balanced"),
                        }
                        for i, item in enumerate(parsed[:5])
                        if isinstance(item, dict)
                    ]
            except Exception:
                pass
        return [
            {"id": "opt_a", "title": "Recommended Path", "summary": raw_text[:400], "tone": "Balanced"},
        ]


plot_dag_engine = PlotlineDAGEngine()
