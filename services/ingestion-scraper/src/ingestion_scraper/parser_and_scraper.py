# omniscribe-studio/services/ingestion-scraper/src/ingestion_scraper/parser_and_scraper.py
from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import structlog
from bs4 import BeautifulSoup
from shared_core.enterprise_database_service import (
    IngestedChapterModel,
    IngestedNovelModel,
    db_service,
)
from sqlalchemy import select

from ingestion_scraper.dag_crawler import (
    CJK_REGEX,
    classify_metadata_and_genres,
    compute_content_hash,
    dag_crawler,
    index_chapters_to_rag,
)
from ingestion_scraper.site_adapters import DomainSpecificExtractor

logger = structlog.get_logger(__name__)

CHAPTER_NUM_REGEX = re.compile(r"(?:chapter|ch\.?|第)\s*([0-9]+)", re.IGNORECASE)


@dataclass
class IngestedChapter:
    chapter_index: int
    title: str
    source_path_or_url: str
    paragraphs: list[str]
    is_non_english_raw: bool = False
    detected_genres: list[str] = field(default_factory=list)
    metadata_tags: list[str] = field(default_factory=list)
    content_hash: str = ""
    skipped_duplicate: bool = False


class NovelIngestionService:
    """
    Ingests local files or directories (.md, .txt, .docx, .doc, .epub, .pdf)
    in strict chapter order with SHA-256 deduplication, metadata tagging,
    optional RAG vector indexing, and clean dynamic web chapter fetching.
    """

    async def ingest_directory(
        self,
        directory_path: str | Path,
        project_id: str,
        explicit_genre: str | None = None,
        index_in_rag: bool = True,
        use_uncensored: bool = False,
    ) -> list[IngestedChapter]:
        root = Path(directory_path)
        if not root.exists():
            raise FileNotFoundError(f"Path not found: {root}")

        supported_exts = {".md", ".txt", ".docx", ".doc", ".pdf", ".epub"}
        if root.is_file():
            files = [root] if root.suffix.lower() in supported_exts else []
        else:
            files = [p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in supported_exts]

        files.sort(key=self._chapter_sort_key)

        async with db_service.session() as session:
            res = await session.execute(
                select(IngestedChapterModel.content_hash).where(
                    IngestedChapterModel.project_id == project_id
                )
            )
            existing_hashes = {row[0] for row in res.all() if row[0]}

        novel_id = hashlib.sha1(f"{project_id}:file:{root.resolve()}".encode()).hexdigest()[:16]
        chapters: list[IngestedChapter] = []
        total = max(len(files), 1)
        new_chapter_dicts: list[dict[str, object]] = []
        all_genres: set[str] = set()

        for idx, file_path in enumerate(files, start=1):
            raw_text = self._extract_text_from_file(file_path)
            paragraphs = [p.strip() for p in raw_text.splitlines() if len(p.strip()) > 1]
            if not paragraphs:
                continue

            joined = "\n\n".join(paragraphs)
            c_hash = compute_content_hash(joined)
            if c_hash in existing_hashes:
                chapters.append(
                    IngestedChapter(
                        chapter_index=idx,
                        title=file_path.stem,
                        source_path_or_url=str(file_path),
                        paragraphs=[],
                        content_hash=c_hash,
                        skipped_duplicate=True,
                    )
                )
                continue
            existing_hashes.add(c_hash)

            is_cjk = bool(CJK_REGEX.search(raw_text[:1200]))
            if explicit_genre:
                _, meta_tags = await classify_metadata_and_genres(
                    "\n".join(paragraphs[:8]), use_uncensored=use_uncensored
                )
                genres = [explicit_genre.lower()]
            else:
                genres, meta_tags = await classify_metadata_and_genres(
                    "\n".join(paragraphs[:8]), use_uncensored=use_uncensored
                )
            all_genres.update(genres)

            chapter = IngestedChapter(
                chapter_index=idx,
                title=file_path.stem,
                source_path_or_url=str(file_path),
                paragraphs=paragraphs,
                is_non_english_raw=is_cjk,
                detected_genres=genres,
                metadata_tags=meta_tags,
                content_hash=c_hash,
            )
            chapters.append(chapter)
            new_chapter_dicts.append(
                {
                    "chapter_index": idx,
                    "title": chapter.title,
                    "paragraphs": paragraphs,
                    "raw_text": joined,
                    "genres": genres,
                    "metadata_tags": meta_tags,
                }
            )

            await db_service.emit_live_telemetry(
                service="ingestion-scraper",
                event_type="chapter_ingested",
                message=(
                    f"Ingested [{idx}/{total}] {file_path.name} "
                    f"(Tags: {meta_tags}, Raw: {is_cjk})"
                ),
                progress=round(idx / total, 2),
            )

        if new_chapter_dicts:
            async with db_service.session() as session:
                novel = await session.get(IngestedNovelModel, novel_id)
                if not novel:
                    session.add(
                        IngestedNovelModel(
                            novel_id=novel_id,
                            project_id=project_id,
                            title=root.stem if root.is_file() else root.name,
                            source_url=str(root),
                            source_domain="local-file",
                            source_type="file",
                            is_raw=any(c.is_non_english_raw for c in chapters),
                            total_chapters=len(new_chapter_dicts),
                            genres_json=sorted(all_genres) or ["fantasy"],
                        )
                    )
                for ch_d in new_chapter_dicts:
                    raw_t = str(ch_d["raw_text"])
                    session.add(
                        IngestedChapterModel(
                            novel_id=novel_id,
                            project_id=project_id,
                            chapter_index=int(ch_d["chapter_index"]),  # type: ignore[arg-type]
                            chapter_url=str(root),
                            title=str(ch_d["title"]),
                            content_hash=compute_content_hash(raw_t),
                            raw_text=raw_t,
                            metadata_tags_json=ch_d["metadata_tags"],
                            genres_json=ch_d["genres"],
                            word_count=len(raw_t.split()),
                        )
                    )

            if index_in_rag:
                await index_chapters_to_rag(project_id, novel_id, new_chapter_dicts)

        return chapters

    def _chapter_sort_key(self, path: Path) -> tuple[int, float, str]:
        match = CHAPTER_NUM_REGEX.search(path.stem)
        chapter_num = int(match.group(1)) if match else 999_999
        stat = path.stat()
        creation_time = getattr(stat, "st_birthtime", stat.st_ctime)
        return (chapter_num, creation_time, path.name.lower())

    def _extract_text_from_file(self, file_path: Path) -> str:
        ext = file_path.suffix.lower()
        if ext in {".md", ".txt"}:
            return file_path.read_text(encoding="utf-8", errors="replace")

        if ext == ".docx":
            import docx

            doc = docx.Document(str(file_path))
            return "\n".join(p.text for p in doc.paragraphs if p.text.strip())

        if ext == ".doc":
            # Graceful fallback for legacy .doc files
            antiword = shutil.which("antiword")
            if antiword:
                proc = subprocess.run([antiword, str(file_path)], capture_output=True, text=True, check=False)
                if proc.returncode == 0 and proc.stdout.strip():
                    return proc.stdout
            soffice = shutil.which("soffice") or shutil.which("libreoffice")
            if soffice:
                out_dir = file_path.parent / ".omniscribe_tmp"
                out_dir.mkdir(exist_ok=True)
                subprocess.run(
                    [soffice, "--headless", "--convert-to", "txt:Text", "--outdir", str(out_dir), str(file_path)],
                    capture_output=True,
                    check=False,
                )
                txt_path = out_dir / f"{file_path.stem}.txt"
                if txt_path.exists():
                    text = txt_path.read_text(encoding="utf-8", errors="replace")
                    shutil.rmtree(out_dir, ignore_errors=True)
                    return text
            raise RuntimeError(
                f"Legacy binary .doc '{file_path.name}' requires LibreOffice or antiword installed, "
                "or re-save it as .docx / .txt / .md."
            )

        if ext == ".pdf":
            from pypdf import PdfReader

            reader = PdfReader(str(file_path))
            return "\n".join(page.extract_text() or "" for page in reader.pages)

        if ext == ".epub":
            import ebooklib
            from ebooklib import epub

            book = epub.read_epub(str(file_path))
            texts: list[str] = []
            for item in book.get_items_of_type(ebooklib.ITEM_DOCUMENT):
                soup = BeautifulSoup(item.get_body_content(), "html.parser")
                texts.append(soup.get_text(separator="\n"))
            return "\n".join(texts)

        return ""

    async def fetch_web_chapter(
        self,
        url: str,
        use_flaresolverr: bool = False,
        use_firecrawl: bool = True,
        use_uncensored: bool = False,
    ) -> IngestedChapter:
        """
        Fetches a single chapter cleanly using DomainSpecificExtractor + universal heuristics.
        Raises RuntimeError honestly if the site blocks access or fails after bounded trials.
        """
        html_content, err, trials = await dag_crawler._fetch_page(
            url, use_firecrawl=use_firecrawl, use_flaresolverr=use_flaresolverr
        )
        if err or not html_content:
            raise RuntimeError(f"Failed to fetch {url} after {trials} trial(s): {err}")

        title, paragraphs = DomainSpecificExtractor.extract_title_and_paragraphs(url, html_content)
        joined_sample = "\n".join(paragraphs[:10])
        is_cjk = bool(CJK_REGEX.search(joined_sample))
        genres, meta_tags = await classify_metadata_and_genres(
            joined_sample, use_uncensored=use_uncensored
        )

        return IngestedChapter(
            chapter_index=1,
            title=title,
            source_path_or_url=url,
            paragraphs=paragraphs,
            is_non_english_raw=is_cjk,
            detected_genres=genres,
            metadata_tags=meta_tags,
            content_hash=compute_content_hash("\n\n".join(paragraphs)),
        )


ingestion_service = NovelIngestionService()
