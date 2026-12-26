# omniscribe-studio/services/manuscript-editor/src/manuscript_editor/workspace_manager.py
from __future__ import annotations

import re
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import litellm
import structlog
from shared_core.model_registry import runtime_settings

logger = structlog.get_logger(__name__)

CHAPTER_NUM_RE = re.compile(r"(?:chapter|ch\.?|第)\s*([0-9]+)|^(\d+)[-_.\s]", re.IGNORECASE)
SUPPORTED_EXTENSIONS = {".md", ".markdown", ".txt"}
BACKUP_DIR_NAME = ".omniscribe_backups"


def split_frontmatter(text: str) -> tuple[str, str]:
    """Preserves YAML frontmatter used by Zettlr, Obsidian, and static-site markdown tools."""
    if text.startswith("---\n") or text.startswith("---\r\n"):
        parts = re.split(r"\r?\n---\r?\n", text, maxsplit=1)
        if len(parts) == 2:
            return parts[0] + "\n---\n", parts[1]
    return "", text


def chapter_sort_key(path: Path) -> tuple[int, str]:
    m = CHAPTER_NUM_RE.search(path.stem)
    if m:
        num = int(m.group(1) or m.group(2))
        return (num, path.name.lower())
    return (999_999, path.name.lower())


class ManuscriptWorkspaceManager:
    """
    Universal markdown/text folder manager compatible with Zettlr, Obsidian,
    VS Code, and plain novel directories. Every rewrite creates an automatic
    timestamped backup before modifying the source file, with one-click Undo.
    """

    def list_chapters(self, workspace_path: str) -> dict[str, Any]:
        root = Path(workspace_path).expanduser().resolve()
        if not root.exists() or not root.is_dir():
            raise FileNotFoundError(f"Workspace directory not found: {root}")

        files = [
            p
            for p in root.rglob("*")
            if p.is_file()
            and p.suffix.lower() in SUPPORTED_EXTENSIONS
            and BACKUP_DIR_NAME not in p.parts
            and not p.name.startswith(".")
        ]
        files.sort(key=chapter_sort_key)

        chapters: list[dict[str, Any]] = []
        for idx, p in enumerate(files, start=1):
            rel = p.relative_to(root).as_posix()
            raw = p.read_text(encoding="utf-8", errors="replace")
            frontmatter, body = split_frontmatter(raw)
            stat = p.stat()
            chapters.append(
                {
                    "index": idx,
                    "relative_path": rel,
                    "name": p.name,
                    "stem": p.stem,
                    "has_frontmatter": bool(frontmatter),
                    "word_count": len(body.split()),
                    "size_bytes": stat.st_size,
                    "modified_at": datetime.fromtimestamp(stat.st_mtime, tz=UTC).isoformat(),
                    "backup_count": len(self._list_backups_for_file(root, rel)),
                }
            )

        runtime_settings.update({"active_workspace_path": str(root)})
        return {
            "workspace_path": str(root),
            "app_hint": self._detect_notes_app(root),
            "chapter_count": len(chapters),
            "chapters": chapters,
        }

    def read_chapter(self, workspace_path: str, relative_path: str) -> dict[str, Any]:
        root, target = self._resolve_safe(workspace_path, relative_path)
        raw = target.read_text(encoding="utf-8", errors="replace")
        frontmatter, body = split_frontmatter(raw)
        paragraphs = [p.strip() for p in re.split(r"\r?\n\s*\r?\n", body) if p.strip()]
        return {
            "workspace_path": str(root),
            "relative_path": target.relative_to(root).as_posix(),
            "title": target.stem,
            "frontmatter": frontmatter,
            "content": body,
            "paragraphs": paragraphs,
            "backups": self._list_backups_for_file(root, target.relative_to(root).as_posix()),
        }

    def write_chapter_with_backup(
        self,
        workspace_path: str,
        relative_path: str,
        new_body: str,
        preserve_frontmatter: bool = True,
    ) -> dict[str, Any]:
        """Saves a timestamped backup BEFORE writing atomically to the original .md/.txt file."""
        root, target = self._resolve_safe(workspace_path, relative_path)
        backup_path = self._create_backup(root, target)

        frontmatter = ""
        if preserve_frontmatter and target.exists():
            old_raw = target.read_text(encoding="utf-8", errors="replace")
            frontmatter, _ = split_frontmatter(old_raw)

        final_content = f"{frontmatter}{new_body.lstrip()}" if frontmatter else new_body
        tmp = target.with_suffix(target.suffix + ".omniscribe_tmp")
        tmp.write_text(final_content, encoding="utf-8")
        tmp.replace(target)

        rel = target.relative_to(root).as_posix()
        return {
            "relative_path": rel,
            "saved": True,
            "backup_created": backup_path.name,
            "backup_path": str(backup_path),
            "word_count": len(new_body.split()),
            "backups": self._list_backups_for_file(root, rel),
        }

    def undo_chapter_backup(
        self,
        workspace_path: str,
        relative_path: str,
        backup_name: str | None = None,
    ) -> dict[str, Any]:
        """Restores the most recent (or specified) backup copy for a chapter file."""
        root, target = self._resolve_safe(workspace_path, relative_path)
        rel = target.relative_to(root).as_posix()
        backup_dir = root / BACKUP_DIR_NAME / rel.replace("/", "__")
        if not backup_dir.exists():
            raise FileNotFoundError(f"No backups found for {rel}")

        backups = sorted(backup_dir.glob("*.bak"), reverse=True)
        if not backups:
            raise FileNotFoundError(f"No backups found for {rel}")

        chosen = (
            next((b for b in backups if b.name == backup_name), backups[0])
            if backup_name
            else backups[0]
        )
        # Preserve current state in backup before rollback so rollback itself is undoable
        self._create_backup(root, target, suffix="pre_undo")
        shutil.copy2(chosen, target)

        restored_raw = target.read_text(encoding="utf-8", errors="replace")
        frontmatter, body = split_frontmatter(restored_raw)
        return {
            "relative_path": rel,
            "restored_from": chosen.name,
            "frontmatter": frontmatter,
            "content": body,
            "paragraphs": [p.strip() for p in re.split(r"\r?\n\s*\r?\n", body) if p.strip()],
            "backups": self._list_backups_for_file(root, rel),
        }

    async def build_plot_till_now(
        self,
        workspace_path: str,
        max_chapters: int = 12,
        use_uncensored: bool = False,
    ) -> dict[str, Any]:
        """Reads chapters sequentially (low-RAM rolling summary) to reconstruct Plot Till Now."""
        listing = self.list_chapters(workspace_path)
        chapters = listing["chapters"][: max(1, min(max_chapters, 100))]
        model_id = runtime_settings.litellm_model(
            "uncensored_model" if use_uncensored else "prose_model"
        )

        rolling_summary = ""
        per_chapter: list[dict[str, str]] = []
        for ch in chapters:
            data = self.read_chapter(workspace_path, ch["relative_path"])
            excerpt = data["content"][:2200]
            prompt = (
                f"Previous story summary:\n{rolling_summary[:1200] or '(Start of novel)'}\n\n"
                f"Current chapter ({ch['stem']}):\n{excerpt}\n\n"
                "Summarize key events, character shifts, and open threads in 2-3 concise sentences."
            )
            summary = ""
            try:
                resp = await litellm.acompletion(
                    model=model_id,
                    api_base=runtime_settings.openai_base_url,
                    api_key=str(runtime_settings.get("llm_api_key", "ollama")),
                    messages=[{"role": "user", "content": prompt}],
                    temperature=0.2,
                    max_tokens=200,
                    timeout=90.0,
                )
                summary = (resp.choices[0].message.content or "").strip()
            except Exception:
                # Deterministic concise fallback excerpt
                first_line = next((ln.strip() for ln in excerpt.splitlines() if len(ln.strip()) > 20), excerpt[:200])
                summary = f"{first_line[:220]}..."

            per_chapter.append({"chapter": ch["relative_path"], "summary": summary})
            rolling_summary = f"{rolling_summary}\n- {ch['stem']}: {summary}".strip()

        return {
            "workspace_path": listing["workspace_path"],
            "chapters_analyzed": len(per_chapter),
            "plot_till_now": rolling_summary,
            "chapter_summaries": per_chapter,
        }

    def _create_backup(self, root: Path, target: Path, suffix: str = "bak") -> Path:
        rel = target.relative_to(root).as_posix()
        backup_dir = root / BACKUP_DIR_NAME / rel.replace("/", "__")
        backup_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S_%fZ")
        backup_path = backup_dir / f"{stamp}_{suffix}.bak"
        shutil.copy2(target, backup_path)
        return backup_path

    def _list_backups_for_file(self, root: Path, relative_path: str) -> list[dict[str, Any]]:
        backup_dir = root / BACKUP_DIR_NAME / relative_path.replace("/", "__")
        if not backup_dir.exists():
            return []
        files = sorted(backup_dir.glob("*.bak"), reverse=True)
        return [
            {
                "name": f.name,
                "size_bytes": f.stat().st_size,
                "created_at": datetime.fromtimestamp(f.stat().st_mtime, tz=UTC).isoformat(),
            }
            for f in files[:30]
        ]

    @staticmethod
    def _resolve_safe(workspace_path: str, relative_path: str) -> tuple[Path, Path]:
        root = Path(workspace_path).expanduser().resolve()
        target = (root / relative_path).resolve()
        if not target.is_relative_to(root):
            raise ValueError("Path traversal outside workspace directory is not allowed.")
        if not target.exists():
            raise FileNotFoundError(f"Chapter file not found: {relative_path}")
        return root, target

    @staticmethod
    def _detect_notes_app(root: Path) -> str:
        if (root / ".obsidian").exists():
            return "Obsidian Vault (Markdown)"
        if (root / ".zettlr").exists() or any(p.name.lower().endswith(".zettlr") for p in root.iterdir()):
            return "Zettlr Project (Markdown)"
        if any(p.suffix.lower() in {".md", ".markdown"} for p in root.rglob("*")):
            return "Markdown Folder (Zettlr / VS Code compatible)"
        return "Plain Text Novel Folder"


workspace_manager = ManuscriptWorkspaceManager()
