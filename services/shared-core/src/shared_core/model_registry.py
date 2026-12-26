# omniscribe-studio/services/shared-core/src/shared_core/model_registry.py
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from shared_core.config import settings


@dataclass(frozen=True)
class TargetedModelSpec:
    id: str
    display_name: str
    role: str  # "prose_censored" | "prose_uncensored" | "translation_censored" | "translation_uncensored" | "embedding"
    ram_tier: str  # "8gb" | "16_32gb"
    params: str
    size_gb: float
    context_window: int
    censored: bool
    prompt_family: str  # "creative" | "translategemma" | "hymt" | "embedding"
    description: str


# Curated targeted models — intentionally excludes general-purpose Qwen/Gemini chat models.
TARGETED_MODEL_CATALOG: tuple[TargetedModelSpec, ...] = (
    # --- Low-Resource Tier (8 GB RAM) ---
    TargetedModelSpec(
        id="fluffy/l3-8b-stheno-v3.2",
        display_name="Stheno v3.2 (8B Fiction)",
        role="prose_uncensored",
        ram_tier="8gb",
        params="8B",
        size_gb=4.9,
        context_window=8192,
        censored=False,
        prompt_family="creative",
        description="Dedicated creative fiction and character roleplay fine-tune (Sao10K). Uncensored, fast on 8 GB RAM.",
    ),
    TargetedModelSpec(
        id="translategemma:4b",
        display_name="TranslateGemma 4B",
        role="translation_censored",
        ram_tier="8gb",
        params="4B",
        size_gb=3.3,
        context_window=8192,
        censored=True,
        prompt_family="translategemma",
        description="Dedicated translation model across 55 languages. Smooth on CPU and 8 GB RAM.",
    ),
    TargetedModelSpec(
        id="huihui_ai/hy-mt1.5-abliterated:1.8b",
        display_name="HY-MT1.5 Abliterated 1.8B",
        role="translation_uncensored",
        ram_tier="8gb",
        params="1.8B",
        size_gb=1.2,
        context_window=4096,
        censored=False,
        prompt_family="hymt",
        description="Compact abliterated translation model for raw dark/mature passages on tight RAM.",
    ),
    TargetedModelSpec(
        id="nomic-embed-text:latest",
        display_name="Nomic Embed Text",
        role="embedding",
        ram_tier="8gb",
        params="137M",
        size_gb=0.27,
        context_window=2048,
        censored=True,
        prompt_family="embedding",
        description="Lightweight 768-dim English/mixed RAG embedding model for 8 GB laptops.",
    ),
    # --- Balanced / High-Quality Tier (16-32 GB RAM) ---
    TargetedModelSpec(
        id="HammerAI/wayfarer:12b-q4_K_M",
        display_name="Wayfarer 12B (Narrative & Plot)",
        role="prose_censored",
        ram_tier="16_32gb",
        params="12B",
        size_gb=7.5,
        context_window=32768,
        censored=True,
        prompt_family="creative",
        description="LatitudeGames narrative adventure & plotting model built for dramatic stakes, pacing, and conflict.",
    ),
    TargetedModelSpec(
        id="HammerAI/rocinante-v1.1:12b-q4_K_M",
        display_name="Rocinante v1.1 12B (Uncensored Prose)",
        role="prose_uncensored",
        ram_tier="16_32gb",
        params="12B",
        size_gb=7.5,
        context_window=32768,
        censored=False,
        prompt_family="creative",
        description="TheDrummer literary prose fine-tune for vivid, uninhibited dark fantasy, horror, combat, and mature romance.",
    ),
    TargetedModelSpec(
        id="nchapman/mn-12b-mag-mell-r1",
        display_name="Mag-Mell R1 12B (Uncensored Story)",
        role="prose_uncensored",
        ram_tier="16_32gb",
        params="12B",
        size_gb=8.1,
        context_window=32768,
        censored=False,
        prompt_family="creative",
        description="Community storytelling merge praised for character dynamics, long-form flow, and scene expansion.",
    ),
    TargetedModelSpec(
        id="demonbyron/HY-MT1.5-7B",
        display_name="HY-MT1.5 7B (CN/EN Translation)",
        role="translation_censored",
        ram_tier="16_32gb",
        params="7B",
        size_gb=4.7,
        context_window=8192,
        censored=True,
        prompt_family="hymt",
        description="Tencent dedicated translation model with terminology/glossary consistency and idiom fidelity.",
    ),
    TargetedModelSpec(
        id="translategemma:12b",
        display_name="TranslateGemma 12B",
        role="translation_censored",
        ram_tier="16_32gb",
        params="12B",
        size_gb=8.1,
        context_window=8192,
        censored=True,
        prompt_family="translategemma",
        description="Higher-fidelity dedicated translation model for nuanced literary prose across 55 languages.",
    ),
    TargetedModelSpec(
        id="huihui_ai/hy-mt1.5-abliterated",
        display_name="HY-MT1.5 Abliterated 7B",
        role="translation_uncensored",
        ram_tier="16_32gb",
        params="7B",
        size_gb=4.7,
        context_window=8192,
        censored=False,
        prompt_family="hymt",
        description="Uncensored dedicated translation model preserving raw mature, grim, or violent webnovel scenes.",
    ),
    TargetedModelSpec(
        id="bge-m3",
        display_name="BGE-M3 (Multilingual Embed)",
        role="embedding",
        ram_tier="16_32gb",
        params="568M",
        size_gb=1.2,
        context_window=8192,
        censored=True,
        prompt_family="embedding",
        description="1024-dim multilingual embedding model for cross-lingual Chinese/Japanese/Korean/English RAG.",
    ),
)

RAM_TIER_PRESETS: dict[str, dict[str, str]] = {
    "8gb": {
        "prose_model": "fluffy/l3-8b-stheno-v3.2",
        "uncensored_model": "fluffy/l3-8b-stheno-v3.2",
        "translation_model": "translategemma:4b",
        "translation_uncensored_model": "huihui_ai/hy-mt1.5-abliterated:1.8b",
        "tagger_model": "translategemma:4b",
        "embedding_model": "nomic-embed-text:latest",
    },
    "16_32gb": {
        "prose_model": "HammerAI/wayfarer:12b-q4_K_M",
        "uncensored_model": "HammerAI/rocinante-v1.1:12b-q4_K_M",
        "translation_model": "translategemma:4b",
        "translation_uncensored_model": "huihui_ai/hy-mt1.5-abliterated",
        "tagger_model": "HammerAI/wayfarer:12b-q4_K_M",
        "embedding_model": "bge-m3",
    },
}


class RuntimeSettingsManager:
    """
    Persists user-selected Ollama host (local or remote Wi-Fi device), targeted models,
    RAM tier, RAG opt-in/out, style synthesis mode, and Firecrawl/FlareSolverr endpoints.
    """

    def __init__(self, path: Path | None = None) -> None:
        self._path = path or (settings.DATA_DIR / "settings.json")
        self._state: dict[str, Any] = self._defaults()
        self.load()

    @staticmethod
    def _defaults() -> dict[str, Any]:
        return {
            "ollama_base_url": settings.ollama_native_url,
            "llm_api_key": settings.LLM_API_KEY,
            "ram_tier": "16_32gb",
            "prose_model": settings.raw_model_name(settings.DEFAULT_PROSE_MODEL),
            "uncensored_model": settings.raw_model_name(settings.UNCENSORED_MODEL),
            "translation_model": settings.raw_model_name(settings.TRANSLATION_MODEL),
            "translation_uncensored_model": settings.raw_model_name(
                settings.TRANSLATION_UNCENSORED_MODEL
            ),
            "tagger_model": settings.raw_model_name(settings.FAST_TAGGER_MODEL),
            "embedding_model": settings.EMBEDDING_MODEL,
            "use_rag_default": True,
            "style_mode_default": "inspired",  # "none" | "inspired" | "structural_mimic"
            "automation_mode_default": "default",  # "ask" | "default" | "turbo"
            "firecrawl_api_url": settings.FIRECRAWL_API_URL,
            "firecrawl_api_key": settings.FIRECRAWL_API_KEY,
            "flaresolverr_url": settings.FLARESOLVERR_URL,
            "active_workspace_path": "",
            "request_timeout_seconds": settings.LLM_TIMEOUT_SECONDS,
        }

    def load(self) -> dict[str, Any]:
        if self._path.exists():
            try:
                loaded = json.loads(self._path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    self._state.update(loaded)
            except Exception:
                pass
        return dict(self._state)

    def save(self) -> dict[str, Any]:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(json.dumps(self._state, indent=2), encoding="utf-8")
        return dict(self._state)

    def get(self, key: str, default: Any = None) -> Any:
        return self._state.get(key, default)

    def snapshot(self) -> dict[str, Any]:
        # Mask any API key when returning to UI
        snap = dict(self._state)
        if snap.get("firecrawl_api_key"):
            snap["firecrawl_api_key_set"] = True
            snap["firecrawl_api_key"] = "***configured***"
        else:
            snap["firecrawl_api_key_set"] = False
        return snap

    def update(self, patch: dict[str, Any]) -> dict[str, Any]:
        for key, value in patch.items():
            if value is None:
                continue
            if key == "firecrawl_api_key" and value == "***configured***":
                continue
            if key == "ollama_base_url":
                cleaned = str(value).strip().rstrip("/")
                if cleaned.endswith("/v1"):
                    cleaned = cleaned[:-3]
                if cleaned and not cleaned.startswith(("http://", "https://")):
                    cleaned = f"http://{cleaned}"
                self._state[key] = cleaned
            elif key in self._state:
                self._state[key] = value
        # Apply RAM preset automatically if ram_tier switched without explicit model overrides
        tier = patch.get("ram_tier")
        if tier in RAM_TIER_PRESETS:
            preset = RAM_TIER_PRESETS[tier]
            for pk, pv in preset.items():
                if pk not in patch or patch[pk] is None:
                    self._state[pk] = pv
        return self.save()

    @property
    def openai_base_url(self) -> str:
        base = str(self._state.get("ollama_base_url") or settings.ollama_native_url).rstrip("/")
        return base if base.endswith("/v1") else f"{base}/v1"

    @property
    def ollama_url(self) -> str:
        base = str(self._state.get("ollama_base_url") or settings.ollama_native_url).rstrip("/")
        return base[:-3] if base.endswith("/v1") else base

    def litellm_model(self, role_key: str) -> str:
        name = str(self._state.get(role_key) or "").strip()
        if not name:
            name = str(self._state.get("prose_model") or "HammerAI/wayfarer:12b-q4_K_M")
        return name if name.startswith("openai/") else f"openai/{name}"

    def catalog(self) -> list[dict[str, Any]]:
        return [asdict(m) for m in TARGETED_MODEL_CATALOG]


def detect_prompt_family(model_name: str) -> str:
    lowered = model_name.lower()
    if "translategemma" in lowered:
        return "translategemma"
    if "hy-mt" in lowered or "hunyuan-mt" in lowered:
        return "hymt"
    return "creative"


runtime_settings = RuntimeSettingsManager()
