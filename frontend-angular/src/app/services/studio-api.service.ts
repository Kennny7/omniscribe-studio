import { Injectable } from '@angular/core';
import type {
  AgentInfo,
  AutomationMode,
  ChapterBackup,
  CrawlInspectResult,
  CrawlJob,
  LibraryNovel,
  ModelRecommendation,
  OllamaCliStatus,
  OllamaProbeResult,
  ParagraphBlock,
  PlotDag,
  RagBackupMeta,
  RagHistoryResponse,
  RagHit,
  RuntimeSettings,
  ServiceHealthStatus,
  StyleMode,
  TargetedModelSpec,
  WorkspaceChapterMeta,
} from '../models';

@Injectable({ providedIn: 'root' })
export class StudioApiService {
  apiBase = 'http://127.0.0.1:8000';

  get wsUrl(): string {
    const clean = this.apiBase.replace(/\/+$/, '');
    if (clean.startsWith('https://')) {
      return `wss://${clean.slice('https://'.length)}/ws/stream`;
    }
    if (clean.startsWith('http://')) {
      return `ws://${clean.slice('http://'.length)}/ws/stream`;
    }
    return `ws://${clean}/ws/stream`;
  }

  setApiBase(url: string): void {
    const trimmed = url.trim().replace(/\/+$/, '');
    if (!trimmed) {
      this.apiBase = 'http://127.0.0.1:8000';
      return;
    }
    this.apiBase = /^https?:\/\//i.test(trimmed) ? trimmed : `http://${trimmed}`;
  }

  private async request<T>(path: string, init?: RequestInit, timeoutMs = 6000): Promise<T> {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);
    try {
      const res = await fetch(`${this.apiBase}${path}`, {
        headers: { 'Content-Type': 'application/json', ...(init?.headers || {}) },
        ...init,
        signal: init?.signal ?? controller.signal,
      });
      if (!res.ok) {
        let detail = `HTTP ${res.status}`;
        try {
          const body = await res.json();
          detail = body.detail || detail;
        } catch {
          // ignore JSON parse errors
        }
        throw new Error(detail);
      }
      return (await res.json()) as T;
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') {
        throw new Error(`Request timed out after ${Math.round(timeoutMs / 1000)}s.`);
      }
      throw err;
    } finally {
      clearTimeout(timer);
    }
  }

  health(): Promise<ServiceHealthStatus> {
    return this.request<ServiceHealthStatus>('/api/health', undefined, 3000);
  }

  switchStorageMode(mode: 'docker' | 'local'): Promise<ServiceHealthStatus> {
    return this.request<ServiceHealthStatus>('/api/settings/storage-mode', {
      method: 'POST',
      body: JSON.stringify({ mode }),
    });
  }

  getRuntimeSettings(): Promise<{
    settings: RuntimeSettings;
    ram_presets: Record<string, Record<string, string>>;
    metadata_tag_options: string[];
  }> {
    return this.request('/api/settings/runtime');
  }

  updateRuntimeSettings(patch: Partial<RuntimeSettings>): Promise<{
    status: string;
    settings: RuntimeSettings;
  }> {
    return this.request('/api/settings/runtime', {
      method: 'POST',
      body: JSON.stringify(patch),
    });
  }

  getModelCatalog(): Promise<{
    catalog: TargetedModelSpec[];
    ram_presets: Record<string, Record<string, string>>;
    active: Record<string, string>;
  }> {
    return this.request('/api/models/catalog');
  }

  probeOllama(ollama_base_url?: string): Promise<OllamaProbeResult> {
    return this.request('/api/models/probe', {
      method: 'POST',
      body: JSON.stringify({ ollama_base_url }),
    }, 15000);
  }

  pullOllamaModel(model: string, ollama_base_url?: string): Promise<{ status: string }> {
    return this.request('/api/models/pull', {
      method: 'POST',
      body: JSON.stringify({ model, ollama_base_url }),
    }, 30000);
  }

  pullOllamaModelBatch(models: string[], ollama_base_url?: string): Promise<{ status: string; count: number }> {
    return this.request('/api/models/pull-batch', {
      method: 'POST',
      body: JSON.stringify({ models, ollama_base_url }),
    }, 30000);
  }

  getOllamaCliStatus(): Promise<OllamaCliStatus> {
    return this.request('/api/models/ollama-status', undefined, 4000);
  }

  installLocalOllama(): Promise<{ status: string; message?: string; command?: string; download_url?: string }> {
    return this.request('/api/models/ollama-install', { method: 'POST' }, 30000);
  }

  addCustomModel(payload: {
    id: string;
    display_name: string;
    role: string;
    ram_tier: string;
    params: string;
    size_gb: number;
    censored: boolean;
    description: string;
    tags: string[];
  }): Promise<{ status: string; catalog: TargetedModelSpec[] }> {
    return this.request('/api/models/custom', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  }

  removeCustomModel(modelId: string): Promise<{ status: string; catalog: TargetedModelSpec[] }> {
    return this.request(`/api/models/custom/${encodeURIComponent(modelId)}`, {
      method: 'DELETE',
    });
  }

  recommendModel(payload: {
    task: string;
    genre: string;
    metadata_tags?: string[];
    use_uncensored: boolean;
    source_lang?: string;
    installed_models?: string[];
  }): Promise<ModelRecommendation> {
    return this.request('/api/models/recommend', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  }

  listAgents(): Promise<AgentInfo[]> {
    return this.request('/api/agents');
  }

  sendChat(payload: {
    session_id: string;
    message: string;
    genre: string;
    use_rag: boolean;
    style_mode: StyleMode;
    use_uncensored: boolean;
    metadata_tags?: string[];
  }): Promise<{ task_id?: string; status: string }> {
    return this.request('/api/chat/send', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  }

  inspectCrawlUrl(payload: {
    project_id: string;
    url: string;
    use_firecrawl: boolean;
    use_flaresolverr: boolean;
  }): Promise<CrawlInspectResult> {
    return this.request('/api/ingest/inspect-url', {
      method: 'POST',
      body: JSON.stringify(payload),
    }, 45000);
  }

  crawlNovelDag(payload: {
    project_id: string;
    url: string;
    max_chapters: number;
    crawl_mode: 'count' | 'all' | 'range';
    range_start?: number | null;
    range_end?: number | null;
    use_firecrawl: boolean;
    use_flaresolverr: boolean;
    translate_if_raw: boolean;
    use_uncensored: boolean;
    index_in_rag: boolean;
    use_ai_selector_plan: boolean;
  }): Promise<CrawlJob> {
    return this.request('/api/ingest/crawl-dag', {
      method: 'POST',
      body: JSON.stringify(payload),
    }, 180000);
  }

  listCrawlJobs(projectId: string): Promise<CrawlJob[]> {
    return this.request(`/api/ingest/jobs?project_id=${encodeURIComponent(projectId)}`, undefined, 4000);
  }

  listLibrary(projectId: string): Promise<LibraryNovel[]> {
    return this.request(`/api/ingest/library?project_id=${encodeURIComponent(projectId)}`, undefined, 4000);
  }

  ingestDirectory(payload: {
    project_id: string;
    directory_path: string;
    explicit_genre?: string | null;
    auto_translate_raws: boolean;
    index_in_rag: boolean;
    use_uncensored: boolean;
  }): Promise<{ new_chapters: number; skipped_duplicates: number }> {
    return this.request('/api/ingest/directory', {
      method: 'POST',
      body: JSON.stringify(payload),
    }, 180000);
  }

  ingestPaste(payload: {
    project_id: string;
    title: string;
    raw_text: string;
    explicit_genre?: string | null;
    metadata_tag_override?: string | null;
    translate_if_raw: boolean;
    use_uncensored: boolean;
    index_in_rag: boolean;
  }): Promise<{
    status: string;
    sections_ingested: number;
    skipped_duplicates: number;
    metadata_tags?: string[];
    chunks_indexed: number;
  }> {
    return this.request('/api/ingest/paste', {
      method: 'POST',
      body: JSON.stringify(payload),
    }, 180000);
  }

  queryRag(payload: {
    project_id: string;
    query: string;
    genre_tag?: string | null;
    metadata_tags?: string[];
    limit?: number;
  }): Promise<{ results: RagHit[] }> {
    return this.request('/api/rag/query', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  }

  getRagHistory(projectId?: string): Promise<RagHistoryResponse> {
    const q = projectId ? `?project_id=${encodeURIComponent(projectId)}` : '';
    return this.request(`/api/rag/history${q}`, undefined, 8000);
  }

  listRagBackups(): Promise<{ backups_dir: string; backups: RagBackupMeta[] }> {
    return this.request('/api/rag/backups', undefined, 8000);
  }

  createRagBackup(projectId?: string): Promise<{
    name: string;
    path: string;
    size_bytes: number;
    novels: number;
    chapters: number;
    chunks: number;
  }> {
    const q = projectId ? `?project_id=${encodeURIComponent(projectId)}` : '';
    return this.request(`/api/rag/backup${q}`, { method: 'POST' }, 60000);
  }

  exportRagJson(projectId?: string): Promise<Record<string, unknown>> {
    const q = projectId ? `?project_id=${encodeURIComponent(projectId)}` : '';
    return this.request(`/api/rag/export${q}`, undefined, 60000);
  }

  restoreRagBackup(payload: {
    backup_name?: string;
    bundle?: Record<string, unknown>;
  }): Promise<{
    status: string;
    novels_restored: number;
    chapters_restored: number;
    chapters_skipped: number;
    chunks_restored: number;
  }> {
    return this.request('/api/rag/restore', {
      method: 'POST',
      body: JSON.stringify(payload),
    }, 60000);
  }

  deleteIngestedNovel(novelId: string): Promise<{ status: string; novel_id: string }> {
    return this.request(`/api/rag/novel/${encodeURIComponent(novelId)}`, {
      method: 'DELETE',
    }, 15000);
  }

  listWorkspaceChapters(workspace_path: string): Promise<{
    workspace_path: string;
    app_hint: string;
    chapter_count: number;
    chapters: WorkspaceChapterMeta[];
  }> {
    return this.request('/api/workspace/list', {
      method: 'POST',
      body: JSON.stringify({ workspace_path }),
    }, 15000);
  }

  readWorkspaceChapter(
    workspace_path: string,
    relative_path: string
  ): Promise<{
    relative_path: string;
    title: string;
    frontmatter: string;
    content: string;
    paragraphs: string[];
    backups: ChapterBackup[];
  }> {
    return this.request('/api/workspace/read', {
      method: 'POST',
      body: JSON.stringify({ workspace_path, relative_path }),
    }, 15000);
  }

  writeWorkspaceChapter(payload: {
    workspace_path: string;
    relative_path: string;
    content: string;
    preserve_frontmatter: boolean;
  }): Promise<{ saved: boolean; backup_created: string; backups: ChapterBackup[] }> {
    return this.request('/api/workspace/write', {
      method: 'POST',
      body: JSON.stringify(payload),
    }, 15000);
  }

  undoWorkspaceChapter(payload: {
    workspace_path: string;
    relative_path: string;
    backup_name?: string;
  }): Promise<{
    restored_from: string;
    content: string;
    paragraphs: string[];
    backups: ChapterBackup[];
  }> {
    return this.request('/api/workspace/undo', {
      method: 'POST',
      body: JSON.stringify(payload),
    }, 15000);
  }

  summarizePlotTillNow(payload: {
    workspace_path: string;
    max_chapters: number;
    use_uncensored: boolean;
  }): Promise<{
    chapters_analyzed: number;
    plot_till_now: string;
    chapter_summaries: Array<{ chapter: string; summary: string }>;
  }> {
    return this.request('/api/workspace/plot-till-now', {
      method: 'POST',
      body: JSON.stringify(payload),
    }, 180000);
  }

  polishChapter(payload: {
    project_id: string;
    chapter_id: string;
    paragraphs: string[];
    instruction: string;
    genre_tag: string;
    use_uncensored_model: boolean;
    author_agent_id: string;
    use_rag: boolean;
    style_mode: StyleMode;
  }): Promise<{ paragraphs: ParagraphBlock[] }> {
    return this.request('/api/editor/process-chapter', {
      method: 'POST',
      body: JSON.stringify(payload),
    }, 180000);
  }

  undoParagraph(payload: {
    project_id: string;
    chapter_id: string;
    paragraph_index: number;
  }): Promise<{ restored_version: number; content: string }> {
    return this.request('/api/editor/undo-paragraph', {
      method: 'POST',
      body: JSON.stringify(payload),
    }, 15000);
  }

  createPlotDag(payload: {
    project_id: string;
    command: string;
    genre_tag: string;
    horizon_chapters: number;
    filler_ratio: number;
    include_fillers: boolean;
    automation_mode: AutomationMode;
    use_rag: boolean;
    style_mode: StyleMode;
    use_uncensored: boolean;
    existing_plot_summary: string;
  }): Promise<PlotDag> {
    return this.request('/api/plot/dag/create', {
      method: 'POST',
      body: JSON.stringify(payload),
    }, 180000);
  }

  executePlotDag(payload: {
    dag_id: string;
    genre_tag: string;
    use_uncensored: boolean;
    existing_plot_summary: string;
  }): Promise<PlotDag> {
    return this.request('/api/plot/dag/execute', {
      method: 'POST',
      body: JSON.stringify(payload),
    }, 180000);
  }

  selectPlotOption(dag_id: string, option_id: string): Promise<{ selected_option_id: string }> {
    return this.request('/api/plot/dag/select-option', {
      method: 'POST',
      body: JSON.stringify({ dag_id, option_id }),
    }, 8000);
  }

  listPlotDags(projectId: string): Promise<PlotDag[]> {
    return this.request(`/api/plot/dag/list?project_id=${encodeURIComponent(projectId)}`, undefined, 4000);
  }

  auditAndPredict(payload: {
    project_id: string;
    draft_text: string;
    genre_tag: string;
    horizon_chapters: number;
    use_rag: boolean;
    style_mode: StyleMode;
    use_uncensored: boolean;
  }): Promise<{
    continuity_audit: {
      is_reasonable: boolean;
      score: number;
      flaws: string[];
      recommended_fixes: string[];
    };
    plot_predictions: { predictions: string };
  }> {
    return this.request('/api/lore/audit-and-predict', {
      method: 'POST',
      body: JSON.stringify(payload),
    }, 180000);
  }
}
