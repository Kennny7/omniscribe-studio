<div align="center">

  <img src="docs/assets/hero-banner.svg" alt="OmniScribe Studio — Local-First Multi-Agent Novel IDE" width="100%" />

  <br />

  [![Release v0.4.0](https://img.shields.io/badge/Release-v0.4.0-f59e0b?style=for-the-badge)](https://github.com/Kennny7/omniscribe-studio/releases/tag/v0.4.0)
  [![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://python.org)
  [![uv Workspace](https://img.shields.io/badge/uv-Workspace-DE5FE9?style=for-the-badge&logo=astral&logoColor=white)](https://docs.astral.sh/uv/)
  [![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
  [![Angular 22](https://img.shields.io/badge/Angular_22-DD0031?style=for-the-badge&logo=angular&logoColor=white)](https://angular.dev)
  [![Tauri 2](https://img.shields.io/badge/Tauri_2-24C8DB?style=for-the-badge&logo=tauri&logoColor=111827)](https://v2.tauri.app)
  [![License](https://img.shields.io/badge/License-Apache_2.0-22c55e?style=for-the-badge)](LICENSE)

  <p>
    <a href="#overview"><kbd> Overview </kbd></a> ·
    <a href="#architecture"><kbd> Architecture </kbd></a> ·
    <a href="#one-click-desktop-start"><kbd> Quick Start </kbd></a> ·
    <a href="#supported-genres-categories-and-uncensored-writing"><kbd> Genres </kbd></a> ·
    <a href="#multi-agent-council-and-reinforcement-learning-trait-dna"><kbd> RL Trait DNA </kbd></a> ·
    <a href="#targeted-open-source-models"><kbd> Models </kbd></a> ·
    <a href="#api-reference"><kbd> API </kbd></a>
  </p>

  <p>
    <a href="services/shared-core/src/shared_core/model_registry.py"><kbd> shared-core </kbd></a> |
    <a href="services/core-gateway/src/core_gateway/main.py"><kbd> core-gateway </kbd></a> |
    <a href="services/ingestion-scraper/src/ingestion_scraper/dag_crawler.py"><kbd> ingestion-scraper </kbd></a> |
    <a href="services/translation-pipeline/src/translation_pipeline/translator.py"><kbd> translation-pipeline </kbd></a> |
    <a href="services/agent-swarm/src/agent_swarm/trait_engine.py"><kbd> agent-swarm </kbd></a> |
    <a href="services/manuscript-editor/src/manuscript_editor/workspace_manager.py"><kbd> manuscript-editor </kbd></a> |
    <a href="services/rag-lore-engine/src/rag_lore_engine/lore_auditor.py"><kbd> rag-lore-engine </kbd></a> |
    <a href="services/model-trainer/src/model_trainer/unsloth_trainer.py"><kbd> model-trainer </kbd></a>
  </p>

</div>

---

## Table of Contents

- [Overview](#overview)
- [Interface Preview](#interface-preview)
- [Architecture](#architecture)
- [One-Click Desktop Start](#one-click-desktop-start)
- [Supported Genres, Categories, and Uncensored Writing](#supported-genres-categories-and-uncensored-writing)
- [Multi-Agent Council and Reinforcement Learning Trait DNA](#multi-agent-council-and-reinforcement-learning-trait-dna)
- [Dynamic Crawling, Multi-Format Ingestion, and Deduplication](#dynamic-crawling-multi-format-ingestion-and-deduplication)
- [Optional RAG and Creative Style Synthesis](#optional-rag-and-creative-style-synthesis)
- [Long-Form Plotline DAG Designer](#long-form-plotline-dag-designer)
- [Universal Workspace Integration (Zettlr, Obsidian, Markdown, Text)](#universal-workspace-integration-zettlr-obsidian-markdown-text)
- [Targeted Open-Source Models](#targeted-open-source-models)
- [Standalone Setup and Custom API Endpoints](#standalone-setup-and-custom-api-endpoints)
- [Docker Services and Storage Backend Switching](#docker-services-and-storage-backend-switching)
- [Microservices Breakdown](#microservices-breakdown)
- [Project Tree Structure](#project-tree-structure)
- [API Reference](#api-reference)
- [Verification, Testing, and CI/CD](#verification-testing-and-cicd)
- [Security Note](#security-note)
- [License](#license)

---

## Overview

**OmniScribe Studio** (*Codename: DaoForge*) is a **local-first, VS Code-style desktop IDE** and modular microservices suite engineered specifically for authors, novelists, world-builders, and translators writing long-form fiction across **Xianxia, Wuxia, Xuanhuan, Martial Arts, Western & Epic Fantasy, LitRPG/Progression, Wizardry, Cyberpunk, Steampunk, Sci-Fi, Urban Supernatural, Medieval Fiction, Historical Fiction, Romance, Mystery, Horror, and Dark/Mature Fiction**.

Standard general-purpose chatbots fall short when writing multi-volume novels: they drift from continuity, repeat formulaic clichés, compress entire story arcs into a single chapter, and censor gritty combat or mature themes. OmniScribe Studio solves these problems end to end:

1. **Zero Chatbot Cliches:** Deterministic post-processing (`AntiClicheScrubber`) strips em-dashes (`—`), en-dashes (`–`), semicolons (`;`), and robotic phrasing (`a testament to`, `a shiver ran down his spine`, `couldn't help but`, `a tapestry of`, `eyes widened in shock`).
2. **Reinforced Personality Evolution (15-Dimension Trait DNA):** Six specialized writer agents run on continuous 15-dimension numerical trait vectors (`0.0`–`1.0`) that compile directly into runtime prompting directives and self-tune from explicit ratings, implicit author edit-distance diffs, and supervisor peer reviews.
3. **Dynamic DAG Ingestion & Anti-Duplication:** Crawls arbitrary novel profile pages via a structured DAG plan, ingests `.epub`, `.pdf`, `.docx`, `.doc`, `.md`, `.txt`, and raw messy copy-paste batches, tags metadata (`character_description`, `scenario`, `worldbuilding`, `combat_action`, etc.), and skips already-ingested chapters via URL, title, and SHA-256 content hashes.
4. **Long-Form Plotline DAG Designer:** Breaks large creative instructions into an ordered Directed Acyclic Graph across **10 to 500 chapters** with customizable filler ratios, multiple branching plot options, and **Ask / Default / Turbo** automation modes.
5. **Uncensored & Censored Targeted Models:** Dedicated routing between clean narrative models and uncensored dark/mature fiction or translation weights (running standalone on **8 GB** and **16–32 GB+ RAM**, with automatic genre/tag-based model selection and optional custom API endpoints in `.env`).
6. **Universal Safe File Editing:** Works directly with **Zettlr, Obsidian, VS Code, and plain Markdown/text folders**, preserving YAML frontmatter and saving timestamped backups before every rewrite with one-click file and paragraph undo.
7. **Continuous QLoRA Fine-Tuning Export:** Converts accepted prose, polished chapters, and translated references into genre-tagged instruction-following JSONL datasets and reproducible **Unsloth 4-bit QLoRA** training scripts.
8. **Zero-Docker Default + Optional Enterprise Stack:** Runs immediately with SQLite Lite, local cosine vector retrieval, and an in-memory async event stream—or connects dynamically to PostgreSQL, Neo4j, Qdrant, Redis, and FlareSolverr via Docker Compose.

<div align="center">
  <img src="docs/assets/workflow-visual.svg" alt="OmniScribe Studio End-to-End Literary Pipeline" width="100%" />
</div>

---

## Interface Preview

<div align="center">
  <img src="docs/assets/ui-preview.svg" alt="OmniScribe Studio VS Code-Style Desktop Workbench" width="100%" />
</div>

- **Instant Home & Setup Launchpad:** Opens immediately (no blocking splash screen) in a resizable `1200×760` window (`min 720×500`) with direct controls to test any LLM server IP or OpenAI-compatible API endpoint, start/stop optional Docker Compose services, launch the local FastAPI gateway, install Ollama, and pick a novel folder natively.
- **VS Code-Style Navigation:** Left Activity Bar switching between **Home & Setup**, **Manuscript Workspace**, **Dynamic Crawler & Ingest**, **Plotline DAG Designer**, **AI Writer Council**, **Models & Connections**, and the built-in **Studio Guide**.
- **Themes:** Dark Obsidian, Warm Parchment Light, Neutral Grey Studio, and OS-aware Auto mode.
- **Contextual Help (`?`):** Inline question-mark-in-circle toggletips beside every major control explaining what the option does in plain language.
- **Non-Blocking Parallel Chat & Live Telemetry Drawer:** Keep typing and dispatching tasks while multiple agents collaborate asynchronously and crawl/plot/translation/pull logs stream live.

---

## Architecture

<div align="center">
  <img src="docs/assets/architecture.svg" alt="OmniScribe Studio System Architecture" width="100%" />
</div>

<details>
<summary><b>Expand text Mermaid source (compatible syntax)</b></summary>

```mermaid
flowchart TD
    UI["Angular 22 and Tauri 2 Desktop Workbench"]
    GW["core-gateway (FastAPI :8000)"]
    Ingest["ingestion-scraper (DAG Crawler, File, Paste)"]
    Trans["translation-pipeline (TranslateGemma / HY-MT1.5)"]
    Editor["manuscript-editor (Zettlr MD, Backups, Undo)"]
    Swarm["agent-swarm (6-Agent Council, Trait DNA, Plot DAG)"]
    Lore["rag-lore-engine (Optional Tagged RAG and Auditor)"]
    Trainer["model-trainer (Unsloth QLoRA Exporter)"]
    Local["Local SQLite Lite, Local Vectors, Event Bus"]
    Docker["Optional Docker: Postgres, Neo4j, Qdrant, Redis"]
    Ollama["Local Ollama or Custom API Server"]

    UI <-->|"REST / WebSocket"| GW
    GW --> Ingest
    GW --> Trans
    GW --> Editor
    GW --> Swarm
    GW --> Lore
    GW --> Trainer
    Ingest --> Local
    Swarm --> Local
    Lore --> Local
    Local -.->|"Optional upgrade"| Docker
    Trans --> Ollama
    Editor --> Ollama
    Swarm --> Ollama
    Lore --> Ollama
```

</details>

---

## One-Click Desktop Start

### Option A: Packaged Desktop Installer (Recommended for Non-Technical Users)
1. Download the `v0.4.0` installer for your platform from [GitHub Releases](https://github.com/Kennny7/omniscribe-studio/releases/tag/v0.4.0):
   - **Windows:** `.exe` (NSIS) or `.msi`
   - **Linux:** `.AppImage` or `.deb`
   - **macOS:** `.dmg`
2. Launch OmniScribe Studio. No Docker setup is required—local SQLite storage, local vector retrieval, and live streaming work automatically.

### Option B: One-Click Windows Source Launch
Double-click `scripts\launch_desktop.bat` to create `.env` if missing, start the FastAPI gateway in local SQLite mode, and launch the desktop UI (or browser fallback).

### Option C: Developer Setup
```bash
cp .env.example .env
uv python pin 3.12
uv sync --all-packages --dev
uv run uvicorn core_gateway.main:app --reload --host 0.0.0.0 --port 8000
```
- Interactive Swagger API Docs: `http://localhost:8000/docs`
- Health Diagnostics: `http://localhost:8000/api/health`

In a second terminal:
```bash
cd frontend-angular
npm ci
npm run start
```
To build or run natively with Tauri 2 (requires [Rust & Cargo](https://rustup.rs/)):
```bash
cd frontend-angular
npx tauri dev
npx tauri build
```

*(Optional)* Start the full Docker enterprise persistence stack:
```bash
docker compose up -d
```

---

## Supported Genres, Categories, and Uncensored Writing

OmniScribe Studio ships with built-in genre routing, terminology handling, continuity checks, and dedicated censored/uncensored specialist profiles for all major fiction styles:

| Genre / Category | Focus, World Elements & Style Support |
| --- | --- |
| **Xianxia & Cultivation** | Qi condensation, dantian, golden cores, Nascent Soul, heavenly tribulations, Daoist philosophy, sect hierarchy, secret realms. |
| **Wuxia & Martial Arts** | Jianghu honor codes, inner strength, meridian pathways, sword/saber stances, clan feuds, martial tournaments. |
| **Xuanhuan & Progression / LitRPG** | Hybrid eastern/western power systems, bloodlines, alchemy, artifacts, tiered progression arcs. |
| **Western & Epic Fantasy** | High magic/wizardry systems, arcane rules, medieval geopolitics, kingdoms, dungeons, mythical beasts. |
| **Cyberpunk & Sci-Fi** | Megacorporations, chrome/implants, netrunning, noir dystopias, orbital colonies, hard sci-fi stakes. |
| **Steampunk & Victorian** | Clockwork machinery, airships, brass aesthetics, alchemical guilds, Victorian intrigue. |
| **Romance & Drama** | Slow-burn emotional tension, relationship dynamics, witty banter, dialogue subtext, dual-POV beats. |
| **Urban Supernatural & Mystery** | Hidden societies, investigative plotting, foreshadowing payoffs, modern dialogue cadence. |
| **Horror & Eldritch** | Psychological dread, survival atmosphere, sensory tension, slow escalation. |
| **Dark, Grim & Mature Fiction** | Unfiltered combat brutality, morally gray arcs, gore, and mature romance routed cleanly to uncensored local models. |

---

## Multi-Agent Council and Reinforcement Learning Trait DNA

Six specialized agents collaborate asynchronously via `@mentions` and dynamic topic routing:

| Agent ID | Role | Specialization & Default Routing |
| --- | --- | --- |
| `director_alfred` | Orchestrator | Plot architecture, pacing balance, multi-chapter forecasting, DAG planning. |
| `pip_continuity` | Supervisor | Lore/continuity auditing, power-scaling consistency, character motivation checks, peer reviews. |
| `grandmaster_lin` | Genre Specialist | Xianxia, Wuxia, cultivation realms, archaic noble cadence, poetic imagery. |
| `nyx_unfiltered` | Uncensored Specialist | Dark fantasy, horror, visceral combat, mature romance, routed to uncensored 8B/12B weights. |
| `kael_blades` | Sub-Agent | Kinetic combat choreography, weapon mechanics, cyberpunk/steampunk action sequences. |
| `lyra_voice` | Sub-Agent | Dialogue polishing, banter, character voice differentiation, memorable quotes. |

### How Reinforcement Learning Evolves Agent Behavior

Each agent maintains a **15-dimension continuous Trait DNA vector** clamped inside per-agent `[floor, ceiling]` safety bounds (so `pip_continuity` never loses skepticism, `grandmaster_lin` preserves classical cadence, etc.):

**The 15 Trait Dimensions (exact keys in `trait_engine.py`):**
`formality` · `curiosity` · `assertiveness` · `warmth` · `directness` · `skepticism` · `playfulness` · `verbosity` · `grimness` · `poeticism` · `archaism` · `pacing_speed` · `sensory_detail` · `combat_brutality` · `sensuality`

**Three Feedback Channels (`feedback_engine.py`):**
1. **Explicit Ratings:** Click `+1 Good` / `-1 Refine` or send `/rate good|bad <agent_id> [comment]` in chat (e.g., feedback mentioning `wordy`, `bland`, or `tame` adjusts verbosity, poeticism, sensory detail, grit, or sensuality).
2. **Implicit Author Edit Distance:** Compares the agent's draft against the author's final edited text (`SequenceMatcher` ratio + length ratio). Heavy trimming lowers verbosity and raises directness; expansion boosts sensory detail and verbosity; high acceptance reinforces assertiveness.
3. **Inter-Agent Peer Review:** When supervisors (`pip_continuity` or `director_alfred`) review specialist output, they apply gentle bounded trait updates automatically.

Every update is persisted to SQLite/PostgreSQL (`trait_evolution_log`), appended to `data/trait_engine/trait_evolution_log.jsonl`, and supports full rollback (`rollback_agent_traits`).

### Continuous Fine-Tuning (`model-trainer`)
Accepted prose and ingested chapters can be exported to genre-tagged JSONL continuation pairs (`data/training_datasets/`) alongside auto-generated **Unsloth 4-bit QLoRA** scripts (`data/lora_adapters/`) for incremental local GPU fine-tuning.

---

## Dynamic Crawling, Multi-Format Ingestion, and Deduplication

- **Dynamic Profile-to-TOC Crawl DAG (`dag_crawler.py`):** Accepts a novel profile page, table-of-contents page, or direct chapter URL. Steps run sequentially with live telemetry:
  `inspect_profile` → `ai_selector_plan` → `discover_chapters` → `deduplicate_manifest` → `fetch_chapters` → `tag_metadata` → `translate_raws` → `index_vectors`.
- **Encoding Auto-Detection:** Cleanly decodes `UTF-8`, `GB18030`, `GBK`, and `Big5` raw novel pages and strips common noise/navigation/watermark text.
- **Universal + Adapter Extraction:** Combines optional site selector hints with a general densest-text-container and chapter-link heuristic so previously unseen websites work dynamically.
- **Incremental Deduplication:** Tracks chapter URLs, normalized titles, and per-section SHA-256 content hashes. Re-crawling a 200-chapter novel after previously ingesting 100 chapters automatically skips chapters 1–100 and only fetches 101–200.
- **Metadata Tagging:** Labels chapters and chunks with `character_description`, `scenario`, `worldbuilding`, `dialogue`, `combat_action`, `cultivation_system`, `romance_mature`, `plot_twist`, and `filler_slice_of_life`.
- **Multi-Format Files & Messy Copy-Paste Batches:**
  - `.epub` (`ebooklib`), `.pdf` (`pypdf`), `.docx` (`python-docx`), `.doc` (uses `antiword`/LibreOffice when installed), `.md`, `.txt`.
  - **Raw Batch Paste:** Paste large batches of character designs, lore notes, or rough cut chapters directly—even with broken grammar or typos—and OmniScribe cleans, splits, deduplicates, tags, translates, and optionally indexes them.
- **Targeted Translation:** Detected non-English raw chapters (Chinese/Japanese/Korean) are translated in parallel batches with glossary consistency using your selected translation model (`TranslateGemma`, `HY-MT1.5`, or uncensored abliterated translation weights).
- **Honest Failure Handling:** Supports optional user-configured Firecrawl API or FlareSolverr endpoints for tough pages. If a site fails after bounded retries or presents a Cloudflare/CAPTCHA/anti-bot challenge, the crawler stops cleanly and reports the exact reason rather than looping indefinitely.

---

## Optional RAG and Creative Style Synthesis

- **Always Optional:** Toggle **RAG ON/OFF** anytime from the top bar. Skip reference novels entirely when writing from scratch.
- **Creative Synthesis (Never Verbatim Copying):** Choose `No Reference Style`, `Creative Inspiration`, or `Structural Rhythm Only`. System prompts instruct models to study pacing, tone, and sensory rhythm while inventing 100% original prose, dialogue, and plot events.
- **Metadata-Filtered Retrieval:** Pull specifically `character_description`, `scenario`, `combat_action`, or `worldbuilding` snippets when drafting or planning matching scenes.
- **Works Offline Without Docker:** Local SQLite cosine-similarity storage (`lore_chunks` table) automatically replaces Qdrant whenever Docker services are off.

---

## Long-Form Plotline DAG Designer

- Decomposes large creative requests into an ordered DAG:
  `decompose_goal` → `reference_synthesis` → `macro_arcs` → `filler_pacing` → `branch_options` → `chapter_windows` → `continuity_check`.
- **Multi-Volume Horizons (10–500 Chapters):** Distributes arcs across dozens or hundreds of chapters instead of cramming events into one chapter.
- **Main Plot + Fillers:** Configurable filler/slice-of-life percentage (`0%`–`50%`) between major climaxes.
- **Multiple Development Options:** Proposes distinct narrative branches (e.g., escalating conflict, slow-burn intrigue, character/world odyssey) for you to choose from.
- **Automation Modes:** **Ask** (plan first, await approval), **Default** (run safe steps, pause at branch choices), or **Turbo** (execute all nodes automatically end-to-end).

---

## Universal Workspace Integration (Zettlr, Obsidian, Markdown, Text)

- Open any local directory containing `.md`, `.markdown`, or `.txt` chapters (works cleanly with **Zettlr**, **Obsidian**, **VS Code**, and plain folders).
- **Frontmatter Safe:** Preserves YAML frontmatter headers and tags on read and rewrite.
- **Plot Till Now Rolling Summary:** Reads chapters sequentially so low-RAM machines build an accurate story-so-far summary without overflowing context windows.
- **Always-On Backups & Undo:** Every file write atomically saves a timestamped snapshot inside `<workspace>/.omniscribe_backups/` before altering the chapter. Undo individual paragraphs (via SQLite/Postgres version history) or restore any previous file backup in one click.

---

## Targeted Open-Source Models

Every recommended model and embedder is built directly into the **Models & Connections** installer list with descriptive tags so you can download only what fits your genre and hardware (or add custom Ollama / `hf.co/...` GGUF tags). Enable **Auto-Select Best Model** to let OmniScribe pick the best installed model automatically based on your novel's genre, language, and metadata tags.

| Model | Pull Tag | Size | RAM Tier | Tags | Best For |
| --- | --- | --- | --- | --- | --- |
| **Wayfarer 12B** | `HammerAI/wayfarer:12b-q4_K_M` | 7.5 GB | 16–32 GB | `narrative`, `plot`, `fantasy`, `xianxia`, `wuxia` | Clean dramatic prose, stakes, and long-form plotting |
| **Rocinante v1.1 12B** | `HammerAI/rocinante-v1.1:12b-q4_K_M` | 7.5 GB | 16–32 GB | `uncensored`, `literary`, `dark-fantasy`, `horror`, `mature` | Vivid uncensored fiction and mature scenes |
| **Dolphin Mistral-Nemo (12B)** | `CognitiveComputations/dolphin-mistral-nemo:12b` | 7.1 GB | 16–32 GB | `uncensored`, `dark-fantasy`, `horror`, `adult`, `gore` | Uncensored dark fantasy, horror, and brutal combat |
| **Violet Twilight v0.2 (12B)** | `hf.co/Epiculous/Violet_Twilight-v0.2-GGUF:Q4_K_M` | 7.5 GB | 16–32 GB | `roleplay`, `prose-merge`, `character`, `dialogue`, `romance` | Stylistic roleplay, rich character voice, dialogue |
| **Mag-Mell R1 12B** | `nchapman/mn-12b-mag-mell-r1` | 8.1 GB | 16–32 GB | `uncensored`, `storytelling`, `dialogue`, `long-form` | Long-form storytelling and character dynamics |
| **Stheno v3.2 (8B)** | `fluffy/l3-8b-stheno-v3.2` | 4.9 GB | 8 GB | `8gb-lite`, `uncensored`, `fiction`, `roleplay`, `dialogue` | Fast low-RAM creative fiction and RP |
| **Command-R (35B)** | `command-r` | 19.0 GB | 32 GB+ | `32gb-plus`, `continuity`, `rag`, `plot-audit`, `long-context` | Extended-context RAG continuity auditing |
| **Dao-9B (Q8_0 GGUF)** | `hf.co/NikolayKozloff/dao-9b-Q8_0-GGUF` | 9.7 GB | 16–32 GB | `translation`, `chinese`, `xianxia`, `wuxia`, `glossary` | Classical Chinese Xianxia/Wuxia raw translation |
| **HY-MT1.5 7B** | `demonbyron/HY-MT1.5-7B` | 4.7 GB | 16–32 GB | `translation`, `chinese`, `english`, `glossary`, `multilingual` | Dedicated CN/EN translation with terminology control |
| **HY-MT1.5 Abliterated 7B** | `huihui_ai/hy-mt1.5-abliterated` | 4.7 GB | 16–32 GB | `translation`, `uncensored`, `chinese`, `dark-fantasy`, `mature` | Uncensored raw translation for mature/dark chapters |
| **HY-MT1.5 Abliterated 1.8B** | `huihui_ai/hy-mt1.5-abliterated:1.8b` | 1.2 GB | 8 GB | `8gb-lite`, `translation`, `uncensored`, `chinese`, `fast` | Ultra-light uncensored translation |
| **TranslateGemma 4B** | `translategemma:4b` | 3.3 GB | 8 GB | `8gb-lite`, `translation`, `multilingual`, `fast` | Fast 55-language literary translation |
| **TranslateGemma 12B** | `translategemma:12b` | 8.1 GB | 16–32 GB | `translation`, `multilingual`, `literary` | Higher-fidelity literary translation |
| **Sakura-GalTransl v3.7 (7B)** | `quantumcookie/Sakura-Galtransl-v3.7:7b` | 4.7 GB | 16–32 GB | `translation`, `japanese`, `light-novel`, `visual-novel`, `jp-to-zh` | Japanese light/visual novel translation (JP -> ZH) |
| **Nomic Embed Text** | `nomic-embed-text:latest` | 0.27 GB | 8 GB | `embedding`, `rag`, `8gb-lite`, `english` | Lightweight 768-dim RAG embedder |
| **BGE-M3** | `bge-m3` | 1.2 GB | 16–32 GB | `embedding`, `rag`, `multilingual`, `chinese`, `japanese` | 1024-dim multilingual RAG embedder |

---

## Standalone Setup and Custom API Endpoints

- **Standalone Mode (Default):** Open **Models & Connections** in the app. If Ollama is not installed on your computer yet, click **Install Ollama** to run the official installer (or download from `https://ollama.com/download`), then check the models you want and click **Pull Selected**.
- **Custom Model Server / External API:** If you already run an inference server or use an OpenAI-compatible API, set `LLM_BASE_URL` and `LLM_API_KEY` in `.env` (or paste your endpoint directly inside **Models & Connections**).

---

## Docker Services and Storage Backend Switching

| Mode | Relational DB | Knowledge Graph | Vector RAG | Event Stream |
| --- | --- | --- | --- | --- |
| **Local Lite (Default)** | SQLite (`data/trait_engine/traits.db`) | Relational Graph Mirror | Local Cosine Vector Table (`lore_chunks`) | In-Memory Async Event Bus |
| **Docker Services (Optional)** | PostgreSQL 16 (`:5432`) | Neo4j 5 (`:7687`) | Qdrant (`:6333`) | Redis 7.4 Streams (`:6379`) |

Switch between Local Lite and Docker Services at any time inside **Models & Connections → Storage Backend** (`POST /api/settings/storage-mode`).

---

## Microservices Breakdown

| Service | Purpose |
| --- | --- |
| `services/shared-core` | Pydantic config (`config.py`), curated targeted model registry + runtime settings (`model_registry.py`), dual-mode DB failover & local vector/event bus (`enterprise_database_service.py`). |
| `services/core-gateway` | FastAPI REST hub + zero-Docker `/ws/stream` WebSocket multiplexer (`main.py`). |
| `services/ingestion-scraper` | Dynamic DAG web crawler (`dag_crawler.py`), hybrid site/universal extractors & anti-bot detector (`site_adapters.py`), multi-format file parser & batch paste ingestion (`parser_and_scraper.py`). |
| `services/translation-pipeline` | Parallel glossary-aware raw-to-English translator with model-native prompting (`translator.py`). |
| `services/agent-swarm` | 6-agent council (`orchestrator.py`), 15-dim Trait DNA (`trait_engine.py`), dynamic prompt compiler (`dynamic_prompt_builder.py`), topic router (`topic_router.py`), multi-channel RL feedback (`feedback_engine.py`), and Plotline DAG Designer (`plot_dag_engine.py`). |
| `services/manuscript-editor` | Parallel paragraph editor + `AntiClicheScrubber` + paragraph undo (`editor_engine.py`), universal Zettlr/Markdown folder manager + backups + rolling Plot-Till-Now (`workspace_manager.py`). |
| `services/rag-lore-engine` | Optional metadata-tagged GraphRAG retrieval, continuity auditing, and multi-branch plot prediction (`lore_auditor.py`). |
| `services/model-trainer` | Genre-tagged JSONL dataset exporter & Unsloth 4-bit QLoRA training script generator (`unsloth_trainer.py`). |

---

## Project Tree Structure

<details>
<summary><b>Click to Expand / Collapse Project Tree</b></summary>

```text
omniscribe-studio/
├── .github/workflows/
│   ├── ci.yml                                 # Ruff, pytest, and Angular build CI
│   └── release.yml                            # Multi-OS Tauri desktop release (.exe/.msi/.AppImage/.dmg)
├── .env.example                               # Clean configuration template (no secrets)
├── docker-compose.yml                         # Optional Postgres, Neo4j, Qdrant, Redis, FlareSolverr
├── pyproject.toml                             # Root uv workspace (v0.4.0)
├── docs/
│   ├── ARCHITECTURE.md
│   ├── CONTRIBUTING.md
│   └── assets/                                # Logo, PNG app icon, hero banner, workflow, UI & architecture SVGs
├── scripts/
│   ├── generate_icons.py                      # Pure-Python supersampled PNG/ICO generator
│   ├── launch_desktop.bat                     # One-click Windows launcher
│   └── launch_desktop.ps1
├── frontend-angular/                          # Angular 22 + Tauri 2 desktop workbench
│   ├── src/app/
│   │   ├── components/                        # Accessible ? toggletip & monochrome SVG icons
│   │   ├── services/
│   │   │   ├── studio-api.service.ts
│   │   │   └── tauri-bridge.service.ts        # Native desktop controls (Docker, Ollama, probe, picker)
│   │   ├── models.ts
│   │   └── app.component.{ts,html,css}
│   └── src-tauri/                             # Tauri 2 Rust shell, capabilities & multi-size icons
├── services/
│   ├── agent-swarm/
│   ├── core-gateway/
│   ├── ingestion-scraper/
│   ├── manuscript-editor/
│   ├── model-trainer/
│   ├── rag-lore-engine/
│   ├── shared-core/
│   └── translation-pipeline/
└── tests/
    └── test_omniscribe_core.py                # 13 unit & integration tests
```

</details>

---

## API Reference

| Category | Method & Path | Description |
| --- | --- | --- |
| **Health & Settings** | `GET /api/health` | Storage status, active Ollama URL, targeted model slots, app version. |
| | `POST /api/settings/storage-mode` | Switch between `local` (SQLite Lite) and `docker`. |
| | `GET` / `POST /api/settings/runtime` | Read or persist LLM endpoint, RAM tier, model slots, Firecrawl URL, defaults. |
| **Models & Endpoints** | `GET /api/models/catalog` | Targeted censored/uncensored/translation/embedding model catalog. |
| | `POST /api/models/probe` | Probe local Ollama or custom API endpoint, latency, and installed models. |
| | `POST /api/models/pull` | Pull any Ollama tag on the configured host with live telemetry. |
| **Ingestion & RAG** | `POST /api/ingest/crawl-dag` | Run dynamic profile-to-TOC crawl DAG with deduplication & tagging. |
| | `GET /api/ingest/jobs` | List crawl jobs, node states, duplicate counts, and failure reasons. |
| | `GET /api/ingest/library` | List ingested novels, chapter counts, genres, and metadata tags. |
| | `POST /api/ingest/directory` | Ingest `.epub`, `.pdf`, `.docx`, `.doc`, `.md`, `.txt` files or folders. |
| | `POST /api/ingest/paste` | Ingest rough copy-pasted text batches with deduplication & tagging. |
| | `POST /api/rag/query` | Query optional metadata-tagged RAG chunks (local SQLite fallback). |
| **Workspace** | `POST /api/workspace/list` | List `.md` / `.txt` chapters in a Zettlr/Obsidian/plain folder. |
| | `POST /api/workspace/read` | Read chapter content, YAML frontmatter, and backup history. |
| | `POST /api/workspace/write` | Create timestamped backup, then atomically save chapter. |
| | `POST /api/workspace/undo` | Restore latest or selected backup copy. |
| | `POST /api/workspace/plot-till-now` | Build low-RAM sequential rolling summary across chapters. |
| **Editor & Council** | `POST /api/editor/process-chapter` | Parallel paragraph polish with anti-cliche filter & versioning. |
| | `POST /api/editor/undo-paragraph` | Restore a paragraph to a previous version. |
| | `GET /api/agents` | List all 6 specialist agents, models, traits, and affinities. |
| | `POST /api/chat/send` | Dispatch non-blocking parallel agent tasks (supports optional RAG). |
| | `POST /api/rl/implicit-feedback` | Update Trait DNA from author edit-distance diffs. |
| **Plot DAG & Lore** | `POST /api/plot/dag/create` | Plan/run long-form multi-chapter Plotline DAG (`ask`/`default`/`turbo`). |
| | `POST /api/plot/dag/execute` | Continue/approve a planned or paused DAG. |
| | `POST /api/plot/dag/select-option` | Choose a branching development option. |
| | `POST /api/lore/character` | Upsert character profile in graph store. |
| | `POST /api/lore/audit-and-predict` | Audit continuity and forecast multi-chapter branches. |
| **Streaming** | `WS /ws/stream` | Live chat, crawl DAG, plot DAG, pull, and telemetry stream. |

---

## Verification, Testing, and CI/CD

Run all checks locally:
```bash
uv run ruff check services tests src
uv run pytest -v
cd frontend-angular && npm run build
```
- **CI (`.github/workflows/ci.yml`):** Runs `ruff check`, `pytest`, and Angular production builds on every push and pull request.
- **Release (`.github/workflows/release.yml`):** Compiles Tauri 2 native installers for Windows (`.exe`/`.msi`), Linux (`.AppImage`/`.deb`), and macOS (`.dmg`), generates per-platform `SHA256SUMS-*.txt` manifests, signs **GitHub Build Provenance Attestations** (Sigstore), and publishes everything to GitHub Releases on `v*` tags.

### Verifying Release Authenticity & Windows SmartScreen

Every installer built by GitHub Actions includes a **free cryptographic GitHub Artifact Attestation** and a `SHA256SUMS-*.txt` file so anyone can confirm the binary genuinely came from `Kennny7/omniscribe-studio` rather than an impersonator:

```bash
# Verify cryptographic provenance via GitHub CLI
gh attestation verify "<installer-file>" --repo Kennny7/omniscribe-studio

# Or verify SHA-256 hash locally (PowerShell on Windows)
Get-FileHash "<installer-file>" -Algorithm SHA256
# Linux / macOS
sha256sum -c SHA256SUMS-*.txt
```

- **About Windows Defender SmartScreen:** GitHub Attestations verify authenticity against impostors, but Windows SmartScreen only removes the *"Unknown publisher / Windows protected your PC"* prompt for binaries signed with a Microsoft-trusted **Authenticode code-signing certificate** (free self-signed certificates do not bypass SmartScreen). For open-source releases, trusted signing options include **SignPath Foundation** (free for eligible OSI-licensed repos), **Azure Trusted Signing**, or a commercial OV/EV certificate, plus submitting new installers to Microsoft Security Intelligence to clear false-positive warnings.

---

## Security Note

Never commit `.env`, API keys, SSH passwords, or HuggingFace tokens (`HF_TOKEN`) to source control. Local runtime preferences (`data/settings.json`), SQLite databases, and automatic chapter backups (`.omniscribe_backups/`) are excluded in `.gitignore`.

## License

Licensed under the [Apache License, Version 2.0](LICENSE).
