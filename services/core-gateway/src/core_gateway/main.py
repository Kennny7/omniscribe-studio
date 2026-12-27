# omniscribe-studio/services/core-gateway/src/core_gateway/main.py
from __future__ import annotations

import asyncio
import json
import platform
import shutil
import subprocess
import time
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any

import httpx
from agent_swarm.feedback_engine import feedback_engine
from agent_swarm.orchestrator import swarm_orchestrator
from agent_swarm.plot_dag_engine import plot_dag_engine
from agent_swarm.trait_engine import trait_engine
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from ingestion_scraper.dag_crawler import (
    METADATA_TAG_KEYS,
    dag_crawler,
    embed_text_with_fallback,
    ingest_pasted_batch,
    record_rag_feed_log,
)
from ingestion_scraper.parser_and_scraper import ingestion_service
from manuscript_editor.editor_engine import manuscript_editor
from manuscript_editor.workspace_manager import workspace_manager
from model_trainer.unsloth_trainer import incremental_trainer
from pydantic import BaseModel, Field
from rag_lore_engine.lore_auditor import lore_engine
from shared_core.config import settings
from shared_core.enterprise_database_service import (
    AgentTraitModel,
    CrawlJobModel,
    IngestedChapterModel,
    IngestedNovelModel,
    LoreChunkModel,
    PlotDAGModel,
    RagFeedLogModel,
    db_service,
)
from shared_core.model_registry import RAM_TIER_PRESETS, runtime_settings
from sqlalchemy import delete, desc, func, select
from translation_pipeline.translator import dao_translator


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncGenerator[None, None]:
    await db_service.initialize()
    await trait_engine.seed_default_agents()
    yield


app = FastAPI(
    title="OmniScribe Studio API Gateway (DaoForge)",
    version=settings.APP_VERSION,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# Request Schemas
# ---------------------------------------------------------------------------
class StorageModeRequest(BaseModel):
    mode: str = "local"  # "docker" | "local"


class RuntimeSettingsPatchRequest(BaseModel):
    ollama_base_url: str | None = None
    ram_tier: str | None = None
    auto_model_selection: bool | None = None
    prose_model: str | None = None
    uncensored_model: str | None = None
    translation_model: str | None = None
    translation_uncensored_model: str | None = None
    tagger_model: str | None = None
    embedding_model: str | None = None
    use_rag_default: bool | None = None
    style_mode_default: str | None = None
    automation_mode_default: str | None = None
    firecrawl_api_url: str | None = None
    firecrawl_api_key: str | None = None
    flaresolverr_url: str | None = None
    request_timeout_seconds: float | None = None


class OllamaProbeRequest(BaseModel):
    ollama_base_url: str | None = None


class OllamaPullRequest(BaseModel):
    model: str
    ollama_base_url: str | None = None


class OllamaPullBatchRequest(BaseModel):
    models: list[str]
    ollama_base_url: str | None = None


class CustomModelRequest(BaseModel):
    id: str
    display_name: str | None = None
    role: str = "prose_censored"
    ram_tier: str = "16_32gb"
    params: str = "Custom"
    size_gb: float = 0.0
    context_window: int = 8192
    censored: bool = True
    description: str = "User-added custom model."
    tags: list[str] = Field(default_factory=list)


class ModelRecommendRequest(BaseModel):
    task: str = "prose"
    genre: str = "xianxia"
    metadata_tags: list[str] = Field(default_factory=list)
    use_uncensored: bool = False
    source_lang: str = "Chinese"
    installed_models: list[str] | None = None


class ChatSubmissionRequest(BaseModel):
    session_id: str = "default-session"
    message: str
    genre: str = "xianxia"
    lore_context: str = ""
    use_rag: bool = True
    style_mode: str = "inspired"
    use_uncensored: bool = False
    metadata_tags: list[str] = Field(default_factory=list)


class DirectoryIngestRequest(BaseModel):
    project_id: str
    directory_path: str
    explicit_genre: str | None = None
    auto_translate_raws: bool = True
    index_in_rag: bool = True
    use_uncensored: bool = False


class PasteIngestRequest(BaseModel):
    project_id: str
    title: str = "Pasted Reference Batch"
    raw_text: str
    explicit_genre: str | None = None
    metadata_tag_override: str | None = None
    translate_if_raw: bool = True
    use_uncensored: bool = False
    index_in_rag: bool = True


class WebScrapeRequest(BaseModel):
    project_id: str
    url: str
    use_firecrawl: bool = True
    use_flaresolverr: bool = False
    translate_if_raw: bool = True
    use_uncensored: bool = False


class CrawlInspectRequest(BaseModel):
    project_id: str
    url: str
    use_firecrawl: bool = True
    use_flaresolverr: bool = False


class CrawlDAGRequest(BaseModel):
    project_id: str
    url: str
    max_chapters: int = 20
    crawl_mode: str = "count"  # "count" | "all" | "range"
    range_start: int | None = None
    range_end: int | None = None
    use_firecrawl: bool = True
    use_flaresolverr: bool = False
    translate_if_raw: bool = True
    use_uncensored: bool = False
    index_in_rag: bool = True
    use_ai_selector_plan: bool = True


class RagRestoreRequest(BaseModel):
    backup_name: str | None = None
    bundle: dict[str, Any] | None = None


class ChapterEditRequest(BaseModel):
    project_id: str
    chapter_id: str
    paragraphs: list[str]
    instruction: str = "Polish grammar and elevate into authentic genre-appropriate novel prose."
    genre_tag: str = "xianxia"
    use_uncensored_model: bool = False
    author_agent_id: str = "grandmaster_lin"
    use_rag: bool = True
    style_mode: str = "inspired"


class UndoParagraphRequest(BaseModel):
    project_id: str
    chapter_id: str
    paragraph_index: int
    target_version: int | None = None


class ImplicitEditFeedbackRequest(BaseModel):
    agent_id: str
    agent_draft: str
    author_final_text: str


class CharacterProfileRequest(BaseModel):
    project_id: str
    name: str
    realm_or_rank: str
    traits: list[str] = Field(default_factory=list)
    faction: str = "Independent"
    relationships: list[dict[str, str]] = Field(default_factory=list)


class AuditAndPredictRequest(BaseModel):
    project_id: str
    draft_text: str
    genre_tag: str = "xianxia"
    horizon_chapters: int = 25
    use_rag: bool = True
    style_mode: str = "inspired"
    use_uncensored: bool = False


class WorkspaceListRequest(BaseModel):
    workspace_path: str


class WorkspaceReadRequest(BaseModel):
    workspace_path: str
    relative_path: str


class WorkspaceWriteRequest(BaseModel):
    workspace_path: str
    relative_path: str
    content: str
    preserve_frontmatter: bool = True


class WorkspaceUndoRequest(BaseModel):
    workspace_path: str
    relative_path: str
    backup_name: str | None = None


class WorkspacePlotRequest(BaseModel):
    workspace_path: str
    max_chapters: int = 12
    use_uncensored: bool = False


class PlotDAGCreateRequest(BaseModel):
    project_id: str
    command: str
    genre_tag: str = "xianxia"
    horizon_chapters: int = 80
    filler_ratio: int = 15
    include_fillers: bool = True
    automation_mode: str = "default"  # ask | default | turbo
    use_rag: bool = True
    style_mode: str = "inspired"
    use_uncensored: bool = False
    existing_plot_summary: str = ""
    metadata_tags: list[str] = Field(default_factory=list)


class PlotDAGExecuteRequest(BaseModel):
    dag_id: str
    genre_tag: str = "xianxia"
    use_uncensored: bool = False
    existing_plot_summary: str = ""


class PlotDAGSelectOptionRequest(BaseModel):
    dag_id: str
    option_id: str


class RagQueryRequest(BaseModel):
    project_id: str
    query: str
    genre_tag: str | None = None
    metadata_tags: list[str] = Field(default_factory=list)
    limit: int = 6


# ---------------------------------------------------------------------------
# Health, Settings, & Targeted LAN Model Endpoints
# ---------------------------------------------------------------------------
@app.get("/api/health")
async def health_check() -> dict[str, Any]:
    status = await db_service.get_service_status()
    return {
        "status": "online",
        "version": settings.APP_VERSION,
        "codename": "DaoForge",
        "ollama_url": runtime_settings.ollama_url,
        "prose_model": runtime_settings.get("prose_model"),
        "uncensored_model": runtime_settings.get("uncensored_model"),
        "translation_model": runtime_settings.get("translation_model"),
        **status,
    }


@app.post("/api/settings/storage-mode")
async def set_storage_mode(req: StorageModeRequest) -> dict[str, Any]:
    return await db_service.set_storage_mode(req.mode)


@app.get("/api/settings/runtime")
async def get_runtime_settings() -> dict[str, Any]:
    return {
        "settings": runtime_settings.snapshot(),
        "ram_presets": RAM_TIER_PRESETS,
        "metadata_tag_options": list(METADATA_TAG_KEYS),
    }


@app.post("/api/settings/runtime")
async def update_runtime_settings(req: RuntimeSettingsPatchRequest) -> dict[str, Any]:
    patch = req.model_dump(exclude_none=True)
    runtime_settings.update(patch)
    await trait_engine.sync_agent_models_with_settings()
    return {
        "status": "saved",
        "settings": runtime_settings.snapshot(),
    }


@app.get("/api/models/catalog")
async def list_targeted_model_catalog() -> dict[str, Any]:
    return {
        "catalog": runtime_settings.catalog(),
        "ram_presets": RAM_TIER_PRESETS,
        "active": {
            "ollama_base_url": runtime_settings.ollama_url,
            "ram_tier": runtime_settings.get("ram_tier"),
            "prose_model": runtime_settings.get("prose_model"),
            "uncensored_model": runtime_settings.get("uncensored_model"),
            "translation_model": runtime_settings.get("translation_model"),
            "translation_uncensored_model": runtime_settings.get("translation_uncensored_model"),
            "embedding_model": runtime_settings.get("embedding_model"),
        },
    }


@app.post("/api/models/probe")
async def probe_ollama_host(req: OllamaProbeRequest) -> dict[str, Any]:
    base = (req.ollama_base_url or runtime_settings.ollama_url).strip().rstrip("/")
    if base.endswith("/v1"):
        base = base[:-3]
    if base and not base.startswith(("http://", "https://")):
        base = f"http://{base}"
    t0 = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.get(f"{base}/api/tags")
            resp.raise_for_status()
            data = resp.json()
        latency_ms = round((time.perf_counter() - t0) * 1000, 1)
        models = [
            {
                "name": m.get("name"),
                "size_gb": round(float(m.get("size", 0)) / (1024**3), 2),
                "modified_at": m.get("modified_at"),
            }
            for m in data.get("models", [])
        ]
        return {"reachable": True, "url": base, "latency_ms": latency_ms, "models": models}
    except Exception as exc:
        return {"reachable": False, "url": base, "error": str(exc), "models": []}


@app.post("/api/models/pull")
async def pull_ollama_model(req: OllamaPullRequest) -> dict[str, Any]:
    """Starts pulling a targeted model on the configured local/LAN Ollama device."""
    base = (req.ollama_base_url or runtime_settings.ollama_url).strip().rstrip("/")
    if base.endswith("/v1"):
        base = base[:-3]
    if not base.startswith(("http://", "https://")):
        base = f"http://{base}"

    async def _pull_task() -> None:
        await db_service.emit_live_telemetry(
            service="model-manager",
            event_type="pull_started",
            message=f"Pulling '{req.model}' on {base}...",
            progress=0.05,
        )
        try:
            async with httpx.AsyncClient(timeout=None) as client, client.stream(
                "POST", f"{base}/api/pull", json={"name": req.model, "stream": True}
            ) as resp:
                resp.raise_for_status()
                last_pct = -1
                async for line in resp.aiter_lines():
                    if not line.strip():
                        continue
                    import json

                    evt = json.loads(line)
                    completed = evt.get("completed")
                    total = evt.get("total")
                    if completed and total:
                        pct = int((completed / total) * 100)
                        if pct >= last_pct + 5 or pct == 100:
                            last_pct = pct
                            await db_service.emit_live_telemetry(
                                service="model-manager",
                                event_type="pull_progress",
                                message=f"{req.model}: {evt.get('status', 'downloading')} ({pct}%)",
                                progress=round(pct / 100, 2),
                            )
            await db_service.emit_live_telemetry(
                service="model-manager",
                event_type="pull_complete",
                message=f"Successfully pulled '{req.model}' on {base}.",
                progress=1.0,
            )
        except Exception as exc:
            await db_service.emit_live_telemetry(
                service="model-manager",
                event_type="pull_failed",
                message=f"Failed pulling '{req.model}': {exc}",
                progress=1.0,
            )

    asyncio.create_task(_pull_task())
    return {"status": "pull_dispatched", "model": req.model, "url": base}


@app.post("/api/models/pull-batch")
async def pull_ollama_model_batch(req: OllamaPullBatchRequest) -> dict[str, Any]:
    """Pulls multiple selected models sequentially so low-RAM hosts stay responsive."""
    base = (req.ollama_base_url or runtime_settings.ollama_url).strip().rstrip("/")
    if base.endswith("/v1"):
        base = base[:-3]
    if not base.startswith(("http://", "https://")):
        base = f"http://{base}"
    targets = [m.strip() for m in req.models if m.strip()]
    if not targets:
        raise HTTPException(status_code=400, detail="No models selected to pull.")

    async def _batch_task() -> None:
        total_models = len(targets)
        for idx, model_name in enumerate(targets, start=1):
            await db_service.emit_live_telemetry(
                service="model-manager",
                event_type="pull_batch_item",
                message=f"[{idx}/{total_models}] Pulling '{model_name}' on {base}...",
                progress=round((idx - 1) / total_models, 2),
            )
            try:
                async with httpx.AsyncClient(timeout=None) as client, client.stream(
                    "POST", f"{base}/api/pull", json={"name": model_name, "stream": True}
                ) as resp:
                    resp.raise_for_status()
                    async for line in resp.aiter_lines():
                        if not line.strip():
                            continue
                        evt = json.loads(line)
                        if evt.get("status") == "success":
                            break
                await db_service.emit_live_telemetry(
                    service="model-manager",
                    event_type="pull_complete",
                    message=f"[{idx}/{total_models}] Installed '{model_name}'.",
                    progress=round(idx / total_models, 2),
                )
            except Exception as exc:
                await db_service.emit_live_telemetry(
                    service="model-manager",
                    event_type="pull_failed",
                    message=f"[{idx}/{total_models}] Failed '{model_name}': {exc}",
                    progress=round(idx / total_models, 2),
                )

    asyncio.create_task(_batch_task())
    return {"status": "batch_dispatched", "count": len(targets), "models": targets, "url": base}


@app.get("/api/models/ollama-status")
async def get_local_ollama_status() -> dict[str, Any]:
    """Checks whether Ollama CLI is installed locally and whether the configured host is reachable."""
    cli_path = shutil.which("ollama")
    version = None
    running = False
    if cli_path:
        try:
            proc = subprocess.run([cli_path, "--version"], capture_output=True, text=True, timeout=4, check=False)
            combined = f"{proc.stdout or ''}\n{proc.stderr or ''}".strip()
            running = "could not connect" not in combined.lower()
            for line in combined.splitlines():
                t = line.strip()
                tl = t.lower()
                if "ollama version is" in tl or "client version is" in tl:
                    parts = t.split(" is ", 1)
                    if len(parts) == 2:
                        version = parts[1].strip().split()[0]
                        break
            if not version:
                version = "installed"
        except Exception:
            version = "installed"
    os_name = platform.system()
    install_cmd = (
        "winget install --id Ollama.Ollama -e"
        if os_name == "Windows"
        else ("brew install ollama" if os_name == "Darwin" else "curl -fsSL https://ollama.com/install.sh | sh")
    )
    can_auto_install = bool(
        (os_name == "Windows" and shutil.which("winget"))
        or (os_name == "Darwin" and shutil.which("brew"))
    )
    return {
        "cli_installed": cli_path is not None,
        "cli_running": running,
        "cli_path": cli_path,
        "version": version,
        "os": os_name,
        "can_auto_install": can_auto_install,
        "install_command": install_cmd,
        "download_url": "https://ollama.com/download",
    }


@app.post("/api/models/ollama-install")
async def install_local_ollama() -> dict[str, Any]:
    """Installs Ollama via the official system package manager when available."""
    if shutil.which("ollama"):
        return {"status": "already_installed", "message": "Ollama is already installed on this machine."}

    os_name = platform.system()
    if os_name == "Windows" and shutil.which("winget"):
        cmd = ["winget", "install", "--id", "Ollama.Ollama", "-e", "--accept-package-agreements", "--accept-source-agreements"]
    elif os_name == "Darwin" and shutil.which("brew"):
        cmd = ["brew", "install", "ollama"]
    else:
        return {
            "status": "manual_required",
            "message": "Download Ollama directly from https://ollama.com/download.",
            "download_url": "https://ollama.com/download",
        }

    async def _run_install() -> None:
        await db_service.emit_live_telemetry(
            service="model-manager",
            event_type="ollama_install_started",
            message=f"Running official Ollama installer: {' '.join(cmd)}",
            progress=0.2,
        )
        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
            )
            await proc.communicate()
            if proc.returncode == 0:
                await db_service.emit_live_telemetry(
                    service="model-manager",
                    event_type="ollama_install_done",
                    message="Ollama installed successfully. Restart OmniScribe or click Test Connection.",
                    progress=1.0,
                )
            else:
                await db_service.emit_live_telemetry(
                    service="model-manager",
                    event_type="ollama_install_failed",
                    message=f"Installer exited with code {proc.returncode}. You can also download from https://ollama.com/download.",
                    progress=1.0,
                )
        except Exception as exc:
            await db_service.emit_live_telemetry(
                service="model-manager",
                event_type="ollama_install_failed",
                message=f"Auto-install error: {exc}",
                progress=1.0,
            )

    asyncio.create_task(_run_install())
    return {"status": "install_dispatched", "command": " ".join(cmd)}


@app.post("/api/models/custom")
async def add_custom_model_to_catalog(req: CustomModelRequest) -> dict[str, Any]:
    if not req.id.strip():
        raise HTTPException(status_code=400, detail="Model ID / Ollama tag is required.")
    catalog = runtime_settings.add_custom_model(req.model_dump())
    return {"status": "added", "catalog": catalog}


@app.delete("/api/models/custom/{model_id:path}")
async def delete_custom_model_from_catalog(model_id: str) -> dict[str, Any]:
    catalog = runtime_settings.remove_custom_model(model_id)
    return {"status": "removed", "catalog": catalog}


@app.post("/api/models/recommend")
async def recommend_model_for_context(req: ModelRecommendRequest) -> dict[str, Any]:
    return runtime_settings.auto_select_model(
        task=req.task,
        genre=req.genre,
        metadata_tags=req.metadata_tags,
        use_uncensored=req.use_uncensored,
        source_lang=req.source_lang,
        installed_models=req.installed_models,
    )


# ---------------------------------------------------------------------------
# Agents & Non-Blocking Parallel Chat
# ---------------------------------------------------------------------------
@app.get("/api/agents")
async def list_agents_and_traits() -> list[dict[str, Any]]:
    async with db_service.session() as session:
        res = await session.execute(select(AgentTraitModel))
        agents = res.scalars().all()
        return [
            {
                "agent_id": a.agent_id,
                "name": a.agent_name,
                "role_category": a.role_category,
                "model": a.model_identifier,
                "traits": a.traits_json,
                "affinities": a.topic_affinities,
            }
            for a in agents
        ]


@app.post("/api/chat/send")
async def send_non_blocking_chat(req: ChatSubmissionRequest) -> dict[str, Any]:
    lore_context = req.lore_context
    if req.use_rag and not lore_context.strip():
        vec = await embed_text_with_fallback(req.message)
        lore_context = await lore_engine.retrieve_genre_context(
            project_id=req.session_id,
            query_vector=vec,
            genre_tag=req.genre,
            metadata_tags=req.metadata_tags or None,
            limit=4,
            use_rag=True,
        )
    return await swarm_orchestrator.submit_user_message(
        session_id=req.session_id,
        user_message=req.message,
        explicit_genre=req.genre,
        lore_context=lore_context,
        use_rag=req.use_rag,
        style_mode=req.style_mode,
        use_uncensored=req.use_uncensored,
    )


# ---------------------------------------------------------------------------
# Ingestion: Dynamic DAG Web Crawler, Files/Dirs, Raw Paste, & Deduplication
# ---------------------------------------------------------------------------
@app.post("/api/ingest/inspect-url")
async def inspect_novel_url_endpoint(req: CrawlInspectRequest) -> dict[str, Any]:
    return await dag_crawler.inspect_novel_url(
        project_id=req.project_id,
        url=req.url,
        use_firecrawl=req.use_firecrawl,
        use_flaresolverr=req.use_flaresolverr,
    )


@app.post("/api/ingest/crawl-dag")
async def crawl_novel_with_dag(req: CrawlDAGRequest) -> dict[str, Any]:
    return await dag_crawler.crawl_novel_dag(
        project_id=req.project_id,
        url=req.url,
        max_chapters=req.max_chapters,
        crawl_mode=req.crawl_mode,
        range_start=req.range_start,
        range_end=req.range_end,
        use_firecrawl=req.use_firecrawl,
        use_flaresolverr=req.use_flaresolverr,
        translate_if_raw=req.translate_if_raw,
        use_uncensored=req.use_uncensored,
        index_in_rag=req.index_in_rag,
        use_ai_selector_plan=req.use_ai_selector_plan,
    )


@app.get("/api/ingest/jobs")
async def list_crawl_jobs(project_id: str | None = None) -> list[dict[str, Any]]:
    async with db_service.session() as session:
        stmt = select(CrawlJobModel).order_by(desc(CrawlJobModel.created_at)).limit(30)
        if project_id:
            stmt = stmt.where(CrawlJobModel.project_id == project_id)
        rows = (await session.execute(stmt)).scalars().all()
        return [
            {
                "job_id": j.job_id,
                "project_id": j.project_id,
                "novel_id": j.novel_id,
                "url": j.url,
                "status": j.status,
                "trials_used": j.trials_used,
                "new_chapters": j.new_chapters,
                "skipped_duplicates": j.skipped_duplicates,
                "failed_chapters": j.failed_chapters,
                "failure_reason": j.failure_reason,
                "dag_nodes": j.dag_plan_json or [],
                "created_at": j.created_at.isoformat() if j.created_at else None,
            }
            for j in rows
        ]


@app.get("/api/ingest/library")
async def list_ingested_library(project_id: str | None = None) -> list[dict[str, Any]]:
    async with db_service.session() as session:
        stmt = select(IngestedNovelModel).order_by(desc(IngestedNovelModel.last_crawled_at))
        if project_id:
            stmt = stmt.where(IngestedNovelModel.project_id == project_id)
        novels = (await session.execute(stmt)).scalars().all()
        result: list[dict[str, Any]] = []
        for n in novels:
            ch_res = await session.execute(
                select(IngestedChapterModel).where(IngestedChapterModel.novel_id == n.novel_id)
            )
            chs = ch_res.scalars().all()
            tag_set = sorted({t for c in chs for t in (c.metadata_tags_json or [])})
            result.append(
                {
                    "novel_id": n.novel_id,
                    "project_id": n.project_id,
                    "title": n.title,
                    "source_url": n.source_url,
                    "source_type": n.source_type,
                    "is_raw": n.is_raw,
                    "chapter_count": len(chs),
                    "genres": n.genres_json or [],
                    "metadata_tags": tag_set,
                    "last_crawled_at": n.last_crawled_at.isoformat() if n.last_crawled_at else None,
                }
            )
        return result


@app.post("/api/ingest/paste")
async def ingest_raw_paste(req: PasteIngestRequest) -> dict[str, Any]:
    return await ingest_pasted_batch(
        project_id=req.project_id,
        title=req.title,
        raw_text=req.raw_text,
        explicit_genre=req.explicit_genre,
        metadata_tag_override=req.metadata_tag_override,
        translate_if_raw=req.translate_if_raw,
        use_uncensored=req.use_uncensored,
        index_in_rag=req.index_in_rag,
    )


@app.post("/api/ingest/directory")
async def ingest_local_directory(req: DirectoryIngestRequest) -> dict[str, Any]:
    try:
        chapters = await ingestion_service.ingest_directory(
            directory_path=req.directory_path,
            project_id=req.project_id,
            explicit_genre=req.explicit_genre,
            index_in_rag=req.index_in_rag,
            use_uncensored=req.use_uncensored,
        )
    except (FileNotFoundError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    output_chapters = []
    skipped = 0
    for ch in chapters:
        if ch.skipped_duplicate:
            skipped += 1
            continue
        paras = ch.paragraphs
        was_translated = False
        if ch.is_non_english_raw and req.auto_translate_raws:
            report = await dao_translator.translate_chapter_with_report(
                paras,
                genre_tag=ch.detected_genres[0] if ch.detected_genres else "xianxia",
                use_uncensored=req.use_uncensored,
            )
            paras = report["paragraphs"]
            was_translated = report["status"] in {"ok", "partial_fallback"}
        output_chapters.append(
            {
                "chapter_index": ch.chapter_index,
                "title": ch.title,
                "genres": ch.detected_genres,
                "metadata_tags": ch.metadata_tags,
                "was_translated": was_translated,
                "paragraphs": paras,
            }
        )
    if output_chapters or skipped:
        await record_rag_feed_log(
            project_id=req.project_id,
            novel_id=None,
            source_type="file",
            source_ref=req.directory_path,
            title=req.directory_path.replace("\\", "/").rsplit("/", 1)[-1] or req.directory_path,
            items_added=len(output_chapters),
            duplicates_skipped=skipped,
            chunks_indexed=0,
            genres=sorted({g for c in output_chapters for g in (c.get("genres") or [])}),
            metadata_tags=sorted({t for c in output_chapters for t in (c.get("metadata_tags") or [])}),
            notes="Local file/folder ingestion",
        )
    return {
        "project_id": req.project_id,
        "new_chapters": len(output_chapters),
        "skipped_duplicates": skipped,
        "chapters": output_chapters,
    }


@app.post("/api/ingest/web")
async def scrape_web_novel_chapter(req: WebScrapeRequest) -> dict[str, Any]:
    try:
        chapter = await ingestion_service.fetch_web_chapter(
            url=req.url,
            use_flaresolverr=req.use_flaresolverr,
            use_firecrawl=req.use_firecrawl,
            use_uncensored=req.use_uncensored,
        )
    except RuntimeError as exc:
        return {"status": "failed", "url": req.url, "failure_reason": str(exc), "paragraphs": []}

    paras = chapter.paragraphs
    was_translated = False
    if chapter.is_non_english_raw and req.translate_if_raw:
        report = await dao_translator.translate_chapter_with_report(
            paras,
            genre_tag=chapter.detected_genres[0] if chapter.detected_genres else "xianxia",
            use_uncensored=req.use_uncensored,
        )
        paras = report["paragraphs"]
        was_translated = report["status"] in {"ok", "partial_fallback"}
    await incremental_trainer.export_genre_dataset(
        genre_tag=chapter.detected_genres[0] if chapter.detected_genres else "fantasy",
        paragraphs=paras,
    )
    return {
        "status": "ok",
        "title": chapter.title,
        "url": req.url,
        "genres": chapter.detected_genres,
        "metadata_tags": chapter.metadata_tags,
        "is_raw": chapter.is_non_english_raw,
        "was_translated": was_translated,
        "paragraphs": paras,
    }


@app.post("/api/rag/query")
async def query_optional_rag(req: RagQueryRequest) -> dict[str, Any]:
    vec = await embed_text_with_fallback(req.query)
    hits = await db_service.search_local_lore_chunks(
        project_id=req.project_id,
        query_vector=vec,
        genre_tag=req.genre_tag,
        metadata_tags=req.metadata_tags or None,
        limit=req.limit,
    )
    return {"query": req.query, "results": hits}


def _rag_backups_dir():
    d = settings.DATA_DIR / "rag_backups"
    d.mkdir(parents=True, exist_ok=True)
    return d


async def _export_rag_bundle(project_id: str | None = None) -> dict[str, Any]:
    from datetime import UTC, datetime

    async with db_service.session() as session:
        n_stmt = select(IngestedNovelModel)
        c_stmt = select(IngestedChapterModel)
        k_stmt = select(LoreChunkModel)
        l_stmt = select(RagFeedLogModel)
        if project_id:
            n_stmt = n_stmt.where(IngestedNovelModel.project_id == project_id)
            c_stmt = c_stmt.where(IngestedChapterModel.project_id == project_id)
            k_stmt = k_stmt.where(LoreChunkModel.project_id == project_id)
            l_stmt = l_stmt.where(RagFeedLogModel.project_id == project_id)

        novels = (await session.execute(n_stmt)).scalars().all()
        chapters = (await session.execute(c_stmt)).scalars().all()
        chunks = (await session.execute(k_stmt)).scalars().all()
        logs = (await session.execute(l_stmt)).scalars().all()

    return {
        "schema_version": "1.0",
        "exported_at": datetime.now(UTC).isoformat(),
        "app_version": settings.APP_VERSION,
        "project_id": project_id or "all",
        "novels": [
            {
                "novel_id": n.novel_id,
                "project_id": n.project_id,
                "title": n.title,
                "source_url": n.source_url,
                "source_domain": n.source_domain,
                "source_type": n.source_type,
                "is_raw": bool(n.is_raw),
                "total_chapters": int(n.total_chapters or 0),
                "genres_json": n.genres_json or [],
            }
            for n in novels
        ],
        "chapters": [
            {
                "novel_id": c.novel_id,
                "project_id": c.project_id,
                "chapter_index": int(c.chapter_index or 1),
                "chapter_url": c.chapter_url,
                "title": c.title,
                "content_hash": c.content_hash,
                "raw_text": c.raw_text,
                "translated_text": c.translated_text,
                "is_translated": bool(c.is_translated),
                "metadata_tags_json": c.metadata_tags_json or [],
                "genres_json": c.genres_json or [],
                "word_count": int(c.word_count or 0),
            }
            for c in chapters
        ],
        "chunks": [
            {
                "chunk_id": k.chunk_id,
                "project_id": k.project_id,
                "novel_id": k.novel_id,
                "chapter_index": int(k.chapter_index or 1),
                "title": k.title,
                "text_content": k.text_content,
                "genres_json": k.genres_json or [],
                "metadata_tags_json": k.metadata_tags_json or [],
                "embedding_json": k.embedding_json or [],
            }
            for k in chunks
        ],
        "feed_logs": [
            {
                "log_id": lg.log_id,
                "project_id": lg.project_id,
                "novel_id": lg.novel_id,
                "source_type": lg.source_type,
                "source_ref": lg.source_ref,
                "title": lg.title,
                "items_added": int(lg.items_added or 0),
                "duplicates_skipped": int(lg.duplicates_skipped or 0),
                "chunks_indexed": int(lg.chunks_indexed or 0),
                "genres_json": lg.genres_json or [],
                "metadata_tags_json": lg.metadata_tags_json or [],
                "notes": lg.notes,
            }
            for lg in logs
        ],
    }


@app.get("/api/rag/history")
async def get_rag_history(project_id: str | None = None) -> dict[str, Any]:
    async with db_service.session() as session:
        l_stmt = select(RagFeedLogModel).order_by(desc(RagFeedLogModel.created_at)).limit(100)
        n_count = select(func.count()).select_from(IngestedNovelModel)
        c_count = select(func.count()).select_from(IngestedChapterModel)
        k_count = select(func.count()).select_from(LoreChunkModel)
        if project_id:
            l_stmt = l_stmt.where(RagFeedLogModel.project_id == project_id)
            n_count = n_count.where(IngestedNovelModel.project_id == project_id)
            c_count = c_count.where(IngestedChapterModel.project_id == project_id)
            k_count = k_count.where(LoreChunkModel.project_id == project_id)
        logs = (await session.execute(l_stmt)).scalars().all()
        total_novels = int((await session.execute(n_count)).scalar() or 0)
        total_chapters = int((await session.execute(c_count)).scalar() or 0)
        total_chunks = int((await session.execute(k_count)).scalar() or 0)

    return {
        "total_novels": total_novels,
        "total_chapters": total_chapters,
        "total_chunks": total_chunks,
        "db_path": str(settings.SQLITE_FALLBACK_PATH),
        "history": [
            {
                "log_id": lg.log_id,
                "project_id": lg.project_id,
                "novel_id": lg.novel_id,
                "source_type": lg.source_type,
                "source_ref": lg.source_ref,
                "title": lg.title,
                "items_added": int(lg.items_added or 0),
                "duplicates_skipped": int(lg.duplicates_skipped or 0),
                "chunks_indexed": int(lg.chunks_indexed or 0),
                "genres": lg.genres_json or [],
                "metadata_tags": lg.metadata_tags_json or [],
                "notes": lg.notes,
                "created_at": lg.created_at.isoformat() if lg.created_at else None,
            }
            for lg in logs
        ],
    }


@app.get("/api/rag/backups")
async def list_rag_backups() -> dict[str, Any]:
    from datetime import UTC, datetime

    bdir = _rag_backups_dir()
    items = []
    for p in sorted(bdir.glob("rag-backup-*.json"), reverse=True):
        stat = p.stat()
        items.append(
            {
                "name": p.name,
                "path": str(p),
                "size_bytes": stat.st_size,
                "created_at": datetime.fromtimestamp(stat.st_mtime, tz=UTC).isoformat(),
            }
        )
    return {"backups_dir": str(bdir), "backups": items}


@app.post("/api/rag/backup")
async def create_rag_backup(project_id: str | None = None) -> dict[str, Any]:
    from datetime import UTC, datetime

    bundle = await _export_rag_bundle(project_id=project_id)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    name = f"rag-backup-{stamp}.json"
    out_path = _rag_backups_dir() / name
    out_path.write_text(json.dumps(bundle, ensure_ascii=False), encoding="utf-8")
    return {
        "name": name,
        "path": str(out_path),
        "size_bytes": out_path.stat().st_size,
        "novels": len(bundle["novels"]),
        "chapters": len(bundle["chapters"]),
        "chunks": len(bundle["chunks"]),
    }


@app.get("/api/rag/export")
async def export_rag_json(project_id: str | None = None) -> dict[str, Any]:
    return await _export_rag_bundle(project_id=project_id)


@app.post("/api/rag/restore")
async def restore_rag_backup(req: RagRestoreRequest) -> dict[str, Any]:
    if req.bundle:
        bundle = req.bundle
        source_ref = "upload://json"
    elif req.backup_name:
        safe_name = req.backup_name.replace("\\", "/").split("/")[-1]
        bpath = _rag_backups_dir() / safe_name
        if not bpath.exists():
            raise HTTPException(status_code=404, detail=f"Backup '{safe_name}' not found.")
        bundle = json.loads(bpath.read_text(encoding="utf-8"))
        source_ref = str(bpath)
    else:
        raise HTTPException(status_code=400, detail="Provide backup_name or JSON bundle.")

    restored_novels = 0
    restored_chapters = 0
    skipped_chapters = 0
    restored_chunks = 0

    async with db_service.session() as session:
        existing_hashes = {
            r[0]
            for r in (await session.execute(select(IngestedChapterModel.content_hash))).all()
            if r[0]
        }
        for n in bundle.get("novels", []):
            if not await session.get(IngestedNovelModel, n["novel_id"]):
                session.add(
                    IngestedNovelModel(
                        novel_id=n["novel_id"],
                        project_id=n.get("project_id", "default-novel"),
                        title=n.get("title", "Restored Novel"),
                        source_url=n.get("source_url"),
                        source_domain=n.get("source_domain"),
                        source_type=n.get("source_type", "restore"),
                        is_raw=bool(n.get("is_raw", False)),
                        total_chapters=int(n.get("total_chapters", 0)),
                        genres_json=n.get("genres_json", []),
                    )
                )
                restored_novels += 1
        for c in bundle.get("chapters", []):
            h = c.get("content_hash", "")
            if h and h in existing_hashes:
                skipped_chapters += 1
                continue
            existing_hashes.add(h)
            session.add(
                IngestedChapterModel(
                    novel_id=c["novel_id"],
                    project_id=c.get("project_id", "default-novel"),
                    chapter_index=int(c.get("chapter_index", 1)),
                    chapter_url=c.get("chapter_url"),
                    title=c.get("title", "Restored Chapter"),
                    content_hash=h,
                    raw_text=c.get("raw_text", ""),
                    translated_text=c.get("translated_text"),
                    is_translated=bool(c.get("is_translated", False)),
                    metadata_tags_json=c.get("metadata_tags_json", []),
                    genres_json=c.get("genres_json", []),
                    word_count=int(c.get("word_count", 0)),
                )
            )
            restored_chapters += 1
        for k in bundle.get("chunks", []):
            await session.merge(
                LoreChunkModel(
                    chunk_id=k["chunk_id"],
                    project_id=k.get("project_id", "default-novel"),
                    novel_id=k.get("novel_id", ""),
                    chapter_index=int(k.get("chapter_index", 1)),
                    title=k.get("title", ""),
                    text_content=k.get("text_content", ""),
                    genres_json=k.get("genres_json", []),
                    metadata_tags_json=k.get("metadata_tags_json", []),
                    embedding_json=k.get("embedding_json", []),
                )
            )
            restored_chunks += 1

    await record_rag_feed_log(
        project_id=str(bundle.get("project_id") or "default-novel"),
        novel_id=None,
        source_type="restore",
        source_ref=source_ref,
        title="RAG Backup Restore",
        items_added=restored_chapters,
        duplicates_skipped=skipped_chapters,
        chunks_indexed=restored_chunks,
        notes=f"Restored {restored_novels} novel(s) from {source_ref}",
    )
    return {
        "status": "restored",
        "novels_restored": restored_novels,
        "chapters_restored": restored_chapters,
        "chapters_skipped": skipped_chapters,
        "chunks_restored": restored_chunks,
    }


@app.delete("/api/rag/novel/{novel_id}")
async def delete_ingested_novel(novel_id: str) -> dict[str, Any]:
    async with db_service.session() as session:
        await session.execute(delete(LoreChunkModel).where(LoreChunkModel.novel_id == novel_id))
        await session.execute(
            delete(IngestedChapterModel).where(IngestedChapterModel.novel_id == novel_id)
        )
        await session.execute(
            delete(IngestedNovelModel).where(IngestedNovelModel.novel_id == novel_id)
        )
    return {"status": "deleted", "novel_id": novel_id}


# ---------------------------------------------------------------------------
# Universal Manuscript Workspace (Zettlr / Markdown / Text + Backups & Undo)
# ---------------------------------------------------------------------------
@app.post("/api/workspace/list")
async def list_workspace_chapters(req: WorkspaceListRequest) -> dict[str, Any]:
    try:
        return workspace_manager.list_chapters(req.workspace_path)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/workspace/read")
async def read_workspace_chapter(req: WorkspaceReadRequest) -> dict[str, Any]:
    try:
        return workspace_manager.read_chapter(req.workspace_path, req.relative_path)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/workspace/write")
async def write_workspace_chapter(req: WorkspaceWriteRequest) -> dict[str, Any]:
    try:
        return workspace_manager.write_chapter_with_backup(
            workspace_path=req.workspace_path,
            relative_path=req.relative_path,
            new_body=req.content,
            preserve_frontmatter=req.preserve_frontmatter,
        )
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/workspace/undo")
async def undo_workspace_chapter(req: WorkspaceUndoRequest) -> dict[str, Any]:
    try:
        return workspace_manager.undo_chapter_backup(
            workspace_path=req.workspace_path,
            relative_path=req.relative_path,
            backup_name=req.backup_name,
        )
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/workspace/plot-till-now")
async def summarize_workspace_plot(req: WorkspacePlotRequest) -> dict[str, Any]:
    try:
        return await workspace_manager.build_plot_till_now(
            workspace_path=req.workspace_path,
            max_chapters=req.max_chapters,
            use_uncensored=req.use_uncensored,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Manuscript Parallel Editor & Paragraph Undo
# ---------------------------------------------------------------------------
@app.post("/api/editor/process-chapter")
async def process_chapter_paragraphs(req: ChapterEditRequest) -> dict[str, Any]:
    style_ref = ""
    if req.use_rag and req.style_mode != "none":
        sample = "\n".join(req.paragraphs[:3])
        vec = await embed_text_with_fallback(sample)
        style_ref = await lore_engine.retrieve_genre_context(
            project_id=req.project_id,
            query_vector=vec,
            genre_tag=req.genre_tag,
            limit=2,
            use_rag=True,
        )
    results = await manuscript_editor.process_chapter_in_parallel(
        project_id=req.project_id,
        chapter_id=req.chapter_id,
        paragraphs=req.paragraphs,
        instruction=req.instruction,
        genre_tag=req.genre_tag,
        use_uncensored_model=req.use_uncensored_model,
        author_agent_id=req.author_agent_id,
        style_reference=style_ref,
        style_mode=req.style_mode,
    )
    return {"project_id": req.project_id, "chapter_id": req.chapter_id, "paragraphs": results}


@app.post("/api/editor/undo-paragraph")
async def undo_paragraph(req: UndoParagraphRequest) -> dict[str, Any]:
    return await manuscript_editor.undo_paragraph_to_version(
        project_id=req.project_id,
        chapter_id=req.chapter_id,
        paragraph_index=req.paragraph_index,
        target_version=req.target_version,
    )


@app.post("/api/rl/implicit-feedback")
async def submit_implicit_edit_feedback(req: ImplicitEditFeedbackRequest) -> dict[str, Any]:
    updated = await feedback_engine.process_implicit_edit_distance(
        agent_id=req.agent_id,
        agent_draft=req.agent_draft,
        author_final_text=req.author_final_text,
    )
    return {"agent_id": req.agent_id, "updated_traits": updated}


# ---------------------------------------------------------------------------
# DAG Plotline Designer & Lore Auditor
# ---------------------------------------------------------------------------
@app.post("/api/plot/dag/create")
async def create_plot_dag(req: PlotDAGCreateRequest) -> dict[str, Any]:
    rag_ctx = ""
    if req.use_rag:
        vec = await embed_text_with_fallback(req.command)
        rag_ctx = await lore_engine.retrieve_genre_context(
            project_id=req.project_id,
            query_vector=vec,
            genre_tag=req.genre_tag,
            metadata_tags=req.metadata_tags or None,
            limit=4,
            use_rag=True,
        )
    return await plot_dag_engine.create_and_optionally_run(
        project_id=req.project_id,
        command=req.command,
        genre_tag=req.genre_tag,
        horizon_chapters=req.horizon_chapters,
        filler_ratio=req.filler_ratio,
        include_fillers=req.include_fillers,
        automation_mode=req.automation_mode,
        use_rag=req.use_rag,
        style_mode=req.style_mode,
        use_uncensored=req.use_uncensored,
        existing_plot_summary=req.existing_plot_summary,
        rag_reference_context=rag_ctx,
    )


@app.post("/api/plot/dag/execute")
async def execute_plot_dag(req: PlotDAGExecuteRequest) -> dict[str, Any]:
    try:
        return await plot_dag_engine.execute_saved_dag(
            dag_id=req.dag_id,
            genre_tag=req.genre_tag,
            use_uncensored=req.use_uncensored,
            existing_plot_summary=req.existing_plot_summary,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/plot/dag/select-option")
async def select_plot_dag_option(req: PlotDAGSelectOptionRequest) -> dict[str, Any]:
    try:
        return await plot_dag_engine.select_branch_option(req.dag_id, req.option_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/plot/dag/list")
async def list_plot_dags(project_id: str | None = None) -> list[dict[str, Any]]:
    async with db_service.session() as session:
        stmt = select(PlotDAGModel).order_by(desc(PlotDAGModel.created_at)).limit(20)
        if project_id:
            stmt = stmt.where(PlotDAGModel.project_id == project_id)
        rows = (await session.execute(stmt)).scalars().all()
        return [
            {
                "dag_id": d.dag_id,
                "project_id": d.project_id,
                "title": d.title,
                "command": d.command,
                "horizon_chapters": d.horizon_chapters,
                "filler_ratio": d.filler_ratio,
                "automation_mode": d.automation_mode,
                "use_rag": d.use_rag,
                "style_mode": d.style_mode,
                "status": d.status,
                "nodes": d.nodes_json or [],
                "options": d.options_json or [],
                "selected_option_id": d.selected_option_id,
            }
            for d in rows
        ]


@app.post("/api/lore/character")
async def save_character_profile(req: CharacterProfileRequest) -> dict[str, Any]:
    return await lore_engine.upsert_character_profile(
        project_id=req.project_id,
        name=req.name,
        realm_or_rank=req.realm_or_rank,
        traits=req.traits,
        faction=req.faction,
        relationships=req.relationships,
    )


@app.post("/api/lore/audit-and-predict")
async def audit_and_predict_plot(req: AuditAndPredictRequest) -> dict[str, Any]:
    rag_ctx = ""
    if req.use_rag:
        vec = await embed_text_with_fallback(req.draft_text[:1000])
        rag_ctx = await lore_engine.retrieve_genre_context(
            project_id=req.project_id,
            query_vector=vec,
            genre_tag=req.genre_tag,
            limit=3,
            use_rag=True,
        )
    audit, predictions = await asyncio.gather(
        lore_engine.audit_chapter_continuity_and_development(
            req.project_id, req.draft_text, req.genre_tag, use_uncensored=req.use_uncensored
        ),
        lore_engine.predict_next_chapters_and_plotline(
            req.project_id,
            req.draft_text[:1500],
            req.genre_tag,
            horizon_chapters=req.horizon_chapters,
            use_rag=req.use_rag,
            style_mode=req.style_mode,
            rag_context=rag_ctx,
            use_uncensored=req.use_uncensored,
        ),
    )
    return {"continuity_audit": audit, "plot_predictions": predictions}


# ---------------------------------------------------------------------------
# WebSocket Multiplexer (Works in both Docker/Redis AND Zero-Docker Local Mode)
# ---------------------------------------------------------------------------
@app.websocket("/ws/stream")
async def websocket_multiplexer(websocket: WebSocket) -> None:
    await websocket.accept()
    queue = db_service.local_bus.subscribe()
    try:
        while True:
            event = await queue.get()
            await websocket.send_json(event)
    except WebSocketDisconnect:
        pass
    finally:
        db_service.local_bus.unsubscribe(queue)
