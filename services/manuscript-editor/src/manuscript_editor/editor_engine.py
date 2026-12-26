# omniscribe-studio/services/manuscript-editor/src/manuscript_editor/editor_engine.py
from __future__ import annotations

import asyncio
import re
from collections.abc import Sequence

import litellm
import structlog
from shared_core.enterprise_database_service import ParagraphVersionModel, db_service
from shared_core.model_registry import runtime_settings
from sqlalchemy import desc, select
from tenacity import retry, stop_after_attempt, wait_exponential

logger = structlog.get_logger(__name__)


class AntiClicheScrubber:
    """
    Deterministic post-processor that strips chatbot clichés, em-dashes (—),
    en-dashes (–), and semicolons (;) from any LLM output.
    """

    CLICHE_REPLACEMENTS: tuple[tuple[re.Pattern[str], str], ...] = (
        (re.compile(r"\ba shiver (?:ran |went )?down (?:his|her|their) spine\b", re.I), "cold dread settled in"),
        (re.compile(r"\blet out a breath (?:he|she|they) didn't know (?:he|she|they) (?:was|were) holding\b", re.I), "exhaled slowly"),
        (re.compile(r"\ba testament to\b", re.I), "proof of"),
        (re.compile(r"\blittle did (?:he|she|they) know\b", re.I), "unseen by anyone"),
        (re.compile(r"\bcouldn't help but\b", re.I), ""),
        (re.compile(r"\beyes widened in (?:shock|surprise|horror)\b", re.I), "gaze sharpened"),
        (re.compile(r"\ba tapestry of\b", re.I), "a web of"),
        (re.compile(r"\ba symphony of\b", re.I), "a chorus of"),
    )

    @classmethod
    def scrub(cls, text: str) -> str:
        cleaned = text
        cleaned = re.sub(r"\s*[—–]\s*", ", ", cleaned)
        cleaned = re.sub(r";\s*", ". ", cleaned)
        for pattern, replacement in cls.CLICHE_REPLACEMENTS:
            cleaned = pattern.sub(replacement, cleaned)
        cleaned = re.sub(r",\s*,", ",", cleaned)
        cleaned = re.sub(r"\s{2,}", " ", cleaned)
        return cleaned.strip()


class ParallelManuscriptEditor:
    """
    Rewrites, grammar-checks, or expands chapters paragraph-by-paragraph in parallel
    using targeted local/LAN models with full paragraph-level Undo versioning.
    """

    def __init__(self, concurrency_limit: int = 3) -> None:
        self.semaphore = asyncio.Semaphore(concurrency_limit)

    async def process_chapter_in_parallel(
        self,
        project_id: str,
        chapter_id: str,
        paragraphs: Sequence[str],
        instruction: str = "Polish grammar and elevate into authentic genre-appropriate novel prose.",
        genre_tag: str = "xianxia",
        use_uncensored_model: bool = False,
        author_agent_id: str = "grandmaster_lin",
        style_reference: str = "",
        style_mode: str = "inspired",
    ) -> list[dict[str, str | int]]:
        total = max(len(paragraphs), 1)
        completed = 0

        async def _worker(p_idx: int, raw_para: str) -> dict[str, str | int]:
            nonlocal completed
            async with self.semaphore:
                styled = await self._rewrite_single_paragraph(
                    raw_para=raw_para,
                    instruction=instruction,
                    genre_tag=genre_tag,
                    use_uncensored_model=use_uncensored_model,
                    style_reference=style_reference,
                    style_mode=style_mode,
                )
                version_num = await self.record_paragraph_version(
                    project_id=project_id,
                    chapter_id=chapter_id,
                    paragraph_index=p_idx,
                    raw_content=raw_para,
                    styled_content=styled,
                    author_agent_id=author_agent_id,
                    operation_type="uncensored_rewrite" if use_uncensored_model else "style_polish",
                )
                completed += 1
                await db_service.emit_live_telemetry(
                    service="manuscript-editor",
                    event_type="paragraph_processed",
                    message=f"Edited paragraph {completed}/{total} (v{version_num})",
                    progress=round(completed / total, 2),
                )
                return {
                    "paragraph_index": p_idx,
                    "version": version_num,
                    "original": raw_para,
                    "edited": styled,
                }

        results = await asyncio.gather(*(_worker(idx, para) for idx, para in enumerate(paragraphs)))
        results.sort(key=lambda item: int(item["paragraph_index"]))
        return results

    @retry(stop=stop_after_attempt(2), wait=wait_exponential(multiplier=1, min=1, max=4))
    async def _rewrite_single_paragraph(
        self,
        raw_para: str,
        instruction: str,
        genre_tag: str,
        use_uncensored_model: bool,
        style_reference: str,
        style_mode: str,
    ) -> str:
        picked = runtime_settings.auto_select_model(
            task="prose",
            genre=genre_tag,
            use_uncensored=use_uncensored_model,
        )
        target_model = picked["litellm_model"]
        ref_note = ""
        if style_reference and style_mode != "none":
            ref_note = (
                "\nOPTIONAL STYLE REFERENCE (do NOT copy words/phrases directly, only absorb rhythm & tone):\n"
                f"{style_reference[:800]}\n"
            )
        system_prompt = (
            f"You are a master {genre_tag.upper()} novelist and line editor.\n"
            f"Task: {instruction}\n"
            f"{ref_note}"
            "STRICT FORMATTING RULES:\n"
            "- Output ONLY the revised paragraph text without commentary.\n"
            "- NEVER use dashes or semicolons.\n"
            "- Avoid robotic transitional phrases or repetitive sentence starters."
        )
        try:
            resp = await litellm.acompletion(
                model=target_model,
                api_base=runtime_settings.openai_base_url,
                api_key=str(runtime_settings.get("llm_api_key", "ollama")),
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": raw_para},
                ],
                temperature=0.65,
                max_tokens=800,
                timeout=float(runtime_settings.get("request_timeout_seconds", 180.0)),
            )
            draft = resp.choices[0].message.content or raw_para
        except Exception as exc:
            logger.warning("editor.offline_fallback", model=target_model, error=str(exc))
            draft = raw_para

        return AntiClicheScrubber.scrub(draft)

    async def record_paragraph_version(
        self,
        project_id: str,
        chapter_id: str,
        paragraph_index: int,
        raw_content: str,
        styled_content: str,
        author_agent_id: str,
        operation_type: str,
    ) -> int:
        async with db_service.session() as session:
            stmt = (
                select(ParagraphVersionModel)
                .where(
                    ParagraphVersionModel.project_id == project_id,
                    ParagraphVersionModel.chapter_id == chapter_id,
                    ParagraphVersionModel.paragraph_index == paragraph_index,
                )
                .order_by(desc(ParagraphVersionModel.version_number))
                .limit(1)
            )
            res = await session.execute(stmt)
            latest = res.scalar_one_or_none()
            next_version = (latest.version_number + 1) if latest else 1

            session.add(
                ParagraphVersionModel(
                    project_id=project_id,
                    chapter_id=chapter_id,
                    paragraph_index=paragraph_index,
                    version_number=next_version,
                    raw_content=raw_content,
                    styled_content=styled_content,
                    author_agent_id=author_agent_id,
                    operation_type=operation_type,
                )
            )
            return next_version

    async def undo_paragraph_to_version(
        self,
        project_id: str,
        chapter_id: str,
        paragraph_index: int,
        target_version: int | None = None,
    ) -> dict[str, str | int]:
        async with db_service.session() as session:
            stmt = (
                select(ParagraphVersionModel)
                .where(
                    ParagraphVersionModel.project_id == project_id,
                    ParagraphVersionModel.chapter_id == chapter_id,
                    ParagraphVersionModel.paragraph_index == paragraph_index,
                )
                .order_by(desc(ParagraphVersionModel.version_number))
            )
            res = await session.execute(stmt)
            history = list(res.scalars().all())
            if not history:
                raise ValueError("No version history found for this paragraph.")

            if target_version is not None:
                chosen = next((h for h in history if h.version_number == target_version), history[-1])
            elif len(history) >= 2:
                chosen = history[1]
            else:
                chosen = history[0]

            return {
                "paragraph_index": paragraph_index,
                "restored_version": chosen.version_number,
                "content": chosen.raw_content if len(history) == 1 else chosen.styled_content,
            }


manuscript_editor = ParallelManuscriptEditor()
