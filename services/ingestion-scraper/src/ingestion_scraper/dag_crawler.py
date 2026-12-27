# omniscribe-studio/services/ingestion-scraper/src/ingestion_scraper/dag_crawler.py
from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlparse

import httpx
import litellm
import structlog
from bs4 import BeautifulSoup
from qdrant_client.http import models as qmodels
from shared_core.config import settings
from shared_core.enterprise_database_service import (
    CrawlJobModel,
    IngestedChapterModel,
    IngestedNovelModel,
    LoreChunkModel,
    RagFeedLogModel,
    db_service,
)
from shared_core.model_registry import runtime_settings
from sqlalchemy import select
from translation_pipeline.translator import dao_translator

from ingestion_scraper.site_adapters import (
    DomainSpecificExtractor,
    decode_html_bytes,
    detect_anti_bot_gate,
)

logger = structlog.get_logger(__name__)

CJK_REGEX = re.compile(r"[\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]")
CHAPTER_NUM_RE = re.compile(r"(?:chapter|ch\.?|第)\s*([0-9]+)", re.IGNORECASE)

METADATA_TAG_KEYS: tuple[str, ...] = (
    "character_description",
    "scenario",
    "worldbuilding",
    "dialogue",
    "combat_action",
    "cultivation_system",
    "romance_mature",
    "plot_twist",
    "filler_slice_of_life",
)

BROWSER_LIKE_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,zh-TW;q=0.8,en;q=0.7",
}


def compute_content_hash(text: str) -> str:
    normalized = re.sub(r"\s+", "", text.strip().lower())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def extract_chapter_number(title: str, fallback: int) -> int:
    m = CHAPTER_NUM_RE.search(title or "")
    if m:
        return int(m.group(1))
    return fallback


async def embed_text_with_fallback(text: str) -> list[float]:
    """Calls Ollama embedding API (bge-m3 / nomic-embed-text), falling back to deterministic hash vector."""
    embed_model = str(runtime_settings.get("embedding_model") or settings.EMBEDDING_MODEL)
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(
                f"{runtime_settings.ollama_url}/api/embeddings",
                json={"model": embed_model, "prompt": text[:4000]},
            )
            if resp.status_code == 200:
                vec = resp.json().get("embedding")
                if isinstance(vec, list) and len(vec) >= 64:
                    return [float(v) for v in vec]
    except Exception:
        pass
    digest = hashlib.sha512(text.encode("utf-8")).digest()
    dim = settings.EMBEDDING_DIM
    repeats = (dim // len(digest)) + 1
    raw_bytes = (digest * repeats)[:dim]
    return [((b / 255.0) * 2.0 - 1.0) for b in raw_bytes]


def heuristic_metadata_tags(text: str) -> list[str]:
    """Fast deterministic metadata tagger for characters, scenarios, combat, dialogue, etc."""
    sample = text.lower()
    tags: list[str] = []
    if any(k in sample for k in ("eyes", "hair", "robe", "appearance", "tall", "muscular", "容貌", "黑发", "衣袍", "眼神", "身材")):
        tags.append("character_description")
    if any(k in sample for k in ("hall", "forest", "mountain", "city", "room", "night", "rain", "大殿", "森林", "山峰", "客栈", "夜幕")):
        tags.append("scenario")
    if any(k in sample for k in ("sect", "empire", "continent", "rule", "history", "legend", "宗门", "王朝", "大陆", "传说", "势力")):
        tags.append("worldbuilding")
    if sample.count('"') >= 2 or sample.count("“") >= 1 or "「" in sample:
        tags.append("dialogue")
    if any(k in sample for k in ("sword", "blade", "strike", "blood", "punch", "dodge", "kill", "剑气", "刀", "轰", "杀", "鲜血", "战斗")):
        tags.append("combat_action")
    if any(k in sample for k in ("qi", "dantian", "realm", "tribulation", "breakthrough", "灵气", "丹田", "境界", "突破", "天劫", "修炼")):
        tags.append("cultivation_system")
    if any(k in sample for k in ("kiss", "bed", "intimate", "desire", "embrace", "sensual", "亲吻", "床", "温柔", "旖旎", "喘息")):
        tags.append("romance_mature")
    if any(k in sample for k in ("betray", "secret", "shocked", "truth", "unexpected", "背叛", "真相", "竟是", "秘密", "反转")):
        tags.append("plot_twist")
    if any(k in sample for k in ("tea", "market", "cook", "rest", "laugh", "daily", "喝茶", "集市", "闲聊", "吃饭", "日常")):
        tags.append("filler_slice_of_life")
    return tags or ["scenario"]


async def classify_metadata_and_genres(
    sample_text: str, use_uncensored: bool = False
) -> tuple[list[str], list[str]]:
    """Uses targeted censored/uncensored model to assign metadata tags + genre tags, with deterministic fallback."""
    meta = heuristic_metadata_tags(sample_text)
    role_key = "uncensored_model" if use_uncensored else "tagger_model"
    model_id = runtime_settings.litellm_model(role_key)
    try:
        resp = await litellm.acompletion(
            model=model_id,
            api_base=runtime_settings.openai_base_url,
            api_key=str(runtime_settings.get("llm_api_key", "ollama")),
            messages=[
                {
                    "role": "system",
                    "content": (
                        "Classify the novel excerpt into JSON with keys 'genres' (1-3 lowercase strings from: "
                        "xianxia,wuxia,martial_arts,wizardry,horror,urban,fantasy,cyberpunk,steampunk,medieval,dark_romance,sci_fi) "
                        f"and 'metadata_tags' (1-4 strings from: {','.join(METADATA_TAG_KEYS)}). Output JSON only."
                    ),
                },
                {"role": "user", "content": sample_text[:1500]},
            ],
            temperature=0.1,
            max_tokens=120,
            timeout=25.0,
        )
        raw = (resp.choices[0].message.content or "").strip()
        m = re.search(r"\{.*\}", raw, re.DOTALL)
        parsed = json.loads(m.group(0) if m else raw)
        genres = [str(g).strip().lower() for g in parsed.get("genres", []) if str(g).strip()]
        ai_tags = [
            str(t).strip().lower()
            for t in parsed.get("metadata_tags", [])
            if str(t).strip().lower() in METADATA_TAG_KEYS
        ]
        merged_tags = list(dict.fromkeys(ai_tags + meta))[:5]
        return (genres or ["fantasy"]), (merged_tags or meta)
    except Exception:
        lowered = sample_text.lower()
        genres: list[str] = []
        if any(k in lowered for k in ("qi", "dantian", "immortal", "修真", "长生", "灵气", "修仙")):
            genres.append("xianxia")
        if any(k in lowered for k in ("jianghu", "martial", "sword", "江湖", "武林", "宗师")):
            genres.append("wuxia")
        if any(k in lowered for k in ("spell", "mana", "wizard", "arcane", "魔法", "巫师")):
            genres.append("wizardry")
        if any(k in lowered for k in ("corpse", "ghost", "terror", "horror", "诡异", "恐怖")):
            genres.append("horror")
        return (genres or ["fantasy"]), meta


class DynamicDAGCrawler:
    """
    Executes a structured, observable DAG crawl pipeline from a novel profile/TOC page:
      1. inspect_profile      -> fetch HTML (direct or optional user-supplied Firecrawl/FlareSolverr)
      2. generate_dag_plan    -> ask censored/uncensored model to propose selector & strategy hints
      3. discover_chapters    -> extract ordered chapter URLs (handles nested TOC pages)
      4. deduplicate_manifest -> skip chapters already stored in DB (100->200 adds only 101..200)
      5. fetch_chapters       -> bounded retries & circuit breaker; reports honest failure if blocked
      6. tag_metadata         -> label character_description, scenario, worldbuilding, combat, etc.
      7. translate_raws       -> translate raw non-English chapters using targeted translation model
      8. index_vectors        -> optionally store chunks into Qdrant and/or local SQLite vector table
    """

    def __init__(self) -> None:
        self.max_trials = int(settings.MAX_CRAWL_TRIALS)
        self.timeout_s = float(settings.CRAWL_TIMEOUT_SECONDS)

    async def _fetch_page(
        self,
        url: str,
        use_firecrawl: bool = False,
        use_flaresolverr: bool = False,
    ) -> tuple[str, str | None, int]:
        """
        Attempts to fetch HTML cleanly within bounded trials.
        Returns (html_text, failure_reason_or_none, trials_used).
        Never attempts to solve or bypass CAPTCHAs/anti-bot challenges itself.
        """
        adapter = DomainSpecificExtractor.resolve_adapter(url)
        encoding_hint = adapter.encoding_hint if adapter else "utf-8"
        last_error: str | None = None
        trials = 0

        async with httpx.AsyncClient(
            timeout=self.timeout_s,
            follow_redirects=True,
            headers=BROWSER_LIKE_HEADERS,
        ) as client:
            for attempt in range(1, self.max_trials + 1):
                trials = attempt
                # 1. Direct HTTP fetch first
                try:
                    resp = await client.get(url)
                    html = decode_html_bytes(
                        resp.content,
                        content_type=resp.headers.get("content-type", ""),
                        encoding_hint=encoding_hint,
                    )
                    gate = detect_anti_bot_gate(resp.status_code, html, dict(resp.headers))
                    if gate:
                        last_error = gate
                        logger.warning("crawler.anti_bot_detected", url=url, attempt=attempt, gate=gate)
                    elif resp.status_code == 200 and len(html.strip()) > 100:
                        return html, None, trials
                    else:
                        last_error = f"HTTP {resp.status_code} (insufficient content)"
                except Exception as exc:
                    last_error = f"Network error: {type(exc).__name__}: {exc}"

                # 2. Optional user-configured Firecrawl endpoint (if explicitly supplied)
                firecrawl_url = str(runtime_settings.get("firecrawl_api_url") or "").strip()
                if use_firecrawl and firecrawl_url:
                    try:
                        headers = {"Content-Type": "application/json"}
                        api_key = str(runtime_settings.get("firecrawl_api_key") or "").strip()
                        if api_key and api_key != "***configured***":
                            headers["Authorization"] = f"Bearer {api_key}"
                        endpoint = firecrawl_url.rstrip("/")
                        if not endpoint.endswith("/scrape"):
                            endpoint = f"{endpoint}/v1/scrape"
                        fc_resp = await client.post(
                            endpoint,
                            headers=headers,
                            json={"url": url, "formats": ["rawHtml", "html"]},
                        )
                        if fc_resp.status_code == 200:
                            payload = fc_resp.json().get("data", {})
                            html = payload.get("rawHtml") or payload.get("html") or ""
                            gate = detect_anti_bot_gate(200, html)
                            if html and not gate:
                                return html, None, trials
                            if gate:
                                last_error = f"Firecrawl returned challenge page: {gate}"
                        else:
                            last_error = f"Firecrawl endpoint HTTP {fc_resp.status_code}"
                    except Exception as exc:
                        last_error = f"Firecrawl error: {exc}"

                # 3. Optional user-configured FlareSolverr service (if explicitly enabled)
                flaresolverr_url = str(runtime_settings.get("flaresolverr_url") or "").strip()
                if use_flaresolverr and flaresolverr_url:
                    try:
                        fs_resp = await client.post(
                            flaresolverr_url,
                            json={"cmd": "request.get", "url": url, "maxTimeout": 25000},
                            timeout=30.0,
                        )
                        if fs_resp.status_code == 200:
                            sol = fs_resp.json().get("solution", {})
                            html = sol.get("response", "") or ""
                            status = int(sol.get("status", 200))
                            gate = detect_anti_bot_gate(status, html)
                            if html and not gate:
                                return html, None, trials
                            if gate:
                                last_error = f"Extraction proxy still gated: {gate}"
                    except Exception as exc:
                        last_error = f"{last_error or ''} | FlareSolverr unavailable: {exc}".strip(" |")

                # If explicitly blocked by anti-bot and no external service succeeded, don't spin needlessly
                if last_error and "challenge" in last_error.lower() and not (use_firecrawl and firecrawl_url) and not (use_flaresolverr and flaresolverr_url):
                    break

        return "", (last_error or "Failed to retrieve target page after bounded retries."), trials

    async def _propose_selectors_with_model(
        self, url: str, html: str, use_uncensored: bool
    ) -> dict[str, str]:
        """Asks the selected censored/uncensored model to inspect stripped DOM hints and suggest selectors."""
        soup = BeautifulSoup(html, "html.parser")
        # Keep snippet tiny so low-RAM CPU models answer swiftly
        candidates: list[str] = []
        for tag in soup.find_all(["div", "ul", "article", "section", "h1"], limit=40):
            tid = tag.get("id")
            cls = " ".join(tag.get("class") or [])
            links = len(tag.find_all("a"))
            txt_len = len(tag.get_text(strip=True))
            if tid or cls:
                candidates.append(f"<{tag.name} id='{tid or ''}' class='{cls[:40]}' links={links} chars={txt_len}>")
        if not candidates:
            return {}

        role_key = "uncensored_model" if use_uncensored else "prose_model"
        model_id = runtime_settings.litellm_model(role_key)
        try:
            resp = await litellm.acompletion(
                model=model_id,
                api_base=runtime_settings.openai_base_url,
                api_key=str(runtime_settings.get("llm_api_key", "ollama")),
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "Given HTML container summaries from a novel site, return JSON with CSS selector hints: "
                            '{"title": "...", "content": "...", "chapter_links": "..."}. '
                            "Return empty strings if unsure. JSON only."
                        ),
                    },
                    {
                        "role": "user",
                        "content": f"URL: {url}\nContainers:\n" + "\n".join(candidates[:25]),
                    },
                ],
                temperature=0.0,
                max_tokens=160,
                timeout=20.0,
            )
            raw = resp.choices[0].message.content or ""
            m = re.search(r"\{.*\}", raw, re.DOTALL)
            data = json.loads(m.group(0) if m else raw)
            return {
                k: str(v).strip()
                for k, v in data.items()
                if k in {"title", "content", "chapter_links"} and v
            }
        except Exception:
            return {}

    async def inspect_novel_url(
        self,
        project_id: str,
        url: str,
        use_firecrawl: bool = True,
        use_flaresolverr: bool = False,
    ) -> dict[str, Any]:
        """Inspects a profile/TOC URL first, reports total chapters, and flags ones already in DB history."""
        domain = urlparse(url).netloc.lower()
        novel_id = hashlib.sha1(f"{project_id}:{domain}:{url.split('?')[0].rstrip('/')}".encode()).hexdigest()[:16]
        profile_html, err, trials = await self._fetch_page(
            url, use_firecrawl=use_firecrawl, use_flaresolverr=use_flaresolverr
        )
        if err or not profile_html:
            return {
                "ok": False,
                "url": url,
                "novel_id": novel_id,
                "error": err or "Unable to fetch profile page.",
                "trials_used": trials,
                "total_chapters": 0,
                "already_crawled": 0,
                "new_chapters": 0,
                "chapters_preview": [],
            }

        profile = DomainSpecificExtractor.extract_profile_metadata(url, profile_html)
        novel_title = str(profile.get("title") or domain)
        links = DomainSpecificExtractor.discover_chapter_links(url, profile_html)
        toc_url = profile.get("toc_url")
        if isinstance(toc_url, str) and toc_url != url:
            toc_html, toc_err, toc_trials = await self._fetch_page(
                toc_url, use_firecrawl=use_firecrawl, use_flaresolverr=use_flaresolverr
            )
            trials += toc_trials
            if toc_html and not toc_err:
                toc_links = DomainSpecificExtractor.discover_chapter_links(toc_url, toc_html)
                if len(toc_links) > len(links):
                    links = toc_links

        if not links:
            _, sample_paras = DomainSpecificExtractor.extract_title_and_paragraphs(url, profile_html)
            if len(sample_paras) >= 3:
                links = [{"url": url, "title": novel_title}]

        async with db_service.session() as session:
            res = await session.execute(
                select(IngestedChapterModel.chapter_url, IngestedChapterModel.novel_id, IngestedChapterModel.title).where(
                    IngestedChapterModel.project_id == project_id
                )
            )
            rows = res.all()
            existing_urls = {r[0] for r in rows if r[0]}
            existing_titles = {(r[1], r[2].strip().lower()) for r in rows if r[2]}

        already_count = 0
        preview: list[dict[str, Any]] = []
        for idx, item in enumerate(links, start=1):
            seen = item["url"] in existing_urls or (novel_id, item["title"].strip().lower()) in existing_titles
            if seen:
                already_count += 1
            if idx <= 25 or idx > len(links) - 5:
                preview.append({"index": idx, "title": item["title"], "url": item["url"], "already_crawled": seen})

        return {
            "ok": True,
            "url": url,
            "novel_id": novel_id,
            "novel_title": novel_title,
            "trials_used": trials,
            "total_chapters": len(links),
            "already_crawled": already_count,
            "new_chapters": max(0, len(links) - already_count),
            "first_title": links[0]["title"] if links else "",
            "last_title": links[-1]["title"] if links else "",
            "chapters_preview": preview,
        }

    async def crawl_novel_dag(
        self,
        project_id: str,
        url: str,
        max_chapters: int = 20,
        crawl_mode: str = "count",  # "count" | "all" | "range"
        range_start: int | None = None,
        range_end: int | None = None,
        use_firecrawl: bool = True,
        use_flaresolverr: bool = False,
        translate_if_raw: bool = True,
        use_uncensored: bool = False,
        index_in_rag: bool = True,
        use_ai_selector_plan: bool = True,
    ) -> dict[str, Any]:
        job_id = str(uuid.uuid4())[:12]
        domain = urlparse(url).netloc.lower()
        novel_id = hashlib.sha1(f"{project_id}:{domain}:{url.split('?')[0].rstrip('/')}".encode()).hexdigest()[:16]

        dag_nodes: list[dict[str, Any]] = [
            {"id": "inspect_profile", "label": "Inspect Profile Page", "status": "pending", "detail": ""},
            {"id": "ai_selector_plan", "label": "Build AI Selector Plan", "status": "pending", "detail": ""},
            {"id": "discover_chapters", "label": "Discover Chapter Links", "status": "pending", "detail": ""},
            {"id": "deduplicate_manifest", "label": "Deduplicate Existing Chapters", "status": "pending", "detail": ""},
            {"id": "fetch_chapters", "label": "Fetch New Chapters", "status": "pending", "detail": ""},
            {"id": "tag_metadata", "label": "Tag Metadata & Genres", "status": "pending", "detail": ""},
            {"id": "translate_raws", "label": "Translate Raw Text", "status": "pending", "detail": ""},
            {"id": "index_vectors", "label": "Optional RAG Vector Index", "status": "pending", "detail": ""},
        ]

        async def _set_node(node_id: str, status: str, detail: str, progress: float) -> None:
            for n in dag_nodes:
                if n["id"] == node_id:
                    n["status"] = status
                    n["detail"] = detail
            await db_service.emit_live_telemetry(
                service="dag-crawler",
                event_type=f"dag_{node_id}",
                message=f"[{job_id}] {node_id} -> {status}: {detail}",
                progress=progress,
                metadata={"job_id": job_id, "dag_nodes": dag_nodes},
            )

        async with db_service.session() as session:
            session.add(
                CrawlJobModel(
                    job_id=job_id,
                    project_id=project_id,
                    novel_id=novel_id,
                    url=url,
                    status="running",
                    dag_plan_json=dag_nodes,
                )
            )

        # Node 1: Inspect profile page
        await _set_node("inspect_profile", "running", f"Probing {url}", 0.08)
        profile_html, err, trials = await self._fetch_page(
            url, use_firecrawl=use_firecrawl, use_flaresolverr=use_flaresolverr
        )
        if err or not profile_html:
            reason = err or "Unable to fetch novel profile page."
            await _set_node("inspect_profile", "failed", reason, 1.0)
            return await self._finalize_failed_job(job_id, url, dag_nodes, trials, reason)

        profile = DomainSpecificExtractor.extract_profile_metadata(url, profile_html)
        novel_title = str(profile.get("title") or domain)
        await _set_node("inspect_profile", "done", f"Loaded '{novel_title}' in {trials} trial(s)", 0.16)

        # Node 2: AI Selector Plan
        custom_selectors: dict[str, str] = {}
        if use_ai_selector_plan:
            await _set_node("ai_selector_plan", "running", "Inspecting DOM structure with targeted model", 0.22)
            custom_selectors = await self._propose_selectors_with_model(
                url, profile_html, use_uncensored=use_uncensored
            )
            detail = (
                f"Suggested selectors: {list(custom_selectors.keys())}"
                if custom_selectors
                else "Using universal heuristic + adapter selectors"
            )
            await _set_node("ai_selector_plan", "done", detail, 0.30)
        else:
            await _set_node("ai_selector_plan", "skipped", "AI selector step skipped", 0.30)

        # Node 3: Discover chapters (profile page first, then linked TOC page if needed)
        await _set_node("discover_chapters", "running", "Extracting ordered chapter list", 0.36)
        links = DomainSpecificExtractor.discover_chapter_links(
            url,
            profile_html,
            custom_link_selector=custom_selectors.get("chapter_links"),
        )
        toc_url = profile.get("toc_url")
        if isinstance(toc_url, str) and toc_url != url:
            toc_html, toc_err, toc_trials = await self._fetch_page(
                toc_url, use_firecrawl=use_firecrawl, use_flaresolverr=use_flaresolverr
            )
            trials += toc_trials
            if toc_html and not toc_err:
                toc_links = DomainSpecificExtractor.discover_chapter_links(
                    toc_url,
                    toc_html,
                    custom_link_selector=custom_selectors.get("chapter_links"),
                )
                if len(toc_links) > len(links):
                    links = toc_links

        # If submitted URL is a direct chapter page instead of profile/TOC, treat it as 1 chapter
        single_page_mode = False
        if not links:
            _, sample_paras = DomainSpecificExtractor.extract_title_and_paragraphs(
                url, profile_html, custom_selectors=custom_selectors
            )
            if len(sample_paras) >= 3:
                links = [{"url": url, "title": novel_title}]
                single_page_mode = True
            else:
                reason = "Page loaded, but no chapter links or readable chapter prose could be discovered."
                await _set_node("discover_chapters", "failed", reason, 1.0)
                return await self._finalize_failed_job(job_id, url, dag_nodes, trials, reason)

        await _set_node("discover_chapters", "done", f"Discovered {len(links)} candidate chapter(s)", 0.44)

        # Node 4: Apply user selection (all / range / count) & deduplicate against DB history
        await _set_node("deduplicate_manifest", "running", "Checking DB for already-ingested chapters", 0.50)
        async with db_service.session() as session:
            res = await session.execute(
                select(IngestedChapterModel).where(IngestedChapterModel.project_id == project_id)
            )
            existing_rows = list(res.scalars().all())
            existing_urls = {r.chapter_url for r in existing_rows if r.chapter_url}
            existing_hashes = {r.content_hash for r in existing_rows if r.content_hash}
            existing_titles = {
                (r.novel_id, r.title.strip().lower()) for r in existing_rows if r.title
            }

        mode = (crawl_mode or "count").strip().lower()
        if mode == "range":
            start_idx = max(1, int(range_start or 1))
            end_idx = int(range_end or len(links))
            if end_idx < start_idx:
                start_idx, end_idx = end_idx, start_idx
            candidate_links = links[start_idx - 1 : end_idx]
        else:
            candidate_links = links

        pending_links: list[dict[str, str]] = []
        skipped_dups = 0
        for item in candidate_links:
            c_url = item["url"]
            c_title = item["title"].strip().lower()
            if c_url in existing_urls or (novel_id, c_title) in existing_titles:
                skipped_dups += 1
                continue
            pending_links.append(item)
            if mode == "count" and len(pending_links) >= max_chapters:
                break

        await _set_node(
            "deduplicate_manifest",
            "done",
            f"Mode={mode} · {len(pending_links)} new chapter(s) queued, {skipped_dups} duplicate(s) skipped",
            0.56,
        )

        # Node 5: Fetch chapters with bounded failure circuit breaker
        await _set_node("fetch_chapters", "running", f"Fetching up to {len(pending_links)} chapter(s)", 0.62)
        saved_chapters: list[dict[str, Any]] = []
        failed_chapters = 0
        consecutive_failures = 0
        any_raw = False
        all_genres: set[str] = set()

        for offset, item in enumerate(pending_links, start=1):
            c_url = item["url"]
            if single_page_mode and c_url == url:
                ch_html, ch_err, ch_trials = profile_html, None, 0
            else:
                ch_html, ch_err, ch_trials = await self._fetch_page(
                    c_url, use_firecrawl=use_firecrawl, use_flaresolverr=use_flaresolverr
                )
            trials += ch_trials
            if ch_err or not ch_html:
                failed_chapters += 1
                consecutive_failures += 1
                if consecutive_failures >= 3:
                    reason = (
                        f"Aborted after 3 consecutive chapter fetch failures (last error: {ch_err}). "
                        "Stopping cleanly instead of looping."
                    )
                    await _set_node("fetch_chapters", "failed", reason, 1.0)
                    return await self._finalize_failed_job(
                        job_id,
                        url,
                        dag_nodes,
                        trials,
                        reason,
                        new_chapters=len(saved_chapters),
                        skipped_duplicates=skipped_dups,
                        failed_chapters=failed_chapters,
                    )
                continue

            consecutive_failures = 0
            title, paras = DomainSpecificExtractor.extract_title_and_paragraphs(
                c_url, ch_html, custom_selectors=custom_selectors
            )
            if not paras:
                failed_chapters += 1
                continue

            raw_text = "\n\n".join(paras)
            content_hash = compute_content_hash(raw_text)
            if content_hash in existing_hashes:
                skipped_dups += 1
                continue
            existing_hashes.add(content_hash)

            is_raw = bool(CJK_REGEX.search(raw_text[:1200]))
            if is_raw:
                any_raw = True
            ch_idx = extract_chapter_number(title, offset + skipped_dups)
            saved_chapters.append(
                {
                    "chapter_index": ch_idx,
                    "chapter_url": c_url,
                    "title": title,
                    "content_hash": content_hash,
                    "paragraphs": paras,
                    "raw_text": raw_text,
                    "is_raw": is_raw,
                }
            )

        if pending_links and not saved_chapters and skipped_dups == 0:
            reason = "All attempted chapter fetches failed or returned empty prose."
            await _set_node("fetch_chapters", "failed", reason, 1.0)
            return await self._finalize_failed_job(job_id, url, dag_nodes, trials, reason, failed_chapters=failed_chapters)

        await _set_node(
            "fetch_chapters",
            "done",
            f"Fetched {len(saved_chapters)} new chapter(s), {failed_chapters} failed, {skipped_dups} skipped",
            0.70,
        )

        # Node 6: Tag metadata & genres
        await _set_node("tag_metadata", "running", "Tagging character descriptions, scenarios, worldbuilding, dialogue", 0.78)
        for ch in saved_chapters:
            sample = "\n".join(ch["paragraphs"][:10])
            genres, meta_tags = await classify_metadata_and_genres(
                sample, use_uncensored=use_uncensored
            )
            ch["genres"] = genres
            ch["metadata_tags"] = meta_tags
            all_genres.update(genres)
        await _set_node("tag_metadata", "done", f"Tagged {len(saved_chapters)} chapter(s)", 0.84)

        # Node 7: Translate raw chapters via targeted translation model
        if translate_if_raw and any(ch["is_raw"] for ch in saved_chapters):
            await _set_node("translate_raws", "running", "Translating raw chapters with targeted MT model", 0.88)
            translated_ok = 0
            for ch in saved_chapters:
                if ch["is_raw"]:
                    report = await dao_translator.translate_chapter_with_report(
                        ch["paragraphs"],
                        genre_tag=ch["genres"][0],
                        use_uncensored=use_uncensored,
                    )
                    ch["translated_paragraphs"] = report["paragraphs"]
                    ch["translated_text"] = "\n\n".join(report["paragraphs"])
                    ch["is_translated"] = report["status"] in {"ok", "partial_fallback"}
                    ch["translation_model"] = report["model_used"]
                    if ch["is_translated"]:
                        translated_ok += 1
                else:
                    ch["translated_text"] = ch["raw_text"]
                    ch["is_translated"] = False
            await _set_node("translate_raws", "done", f"Translated {translated_ok} raw chapter(s)", 0.92)
        else:
            await _set_node("translate_raws", "skipped", "No raw translation needed or skipped by user", 0.92)

        # Persist novel & chapters
        async with db_service.session() as session:
            novel = await session.get(IngestedNovelModel, novel_id)
            if not novel:
                novel = IngestedNovelModel(
                    novel_id=novel_id,
                    project_id=project_id,
                    title=novel_title,
                    source_url=url,
                    source_domain=domain,
                    source_type="web",
                    is_raw=any_raw,
                    total_chapters=len(saved_chapters),
                    genres_json=sorted(all_genres) or ["fantasy"],
                )
                session.add(novel)
            else:
                novel.total_chapters = int(novel.total_chapters or 0) + len(saved_chapters)
                novel.last_crawled_at = datetime.now(UTC)
                novel.genres_json = sorted(set(novel.genres_json or []) | all_genres)

            for ch in saved_chapters:
                final_text = ch.get("translated_text") or ch["raw_text"]
                session.add(
                    IngestedChapterModel(
                        novel_id=novel_id,
                        project_id=project_id,
                        chapter_index=ch["chapter_index"],
                        chapter_url=ch["chapter_url"],
                        title=ch["title"],
                        content_hash=ch["content_hash"],
                        raw_text=ch["raw_text"],
                        translated_text=ch.get("translated_text"),
                        is_translated=bool(ch.get("is_translated", False)),
                        metadata_tags_json=ch["metadata_tags"],
                        genres_json=ch["genres"],
                        word_count=len(final_text.split()),
                    )
                )

        # Node 8: Optional RAG Vector Index (Qdrant + Local SQLite Fallback)
        chunks_indexed = 0
        if index_in_rag and saved_chapters:
            await _set_node("index_vectors", "running", "Indexing chunks with metadata tags into RAG store", 0.96)
            chunks_indexed = await index_chapters_to_rag(
                project_id=project_id,
                novel_id=novel_id,
                chapters=saved_chapters,
            )
            await _set_node("index_vectors", "done", f"Indexed {chunks_indexed} metadata-tagged chunk(s)", 1.0)
        else:
            await _set_node("index_vectors", "skipped", "RAG indexing skipped (optional)", 1.0)

        async with db_service.session() as session:
            job = await session.get(CrawlJobModel, job_id)
            if job:
                job.status = "completed"
                job.dag_plan_json = dag_nodes
                job.trials_used = trials
                job.new_chapters = len(saved_chapters)
                job.skipped_duplicates = skipped_dups
                job.failed_chapters = failed_chapters
                job.updated_at = datetime.now(UTC)

        await record_rag_feed_log(
            project_id=project_id,
            novel_id=novel_id,
            source_type="web",
            source_ref=url,
            title=novel_title,
            items_added=len(saved_chapters),
            duplicates_skipped=skipped_dups,
            chunks_indexed=chunks_indexed,
            genres=sorted(all_genres) or ["fantasy"],
            metadata_tags=sorted({t for ch in saved_chapters for t in (ch.get("metadata_tags") or [])}),
            notes=f"Crawl mode: {mode} · discovered {len(links)} total chapter(s)",
        )

        return {
            "job_id": job_id,
            "novel_id": novel_id,
            "novel_title": novel_title,
            "url": url,
            "status": "completed",
            "total_discovered": len(links),
            "new_chapters": len(saved_chapters),
            "skipped_duplicates": skipped_dups,
            "failed_chapters": failed_chapters,
            "chunks_indexed": chunks_indexed,
            "trials_used": trials,
            "dag_nodes": dag_nodes,
            "chapters": [
                {
                    "chapter_index": ch["chapter_index"],
                    "title": ch["title"],
                    "url": ch["chapter_url"],
                    "is_raw": ch["is_raw"],
                    "is_translated": bool(ch.get("is_translated", False)),
                    "genres": ch["genres"],
                    "metadata_tags": ch["metadata_tags"],
                    "preview": (ch.get("translated_text") or ch["raw_text"])[:320],
                }
                for ch in saved_chapters
            ],
        }

    async def _finalize_failed_job(
        self,
        job_id: str,
        url: str,
        dag_nodes: list[dict[str, Any]],
        trials: int,
        reason: str,
        new_chapters: int = 0,
        skipped_duplicates: int = 0,
        failed_chapters: int = 0,
    ) -> dict[str, Any]:
        async with db_service.session() as session:
            job = await session.get(CrawlJobModel, job_id)
            if job:
                job.status = "failed"
                job.dag_plan_json = dag_nodes
                job.trials_used = trials
                job.new_chapters = new_chapters
                job.skipped_duplicates = skipped_duplicates
                job.failed_chapters = failed_chapters
                job.failure_reason = reason
                job.updated_at = datetime.now(UTC)
        return {
            "job_id": job_id,
            "url": url,
            "status": "failed",
            "failure_reason": reason,
            "trials_used": trials,
            "new_chapters": new_chapters,
            "skipped_duplicates": skipped_duplicates,
            "failed_chapters": failed_chapters,
            "dag_nodes": dag_nodes,
        }


async def record_rag_feed_log(
    project_id: str,
    novel_id: str | None,
    source_type: str,
    source_ref: str,
    title: str,
    items_added: int,
    duplicates_skipped: int = 0,
    chunks_indexed: int = 0,
    genres: list[str] | None = None,
    metadata_tags: list[str] | None = None,
    notes: str = "",
) -> None:
    """Appends an immutable entry to rag_feed_logs so users always know what was fed and when."""
    async with db_service.session() as session:
        session.add(
            RagFeedLogModel(
                log_id=str(uuid.uuid4())[:12],
                project_id=project_id,
                novel_id=novel_id,
                source_type=source_type,
                source_ref=source_ref[:1024],
                title=title[:512],
                items_added=items_added,
                duplicates_skipped=duplicates_skipped,
                chunks_indexed=chunks_indexed,
                genres_json=genres or [],
                metadata_tags_json=metadata_tags or [],
                notes=notes,
            )
        )


async def index_chapters_to_rag(
    project_id: str,
    novel_id: str,
    chapters: list[dict[str, Any]],
) -> int:
    """Indexes 4-paragraph chunks into both Qdrant (if online) and local SQLite LoreChunkModel."""
    qdrant_points: list[qmodels.PointStruct] = []
    sqlite_rows: list[LoreChunkModel] = []

    for ch in chapters:
        source_paras = ch.get("translated_paragraphs") or ch.get("paragraphs") or []
        if not source_paras and ch.get("raw_text"):
            source_paras = [p.strip() for p in str(ch["raw_text"]).splitlines() if p.strip()]
        for i in range(0, len(source_paras), 4):
            chunk_text = "\n".join(source_paras[i : i + 4]).strip()
            if len(chunk_text) < 20:
                continue
            vec = await embed_text_with_fallback(chunk_text)
            chunk_id = str(
                uuid.uuid5(
                    uuid.NAMESPACE_DNS,
                    f"{project_id}:{novel_id}:{ch['chapter_index']}:{i}:{compute_content_hash(chunk_text)[:12]}",
                )
            )
            meta_tags = list(dict.fromkeys((ch.get("metadata_tags") or []) + heuristic_metadata_tags(chunk_text)))
            genres = ch.get("genres") or ["fantasy"]

            sqlite_rows.append(
                LoreChunkModel(
                    chunk_id=chunk_id,
                    project_id=project_id,
                    novel_id=novel_id,
                    chapter_index=int(ch["chapter_index"]),
                    title=str(ch["title"]),
                    text_content=chunk_text,
                    genres_json=genres,
                    metadata_tags_json=meta_tags,
                    embedding_json=vec,
                )
            )
            if db_service.qdrant_client and len(vec) == settings.EMBEDDING_DIM:
                qdrant_points.append(
                    qmodels.PointStruct(
                        id=chunk_id,
                        vector=vec,
                        payload={
                            "project_id": project_id,
                            "novel_id": novel_id,
                            "chapter_index": int(ch["chapter_index"]),
                            "title": str(ch["title"]),
                            "genres": genres,
                            "metadata_tags": meta_tags,
                            "text": chunk_text,
                        },
                    )
                )

    if sqlite_rows:
        async with db_service.session() as session:
            for row in sqlite_rows:
                await session.merge(row)

    if qdrant_points and db_service.qdrant_client:
        try:
            await db_service.qdrant_client.upsert(
                collection_name=settings.VECTOR_COLLECTION_NAME, points=qdrant_points
            )
        except Exception as exc:
            logger.warning("qdrant.upsert_failed_using_sqlite", error=str(exc))

    return len(sqlite_rows)


async def ingest_pasted_batch(
    project_id: str,
    title: str,
    raw_text: str,
    explicit_genre: str | None = None,
    metadata_tag_override: str | None = None,
    translate_if_raw: bool = True,
    use_uncensored: bool = False,
    index_in_rag: bool = True,
) -> dict[str, Any]:
    """
    Ingests messy copy-pasted text (character sheets, world notes, raw novel snippets,
    broken grammar/typos) in large batches with automatic deduplication and metadata tagging.
    """
    novel_id = hashlib.sha1(f"{project_id}:paste:{title.strip().lower()}".encode()).hexdigest()[:16]
    # Split on blank lines or common markdown/chapter dividers
    sections = [s.strip() for s in re.split(r"\n{2,}|^-{3,}$", raw_text, flags=re.MULTILINE) if len(s.strip()) > 3]
    if not sections and raw_text.strip():
        sections = [raw_text.strip()]

    async with db_service.session() as session:
        res = await session.execute(
            select(IngestedChapterModel.content_hash, IngestedChapterModel.raw_text).where(
                IngestedChapterModel.project_id == project_id
            )
        )
        existing_hashes: set[str] = set()
        for row_hash, row_raw in res.all():
            if row_hash:
                existing_hashes.add(row_hash)
            if row_raw:
                for prev_sec in re.split(r"\n{2,}", row_raw):
                    if len(prev_sec.strip()) > 3:
                        existing_hashes.add(compute_content_hash(prev_sec))

    accepted_paras: list[str] = []
    skipped = 0
    for sec in sections:
        h = compute_content_hash(sec)
        if h in existing_hashes:
            skipped += 1
            continue
        existing_hashes.add(h)
        accepted_paras.append(sec)

    if not accepted_paras:
        return {
            "novel_id": novel_id,
            "title": title,
            "status": "all_duplicates",
            "sections_ingested": 0,
            "skipped_duplicates": skipped,
            "chunks_indexed": 0,
        }

    joined = "\n\n".join(accepted_paras)
    is_raw = bool(CJK_REGEX.search(joined[:1500]))
    if explicit_genre:
        genres = [explicit_genre.lower()]
        meta_tags = heuristic_metadata_tags(joined)
    else:
        genres, meta_tags = await classify_metadata_and_genres(joined[:2000], use_uncensored=use_uncensored)

    if metadata_tag_override and metadata_tag_override in METADATA_TAG_KEYS:
        meta_tags = list(dict.fromkeys([metadata_tag_override] + meta_tags))

    translated_paras = accepted_paras
    was_translated = False
    if is_raw and translate_if_raw:
        report = await dao_translator.translate_chapter_with_report(
            accepted_paras, genre_tag=genres[0], use_uncensored=use_uncensored
        )
        translated_paras = report["paragraphs"]
        was_translated = report["status"] in {"ok", "partial_fallback"}

    content_hash = compute_content_hash(joined)
    async with db_service.session() as session:
        novel = await session.get(IngestedNovelModel, novel_id)
        if not novel:
            novel = IngestedNovelModel(
                novel_id=novel_id,
                project_id=project_id,
                title=title,
                source_url="paste://batch",
                source_domain="local-paste",
                source_type="paste",
                is_raw=is_raw,
                total_chapters=1,
                genres_json=genres,
            )
            session.add(novel)
        else:
            novel.total_chapters = int(novel.total_chapters or 0) + 1
            novel.last_crawled_at = datetime.now(UTC)

        session.add(
            IngestedChapterModel(
                novel_id=novel_id,
                project_id=project_id,
                chapter_index=int(novel.total_chapters or 1),
                chapter_url=f"paste://{novel_id}/{content_hash[:10]}",
                title=title,
                content_hash=content_hash,
                raw_text=joined,
                translated_text="\n\n".join(translated_paras) if was_translated else None,
                is_translated=was_translated,
                metadata_tags_json=meta_tags,
                genres_json=genres,
                word_count=len("\n".join(translated_paras).split()),
            )
        )

    chunks_indexed = 0
    if index_in_rag:
        chunks_indexed = await index_chapters_to_rag(
            project_id=project_id,
            novel_id=novel_id,
            chapters=[
                {
                    "chapter_index": 1,
                    "title": title,
                    "paragraphs": accepted_paras,
                    "translated_paragraphs": translated_paras,
                    "raw_text": joined,
                    "genres": genres,
                    "metadata_tags": meta_tags,
                }
            ],
        )

    await record_rag_feed_log(
        project_id=project_id,
        novel_id=novel_id,
        source_type="paste",
        source_ref="paste://batch",
        title=title,
        items_added=len(accepted_paras),
        duplicates_skipped=skipped,
        chunks_indexed=chunks_indexed,
        genres=genres,
        metadata_tags=meta_tags,
        notes="Raw copy-paste batch ingestion",
    )

    return {
        "novel_id": novel_id,
        "title": title,
        "status": "ingested",
        "sections_ingested": len(accepted_paras),
        "skipped_duplicates": skipped,
        "is_raw": is_raw,
        "was_translated": was_translated,
        "genres": genres,
        "metadata_tags": meta_tags,
        "chunks_indexed": chunks_indexed,
    }


dag_crawler = DynamicDAGCrawler()
