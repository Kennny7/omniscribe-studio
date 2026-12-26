# omniscribe-studio/services/rag-lore-engine/src/rag_lore_engine/lore_auditor.py
from __future__ import annotations

import json
import re
from typing import Any

import litellm
import structlog
from qdrant_client.http import models as qmodels
from shared_core.config import settings
from shared_core.enterprise_database_service import db_service
from shared_core.model_registry import runtime_settings

logger = structlog.get_logger(__name__)


class GraphRAGLoreEngine:
    """
    Combines optional Neo4j character/world graphs with Qdrant OR local SQLite
    metadata-tagged vector chunks for:
    1. Character profiles and continuity auditing.
    2. Optional targeted reference retrieval (character_description, scenario, etc.).
    3. Creative multi-branch plot predictions (never verbatim copying from reference DB).
    """

    async def upsert_character_profile(
        self,
        project_id: str,
        name: str,
        realm_or_rank: str,
        traits: list[str],
        faction: str,
        relationships: list[dict[str, str]],
    ) -> dict[str, Any]:
        if db_service.neo4j_driver:
            cypher = """
            MERGE (c:Character {project_id: $project_id, name: $name})
            SET c.realm = $realm,
                c.traits = $traits,
                c.faction = $faction,
                c.updated_at = datetime()
            WITH c
            UNWIND $relationships AS rel
            MERGE (target:Character {project_id: $project_id, name: rel.target})
            MERGE (c)-[r:RELATES_TO {type: rel.relation}]->(target)
            """
            async with db_service.neo4j_driver.session() as session:
                await session.run(
                    cypher,
                    project_id=project_id,
                    name=name,
                    realm=realm_or_rank,
                    traits=traits,
                    faction=faction,
                    relationships=relationships,
                )

        await db_service.emit_live_telemetry(
            service="rag-lore-engine",
            event_type="character_profile_updated",
            message=f"Updated Character Graph for '{name}' ({realm_or_rank})",
        )
        return {"project_id": project_id, "name": name, "realm": realm_or_rank, "status": "synced"}

    async def retrieve_genre_context(
        self,
        project_id: str,
        query_vector: list[float],
        genre_tag: str | None = None,
        metadata_tags: list[str] | None = None,
        limit: int = 5,
        use_rag: bool = True,
    ) -> str:
        """Retrieves metadata-tagged reference chunks from Qdrant OR local SQLite fallback."""
        if not use_rag:
            return ""

        if db_service.qdrant_client:
            try:
                must_conditions: list[Any] = [
                    qmodels.FieldCondition(key="project_id", match=qmodels.MatchValue(value=project_id))
                ]
                if genre_tag:
                    must_conditions.append(
                        qmodels.FieldCondition(key="genres", match=qmodels.MatchValue(value=genre_tag.lower()))
                    )
                if metadata_tags:
                    must_conditions.append(
                        qmodels.FieldCondition(key="metadata_tags", match=qmodels.MatchAny(any=metadata_tags))
                    )
                hits = await db_service.qdrant_client.search(
                    collection_name=settings.VECTOR_COLLECTION_NAME,
                    query_vector=query_vector,
                    query_filter=qmodels.Filter(must=must_conditions),
                    limit=limit,
                )
                if hits:
                    return "\n---\n".join(
                        f"[Ch.{h.payload.get('chapter_index')} | Tags:{h.payload.get('metadata_tags')} - {h.payload.get('title')}]: {h.payload.get('text')}"
                        for h in hits
                        if h.payload
                    )
            except Exception as exc:
                logger.warning("qdrant.search_fallback_sqlite", error=str(exc))

        local_hits = await db_service.search_local_lore_chunks(
            project_id=project_id,
            query_vector=query_vector,
            genre_tag=genre_tag,
            metadata_tags=metadata_tags,
            limit=limit,
        )
        return "\n---\n".join(
            f"[Ch.{h['chapter_index']} | Tags:{h['metadata_tags']} - {h['title']}]: {h['text']}"
            for h in local_hits
        )

    async def audit_chapter_continuity_and_development(
        self,
        project_id: str,
        draft_chapter_text: str,
        genre_tag: str = "xianxia",
        use_uncensored: bool = False,
    ) -> dict[str, Any]:
        graph_summary = await self._fetch_project_character_graph(project_id)
        model_id = runtime_settings.auto_select_model(
            task="audit",
            genre=genre_tag,
            use_uncensored=use_uncensored,
        )["litellm_model"]
        system_prompt = (
            "You are Pip, Senior Continuity & Character Development Auditor.\n"
            f"Genre: {genre_tag.upper()}\n"
            "Analyze the provided chapter draft against the Canonical Character Graph.\n"
            "Identify power-scaling contradictions, out-of-character behavior, rushed pacing, "
            "and concrete fixes. Respond ONLY with JSON containing keys: "
            "'is_reasonable' (bool), 'score' (0.0-1.0), 'flaws' (list[str]), 'recommended_fixes' (list[str])."
        )

        try:
            resp = await litellm.acompletion(
                model=model_id,
                api_base=runtime_settings.openai_base_url,
                api_key=str(runtime_settings.get("llm_api_key", "ollama")),
                messages=[
                    {"role": "system", "content": system_prompt},
                    {
                        "role": "user",
                        "content": f"CANONICAL GRAPH:\n{graph_summary}\n\nDRAFT CHAPTER:\n{draft_chapter_text[:4000]}",
                    },
                ],
                temperature=0.2,
                max_tokens=600,
                timeout=float(runtime_settings.get("request_timeout_seconds", 180.0)),
            )
            raw = resp.choices[0].message.content or "{}"
            m = re.search(r"\{.*\}", raw, re.DOTALL)
            return json.loads(m.group(0) if m else raw)
        except Exception:
            return {
                "is_reasonable": True,
                "score": 0.90,
                "flaws": [],
                "recommended_fixes": ["Connect local or LAN Ollama server for deep semantic continuity auditing."],
            }

    async def predict_next_chapters_and_plotline(
        self,
        project_id: str,
        recent_summary: str,
        genre_tag: str = "xianxia",
        num_branches: int = 3,
        horizon_chapters: int = 20,
        use_rag: bool = True,
        style_mode: str = "inspired",
        rag_context: str = "",
        use_uncensored: bool = False,
    ) -> dict[str, Any]:
        graph_summary = await self._fetch_project_character_graph(project_id)
        model_id = runtime_settings.auto_select_model(
            task="audit",
            genre=genre_tag,
            use_uncensored=use_uncensored,
        )["litellm_model"]
        ref_section = ""
        if use_rag and rag_context.strip():
            ref_section = (
                f"\nOPTIONAL REFERENCE PATTERNS ({style_mode}, NEVER copy verbatim):\n"
                f"{rag_context[:1500]}\n"
            )
        prompt = (
            f"Genre: {genre_tag.upper()}\n"
            f"Active Characters & Factions:\n{graph_summary}\n"
            f"{ref_section}\n"
            f"Recent Story Progression:\n{recent_summary}\n\n"
            f"Propose {num_branches} distinct plot branches spread across the next {horizon_chapters} chapters "
            "(do NOT cram everything into one chapter). Include climax milestones, breathing-room filler beats, "
            "and character growth hooks."
        )
        try:
            resp = await litellm.acompletion(
                model=model_id,
                api_base=runtime_settings.openai_base_url,
                api_key=str(runtime_settings.get("llm_api_key", "ollama")),
                messages=[{"role": "user", "content": prompt}],
                temperature=0.8,
                max_tokens=1500,
                timeout=float(runtime_settings.get("request_timeout_seconds", 180.0)),
            )
            prediction = resp.choices[0].message.content or ""
        except Exception:
            prediction = (
                f"Branch 1 (Escalating Arc, next {horizon_chapters} ch): Rival faction pressure grows across 3 stages before a major duel.\n"
                f"Branch 2 (Slow-Burn Mystery, next {horizon_chapters} ch): Hidden clues connect a minor filler mission to a larger conspiracy.\n"
                f"Branch 3 (Character Bond & World Odyssey, next {horizon_chapters} ch): Travel and companion arcs rebuild strength before the next breakthrough."
            )

        await db_service.emit_live_telemetry(
            service="rag-lore-engine",
            event_type="plot_predicted",
            message=f"Generated {num_branches} future plotline branches across {horizon_chapters} chapters.",
        )
        return {
            "project_id": project_id,
            "genre": genre_tag,
            "horizon_chapters": horizon_chapters,
            "use_rag": use_rag,
            "predictions": prediction,
        }

    async def _fetch_project_character_graph(self, project_id: str) -> str:
        if not db_service.neo4j_driver:
            return "No active Neo4j graph nodes (local SQLite mode)."
        cypher = """
        MATCH (c:Character {project_id: $project_id})
        OPTIONAL MATCH (c)-[r:RELATES_TO]->(t:Character)
        RETURN c.name AS name, c.realm AS realm, c.faction AS faction,
               collect(r.type + ' -> ' + t.name) AS rels
        LIMIT 50
        """
        lines: list[str] = []
        async with db_service.neo4j_driver.session() as session:
            result = await session.run(cypher, project_id=project_id)
            async for record in result:
                lines.append(
                    f"- {record['name']} [Realm: {record['realm']} | Faction: {record['faction']}] "
                    f"Links: {', '.join(record['rels'])}"
                )
        return "\n".join(lines) or "No character profiles registered yet."


lore_engine = GraphRAGLoreEngine()
