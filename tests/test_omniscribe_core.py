# omniscribe-studio/tests/test_omniscribe_core.py
from __future__ import annotations

from pathlib import Path

import pytest
from agent_swarm.dynamic_prompt_builder import DynamicPromptBuilder
from agent_swarm.feedback_engine import feedback_engine
from agent_swarm.plot_dag_engine import plot_dag_engine
from agent_swarm.trait_engine import TRAIT_DIMENSIONS, trait_engine
from ingestion_scraper.dag_crawler import (
    compute_content_hash,
    dag_crawler,
    heuristic_metadata_tags,
    ingest_pasted_batch,
)
from ingestion_scraper.site_adapters import (
    DomainSpecificExtractor,
    decode_html_bytes,
    detect_anti_bot_gate,
)
from manuscript_editor.editor_engine import AntiClicheScrubber
from manuscript_editor.workspace_manager import ManuscriptWorkspaceManager, split_frontmatter
from shared_core.enterprise_database_service import db_service
from shared_core.model_registry import TARGETED_MODEL_CATALOG, runtime_settings


@pytest.fixture(autouse=True)
def _force_local_sqlite_for_tests(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    db_service.force_local_mode = True
    tmp_db = tmp_path_factory.mktemp("omniscribe_db") / "test.db"
    monkeypatch.setattr(db_service, "active_session_factory", None)
    from shared_core.config import settings
    monkeypatch.setattr(settings, "SQLITE_FALLBACK_PATH", tmp_db)


@pytest.mark.asyncio
async def test_trait_dna_bounds_and_evolution() -> None:
    """Verifies 15 continuous dimensions stay strictly within [floor, ceiling] boundaries."""
    await db_service.initialize()
    await trait_engine.seed_default_agents()

    agent = await trait_engine.get_agent_dna("grandmaster_lin")
    assert len(agent.traits_json) == 15
    for dim in TRAIT_DIMENSIONS:
        assert dim in agent.traits_json

    updated = await trait_engine.evolve_traits(
        agent_id="grandmaster_lin",
        deltas={"archaism": 5.0, "formality": -5.0},
        trigger_channel="explicit",
        reason="Boundary stress test",
    )
    assert updated["archaism"] <= 0.98
    assert updated["formality"] >= 0.10


@pytest.mark.asyncio
async def test_dynamic_prompt_builder_reflects_traits() -> None:
    await db_service.initialize()
    await trait_engine.seed_default_agents()

    nyx = await trait_engine.get_agent_dna("nyx_unfiltered")
    prompt = DynamicPromptBuilder.build_system_prompt(
        agent=nyx,
        genre_tag="dark_fantasy",
        lore_context="Blood Moon Sect controls the Northern Abyss.",
    )
    assert "NEVER use em-dashes" in prompt
    assert "Blood Moon Sect" in prompt
    assert "Nyx" in prompt


@pytest.mark.asyncio
async def test_implicit_edit_distance_feedback() -> None:
    await db_service.initialize()
    await trait_engine.seed_default_agents()

    before = (await trait_engine.get_agent_dna("director_alfred")).traits_json["verbosity"]
    bloated_draft = " ".join(["The sky was very dark and ominous."] * 25)
    concise_author_edit = "The sky darkened."

    updated = await feedback_engine.process_implicit_edit_distance(
        agent_id="director_alfred",
        agent_draft=bloated_draft,
        author_final_text=concise_author_edit,
    )
    assert updated is not None
    assert updated["verbosity"] < before


def test_anti_cliche_and_punctuation_scrubber() -> None:
    raw = (
        "A shiver ran down his spine—he couldn't help but stare; "
        "it was a testament to the sect's power."
    )
    cleaned = AntiClicheScrubber.scrub(raw)
    assert "—" not in cleaned
    assert ";" not in cleaned
    assert "shiver ran down his spine" not in cleaned.lower()
    assert "a testament to" not in cleaned.lower()
    assert "couldn't help but" not in cleaned.lower()


def test_targeted_models_exclude_general_purpose_defaults() -> None:
    """Ensures targeted catalog includes requested specialized models and avoids generic Qwen defaults."""
    ids = [m.id.lower() for m in TARGETED_MODEL_CATALOG]
    assert all("qwen" not in mid for mid in ids)
    for token in (
        "wayfarer",
        "rocinante",
        "stheno",
        "translategemma",
        "hy-mt",
        "dao-9b",
        "dolphin-mistral-nemo",
        "violet_twilight",
        "command-r",
        "sakura-galtransl",
        "bge-m3",
        "nomic-embed-text",
    ):
        assert any(token in mid for mid in ids), f"Missing expected model token: {token}"
    assert "qwen" not in str(runtime_settings.get("prose_model")).lower()
    assert "qwen" not in str(runtime_settings.get("uncensored_model")).lower()


def test_auto_model_selection_and_custom_catalog() -> None:
    installed = [
        "hf.co/NikolayKozloff/dao-9b-Q8_0-GGUF",
        "quantumcookie/Sakura-Galtransl-v3.7:7b",
        "CognitiveComputations/dolphin-mistral-nemo:12b",
        "hf.co/Epiculous/Violet_Twilight-v0.2-GGUF:Q4_K_M",
        "command-r",
        "HammerAI/wayfarer:12b-q4_K_M",
    ]
    assert "dao-9b" in runtime_settings.auto_select_model(
        task="translation", genre="xianxia", source_lang="Chinese", installed_models=installed
    )["model"].lower()
    assert "sakura" in runtime_settings.auto_select_model(
        task="translation", genre="fantasy", source_lang="Japanese", installed_models=installed
    )["model"].lower()
    assert "command-r" in runtime_settings.auto_select_model(
        task="audit", genre="xianxia", installed_models=installed
    )["model"].lower()
    assert "violet_twilight" in runtime_settings.auto_select_model(
        task="prose", genre="fantasy", metadata_tags=["dialogue", "character_description"], installed_models=installed
    )["model"].lower()

    updated = runtime_settings.add_custom_model(
        {"id": "custom/test-model:7b", "display_name": "Test 7B", "tags": ["wuxia", "fast"]}
    )
    assert any(m["id"] == "custom/test-model:7b" for m in updated)
    cleaned = runtime_settings.remove_custom_model("custom/test-model:7b")
    assert all(m["id"] != "custom/test-model:7b" for m in cleaned)


def test_site_specific_and_universal_extractors() -> None:
    sample_raw_html = """
    <html><body>
      <div class="txtnav">
        <h1>第42章 剑斩星辰</h1>
        <div class="txtinfo">69书吧 www.69shuba.com</div>
        苍穹之上，剑气纵横三万里。<br/><br/>
        林玄一步踏出，天地变色。<br/>
        本章未完，请点击下一页继续阅读
      </div>
    </body></html>
    """
    title, paras = DomainSpecificExtractor.extract_title_and_paragraphs(
        "https://www.69shuba.com/txt/12345/67890", sample_raw_html
    )
    assert title == "第42章 剑斩星辰"
    assert len(paras) == 2
    assert "69书吧" not in paras[0]
    assert "本章未完" not in paras[-1]

    # Universal heuristic discovery on an unknown domain
    unknown_toc = """
    <html><body>
      <div class="list">
        <a href="/read/1">Chapter 1 Awakening</a>
        <a href="/read/2">Chapter 2 The Sword Hall</a>
        <a href="/read/3">Chapter 3 Crimson Peak</a>
      </div>
    </body></html>
    """
    links = DomainSpecificExtractor.discover_chapter_links("https://unknown-site.example/book/9", unknown_toc)
    assert len(links) == 3
    assert links[0]["url"] == "https://unknown-site.example/read/1"


def test_gbk_decoding_and_anti_bot_detection() -> None:
    gbk_bytes = "<html><head><meta charset='gbk'></head><body>第1章 问道长生</body></html>".encode("gbk")
    decoded = decode_html_bytes(gbk_bytes)
    assert "问道长生" in decoded

    assert detect_anti_bot_gate(403, "<html><title>Just a moment...</title></html>") is not None
    assert detect_anti_bot_gate(200, "<html><body><div class='cf-turnstile'></div></body></html>") is not None
    assert detect_anti_bot_gate(200, "<html><body><h1>Chapter 1</h1><p>Calm morning rain.</p></body></html>") is None


def test_metadata_tagging_and_dedup_hash() -> None:
    sample = (
        "Her dark eyes gleamed beneath a silver robe inside the ancient sect hall. "
        '"Draw your sword," she said, spiritual qi surging across her dantian.'
    )
    tags = heuristic_metadata_tags(sample)
    assert "character_description" in tags
    assert "dialogue" in tags
    assert "cultivation_system" in tags
    assert compute_content_hash("Hello   World") == compute_content_hash("hello\nworld")


@pytest.mark.asyncio
async def test_paste_batch_deduplication_and_rag_skip() -> None:
    await db_service.initialize()
    project = "pytest-paste-dedup"
    text = "Elder Han had scarred hands and wore faded indigo robes.\n\nThe market smelled of roasted chestnuts and rain."
    first = await ingest_pasted_batch(
        project_id=project,
        title="Batch Unique Test",
        raw_text=text,
        explicit_genre="wuxia",
        translate_if_raw=False,
        index_in_rag=False,
    )
    assert first["sections_ingested"] == 2
    assert first["chunks_indexed"] == 0

    second = await ingest_pasted_batch(
        project_id=project,
        title="Batch Unique Test",
        raw_text=text,
        explicit_genre="wuxia",
        translate_if_raw=False,
        index_in_rag=False,
    )
    assert second["status"] == "all_duplicates"
    assert second["skipped_duplicates"] == 2


@pytest.mark.asyncio
async def test_plot_dag_horizon_ask_and_turbo_modes() -> None:
    await db_service.initialize()
    dag_ask = await plot_dag_engine.create_and_optionally_run(
        project_id="pytest-dag",
        command="Plan a 120-chapter sect war with tournament arcs and quiet recovery chapters.",
        horizon_chapters=120,
        filler_ratio=20,
        automation_mode="ask",
        use_rag=False,
    )
    assert dag_ask["status"] == "awaiting_approval"
    assert dag_ask["horizon_chapters"] == 120
    assert len(dag_ask["nodes"]) >= 6

    dag_turbo = await plot_dag_engine.execute_saved_dag(dag_ask["dag_id"])
    assert dag_turbo["status"] == "completed"
    assert len(dag_turbo["options"]) >= 1
    assert all(n["status"] in {"done", "skipped"} for n in dag_turbo["nodes"])


def test_zettlr_markdown_workspace_backup_and_undo(tmp_path: Path) -> None:
    wm = ManuscriptWorkspaceManager()
    ch1 = tmp_path / "01-opening.md"
    ch1.write_text("---\ntitle: Opening\ntags: [draft]\n---\n\nOriginal paragraph one.\n", encoding="utf-8")

    fm, body = split_frontmatter(ch1.read_text(encoding="utf-8"))
    assert "tags: [draft]" in fm
    assert "Original paragraph one." in body

    listed = wm.list_chapters(str(tmp_path))
    assert listed["chapter_count"] == 1

    saved = wm.write_chapter_with_backup(str(tmp_path), "01-opening.md", "Rewritten paragraph one.\n")
    assert saved["saved"] is True
    assert "tags: [draft]" in ch1.read_text(encoding="utf-8")
    assert "Rewritten paragraph one." in ch1.read_text(encoding="utf-8")

    restored = wm.undo_chapter_backup(str(tmp_path), "01-opening.md")
    assert "Original paragraph one." in restored["content"]


@pytest.mark.asyncio
async def test_dag_crawler_deduplicates_100_to_200_chapters(monkeypatch: pytest.MonkeyPatch) -> None:
    await db_service.initialize()
    toc_100 = "<html><body><h1>Mock Novel</h1>" + "".join(
        f'<a href="/ch/{i}.html">Chapter {i}</a>' for i in range(1, 101)
    ) + "</body></html>"
    toc_200 = "<html><body><h1>Mock Novel</h1>" + "".join(
        f'<a href="/ch/{i}.html">Chapter {i}</a>' for i in range(1, 201)
    ) + "</body></html>"

    state = {"phase": 1}

    async def fake_fetch(url: str, use_firecrawl: bool = False, use_flaresolverr: bool = False) -> tuple[str, str | None, int]:
        if url.endswith("/book/999"):
            return (toc_100 if state["phase"] == 1 else toc_200), None, 1
        ch_num = url.rsplit("/", 1)[-1].replace(".html", "")
        return f"<html><body><h1>Chapter {ch_num}</h1><p>Unique scene prose for chapter {ch_num}.</p><p>Second line {ch_num}.</p><p>Third line {ch_num}.</p></body></html>", None, 1

    monkeypatch.setattr(dag_crawler, "_fetch_page", fake_fetch)

    job1 = await dag_crawler.crawl_novel_dag(
        project_id="pytest-dedup-crawl",
        url="https://mock-novel.example/book/999",
        max_chapters=5,
        translate_if_raw=False,
        index_in_rag=False,
        use_ai_selector_plan=False,
    )
    assert job1["status"] == "completed"
    assert job1["new_chapters"] == 5
    assert job1["skipped_duplicates"] == 0

    state["phase"] = 2
    job2 = await dag_crawler.crawl_novel_dag(
        project_id="pytest-dedup-crawl",
        url="https://mock-novel.example/book/999",
        max_chapters=5,
        translate_if_raw=False,
        index_in_rag=False,
        use_ai_selector_plan=False,
    )
    assert job2["status"] == "completed"
    assert job2["skipped_duplicates"] == 5
    assert job2["new_chapters"] == 5
    assert job2["chapters"][0]["title"] == "Chapter 6"
