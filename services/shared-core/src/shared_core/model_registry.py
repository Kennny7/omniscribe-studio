# omniscribe-studio/services/shared-core/src/shared_core/model_registry.py
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from shared_core.config import settings


@dataclass(frozen=True)
class TargetedModelSpec:
    id: str
    display_name: str
    role: str  # "prose_censored" | "prose_uncensored" | "translation_censored" | "translation_uncensored" | "audit_long_context" | "embedding"
    ram_tier: str  # "8gb" | "16_32gb" | "32gb_plus"
    params: str
    size_gb: float
    context_window: int
    censored: bool
    prompt_family: str  # "creative" | "translategemma" | "hymt" | "dao" | "sakura" | "embedding"
    description: str
    tags: tuple[str, ...] = field(default_factory=tuple)


# Curated targeted models — intentionally excludes general-purpose Qwen/Gemini chat defaults.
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
        description="Creative fiction and character roleplay fine-tune (Sao10K). Uncensored and responsive on 8 GB RAM.",
        tags=("8gb-lite", "uncensored", "fiction", "roleplay", "dialogue"),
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
        description="Dedicated translation model across 55 languages. Fast on CPU and 8 GB RAM.",
        tags=("8gb-lite", "translation", "multilingual", "fast"),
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
        description="Compact abliterated translation model for raw dark or mature passages on tight RAM.",
        tags=("8gb-lite", "translation", "uncensored", "chinese", "fast"),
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
        description="Lightweight 768-dim embedding model for optional RAG on 8 GB systems.",
        tags=("embedding", "rag", "8gb-lite", "english"),
    ),
    # --- Balanced Tier (16-32 GB RAM) ---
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
        description="LatitudeGames narrative adventure and plotting model built for dramatic stakes, pacing, and conflict.",
        tags=("narrative", "plot", "fantasy", "xianxia", "wuxia"),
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
        tags=("uncensored", "literary", "dark-fantasy", "horror", "mature"),
    ),
    TargetedModelSpec(
        id="CognitiveComputations/dolphin-mistral-nemo:12b",
        display_name="Dolphin Mistral-Nemo (12B)",
        role="prose_uncensored",
        ram_tier="16_32gb",
        params="12B",
        size_gb=7.1,
        context_window=32768,
        censored=False,
        prompt_family="creative",
        description="Uncensored 12B model for dark fantasy, horror, grim combat, and mature fiction with long context.",
        tags=("uncensored", "dark-fantasy", "horror", "adult", "gore"),
    ),
    TargetedModelSpec(
        id="hf.co/Epiculous/Violet_Twilight-v0.2-GGUF:Q4_K_M",
        display_name="Violet Twilight v0.2 (12B Merge)",
        role="prose_uncensored",
        ram_tier="16_32gb",
        params="12B",
        size_gb=7.5,
        context_window=32768,
        censored=False,
        prompt_family="creative",
        description="Stylistic SLERP merge tuned for dense roleplay, rich character voice, dialogue nuance, and immersion.",
        tags=("roleplay", "prose-merge", "character", "dialogue", "romance"),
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
        description="Storytelling merge praised for character dynamics, long-form flow, and smooth scene expansion.",
        tags=("uncensored", "storytelling", "dialogue", "long-form"),
    ),
    TargetedModelSpec(
        id="hf.co/NikolayKozloff/dao-9b-Q8_0-GGUF",
        display_name="Dao-9B (Xianxia / Wuxia Translator)",
        role="translation_censored",
        ram_tier="16_32gb",
        params="9B",
        size_gb=9.7,
        context_window=16384,
        censored=True,
        prompt_family="dao",
        description="Dedicated classical Chinese Xianxia and Wuxia to English literary translator with glossary support.",
        tags=("translation", "chinese", "xianxia", "wuxia", "glossary"),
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
        description="Tencent dedicated translation model with terminology consistency and idiom fidelity across 33 languages.",
        tags=("translation", "chinese", "english", "glossary", "multilingual"),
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
        tags=("translation", "uncensored", "chinese", "dark-fantasy", "mature"),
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
        tags=("translation", "multilingual", "literary"),
    ),
    TargetedModelSpec(
        id="quantumcookie/Sakura-Galtransl-v3.7:7b",
        display_name="Sakura-GalTransl v3.7 (7B)",
        role="translation_censored",
        ram_tier="16_32gb",
        params="7B",
        size_gb=4.7,
        context_window=8192,
        censored=True,
        prompt_family="sakura",
        description="Specialized Japanese light novel and visual novel translator (JP -> ZH) with pronoun and glossary control.",
        tags=("translation", "japanese", "light-novel", "visual-novel", "jp-to-zh"),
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
        description="1024-dim multilingual embedding model for cross-lingual Chinese, Japanese, Korean, and English RAG.",
        tags=("embedding", "rag", "multilingual", "chinese", "japanese"),
    ),
    # --- High-Memory Tier (32 GB+ RAM) ---
    TargetedModelSpec(
        id="command-r",
        display_name="Command-R (35B Continuity & RAG)",
        role="audit_long_context",
        ram_tier="32gb_plus",
        params="35B",
        size_gb=19.0,
        context_window=131072,
        censored=True,
        prompt_family="creative",
        description="Extended-context 35B model built for RAG grounding, deep continuity auditing, and long-arc plot checks on high-memory hosts.",
        tags=("32gb-plus", "continuity", "rag", "plot-audit", "long-context"),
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
    Persists standalone/custom Ollama host settings, targeted model assignments,
    user-added custom models, auto-model selection, RAM tier, RAG defaults,
    and optional extraction service endpoints.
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
            "auto_model_selection": True,
            "prose_model": settings.raw_model_name(settings.DEFAULT_PROSE_MODEL),
            "uncensored_model": settings.raw_model_name(settings.UNCENSORED_MODEL),
            "translation_model": settings.raw_model_name(settings.TRANSLATION_MODEL),
            "translation_uncensored_model": settings.raw_model_name(
                settings.TRANSLATION_UNCENSORED_MODEL
            ),
            "tagger_model": settings.raw_model_name(settings.FAST_TAGGER_MODEL),
            "embedding_model": settings.EMBEDDING_MODEL,
            "use_rag_default": True,
            "style_mode_default": "inspired",
            "automation_mode_default": "default",
            "firecrawl_api_url": settings.FIRECRAWL_API_URL,
            "firecrawl_api_key": settings.FIRECRAWL_API_KEY,
            "flaresolverr_url": settings.FLARESOLVERR_URL,
            "active_workspace_path": "",
            "request_timeout_seconds": settings.LLM_TIMEOUT_SECONDS,
            "custom_models": [],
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
        tier = patch.get("ram_tier")
        if tier in RAM_TIER_PRESETS:
            preset = RAM_TIER_PRESETS[tier]
            for pk, pv in preset.items():
                if pk not in patch or patch[pk] is None:
                    self._state[pk] = pv
        return self.save()

    def add_custom_model(self, model_entry: dict[str, Any]) -> list[dict[str, Any]]:
        custom: list[dict[str, Any]] = list(self._state.get("custom_models") or [])
        mid = str(model_entry["id"]).strip()
        custom = [m for m in custom if m.get("id") != mid]
        tags_raw = model_entry.get("tags") or []
        tags = [str(t).strip().lower() for t in tags_raw if str(t).strip()]
        custom.append(
            {
                "id": mid,
                "display_name": str(model_entry.get("display_name") or mid).strip(),
                "role": str(model_entry.get("role") or "prose_censored"),
                "ram_tier": str(model_entry.get("ram_tier") or "16_32gb"),
                "params": str(model_entry.get("params") or "Custom"),
                "size_gb": float(model_entry.get("size_gb") or 0.0),
                "context_window": int(model_entry.get("context_window") or 8192),
                "censored": bool(model_entry.get("censored", True)),
                "prompt_family": detect_prompt_family(mid),
                "description": str(model_entry.get("description") or "User-added custom model."),
                "tags": tags or ["custom"],
                "is_custom": True,
            }
        )
        self._state["custom_models"] = custom
        self.save()
        return self.catalog()

    def remove_custom_model(self, model_id: str) -> list[dict[str, Any]]:
        custom: list[dict[str, Any]] = list(self._state.get("custom_models") or [])
        self._state["custom_models"] = [m for m in custom if m.get("id") != model_id]
        self.save()
        return self.catalog()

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
        built_in = [{**asdict(m), "tags": list(m.tags), "is_custom": False} for m in TARGETED_MODEL_CATALOG]
        custom = list(self._state.get("custom_models") or [])
        return built_in + custom

    def auto_select_model(
        self,
        *,
        task: str = "prose",  # "prose" | "translation" | "audit" | "plot"
        genre: str = "fantasy",
        metadata_tags: list[str] | None = None,
        use_uncensored: bool = False,
        source_lang: str = "",
        installed_models: list[str] | None = None,
    ) -> dict[str, str]:
        """
        Automatically chooses the best targeted model based on task, genre,
        metadata tags, source language, and censored/uncensored preference.
        Prefers installed models when `installed_models` is supplied.
        """
        if not self._state.get("auto_model_selection", True):
            role_key = (
                ("translation_uncensored_model" if use_uncensored else "translation_model")
                if task == "translation"
                else ("uncensored_model" if use_uncensored else "prose_model")
            )
            chosen = str(self._state.get(role_key) or self._state.get("prose_model"))
            return {"model": chosen, "litellm_model": _ensure_openai(chosen), "reason": "Manual model override active."}

        g = (genre or "").lower()
        tags = {t.lower() for t in (metadata_tags or [])}
        lang = (source_lang or "").lower()
        uncensored_needed = use_uncensored or g in {
            "dark_romance", "horror", "erotica", "adult", "gore", "grimdark",
        } or bool(tags & {"romance_mature", "gore"})

        def _match_installed(candidates: list[str]) -> str | None:
            if not installed_models:
                return None
            norm_installed = {m.lower(): m for m in installed_models}
            for cand in candidates:
                cl = cand.lower()
                for inst_l, inst_raw in norm_installed.items():
                    if inst_l == cl or inst_l.startswith(cl + ":") or cl.startswith(inst_l.split(":")[0] + ":"):
                        return inst_raw
            return None

        if task == "translation":
            if "japan" in lang or lang in {"ja", "jp"}:
                cands = [
                    "quantumcookie/Sakura-Galtransl-v3.7:7b",
                    "translategemma:12b",
                    "translategemma:4b",
                ]
                reason = "Japanese light/visual novel detected -> specialized Sakura/TranslateGemma translator."
            elif uncensored_needed:
                cands = [
                    "huihui_ai/hy-mt1.5-abliterated",
                    "huihui_ai/hy-mt1.5-abliterated:1.8b",
                    str(self._state.get("translation_uncensored_model") or ""),
                ]
                reason = "Mature/dark translation context -> abliterated HY-MT1.5."
            elif g in {"xianxia", "wuxia", "xuanhuan", "martial_arts"}:
                cands = [
                    "hf.co/NikolayKozloff/dao-9b-Q8_0-GGUF",
                    "demonbyron/HY-MT1.5-7B",
                    "translategemma:12b",
                    "translategemma:4b",
                ]
                reason = "Xianxia/Wuxia terminology -> Dao-9B / HY-MT1.5 / TranslateGemma."
            else:
                cands = [
                    str(self._state.get("translation_model") or ""),
                    "demonbyron/HY-MT1.5-7B",
                    "translategemma:12b",
                    "translategemma:4b",
                ]
                reason = "Standard literary translation -> targeted translation model."
            picked = _match_installed([c for c in cands if c]) or next(
                (c for c in cands if c), str(self._state.get("translation_model"))
            )
            return {"model": picked, "litellm_model": _ensure_openai(picked), "reason": reason}

        if task == "audit":
            cands = ["command-r", "HammerAI/wayfarer:12b-q4_K_M", str(self._state.get("prose_model") or "")]
            reason = "Continuity/lore audit -> Command-R (if installed) or narrative planner."
            picked = _match_installed([c for c in cands if c]) or str(self._state.get("prose_model"))
            return {"model": picked, "litellm_model": _ensure_openai(picked), "reason": reason}

        if uncensored_needed:
            if tags & {"dialogue", "character_description"} and not (tags & {"combat_action"}):
                cands = [
                    "hf.co/Epiculous/Violet_Twilight-v0.2-GGUF:Q4_K_M",
                    "HammerAI/rocinante-v1.1:12b-q4_K_M",
                    "nchapman/mn-12b-mag-mell-r1",
                    "CognitiveComputations/dolphin-mistral-nemo:12b",
                    "fluffy/l3-8b-stheno-v3.2",
                ]
                reason = "Character/dialogue-heavy mature scene -> Violet Twilight / Rocinante / Stheno."
            else:
                cands = [
                    "HammerAI/rocinante-v1.1:12b-q4_K_M",
                    "CognitiveComputations/dolphin-mistral-nemo:12b",
                    "nchapman/mn-12b-mag-mell-r1",
                    "fluffy/l3-8b-stheno-v3.2",
                ]
                reason = "Dark/horror/mature genre or uncensored toggle -> Rocinante / Dolphin / Stheno."
            picked = _match_installed(cands) or str(self._state.get("uncensored_model") or cands[0])
            return {"model": picked, "litellm_model": _ensure_openai(picked), "reason": reason}

        if tags & {"character_description", "dialogue"}:
            cands = [
                "hf.co/Epiculous/Violet_Twilight-v0.2-GGUF:Q4_K_M",
                "HammerAI/wayfarer:12b-q4_K_M",
                "nchapman/mn-12b-mag-mell-r1",
                str(self._state.get("prose_model") or ""),
            ]
            reason = "Dialogue or character-focused scene -> Violet Twilight / Wayfarer."
        else:
            cands = [
                "HammerAI/wayfarer:12b-q4_K_M",
                str(self._state.get("prose_model") or ""),
                "fluffy/l3-8b-stheno-v3.2",
            ]
            reason = "Narrative prose and long-form plotting -> Wayfarer 12B / configured prose model."
        picked = _match_installed([c for c in cands if c]) or str(self._state.get("prose_model"))
        return {"model": picked, "litellm_model": _ensure_openai(picked), "reason": reason}


def _ensure_openai(name: str) -> str:
    return name if name.startswith("openai/") else f"openai/{name}"


def detect_prompt_family(model_name: str) -> str:
    lowered = model_name.lower()
    if "translategemma" in lowered:
        return "translategemma"
    if "hy-mt" in lowered or "hunyuan-mt" in lowered:
        return "hymt"
    if "dao-9b" in lowered or "dao9b" in lowered:
        return "dao"
    if "sakura" in lowered or "galtransl" in lowered:
        return "sakura"
    return "creative"


runtime_settings = RuntimeSettingsManager()
