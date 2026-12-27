export type StudioTheme = 'theme-dark' | 'theme-light' | 'theme-grey' | 'system';
export type ActivityView = 'home' | 'explorer' | 'ingest' | 'plot' | 'council' | 'models' | 'guide';
export type StyleMode = 'none' | 'inspired' | 'structural_mimic';
export type AutomationMode = 'ask' | 'default' | 'turbo';
export type RamTier = '8gb' | '16_32gb';
export type LlmServerType = 'auto' | 'ollama' | 'vllm' | 'lm_studio' | 'llama_cpp' | 'openai_compatible';

export interface EnvironmentReport {
  os: string;
  app_version: string;
  ollama_installed: boolean;
  ollama_running: boolean;
  ollama_version: string;
  docker_installed: boolean;
  docker_running: boolean;
  uv_installed: boolean;
  backend_online: boolean;
  curl_available: boolean;
  detected_compose_dir: string;
  default_compose_dir: string;
}

export interface NativeActionResult {
  ok: boolean;
  message: string;
  output: string;
  active_ports?: Record<string, number>;
  compose_dir?: string;
}

export interface NativeLlmProbeResult {
  reachable: boolean;
  url: string;
  latency_ms: number;
  provider: string;
  error: string;
  models: Array<{ name: string; size_gb: number }>;
}

export interface ServiceLogSnapshot {
  kind: string;
  path: string;
  content: string;
}

export interface CrawlInspectResult {
  ok: boolean;
  url: string;
  novel_id: string;
  novel_title?: string;
  error?: string;
  trials_used: number;
  total_chapters: number;
  already_crawled: number;
  new_chapters: number;
  first_title?: string;
  last_title?: string;
  chapters_preview: Array<{
    index: number;
    title: string;
    url: string;
    already_crawled: boolean;
  }>;
}

export interface RagFeedLogEntry {
  log_id: string;
  project_id: string;
  novel_id?: string | null;
  source_type: string;
  source_ref?: string;
  title: string;
  items_added: number;
  duplicates_skipped: number;
  chunks_indexed: number;
  genres: string[];
  metadata_tags: string[];
  notes?: string;
  created_at?: string;
}

export interface RagBackupMeta {
  name: string;
  path: string;
  size_bytes: number;
  created_at: string;
}

export interface RagHistoryResponse {
  total_novels: number;
  total_chapters: number;
  total_chunks: number;
  db_path: string;
  history: RagFeedLogEntry[];
}

export interface ParagraphBlock {
  paragraph_index: number;
  version: number;
  original: string;
  edited: string;
}

export interface ChatMessage {
  sender_id: string;
  sender_name: string;
  content: string;
  timestamp: string;
  role?: string;
}

export interface TelemetryEvent {
  timestamp: string;
  service: string;
  event_type: string;
  message: string;
  progress?: number;
}

export interface ServiceDetail {
  connected: boolean;
  target: string;
  status: string;
}

export interface ServiceHealthStatus {
  status?: string;
  version?: string;
  codename?: string;
  ollama_url?: string;
  prose_model?: string;
  uncensored_model?: string;
  translation_model?: string;
  storage_target: 'docker' | 'local';
  sqlite_fallback_active: boolean;
  force_local_mode: boolean;
  services?: {
    postgres?: ServiceDetail;
    neo4j?: ServiceDetail;
    qdrant?: ServiceDetail;
    redis?: ServiceDetail;
  };
}

export interface RuntimeSettings {
  ollama_base_url: string;
  ram_tier: RamTier;
  auto_model_selection: boolean;
  prose_model: string;
  uncensored_model: string;
  translation_model: string;
  translation_uncensored_model: string;
  tagger_model: string;
  embedding_model: string;
  use_rag_default: boolean;
  style_mode_default: StyleMode;
  automation_mode_default: AutomationMode;
  firecrawl_api_url: string;
  firecrawl_api_key: string;
  firecrawl_api_key_set?: boolean;
  flaresolverr_url: string;
  active_workspace_path: string;
  request_timeout_seconds: number;
}

export interface TargetedModelSpec {
  id: string;
  display_name: string;
  role: string;
  ram_tier: string;
  params: string;
  size_gb: number;
  context_window: number;
  censored: boolean;
  prompt_family: string;
  description: string;
  tags: string[];
  is_custom?: boolean;
}

export interface OllamaCliStatus {
  cli_installed: boolean;
  cli_path?: string | null;
  version?: string | null;
  os: string;
  can_auto_install: boolean;
  install_command: string;
  download_url: string;
}

export interface ModelRecommendation {
  model: string;
  litellm_model: string;
  reason: string;
}

export interface InstalledOllamaModel {
  name: string;
  size_gb: number;
  modified_at?: string;
}

export interface OllamaProbeResult {
  reachable: boolean;
  url: string;
  latency_ms?: number;
  error?: string;
  models: InstalledOllamaModel[];
}

export interface AgentInfo {
  agent_id: string;
  name: string;
  role_category: string;
  model: string;
  traits: Record<string, number>;
  affinities: Record<string, number>;
}

export interface DagNode {
  id: string;
  label?: string;
  title?: string;
  status: 'pending' | 'running' | 'done' | 'failed' | 'skipped';
  detail?: string;
  output?: string;
  depends_on?: string[];
}

export interface CrawlJob {
  job_id: string;
  novel_id?: string;
  novel_title?: string;
  url: string;
  status: 'pending' | 'running' | 'completed' | 'failed';
  total_discovered?: number;
  new_chapters: number;
  skipped_duplicates: number;
  failed_chapters: number;
  chunks_indexed?: number;
  trials_used: number;
  failure_reason?: string;
  dag_nodes: DagNode[];
  created_at?: string;
}

export interface LibraryNovel {
  novel_id: string;
  project_id: string;
  title: string;
  source_url: string;
  source_type: string;
  is_raw: boolean;
  chapter_count: number;
  genres: string[];
  metadata_tags: string[];
  last_crawled_at?: string;
}

export interface RagHit {
  chunk_id: string;
  chapter_index: number;
  title: string;
  genres: string[];
  metadata_tags: string[];
  score: number;
  text: string;
}

export interface WorkspaceChapterMeta {
  index: number;
  relative_path: string;
  name: string;
  stem: string;
  has_frontmatter: boolean;
  word_count: number;
  size_bytes: number;
  modified_at: string;
  backup_count: number;
}

export interface ChapterBackup {
  name: string;
  size_bytes: number;
  created_at: string;
}

export interface PlotOption {
  id: string;
  title: string;
  summary: string;
  tone: string;
}

export interface PlotDag {
  dag_id: string;
  project_id?: string;
  title?: string;
  command: string;
  horizon_chapters: number;
  filler_ratio: number;
  automation_mode: AutomationMode;
  use_rag?: boolean;
  style_mode: StyleMode;
  status: string;
  nodes: DagNode[];
  options: PlotOption[];
  selected_option_id?: string;
}
