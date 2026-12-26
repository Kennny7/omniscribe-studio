<div align="center">

  <img src="docs/assets/hero-banner.svg" alt="OmniScribe Studio — Local-First Multi-Agent Novel IDE" width="100%" />

  <br />

  [![Release v0.1.0](https://img.shields.io/badge/Release-v0.1.0-f59e0b?style=for-the-badge)](https://github.com/Kennny7/omniscribe-studio/releases/tag/v0.1.0)
  [![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://python.org)
  [![Angular 22](https://img.shields.io/badge/Angular_22-DD0031?style=for-the-badge&logo=angular&logoColor=white)](https://angular.dev)
  [![Tauri 2](https://img.shields.io/badge/Tauri_2-24C8DB?style=for-the-badge&logo=tauri&logoColor=111827)](https://v2.tauri.app)
  [![License](https://img.shields.io/badge/License-Apache_2.0-22c55e?style=for-the-badge)](LICENSE)

  <p>
    <a href="#one-click-desktop-start">Desktop Start</a> ·
    <a href="#interface-preview">Interface</a> ·
    <a href="#key-capabilities">Capabilities</a> ·
    <a href="#targeted-local-models">Targeted Models</a> ·
    <a href="#same-wi-fi-remote-hosting">LAN Hosting</a> ·
    <a href="#architecture">Architecture</a> ·
    <a href="docs/CONTRIBUTING.md">Contributing</a>
  </p>

</div>

---

OmniScribe Studio is a **local-first, VS Code-style desktop IDE** built for authors, translators, and world-builders working on long-form fiction across Fantasy, Xianxia, Wuxia, Sci-Fi, Mystery, Romance, Horror, Cyberpunk, Steampunk, and mature/dark genres.

It runs completely **without Docker** in Zero-Config SQLite Lite mode, works directly with **Zettlr, Obsidian, and plain Markdown/text folders**, supports **targeted censored and uncensored local models** (from 8 GB to 32 GB RAM), and lets you offload inference to **another laptop on your same Wi-Fi network**.

<div align="center">
  <img src="docs/assets/workflow-visual.svg" alt="OmniScribe Studio End-to-End Pipeline" width="100%" />
</div>

---

## Interface Preview

<div align="center">
  <img src="docs/assets/ui-preview.svg" alt="OmniScribe Studio VS Code-style Workbench" width="100%" />
</div>

Designed like a calm modern editor rather than a cluttered dashboard:
- **Themes:** Dark Obsidian, Warm Parchment Light, Neutral Grey, and automatic OS matching.
- **Contextual Help (`?`):** Every major setting includes an inline question-mark toggletip explaining exactly what it does.
- **Built-in Studio Guide:** Step-by-step walkthrough inside the app for non-technical authors.
- **Live Output & DAG Telemetry Drawer:** Watch crawl steps, deduplication counts, translation batches, plot DAG nodes, and model downloads in real time.

---

## One-Click Desktop Start

### Option A: Packaged Desktop Installer (Recommended for Non-Technical Users)
1. Download the `v0.1.0` installer for your OS from [GitHub Releases](https://github.com/Kennny7/omniscribe-studio/releases/tag/v0.1.0):
   - **Windows:** `.exe` (NSIS) or `.msi`
   - **Linux:** `.AppImage` or `.deb`
   - **macOS:** `.dmg`
2. Launch OmniScribe Studio. No Docker setup is required—local SQLite storage, local vector retrieval, and live in-app streaming start automatically.

### Option B: One-Click Source Launch (Windows)
Double-click `scripts\launch_desktop.bat` to automatically create `.env`, start the FastAPI gateway in local SQLite mode, and open the desktop UI.

### Option C: Developer Setup
```bash
cp .env.example .env
uv sync --all-packages --dev
uv run uvicorn core_gateway.main:app --reload --port 8000
```
In a second terminal:
```bash
cd frontend-angular
npm ci
npm run start
```
*(Optional)* To enable PostgreSQL, Neo4j, Qdrant, Redis, and FlareSolverr containers:
```bash
docker compose up -d
```

---

## Key Capabilities

### 1. Dynamic DAG Web Crawler & Multi-Format Ingestion
- **Dynamic Structure Inspection:** Submit a novel profile page, table-of-contents URL, or chapter URL. The crawler inspects page structure, builds a structured DAG crawling plan using your selected censored or uncensored model, and discovers ordered chapter links dynamically across unknown sites.
- **Automatic Deduplication:** Chapter URLs, normalized titles, and SHA-256 content hashes are tracked per project. If you ingest 100 chapters today and re-run the same novel later with 200 chapters, chapters 1–100 are skipped automatically and only chapters 101–200 are fetched.
- **Metadata Tagging:** Every chapter and chunk is tagged (`character_description`, `scenario`, `worldbuilding`, `dialogue`, `combat_action`, `cultivation_system`, `romance_mature`, `plot_twist`, `filler_slice_of_life`) so retrieval pulls exactly the type of scene reference you need.
- **Multi-Format & Messy Paste Batches:** Ingest `.epub`, `.pdf`, `.docx`, `.doc` (via LibreOffice/antiword when installed), `.md`, `.txt`, or paste large batches of rough copy-pasted text (character sheets, world notes, raw chapters) directly—broken grammar or typos are handled cleanly.
- **Targeted Translation:** Detected non-English raw chapters are routed through your targeted translation model (with glossary consistency and optional uncensored translation mode).
- **Honest Failure Handling:** Optional user-supplied extraction endpoints (such as a configured Firecrawl API or FlareSolverr instance) are supported. If a site remains unreachable or gated behind an anti-bot/CAPTCHA challenge after bounded retries, the DAG stops cleanly and reports the failure reason instead of looping indefinitely.

### 2. Optional RAG & Original Style Synthesis
- **Always Optional:** Toggle **RAG ON/OFF** anytime in the top bar. If you do not want existing novels in your database to influence a project, skip them completely.
- **Never Verbatim Copying:** Choose between *No Reference Style*, *Creative Inspiration*, and *Structural Rhythm Only*. System directives guide the model to absorb pacing and tone while inventing 100% original prose, dialogue, and plot events.
- **Works Without Docker:** Includes a built-in SQLite cosine-similarity vector store fallback whenever Qdrant is offline.

### 3. Long-Form Plotline DAG Designer
- Breaks large creative instructions into an ordered **Directed Acyclic Graph (DAG)** of dependent steps (`decompose_goal` → `reference_synthesis` → `macro_arcs` → `filler_pacing` → `branch_options` → `chapter_windows` → `continuity_check`).
- Supports **10 to 500 chapter horizons** so complex stories breathe across dozens or hundreds of chapters instead of cramming everything into one chapter.
- Balances main arcs with configurable **filler / slice-of-life ratios** and returns **multiple development options** to choose from.
- **Automation Modes:** Choose **Ask** (inspect plan before executing), **Default** (pause at branching choices), or **Turbo** (auto-run end-to-end).

### 4. Universal Workspace Integration (Zettlr, Obsidian, Markdown & Plain Text)
- Open any local folder of `.md`, `.markdown`, or `.txt` chapters directly.
- Preserves YAML frontmatter used by Zettlr, Obsidian, and static-site tools.
- **Plot Till Now Reader:** Reads chapters sequentially into a low-RAM rolling summary so the model stays aware of past events.
- **Always-On Backups & Undo:** Every file save automatically creates a timestamped snapshot inside `.omniscribe_backups/` before modifying the chapter. Undo any individual paragraph version or roll back the entire file in one click.

---

## Targeted Local Models

Instead of defaulting to generic all-purpose chat models, OmniScribe Studio curates **purpose-built fiction, uncensored creative writing, and dedicated literary translation models** sized for **8 GB** and **16–32 GB RAM** machines:

| Role | RAM Tier | Censored / Standard | Uncensored (Dark / Adult / Gore) |
| --- | --- | --- | --- |
| **Novel Writing & Plot** | 16–32 GB | `HammerAI/wayfarer:12b-q4_K_M` (7.5 GB) | `HammerAI/rocinante-v1.1:12b-q4_K_M` (7.5 GB) · `nchapman/mn-12b-mag-mell-r1` (8.1 GB) |
| **Novel Writing & Plot** | 8 GB Lite | `fluffy/l3-8b-stheno-v3.2` (4.9 GB) | `fluffy/l3-8b-stheno-v3.2` (4.9 GB) |
| **Raw Translation (CN/JP/KR → EN)** | 16–32 GB | `demonbyron/HY-MT1.5-7B` (4.7 GB) · `translategemma:12b` (8.1 GB) | `huihui_ai/hy-mt1.5-abliterated` (4.7 GB) |
| **Raw Translation** | 8 GB Lite | `translategemma:4b` (3.3 GB) | `huihui_ai/hy-mt1.5-abliterated:1.8b` (1.2 GB) |
| **Embeddings (Optional RAG)** | 8 GB / 16–32 GB | `nomic-embed-text:latest` (274 MB, 768-dim) · `bge-m3` (1.2 GB, 1024-dim multilingual) | — |

You can pull any custom Ollama or `hf.co/...` GGUF tag directly inside **Models & Connections**.

---

## Same-Wi-Fi Remote Hosting

If your writing laptop has limited RAM, run Ollama on a second laptop connected to the same Wi-Fi network:

1. **On the hosting laptop**, expose Ollama on the local network and restart it:
   ```powershell
   [Environment]::SetEnvironmentVariable("OLLAMA_HOST", "0.0.0.0:11434", "User")
   ```
   *(Ensure Windows Firewall allows inbound TCP on port `11434` on Private networks.)*
2. **Pull targeted models** from the hosting laptop (or trigger pulls directly from OmniScribe Studio):
   ```powershell
   ollama pull translategemma:4b
   ollama pull fluffy/l3-8b-stheno-v3.2
   ollama pull HammerAI/wayfarer:12b-q4_K_M
   ollama pull HammerAI/rocinante-v1.1:12b-q4_K_M
   ollama pull bge-m3
   ```
3. **In OmniScribe Studio**, open **Models & Connections**, set the host URL to `http://<HOST-LAPTOP-IP>:11434`, click **Test Connection**, select your RAM preset, and save.

---

## Architecture

```mermaid
flowchart TD
    UI["Angular 22 / Tauri 2 Desktop Workbench"] <-->|REST + WebSocket| GW["core-gateway (FastAPI :8000)"]

    subgraph Engines["Modular Python Workspace (uv)"]
        Ingest["ingestion-scraper (Dynamic DAG Crawler, File & Paste)"]
        Trans["translation-pipeline (TranslateGemma / HY-MT1.5)"]
        Editor["manuscript-editor (Zettlr MD, Backups, Undo, Anti-Cliche)"]
        Swarm["agent-swarm (15-Dim Trait DNA & Plotline DAG)"]
        Lore["rag-lore-engine (Optional Metadata-Tagged RAG & Auditor)"]
        Trainer["model-trainer (Unsloth QLoRA Dataset Exporter)"]
    end

    GW --> Engines
    Engines --> Local["Zero-Config SQLite Lite + Local Vectors + Async Event Bus"]
    Engines -.-> Docker["Optional Docker: PostgreSQL + Neo4j + Qdrant + Redis"]
    Engines --> Ollama["Local or Same-Wi-Fi LAN Ollama (Targeted Models)"]
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for service contracts and storage failover details.

---

## Verification & CI/CD

- **CI Pipeline (`.github/workflows/ci.yml`):** Runs `ruff check`, `pytest`, and Angular production builds on every push and pull request.
- **Release Pipeline (`.github/workflows/release.yml`):** Builds native **Windows (`.exe`/`.msi`)**, **Linux (`.AppImage`/`.deb`)**, and **macOS (`.dmg`)** Tauri bundles and publishes them automatically on `v*` tags.

Run checks locally:
```bash
uv run ruff check services tests src
uv run pytest -v
cd frontend-angular && npm run build
```

---

## Security Note

Never commit `.env`, API keys, SSH passwords, or HuggingFace tokens (`HF_TOKEN`) to source control. Use environment variables or the local UI settings panel (`data/settings.json`, excluded by `.gitignore`).

## License

Licensed under the [Apache License, Version 2.0](LICENSE).
