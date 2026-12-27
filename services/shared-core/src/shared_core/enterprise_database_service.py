# omniscribe-studio/services/shared-core/src/shared_core/enterprise_database_service.py
from __future__ import annotations

import asyncio
import json
import math
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any

import redis.asyncio as aioredis
import structlog
from neo4j import AsyncDriver, AsyncGraphDatabase
from qdrant_client import AsyncQdrantClient
from qdrant_client.http import models as qmodels
from shared_core.config import settings
from sqlalchemy import JSON, Boolean, Column, DateTime, Integer, String, Text, select, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

logger = structlog.get_logger(__name__)


class Base(DeclarativeBase):
    pass


# ---------------------------------------------------------------------------
# Relational Models (PostgreSQL & SQLite Fallback Compatible)
# ---------------------------------------------------------------------------
class AgentTraitModel(Base):
    __tablename__ = "agent_traits"

    agent_id = Column(String(64), primary_key=True, index=True)
    agent_name = Column(String(128), nullable=False)
    role_category = Column(String(64), nullable=False)
    model_identifier = Column(String(128), nullable=False)
    traits_json = Column(JSON, nullable=False)       # Current 15 float values
    bounds_json = Column(JSON, nullable=False)       # {trait: {"floor": float, "ceiling": float}}
    topic_affinities = Column(JSON, nullable=False)  # {topic_tag: float}
    updated_at = Column(DateTime, default=lambda: datetime.now(UTC))


class TraitEvolutionLogModel(Base):
    __tablename__ = "trait_evolution_log"

    log_id = Column(Integer, primary_key=True, autoincrement=True)
    agent_id = Column(String(64), nullable=False, index=True)
    previous_traits = Column(JSON, nullable=False)
    new_traits = Column(JSON, nullable=False)
    delta_applied = Column(JSON, nullable=False)
    trigger_channel = Column(String(32), nullable=False)  # explicit | implicit | inter_agent
    reason = Column(Text, nullable=True)
    timestamp = Column(DateTime, default=lambda: datetime.now(UTC))


class ParagraphVersionModel(Base):
    __tablename__ = "chapter_paragraph_versions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    project_id = Column(String(64), nullable=False, index=True)
    chapter_id = Column(String(128), nullable=False, index=True)
    paragraph_index = Column(Integer, nullable=False)
    version_number = Column(Integer, nullable=False)
    raw_content = Column(Text, nullable=False)
    styled_content = Column(Text, nullable=False)
    author_agent_id = Column(String(64), nullable=False)
    operation_type = Column(String(64), nullable=False)  # translate | polish | uncensored_rewrite
    created_at = Column(DateTime, default=lambda: datetime.now(UTC))


class IngestedNovelModel(Base):
    __tablename__ = "ingested_novels"

    novel_id = Column(String(128), primary_key=True, index=True)
    project_id = Column(String(64), nullable=False, index=True)
    title = Column(String(256), nullable=False)
    source_url = Column(String(1024), nullable=True)
    source_domain = Column(String(128), nullable=True)
    source_type = Column(String(32), nullable=False, default="web")  # web | file | paste
    is_raw = Column(Boolean, default=False)
    total_chapters = Column(Integer, default=0)
    genres_json = Column(JSON, default=list)
    last_crawled_at = Column(DateTime, default=lambda: datetime.now(UTC))


class IngestedChapterModel(Base):
    __tablename__ = "ingested_chapters"

    id = Column(Integer, primary_key=True, autoincrement=True)
    novel_id = Column(String(128), nullable=False, index=True)
    project_id = Column(String(64), nullable=False, index=True)
    chapter_index = Column(Integer, nullable=False)
    chapter_url = Column(String(1024), nullable=True, index=True)
    title = Column(String(512), nullable=False)
    content_hash = Column(String(64), nullable=False, index=True)
    raw_text = Column(Text, nullable=False)
    translated_text = Column(Text, nullable=True)
    is_translated = Column(Boolean, default=False)
    metadata_tags_json = Column(JSON, default=list)
    genres_json = Column(JSON, default=list)
    word_count = Column(Integer, default=0)
    created_at = Column(DateTime, default=lambda: datetime.now(UTC))


class CrawlJobModel(Base):
    __tablename__ = "crawl_jobs"

    job_id = Column(String(64), primary_key=True, index=True)
    project_id = Column(String(64), nullable=False, index=True)
    novel_id = Column(String(128), nullable=True)
    url = Column(String(1024), nullable=False)
    status = Column(String(32), nullable=False, default="pending")  # pending | running | completed | failed
    dag_plan_json = Column(JSON, default=list)
    trials_used = Column(Integer, default=0)
    new_chapters = Column(Integer, default=0)
    skipped_duplicates = Column(Integer, default=0)
    failed_chapters = Column(Integer, default=0)
    failure_reason = Column(Text, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(UTC))
    updated_at = Column(DateTime, default=lambda: datetime.now(UTC))


class LoreChunkModel(Base):
    """Local SQLite/Postgres vector store fallback so optional RAG works without Docker/Qdrant."""

    __tablename__ = "lore_chunks"

    chunk_id = Column(String(128), primary_key=True, index=True)
    project_id = Column(String(64), nullable=False, index=True)
    novel_id = Column(String(128), nullable=False, index=True)
    chapter_index = Column(Integer, nullable=False)
    title = Column(String(512), nullable=False)
    text_content = Column(Text, nullable=False)
    genres_json = Column(JSON, default=list)
    metadata_tags_json = Column(JSON, default=list)
    embedding_json = Column(JSON, default=list)
    created_at = Column(DateTime, default=lambda: datetime.now(UTC))


class PlotDAGModel(Base):
    __tablename__ = "plot_dags"

    dag_id = Column(String(64), primary_key=True, index=True)
    project_id = Column(String(64), nullable=False, index=True)
    title = Column(String(256), nullable=False)
    command = Column(Text, nullable=False)
    horizon_chapters = Column(Integer, default=60)
    filler_ratio = Column(Integer, default=15)  # percentage 0-50
    automation_mode = Column(String(16), default="default")  # ask | default | turbo
    use_rag = Column(Boolean, default=True)
    style_mode = Column(String(32), default="inspired")  # none | inspired | structural_mimic
    status = Column(String(32), default="planned")
    nodes_json = Column(JSON, default=list)
    options_json = Column(JSON, default=list)
    selected_option_id = Column(String(64), nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(UTC))
    updated_at = Column(DateTime, default=lambda: datetime.now(UTC))


class RagFeedLogModel(Base):
    """Tracks every novel/file/paste/restore event fed into the RAG & reference store."""

    __tablename__ = "rag_feed_logs"

    log_id = Column(String(64), primary_key=True, index=True)
    project_id = Column(String(64), nullable=False, index=True)
    novel_id = Column(String(128), nullable=True, index=True)
    source_type = Column(String(32), nullable=False)  # web | file | paste | restore
    source_ref = Column(String(1024), nullable=True)
    title = Column(String(512), nullable=False)
    items_added = Column(Integer, default=0)
    duplicates_skipped = Column(Integer, default=0)
    chunks_indexed = Column(Integer, default=0)
    genres_json = Column(JSON, default=list)
    metadata_tags_json = Column(JSON, default=list)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(UTC))


# ---------------------------------------------------------------------------
# In-Memory Local Event Hub (Zero-Docker Live Streaming Fallback)
# ---------------------------------------------------------------------------
class LocalEventBus:
    def __init__(self) -> None:
        self._subscribers: set[asyncio.Queue[dict[str, Any]]] = set()

    def subscribe(self) -> asyncio.Queue[dict[str, Any]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=256)
        self._subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue[dict[str, Any]]) -> None:
        self._subscribers.discard(q)

    async def publish(self, channel: str, payload_json: str) -> None:
        event = {"channel": channel, "payload": payload_json}
        dead: list[asyncio.Queue[dict[str, Any]]] = []
        for q in self._subscribers:
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                dead.append(q)
        for q in dead:
            self._subscribers.discard(q)


def cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


# ---------------------------------------------------------------------------
# Enterprise Multi-Engine Database Service
# ---------------------------------------------------------------------------
class EnterpriseDatabaseService:
    """
    Manages PostgreSQL (with automatic SQLite fallback), Neo4j Knowledge Graph,
    Qdrant Genre-Tagged Vector Store (with local SQLite vector fallback),
    and Redis Live Telemetry Streams (with in-memory async event bus fallback).
    """

    def __init__(self) -> None:
        self.pg_engine: AsyncEngine | None = None
        self.sqlite_engine: AsyncEngine | None = None
        self.active_session_factory: async_sessionmaker[AsyncSession] | None = None
        self.using_sqlite_fallback: bool = False
        self.force_local_mode: bool = False

        self.neo4j_driver: AsyncDriver | None = None
        self.qdrant_client: AsyncQdrantClient | None = None
        self.redis_client: aioredis.Redis | None = None
        self.local_bus = LocalEventBus()

    async def initialize(self) -> None:
        """Initializes all database engines with parallel optional-service checks and zero-Docker failover."""
        await self._init_relational_db()
        if not self.force_local_mode:
            await asyncio.gather(
                self._init_redis(),
                self._init_neo4j(),
                self._init_qdrant(),
            )

    async def set_storage_mode(self, mode: str) -> dict[str, Any]:
        """Manually switch storage target between 'docker' and 'local'."""
        if mode == "local":
            self.force_local_mode = True
            self.redis_client = None
            self.neo4j_driver = None
            self.qdrant_client = None
            if not self.sqlite_engine:
                self.sqlite_engine = create_async_engine(settings.sqlite_dsn, echo=False)
            async with self.sqlite_engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            self.active_session_factory = async_sessionmaker(
                self.sqlite_engine, expire_on_commit=False
            )
            self.using_sqlite_fallback = True
            logger.info("storage_mode.switched", mode="local_sqlite")
        else:
            self.force_local_mode = False
            await self.initialize()
            logger.info("storage_mode.switched", mode="docker_services")

        return await self.get_service_status()

    async def get_service_status(self) -> dict[str, Any]:
        """Returns comprehensive diagnostic and health status of all storage engines."""
        return {
            "storage_target": "local" if self.using_sqlite_fallback else "docker",
            "sqlite_fallback_active": self.using_sqlite_fallback,
            "force_local_mode": self.force_local_mode,
            "services": {
                "postgres": {
                    "connected": not self.using_sqlite_fallback and self.pg_engine is not None,
                    "target": (
                        "PostgreSQL 16 (omniscribe-postgres:5432)"
                        if not self.using_sqlite_fallback
                        else f"Local SQLite ({settings.SQLITE_FALLBACK_PATH})"
                    ),
                    "status": (
                        "online"
                        if (not self.using_sqlite_fallback and self.pg_engine is not None)
                        else "local_fallback"
                    ),
                },
                "neo4j": {
                    "connected": self.neo4j_driver is not None,
                    "target": (
                        "Neo4j 5 Graph (omniscribe-neo4j:7687)"
                        if self.neo4j_driver
                        else "Local Relational Graph Mirror"
                    ),
                    "status": "online" if self.neo4j_driver is not None else "local_fallback",
                },
                "qdrant": {
                    "connected": self.qdrant_client is not None,
                    "target": (
                        "Qdrant Vector DB (omniscribe-qdrant:6333)"
                        if self.qdrant_client
                        else "Local SQLite Vector Index"
                    ),
                    "status": "online" if self.qdrant_client is not None else "local_fallback",
                },
                "redis": {
                    "connected": self.redis_client is not None,
                    "target": (
                        "Redis 7.4 Streams (omniscribe-redis:6379)"
                        if self.redis_client
                        else "In-Memory Async Event Bus"
                    ),
                    "status": "online" if self.redis_client is not None else "local_fallback",
                },
            },
        }

    async def _init_relational_db(self) -> None:
        self.sqlite_engine = create_async_engine(settings.sqlite_dsn, echo=False)
        async with self.sqlite_engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        if self.force_local_mode:
            self.active_session_factory = async_sessionmaker(
                self.sqlite_engine, expire_on_commit=False
            )
            self.using_sqlite_fallback = True
            logger.info("relational_db.using_forced_local_sqlite")
            return

        try:
            self.pg_engine = create_async_engine(
                settings.postgres_dsn,
                pool_pre_ping=True,
                pool_size=10,
                max_overflow=20,
                connect_args={"timeout": 2},
            )
            async with self.pg_engine.begin() as conn:
                await conn.execute(text("SELECT 1"))
                await conn.run_sync(Base.metadata.create_all)
            self.active_session_factory = async_sessionmaker(
                self.pg_engine, expire_on_commit=False
            )
            self.using_sqlite_fallback = False
            logger.info("relational_db.connected", engine="PostgreSQL")
        except Exception as exc:
            logger.warning(
                "relational_db.postgres_unavailable_using_sqlite_fallback",
                error=str(exc),
                fallback_path=str(settings.SQLITE_FALLBACK_PATH),
            )
            self.active_session_factory = async_sessionmaker(
                self.sqlite_engine, expire_on_commit=False
            )
            self.using_sqlite_fallback = True

    async def _init_redis(self) -> None:
        if self.force_local_mode:
            self.redis_client = None
            return
        try:
            self.redis_client = aioredis.from_url(
                settings.REDIS_URL, decode_responses=True, socket_connect_timeout=1.5
            )
            await self.redis_client.ping()
            logger.info("redis.connected", url=settings.REDIS_URL)
        except Exception as exc:
            logger.warning("redis.unavailable", error=str(exc))
            self.redis_client = None

    async def _init_neo4j(self) -> None:
        if self.force_local_mode:
            self.neo4j_driver = None
            return
        try:
            self.neo4j_driver = AsyncGraphDatabase.driver(
                settings.NEO4J_URI,
                auth=(settings.NEO4J_USER, settings.NEO4J_PASSWORD),
                connection_timeout=2.0,
            )
            await self.neo4j_driver.verify_connectivity()
            await self._seed_agent_topology_graph()
            logger.info("neo4j.connected", uri=settings.NEO4J_URI)
        except Exception as exc:
            logger.warning("neo4j.unavailable", error=str(exc))
            self.neo4j_driver = None

    async def _init_qdrant(self) -> None:
        if self.force_local_mode:
            self.qdrant_client = None
            return
        try:
            self.qdrant_client = AsyncQdrantClient(
                host=settings.QDRANT_HOST, port=settings.QDRANT_PORT, timeout=2.0
            )
            collections = await self.qdrant_client.get_collections()
            existing = {c.name for c in collections.collections}
            if settings.VECTOR_COLLECTION_NAME not in existing:
                await self.qdrant_client.create_collection(
                    collection_name=settings.VECTOR_COLLECTION_NAME,
                    vectors_config=qmodels.VectorParams(
                        size=settings.EMBEDDING_DIM, distance=qmodels.Distance.COSINE
                    ),
                )
            logger.info("qdrant.connected", collection=settings.VECTOR_COLLECTION_NAME)
        except Exception as exc:
            logger.warning("qdrant.unavailable", error=str(exc))
            self.qdrant_client = None

    @asynccontextmanager
    async def session(self) -> AsyncGenerator[AsyncSession, None]:
        """Provides a transactional relational session (Postgres or SQLite fallback)."""
        if not self.active_session_factory:
            await self._init_relational_db()
        assert self.active_session_factory is not None
        async with self.active_session_factory() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    async def sync_to_sqlite_mirror(self, model_instance: Base) -> None:
        """Mirrors critical trait updates to local SQLite even when Postgres is primary."""
        if self.using_sqlite_fallback or not self.sqlite_engine:
            return
        sqlite_session_factory = async_sessionmaker(self.sqlite_engine, expire_on_commit=False)
        async with sqlite_session_factory() as s_session:
            await s_session.merge(model_instance)
            await s_session.commit()

    async def search_local_lore_chunks(
        self,
        project_id: str,
        query_vector: list[float],
        genre_tag: str | None = None,
        metadata_tags: list[str] | None = None,
        limit: int = 5,
    ) -> list[dict[str, Any]]:
        """Cosine-similarity vector search over local SQLite LoreChunkModel."""
        async with self.session() as session:
            res = await session.execute(
                select(LoreChunkModel).where(LoreChunkModel.project_id == project_id)
            )
            rows = list(res.scalars().all())

        scored: list[tuple[float, LoreChunkModel]] = []
        wanted_tags = {t.lower() for t in (metadata_tags or []) if t}
        for row in rows:
            genres = [g.lower() for g in (row.genres_json or [])]
            tags = [t.lower() for t in (row.metadata_tags_json or [])]
            if genre_tag and genre_tag.lower() not in genres:
                continue
            if wanted_tags and not wanted_tags.intersection(tags):
                continue
            sim = cosine_similarity(query_vector, row.embedding_json or [])
            scored.append((sim, row))

        scored.sort(key=lambda item: item[0], reverse=True)
        return [
            {
                "chunk_id": r.chunk_id,
                "chapter_index": r.chapter_index,
                "title": r.title,
                "genres": r.genres_json or [],
                "metadata_tags": r.metadata_tags_json or [],
                "score": round(s, 4),
                "text": r.text_content,
            }
            for s, r in scored[:limit]
        ]

    async def _seed_agent_topology_graph(self) -> None:
        if not self.neo4j_driver:
            return
        cypher = """
        MERGE (director:Agent {id: 'director_alfred', name: 'Director Alfred', tier: 'Orchestrator'})
        MERGE (lead_editor:Agent {id: 'pip_continuity', name: 'Pip Continuity & Lore Reviewer', tier: 'Supervisor'})
        MERGE (wuxia_master:Agent {id: 'grandmaster_lin', name: 'Grandmaster Lin (Xianxia/Wuxia)', tier: 'Specialist'})
        MERGE (dark_weaver:Agent {id: 'nyx_unfiltered', name: 'Nyx (Dark/Mature/Uncensored)', tier: 'Specialist'})
        MERGE (combat_choreo:Agent {id: 'kael_blades', name: 'Kael (Combat & Action)', tier: 'SubAgent'})
        MERGE (dialogue_bard:Agent {id: 'lyra_voice', name: 'Lyra (Dialogue & Quotes)', tier: 'SubAgent'})

        MERGE (director)-[:MANAGES {weight: 1.0}]->(lead_editor)
        MERGE (lead_editor)-[:REVIEWS {weight: 0.95}]->(wuxia_master)
        MERGE (lead_editor)-[:REVIEWS {weight: 0.95}]->(dark_weaver)
        MERGE (wuxia_master)-[:COLLABORATES_WITH {weight: 0.9}]->(combat_choreo)
        MERGE (wuxia_master)-[:COLLABORATES_WITH {weight: 0.85}]->(dialogue_bard)
        MERGE (dark_weaver)-[:COLLABORATES_WITH {weight: 0.88}]->(dialogue_bard)
        """
        async with self.neo4j_driver.session() as session:
            await session.run(cypher)

    async def publish_event(self, channel: str, payload: dict[str, Any]) -> None:
        encoded = json.dumps(payload, ensure_ascii=False)
        await self.local_bus.publish(channel, encoded)
        if self.redis_client:
            try:
                await self.redis_client.publish(channel, encoded)
            except Exception as exc:
                logger.warning("redis.publish_failed", error=str(exc))

    async def emit_live_telemetry(
        self,
        service: str,
        event_type: str,
        message: str,
        progress: float | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        payload = {
            "timestamp": datetime.now(UTC).isoformat(),
            "service": service,
            "event_type": event_type,
            "message": message,
            "progress": progress,
            "metadata": metadata or {},
        }
        logger.info("telemetry.emit", **payload)
        await self.publish_event("omniscribe:telemetry_stream", payload)


db_service = EnterpriseDatabaseService()
