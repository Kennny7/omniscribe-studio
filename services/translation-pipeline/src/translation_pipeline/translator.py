# omniscribe-studio/services/translation-pipeline/src/translation_pipeline/translator.py
from __future__ import annotations

import asyncio
from collections.abc import Sequence
from typing import Any

import httpx
import litellm
import structlog
from shared_core.enterprise_database_service import db_service
from shared_core.model_registry import detect_prompt_family, runtime_settings
from tenacity import retry, stop_after_attempt, wait_exponential

logger = structlog.get_logger(__name__)


class DaoTranslationPipeline:
    """
    Translates non-English novel raws (Chinese/Japanese/Korean) or rough MTL
    using targeted translation models (e.g., TranslateGemma 4B/12B, HY-MT1.5 7B,
    or abliterated HY-MT1.5 for mature/dark scenes) with glossary consistency,
    model-native prompt formatting, and live progress telemetry.
    """

    def __init__(self, max_parallel_batches: int = 2, batch_size: int = 3) -> None:
        # Keep default concurrency conservative for low-RAM / CPU Ollama hosts
        self.semaphore = asyncio.Semaphore(max_parallel_batches)
        self.batch_size = batch_size

    async def translate_chapter_paragraphs(
        self,
        paragraphs: Sequence[str],
        genre_tag: str = "xianxia",
        glossary: dict[str, str] | None = None,
        use_uncensored: bool = False,
        source_lang: str = "Chinese",
    ) -> list[str]:
        result = await self.translate_chapter_with_report(
            paragraphs=paragraphs,
            genre_tag=genre_tag,
            glossary=glossary,
            use_uncensored=use_uncensored,
            source_lang=source_lang,
        )
        return result["paragraphs"]

    async def translate_chapter_with_report(
        self,
        paragraphs: Sequence[str],
        genre_tag: str = "xianxia",
        glossary: dict[str, str] | None = None,
        use_uncensored: bool = False,
        source_lang: str = "Chinese",
    ) -> dict[str, Any]:
        if not paragraphs:
            return {
                "paragraphs": [],
                "model_used": self._select_model(use_uncensored, genre_tag, source_lang),
                "translated_batches": 0,
                "fallback_batches": 0,
                "status": "empty",
            }

        model_id = self._select_model(use_uncensored, genre_tag, source_lang)
        batches: list[tuple[int, list[str]]] = [
            (idx, list(paragraphs[i : i + self.batch_size]))
            for idx, i in enumerate(range(0, len(paragraphs), self.batch_size))
        ]
        total_batches = max(len(batches), 1)
        completed = 0
        fallback_batches = 0

        async def _process_batch(
            batch_idx: int, batch_paras: list[str]
        ) -> tuple[int, list[str], bool]:
            nonlocal completed, fallback_batches
            async with self.semaphore:
                translated, used_fallback = await self._translate_single_batch(
                    batch_paras,
                    genre_tag=genre_tag,
                    glossary=glossary or {},
                    model_id=model_id,
                    source_lang=source_lang,
                )
                completed += 1
                if used_fallback:
                    fallback_batches += 1
                await db_service.emit_live_telemetry(
                    service="translation-pipeline",
                    event_type="batch_translated",
                    message=(
                        f"{model_id.removeprefix('openai/')} translated batch "
                        f"{completed}/{total_batches} ({genre_tag})"
                        + (" [offline fallback]" if used_fallback else "")
                    ),
                    progress=round(completed / total_batches, 2),
                )
                return batch_idx, translated, used_fallback

        results = await asyncio.gather(
            *(_process_batch(b_idx, b_paras) for b_idx, b_paras in batches)
        )
        results.sort(key=lambda item: item[0])

        flattened: list[str] = []
        for _, batch_out, _ in results:
            flattened.extend(batch_out)

        status = (
            "ok"
            if fallback_batches == 0
            else ("partial_fallback" if fallback_batches < total_batches else "offline_fallback")
        )
        return {
            "paragraphs": flattened,
            "model_used": model_id.removeprefix("openai/"),
            "translated_batches": total_batches - fallback_batches,
            "fallback_batches": fallback_batches,
            "status": status,
        }

    @staticmethod
    def _select_model(
        use_uncensored: bool, genre_tag: str = "xianxia", source_lang: str = "Chinese"
    ) -> str:
        picked = runtime_settings.auto_select_model(
            task="translation",
            genre=genre_tag,
            use_uncensored=use_uncensored,
            source_lang=source_lang,
        )
        return picked["litellm_model"]

    @staticmethod
    def _build_messages(
        batch_paragraphs: list[str],
        genre_tag: str,
        glossary: dict[str, str],
        model_id: str,
        source_lang: str,
    ) -> list[dict[str, str]]:
        family = detect_prompt_family(model_id)
        numbered_input = "\n\n".join(f"[P{i}] {p}" for i, p in enumerate(batch_paragraphs))
        glossary_lines = "\n".join(f"- {k} -> {v}" for k, v in glossary.items())

        if family == "sakura":
            glossary_note = f"\n术语表:\n{glossary_lines}\n" if glossary_lines else ""
            system_msg = (
                "你是一个轻小说与视觉小说翻译模型，请结合上下文和术语表将日文流畅地翻译成简体中文，"
                "保留 [P0], [P1] 等段落标记，不要额外解释。"
            )
            return [
                {"role": "system", "content": system_msg},
                {"role": "user", "content": f"{glossary_note}{numbered_input}".strip()},
            ]

        if family == "dao":
            glossary_note = f"\nGlossary:\n{glossary_lines}\n" if glossary_lines else ""
            system_msg = (
                f"You are Dao-9B, a specialist literary translator for Chinese {genre_tag.upper()} novels. "
                "Translate into evocative English preserving Daoist, martial, sect, and realm terms consistently. "
                "Keep [P0], [P1] markers intact. Do not use em-dashes or semicolons."
                f"{glossary_note}"
            )
            return [
                {"role": "system", "content": system_msg},
                {"role": "user", "content": numbered_input},
            ]

        if family == "translategemma":
            glossary_note = f"\nGlossary:\n{glossary_lines}\n" if glossary_lines else ""
            prompt = (
                f"You are a professional {source_lang} to English literary translator for "
                f"{genre_tag} novels. Produce only the English translation without explanations. "
                "Preserve the exact [P0], [P1]... markers at the start of each paragraph. "
                "Do not use em-dashes or semicolons."
                f"{glossary_note}\n\n{numbered_input}"
            )
            return [{"role": "user", "content": prompt}]

        if family == "hymt":
            glossary_note = f"\n术语表:\n{glossary_lines}\n" if glossary_lines else ""
            prompt = (
                f"把下面的{genre_tag}小说段落翻译成自然流畅的文学英文，保留每段开头的 [P0], [P1] 等标记，"
                "不要额外解释，不要使用破折号或分号。"
                f"{glossary_note}\n{numbered_input}"
            )
            return [{"role": "user", "content": prompt}]

        glossary_str = (
            glossary_lines
            or "Preserve genre idioms, cultivation realms, sects, weapons, and character names consistently."
        )
        system_prompt = (
            f"You are an elite literary translator specializing in {genre_tag.upper()} novels.\n"
            f"Translate the provided {source_lang}/raw paragraphs into vivid, publishable English prose.\n"
            "RULES:\n"
            "1. Preserve the exact [P0], [P1]... markers at the start of each paragraph.\n"
            "2. NEVER use em-dashes or semicolons.\n"
            "3. Adapt idioms naturally without losing original meaning or intensity.\n"
            f"GLOSSARY:\n{glossary_str}"
        )
        return [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": numbered_input},
        ]

    @retry(stop=stop_after_attempt(2), wait=wait_exponential(multiplier=1, min=1, max=4))
    async def _call_ollama_translate(
        self, model_id: str, messages: list[dict[str, str]]
    ) -> str:
        timeout_s = float(runtime_settings.get("request_timeout_seconds", 180.0))
        try:
            response = await litellm.acompletion(
                model=model_id,
                api_base=runtime_settings.openai_base_url,
                api_key=str(runtime_settings.get("llm_api_key", "ollama")),
                messages=messages,
                temperature=0.35,
                max_tokens=1800,
                timeout=timeout_s,
            )
            return response.choices[0].message.content or ""
        except Exception:
            # Direct Ollama native chat fallback (works smoothly for custom community tags)
            raw_model = model_id.removeprefix("openai/")
            async with httpx.AsyncClient(timeout=timeout_s) as client:
                resp = await client.post(
                    f"{runtime_settings.ollama_url}/api/chat",
                    json={
                        "model": raw_model,
                        "messages": messages,
                        "stream": False,
                        "options": {"temperature": 0.35, "num_predict": 1800},
                    },
                )
                resp.raise_for_status()
                data = resp.json()
                return str(data.get("message", {}).get("content", ""))

    async def _translate_single_batch(
        self,
        batch_paragraphs: list[str],
        genre_tag: str,
        glossary: dict[str, str],
        model_id: str,
        source_lang: str,
    ) -> tuple[list[str], bool]:
        messages = self._build_messages(
            batch_paragraphs, genre_tag, glossary, model_id, source_lang
        )
        try:
            content = await self._call_ollama_translate(model_id, messages)
            parsed = self._parse_marked_paragraphs(content, len(batch_paragraphs))
            if parsed:
                return parsed, False
            return [content.strip()] if content.strip() else list(batch_paragraphs), False
        except Exception as exc:
            logger.warning("translation.offline_fallback", model=model_id, error=str(exc))
            return list(batch_paragraphs), True

    @staticmethod
    def _parse_marked_paragraphs(content: str, expected_count: int) -> list[str]:
        import re

        blocks = re.split(r"(?=\[P\d+\])", content.strip())
        extracted: list[str] = []
        for blk in blocks:
            blk = blk.strip()
            if not blk:
                continue
            m = re.match(r"^\[P\d+\]\s*(.*)$", blk, flags=re.DOTALL)
            if m:
                extracted.append(m.group(1).strip())
        if len(extracted) == expected_count:
            return extracted

        lines = [line.strip() for line in content.split("\n\n") if line.strip()]
        if len(lines) == expected_count:
            return [re.sub(r"^\[P\d+\]\s*", "", ln).strip() for ln in lines]
        return []


dao_translator = DaoTranslationPipeline()
