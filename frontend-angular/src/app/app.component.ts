import { CommonModule } from '@angular/common';
import { Component, OnDestroy, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { HelpTipComponent } from './components/help-tip.component';
import { IconComponent } from './components/icon.component';
import type {
  ActivityView,
  AgentInfo,
  AutomationMode,
  ChapterBackup,
  ChatMessage,
  CrawlInspectResult,
  CrawlJob,
  EnvironmentReport,
  LibraryNovel,
  LlmServerType,
  ModelRecommendation,
  OllamaCliStatus,
  OllamaProbeResult,
  ParagraphBlock,
  PlotDag,
  RagBackupMeta,
  RagHistoryResponse,
  RagHit,
  RamTier,
  RuntimeSettings,
  ServiceHealthStatus,
  StudioTheme,
  StyleMode,
  TargetedModelSpec,
  TelemetryEvent,
  WorkspaceChapterMeta,
} from './models';
import { StudioApiService } from './services/studio-api.service';
import { TauriBridgeService } from './services/tauri-bridge.service';

@Component({
  selector: 'app-root',
  imports: [CommonModule, FormsModule, IconComponent, HelpTipComponent],
  templateUrl: './app.component.html',
  styleUrl: './app.component.css',
})
export class AppComponent implements OnInit, OnDestroy {
  private readonly api = inject(StudioApiService);
  private readonly tauri = inject(TauriBridgeService);
  private ws?: WebSocket;
  private reconnectTimer?: ReturnType<typeof setTimeout>;
  private dockerLogTimer?: ReturnType<typeof setInterval>;
  private backendPollTimer?: ReturnType<typeof setInterval>;

  // Runtime & Theme (instant render — zero blocking splash screen)
  readonly appVersion = '0.4.0';
  readonly isDesktopApp = signal(false);
  readonly isCheckingEnv = signal(false);
  readonly envReport = signal<EnvironmentReport | null>(null);
  readonly projectDir = signal('');
  readonly showCustomCompose = signal(false);
  readonly activeDockerPorts = signal<Record<string, number>>({});
  readonly gatewayUrl = signal('http://127.0.0.1:8000');
  readonly llmServerType = signal<LlmServerType>('auto');
  readonly lastProbeProvider = signal('');
  readonly isRunningDockerAction = signal(false);
  readonly isStartingBackend = signal(false);
  readonly backendElapsedSec = signal(0);
  readonly isStartingOllama = signal(false);
  readonly dockerLogText = signal('');
  readonly dockerLogPath = signal('');
  readonly backendLogText = signal('');
  readonly backendLogPath = signal('');
  readonly expandedLogKind = signal<'docker' | 'backend' | null>(null);
  readonly serviceActionMessage = signal<{ kind: 'ok' | 'err' | 'info'; text: string; output?: string } | null>(null);

  readonly activeTheme = signal<StudioTheme>('theme-dark');
  readonly activeView = signal<ActivityView>('home');
  readonly isSidebarOpen = signal(true);
  readonly isLogDrawerOpen = signal(false);
  readonly toastMessage = signal<{ kind: 'ok' | 'err' | 'info'; text: string } | null>(null);
  readonly backendOnline = signal(false);

  // Global Project & Author Mode Preferences
  readonly projectId = signal('default-novel');
  readonly chapterId = signal('chapter-001');
  readonly selectedGenre = signal('xianxia');
  readonly useUncensoredModel = signal(false);
  readonly useRag = signal(true);
  readonly styleMode = signal<StyleMode>('inspired');
  readonly automationMode = signal<AutomationMode>('default');

  readonly genres = [
    'xianxia', 'wuxia', 'martial_arts', 'wizardry', 'horror',
    'urban', 'fantasy', 'cyberpunk', 'steampunk', 'medieval',
    'dark_romance', 'sci_fi',
  ];

  readonly metadataTagOptions = signal<string[]>([
    'character_description', 'scenario', 'worldbuilding', 'dialogue',
    'combat_action', 'cultivation_system', 'romance_mature', 'plot_twist',
    'filler_slice_of_life',
  ]);

  // Storage Health & Runtime Settings
  readonly serviceHealth = signal<ServiceHealthStatus>({
    storage_target: 'local',
    sqlite_fallback_active: true,
    force_local_mode: false,
    services: {
      postgres: { connected: false, target: 'Local SQLite', status: 'local_fallback' },
      neo4j: { connected: false, target: 'Local Relational Graph Mirror', status: 'local_fallback' },
      qdrant: { connected: false, target: 'Local SQLite Vector Index', status: 'local_fallback' },
      redis: { connected: false, target: 'In-Memory Async Event Bus', status: 'local_fallback' },
    },
  });

  readonly runtimeSettings = signal<RuntimeSettings>({
    ollama_base_url: 'http://localhost:11434',
    ram_tier: '16_32gb',
    auto_model_selection: true,
    prose_model: 'HammerAI/wayfarer:12b-q4_K_M',
    uncensored_model: 'HammerAI/rocinante-v1.1:12b-q4_K_M',
    translation_model: 'translategemma:4b',
    translation_uncensored_model: 'huihui_ai/hy-mt1.5-abliterated',
    tagger_model: 'HammerAI/wayfarer:12b-q4_K_M',
    embedding_model: 'bge-m3',
    use_rag_default: true,
    style_mode_default: 'inspired',
    automation_mode_default: 'default',
    firecrawl_api_url: '',
    firecrawl_api_key: '',
    flaresolverr_url: 'http://localhost:8191/v1',
    active_workspace_path: '',
    request_timeout_seconds: 180,
  });

  readonly modelCatalog = signal<TargetedModelSpec[]>([]);
  readonly ollamaProbe = signal<OllamaProbeResult | null>(null);
  readonly ollamaCli = signal<OllamaCliStatus | null>(null);
  readonly isInstallingOllama = signal(false);
  readonly isProbingOllama = signal(false);
  readonly customModelToPull = signal('');
  readonly modelRoleFilter = signal<string>('all');
  readonly selectedModelsToPull = signal<string[]>([]);
  readonly recommendedModel = signal<ModelRecommendation | null>(null);

  // Add Custom Model Form
  readonly newModelId = signal('');
  readonly newModelName = signal('');
  readonly newModelRole = signal('prose_censored');
  readonly newModelTier = signal('16_32gb');
  readonly newModelCensored = signal(true);
  readonly newModelTags = signal('');
  readonly newModelDesc = signal('');

  readonly filteredCatalog = computed(() => {
    const f = this.modelRoleFilter();
    const list = this.modelCatalog();
    if (f === 'all') return list;
    if (f === 'writing') return list.filter((m) => m.role === 'prose_censored');
    if (f === 'uncensored') return list.filter((m) => !m.censored);
    if (f === 'translation') return list.filter((m) => m.role.startsWith('translation'));
    if (f === 'continuity') return list.filter((m) => m.role === 'audit_long_context');
    if (f === 'embedding') return list.filter((m) => m.role === 'embedding');
    return list;
  });

  // Workspace & Manuscript Editor (Zettlr / Markdown / Plain Text)
  readonly workspacePath = signal('');
  readonly workspaceAppHint = signal('Markdown / Zettlr compatible');
  readonly workspaceChapters = signal<WorkspaceChapterMeta[]>([]);
  readonly activeChapterPath = signal<string | null>(null);
  readonly activeChapterFrontmatter = signal('');
  readonly activeChapterBackups = signal<ChapterBackup[]>([]);
  readonly plotTillNowText = signal('');
  readonly isLoadingWorkspace = signal(false);
  readonly isPolishing = signal(false);
  readonly isSavingChapter = signal(false);
  readonly editInstruction = signal('Fix grammar, smooth dialogue pacing, and elevate prose without altering plot facts.');

  readonly paragraphs = signal<ParagraphBlock[]>([
    {
      paragraph_index: 0,
      version: 1,
      original: 'Lin Xuan sat atop Jade Cloud Peak as spiritual qi surged through his meridians.',
      edited: 'Atop Jade Cloud Peak, Lin Xuan sat cross-legged as vast tides of spiritual qi surged through his meridians.',
    },
    {
      paragraph_index: 1,
      version: 1,
      original: 'At the mountain base, Elder Mo drew his saber with murderous intent.',
      edited: 'At the mountain base, Elder Mo unsheathed his blood-stained saber, cold killing intent locking onto the peak.',
    },
  ]);

  // Dynamic Crawler & Multi-Format Ingestion State
  readonly ingestTab = signal<'crawl' | 'file' | 'paste' | 'rag' | 'history'>('crawl');
  readonly crawlUrl = signal('');
  readonly crawlMode = signal<'all' | 'range' | 'count'>('count');
  readonly crawlRangeStart = signal(1);
  readonly crawlRangeEnd = signal(50);
  readonly crawlMaxChapters = signal(15);
  readonly crawlInspect = signal<CrawlInspectResult | null>(null);
  readonly isInspectingCrawl = signal(false);
  readonly crawlUseFirecrawl = signal(true);
  readonly crawlUseFlaresolverr = signal(false);
  readonly crawlTranslateRaw = signal(true);
  readonly crawlUseAiPlan = signal(true);
  readonly isCrawling = signal(false);
  readonly activeCrawlJob = signal<CrawlJob | null>(null);
  readonly crawlJobs = signal<CrawlJob[]>([]);
  readonly libraryNovels = signal<LibraryNovel[]>([]);

  readonly ingestDirPath = signal('');
  readonly ingestAutoTranslate = signal(true);
  readonly isIngestingDir = signal(false);

  readonly pasteTitle = signal('Character & Scene Notes');
  readonly pasteText = signal('');
  readonly pasteTagOverride = signal('');
  readonly isIngestingPaste = signal(false);

  readonly ragQueryText = signal('');
  readonly ragFilterTag = signal('');
  readonly ragHits = signal<RagHit[]>([]);
  readonly ragHistory = signal<RagHistoryResponse | null>(null);
  readonly ragBackups = signal<RagBackupMeta[]>([]);
  readonly ragBackupsDir = signal('');
  readonly isWorkingRagBackup = signal(false);

  // DAG Plotline Designer State
  readonly plotCommand = signal(
    'Design a multi-volume Xianxia revenge and sect tournament arc with gradual power progression, romantic subplot, and breathing-room filler chapters.'
  );
  readonly plotHorizon = signal(120);
  readonly plotFillerRatio = signal(15);
  readonly plotIncludeFillers = signal(true);
  readonly isRunningPlotDag = signal(false);
  readonly activePlotDag = signal<PlotDag | null>(null);
  readonly savedPlotDags = signal<PlotDag[]>([]);

  // Multi-Agent Council State
  readonly agents = signal<AgentInfo[]>([]);
  readonly chatInput = signal('');
  readonly activeTasksCount = signal(0);
  readonly chatMessages = signal<ChatMessage[]>([
    {
      sender_id: 'director_alfred',
      sender_name: 'Director Alfred (Plot Architect)',
      content:
        'OmniScribe Studio is ready. Start on the Home launchpad to connect an LLM server or optional Docker stack, or use the left Activity Bar to open a Zettlr or Markdown novel folder, crawl or paste reference material (optional), and design multi-hundred-chapter DAG plotlines.',
      timestamp: 'Ready',
    },
  ]);

  // Bottom Telemetry Drawer
  readonly overallProgress = signal(100);
  readonly telemetryLogs = signal<TelemetryEvent[]>([]);

  // Computed Indicators
  readonly activeModelLabel = computed(() => {
    const rs = this.runtimeSettings();
    return this.useUncensoredModel() ? rs.uncensored_model : rs.prose_model;
  });

  readonly resolvedThemeClass = computed(() => {
    const t = this.activeTheme();
    if (t !== 'system') return t;
    const prefersLight =
      typeof window !== 'undefined' && window.matchMedia('(prefers-color-scheme: light)').matches;
    return prefersLight ? 'theme-light' : 'theme-dark';
  });

  readonly viewTitle = computed(() => {
    switch (this.activeView()) {
      case 'home':
        return 'GET STARTED';
      case 'explorer':
        return 'MANUSCRIPT WORKSPACE';
      case 'ingest':
        return 'DYNAMIC CRAWLER & INGEST';
      case 'plot':
        return 'PLOTLINE DAG DESIGNER';
      case 'council':
        return 'AI WRITER COUNCIL';
      case 'models':
        return 'MODELS & CONNECTIONS';
      case 'guide':
        return 'STUDIO GUIDE';
    }
  });

  readonly llmStatusLabel = computed(() => {
    const probe = this.ollamaProbe();
    if (!probe) return 'Not Checked';
    return probe.reachable ? `Connected (${probe.models.length})` : 'Offline';
  });

  readonly dockerStatusLabel = computed(() => {
    const env = this.envReport();
    if (this.serviceHealth().storage_target === 'docker' && this.serviceHealth().services?.postgres?.connected) {
      return 'Running';
    }
    if (!env) return this.isDesktopApp() ? 'Checking' : 'Optional';
    if (!env.docker_installed) return 'Not Installed';
    return env.docker_running ? 'Running' : 'Stopped';
  });

  readonly ollamaStatusLabel = computed(() => {
    const cli = this.ollamaCli();
    const env = this.envReport();
    if (env) {
      if (!env.ollama_installed) return 'Missing';
      const ver = env.ollama_version ? ` (${env.ollama_version})` : '';
      return env.ollama_running ? `Running${ver}` : `Stopped${ver}`;
    }
    if (cli) {
      if (!cli.cli_installed) return 'Missing';
      const cleaned = (cli.version || '')
        .replace(/warning:.*$/i, '')
        .replace(/ollama version is/i, '')
        .replace(/client version is/i, '')
        .trim();
      return cleaned ? `Installed (${cleaned})` : 'Installed';
    }
    return this.isDesktopApp() ? 'Checking' : 'Unknown';
  });

  readonly ollamaNeedsStart = computed(() => {
    const env = this.envReport();
    return Boolean(env?.ollama_installed && !env.ollama_running);
  });

  readonly llmServerMeta = computed(() => {
    switch (this.llmServerType()) {
      case 'ollama':
        return {
          label: 'Ollama',
          placeholder: 'http://localhost:11434',
          example: 'http://your-server-host:11434 (omit /v1)',
          hint: 'Ollama uses port 11434 without /v1 (e.g. http://localhost:11434 or http://your-server-host:11434). OmniScribe handles /api/tags automatically.',
        };
      case 'vllm':
        return {
          label: 'vLLM',
          placeholder: 'http://localhost:8000/v1',
          example: 'http://your-server-host:8000/v1',
          hint: 'vLLM serves an OpenAI-compatible API under /v1 (e.g. http://localhost:8000/v1 or http://your-server-host:8000/v1).',
        };
      case 'lm_studio':
        return {
          label: 'LM Studio',
          placeholder: 'http://localhost:1234/v1',
          example: 'http://localhost:1234/v1',
          hint: 'LM Studio exposes OpenAI-compatible endpoints on port 1234 with /v1.',
        };
      case 'llama_cpp':
        return {
          label: 'llama.cpp Server',
          placeholder: 'http://localhost:8080/v1',
          example: 'http://your-server-host:8080/v1',
          hint: 'llama.cpp server (llama-server) listens on port 8080 by default with /v1.',
        };
      case 'openai_compatible':
        return {
          label: 'OpenAI-Compatible API',
          placeholder: 'https://api.example.com/v1',
          example: 'https://api.example.com/v1',
          hint: 'Set your endpoint ending in /v1. Put private API keys in .env as LLM_API_KEY (never share keys in chat).',
        };
      default:
        return {
          label: 'Auto-Detect',
          placeholder: 'http://localhost:11434',
          example: 'Ollama: :11434 | vLLM: :8000/v1 | LM Studio: :1234/v1',
          hint: 'Paste either form — with or without /v1. Auto-Detect checks Ollama (/api/tags) first, then OpenAI-compatible (/v1/models) for vLLM, LM Studio, or llama.cpp.',
        };
    }
  });

  readonly activeDockerPortList = computed(() =>
    Object.entries(this.activeDockerPorts()).map(([service, port]) => ({ service, port }))
  );

  readonly modelConflictWarnings = computed(() => {
    const probe = this.ollamaProbe();
    const warnings: string[] = [];
    const rs = this.runtimeSettings();

    if (rs.prose_model && rs.prose_model === rs.uncensored_model) {
      warnings.push(
        `Default prose and uncensored slots both use "${rs.prose_model}". Choose a separate uncensored model if you want distinct SFW vs mature routing.`
      );
    }

    if (!probe?.reachable) return warnings;

    const installed = probe.models.map((m) => m.name.toLowerCase());
    const matchesInstalled = (slotModel: string): boolean => {
      const target = slotModel.trim().toLowerCase();
      if (!target) return true;
      const base = target.split(':')[0];
      return installed.some((name) => name === target || name.startsWith(target + ':') || name.split(':')[0] === base);
    };

    const slots: Array<{ label: string; model: string }> = [
      { label: 'Prose', model: rs.prose_model },
      { label: 'Uncensored', model: rs.uncensored_model },
      { label: 'Translation', model: rs.translation_model },
      { label: 'Embedding', model: rs.embedding_model },
    ];
    const missing = slots.filter((s) => !matchesInstalled(s.model));
    if (installed.length === 0) {
      warnings.push('Connected server reported 0 installed models. Pull at least one writing model in Models & Connections.');
    } else if (missing.length > 0) {
      warnings.push(
        `Not found on connected host: ${missing.map((m) => `${m.label} (${m.model})`).join(', ')}.`
      );
    }

    const provider = this.lastProbeProvider();
    if (provider && provider !== 'ollama' && rs.prose_model.includes(':q4_')) {
      warnings.push(
        `Connected to ${provider}, which expects its own loaded model ID instead of Ollama GGUF tags (such as ${rs.prose_model}).`
      );
    }
    return warnings;
  });

  readonly showSidebar = computed(() => this.isSidebarOpen() && this.activeView() !== 'home');

  ngOnInit(): void {
    this.isDesktopApp.set(this.tauri.isTauri);
    this.restoreThemePreference();
    this.restoreLocalPrefs();
    void this.initializeInBackground();
  }

  ngOnDestroy(): void {
    if (this.reconnectTimer) clearTimeout(this.reconnectTimer);
    if (this.dockerLogTimer) clearInterval(this.dockerLogTimer);
    if (this.backendPollTimer) clearInterval(this.backendPollTimer);
    this.ws?.close();
  }

  private restoreLocalPrefs(): void {
    try {
      const savedGateway = localStorage.getItem('omniscribe-api-base');
      if (savedGateway) {
        this.gatewayUrl.set(savedGateway);
        this.api.setApiBase(savedGateway);
      }
      const savedLlm = localStorage.getItem('omniscribe-llm-url');
      if (savedLlm) {
        this.runtimeSettings.update((curr) => ({ ...curr, ollama_base_url: savedLlm }));
      }
      const savedServerType = localStorage.getItem('omniscribe-llm-server-type') as LlmServerType | null;
      if (
        savedServerType &&
        ['auto', 'ollama', 'vllm', 'lm_studio', 'llama_cpp', 'openai_compatible'].includes(savedServerType)
      ) {
        this.llmServerType.set(savedServerType);
      }
      const savedProjectDir = localStorage.getItem('omniscribe-project-dir');
      if (savedProjectDir) {
        this.projectDir.set(savedProjectDir);
      }
      const savedWorkspace = localStorage.getItem('omniscribe-workspace-path');
      if (savedWorkspace) {
        this.workspacePath.set(savedWorkspace);
      }
    } catch {
      // ignore storage errors
    }
  }

  private saveLocalPref(key: string, value: string): void {
    try {
      localStorage.setItem(key, value);
    } catch {
      // ignore storage errors
    }
  }

  private async initializeInBackground(): Promise<void> {
    const tasks: Array<Promise<unknown>> = [
      this.refreshEnvironment(),
      this.refreshServiceLog('docker'),
      this.refreshServiceLog('backend'),
    ];
    tasks.push(
      this.refreshHealthStatus().then(async () => {
        if (this.backendOnline()) {
          await this.loadAllBackendData();
        }
      })
    );
    await Promise.allSettled(tasks);
  }

  private async loadAllBackendData(): Promise<void> {
    await Promise.allSettled([
      this.loadRuntimeSettings(),
      this.loadModelCatalog(),
      this.refreshOllamaCliStatus(),
      this.loadAgents(),
      this.refreshLibrary(),
      this.refreshCrawlJobs(),
      this.refreshPlotDags(),
      this.refreshRagHistory(),
    ]);
    this.refreshRecommendation();
    if (!this.ws || this.ws.readyState > WebSocket.OPEN) {
      this.connectWebSocketStreams();
    }
  }

  async refreshAllStatus(): Promise<void> {
    this.api.setApiBase(this.gatewayUrl());
    this.saveLocalPref('omniscribe-api-base', this.api.apiBase);
    await Promise.allSettled([
      this.refreshEnvironment(),
      this.refreshHealthStatus(),
      this.refreshServiceLog('docker'),
      this.refreshServiceLog('backend'),
    ]);
    if (this.backendOnline()) {
      await this.loadAllBackendData();
      this.notify('ok', 'Status refreshed — backend gateway online.');
    } else {
      this.notify('info', 'Status refreshed. Backend gateway is offline (direct desktop controls remain active).');
    }
  }

  resetCachedPreferences(): void {
    try {
      for (const k of [
        'omniscribe-llm-url',
        'omniscribe-llm-server-type',
        'omniscribe-api-base',
        'omniscribe-project-dir',
        'omniscribe-workspace-path',
      ]) {
        localStorage.removeItem(k);
      }
    } catch {
      // ignore
    }
    this.gatewayUrl.set('http://127.0.0.1:8000');
    this.api.setApiBase('http://127.0.0.1:8000');
    this.llmServerType.set('auto');
    this.projectDir.set('');
    this.workspacePath.set('');
    this.runtimeSettings.update((curr) => ({ ...curr, ollama_base_url: 'http://localhost:11434' }));
    this.ollamaProbe.set(null);
    this.notify('ok', 'Cleared cached URLs and folder paths.');
  }

  async refreshEnvironment(): Promise<void> {
    if (!this.tauri.isTauri) return;
    this.isCheckingEnv.set(true);
    try {
      const report = await this.tauri.detectEnvironment(this.projectDir());
      if (report) {
        this.envReport.set(report);
        if (!this.projectDir().trim() && report.detected_compose_dir) {
          this.projectDir.set(report.detected_compose_dir);
          this.saveLocalPref('omniscribe-project-dir', report.detected_compose_dir);
        }
        if (!this.ollamaCli()) {
          this.ollamaCli.set({
            cli_installed: report.ollama_installed,
            version: report.ollama_version || null,
            os: report.os,
            can_auto_install: report.os === 'windows' || report.os === 'macos',
            install_command: report.os === 'windows' ? 'winget install Ollama.Ollama' : 'brew install ollama',
            download_url: 'https://ollama.com/download',
          });
        }
      }
    } catch {
      // ignore detection error
    } finally {
      this.isCheckingEnv.set(false);
    }
  }

  async applyGatewayUrl(): Promise<void> {
    this.api.setApiBase(this.gatewayUrl());
    this.gatewayUrl.set(this.api.apiBase);
    this.saveLocalPref('omniscribe-api-base', this.api.apiBase);
    await this.refreshAllStatus();
  }

  setProjectDir(path: string): void {
    this.projectDir.set(path);
    this.saveLocalPref('omniscribe-project-dir', path);
  }

  async browseProjectDir(): Promise<void> {
    const picked = await this.tauri.pickDirectory('Select OmniScribe Studio Project Folder');
    if (picked) {
      this.setProjectDir(picked);
      await this.refreshEnvironment();
      this.notify('ok', `Selected project folder: ${picked}`);
    } else if (!this.tauri.isTauri) {
      this.notify('info', 'Paste the OmniScribe folder path containing docker-compose.yml or pyproject.toml.');
    }
  }

  async browseNovelWorkspace(openExplorer = false): Promise<void> {
    const picked = await this.tauri.pickDirectory('Select Novel / Manuscript Folder');
    if (picked) {
      this.workspacePath.set(picked);
      this.saveLocalPref('omniscribe-workspace-path', picked);
      if (openExplorer) {
        this.activeView.set('explorer');
        this.isSidebarOpen.set(true);
      }
      if (this.backendOnline()) {
        await this.loadWorkspace();
      } else {
        this.notify('info', `Folder selected (${picked}). Start the Backend Gateway to load & back up chapters.`);
      }
    } else if (openExplorer) {
      this.activeView.set('explorer');
      this.isSidebarOpen.set(true);
    }
  }

  async refreshServiceLog(kind: 'docker' | 'backend'): Promise<void> {
    if (!this.tauri.isTauri) return;
    try {
      const snap = await this.tauri.readServiceLog(kind);
      if (kind === 'docker') {
        this.dockerLogText.set(snap.content);
        this.dockerLogPath.set(snap.path);
      } else {
        this.backendLogText.set(snap.content);
        this.backendLogPath.set(snap.path);
      }
    } catch {
      // ignore
    }
  }

  async clearServiceLog(kind: 'docker' | 'backend'): Promise<void> {
    await this.tauri.clearServiceLog(kind);
    if (kind === 'docker') this.dockerLogText.set('');
    else this.backendLogText.set('');
  }

  private pollDockerLogUntilDone(): void {
    if (this.dockerLogTimer) clearInterval(this.dockerLogTimer);
    let ticks = 0;
    this.dockerLogTimer = setInterval(async () => {
      ticks += 1;
      await this.refreshServiceLog('docker');
      const txt = this.dockerLogText();
      const finished =
        txt.includes('[OMNISCRIBE] STATUS: DONE') ||
        txt.includes('[OMNISCRIBE] STATUS: FAILED') ||
        txt.includes('[OMNISCRIBE] STATUS: ERROR');
      if (finished || ticks >= 160) {
        if (this.dockerLogTimer) clearInterval(this.dockerLogTimer);
        this.isRunningDockerAction.set(false);
        await this.refreshEnvironment();
        if (txt.includes('STATUS: DONE')) {
          this.notify('ok', 'Docker operation finished cleanly.');
          if (this.backendOnline() && txt.includes('up -d')) {
            await this.switchStorageTarget('docker');
          }
        } else if (finished) {
          this.notify('err', 'Docker command failed — expand the Docker log terminal for details.');
        }
      }
    }, 1500);
  }

  async startDocker(): Promise<void> {
    this.isRunningDockerAction.set(true);
    this.serviceActionMessage.set({ kind: 'info', text: 'Starting Docker Compose services...' });
    try {
      const res = await this.tauri.startDockerServices(this.projectDir());
      if (res.active_ports && Object.keys(res.active_ports).length > 0) {
        this.activeDockerPorts.set(res.active_ports);
      }
      this.serviceActionMessage.set({
        kind: res.ok ? 'info' : 'err',
        text: res.message,
        output: res.output || undefined,
      });
      await this.refreshServiceLog('docker');
      if (res.ok && this.tauri.isTauri) {
        this.pollDockerLogUntilDone();
      } else {
        this.isRunningDockerAction.set(false);
        this.notify(res.ok ? 'ok' : 'err', res.message);
      }
    } catch (e) {
      this.isRunningDockerAction.set(false);
      this.serviceActionMessage.set({ kind: 'err', text: `Docker start error: ${e}` });
      this.notify('err', `Docker start error: ${e}`);
    }
  }

  async stopDocker(): Promise<void> {
    this.isRunningDockerAction.set(true);
    this.serviceActionMessage.set({ kind: 'info', text: 'Stopping Docker Compose services...' });
    try {
      const res = await this.tauri.stopDockerServices(this.projectDir());
      this.serviceActionMessage.set({
        kind: res.ok ? 'info' : 'err',
        text: res.message,
        output: res.output || undefined,
      });
      await this.refreshServiceLog('docker');
      if (res.ok && this.tauri.isTauri) {
        this.pollDockerLogUntilDone();
      } else {
        this.isRunningDockerAction.set(false);
        this.notify(res.ok ? 'ok' : 'err', res.message);
      }
    } catch (e) {
      this.isRunningDockerAction.set(false);
      this.serviceActionMessage.set({ kind: 'err', text: `Docker stop error: ${e}` });
      this.notify('err', `Docker stop error: ${e}`);
    }
  }

  async startBackend(): Promise<void> {
    this.isStartingBackend.set(true);
    this.backendElapsedSec.set(0);
    this.serviceActionMessage.set({ kind: 'info', text: 'Launching local FastAPI gateway (~15–25s on cold start)...' });
    try {
      const res = await this.tauri.startLocalBackend(this.projectDir());
      this.serviceActionMessage.set({
        kind: res.ok ? 'info' : 'err',
        text: res.message,
        output: res.output || undefined,
      });
      await this.refreshServiceLog('backend');
      if (!res.ok) {
        this.isStartingBackend.set(false);
        this.notify('err', res.message);
        return;
      }
      if (this.backendPollTimer) clearInterval(this.backendPollTimer);
      const startedAt = Date.now();
      this.backendPollTimer = setInterval(async () => {
        const elapsed = Math.round((Date.now() - startedAt) / 1000);
        this.backendElapsedSec.set(elapsed);
        await this.refreshServiceLog('backend');
        await this.refreshHealthStatus();
        const txt = this.backendLogText();
        if (this.backendOnline()) {
          if (this.backendPollTimer) clearInterval(this.backendPollTimer);
          this.isStartingBackend.set(false);
          await this.loadAllBackendData();
          this.serviceActionMessage.set({ kind: 'ok', text: `Backend gateway online in ${elapsed}s.` });
          this.notify('ok', `Backend gateway online in ${elapsed}s.`);
        } else if (txt.includes('[OMNISCRIBE] STATUS: FAILED') || txt.includes('[OMNISCRIBE] STATUS: ERROR')) {
          if (this.backendPollTimer) clearInterval(this.backendPollTimer);
          this.isStartingBackend.set(false);
          this.serviceActionMessage.set({
            kind: 'err',
            text: 'Backend exited before binding port 8000 — check the Backend Log terminal.',
          });
          this.notify('err', 'Backend failed to start — expand the Backend log for details.');
        } else if (elapsed >= 60) {
          if (this.backendPollTimer) clearInterval(this.backendPollTimer);
          this.isStartingBackend.set(false);
          this.serviceActionMessage.set({
            kind: 'err',
            text: 'Backend did not respond within 60s. Expand the Backend Log terminal to inspect progress or errors.',
          });
        }
      }, 2000);
    } catch (e) {
      this.isStartingBackend.set(false);
      this.serviceActionMessage.set({ kind: 'err', text: `Backend launch error: ${e}` });
      this.notify('err', `Backend launch error: ${e}`);
    }
  }

  goToView(view: ActivityView): void {
    this.activeView.set(view);
    if (view !== 'home') {
      this.isSidebarOpen.set(true);
    }
  }

  async copyText(text: string, label = 'Command'): Promise<void> {
    try {
      await navigator.clipboard.writeText(text);
      this.notify('ok', `${label} copied to clipboard.`);
    } catch {
      this.notify('info', text);
    }
  }

  private restoreThemePreference(): void {
    try {
      const saved = localStorage.getItem('omniscribe-theme') as StudioTheme | null;
      if (saved && ['theme-dark', 'theme-light', 'theme-grey', 'system'].includes(saved)) {
        this.activeTheme.set(saved);
      }
    } catch {
      // ignore storage errors
    }
  }

  setTheme(theme: StudioTheme): void {
    this.activeTheme.set(theme);
    try {
      localStorage.setItem('omniscribe-theme', theme);
      const meta = document.querySelector('meta[name="color-scheme"]');
      if (theme === 'theme-light') {
        localStorage.setItem('omniscribe-color-scheme', 'light');
        meta?.setAttribute('content', 'light');
      } else if (theme === 'theme-dark' || theme === 'theme-grey') {
        localStorage.setItem('omniscribe-color-scheme', 'dark');
        meta?.setAttribute('content', 'dark');
      } else {
        localStorage.removeItem('omniscribe-color-scheme');
        meta?.setAttribute('content', 'light dark');
      }
    } catch {
      // ignore
    }
  }

  selectView(view: ActivityView): void {
    if (this.activeView() === view) {
      this.isSidebarOpen.update((v) => !v);
    } else {
      this.activeView.set(view);
      this.isSidebarOpen.set(true);
    }
  }

  private notify(kind: 'ok' | 'err' | 'info', text: string): void {
    this.toastMessage.set({ kind, text });
    setTimeout(() => {
      if (this.toastMessage()?.text === text) {
        this.toastMessage.set(null);
      }
    }, 4500);
  }

  // --- Health, Settings & LAN Models ---
  async refreshHealthStatus(): Promise<void> {
    try {
      const data = await this.api.health();
      this.serviceHealth.set(data);
      this.backendOnline.set(true);
    } catch {
      this.backendOnline.set(false);
    }
  }

  async loadRuntimeSettings(): Promise<void> {
    try {
      const res = await this.api.getRuntimeSettings();
      this.runtimeSettings.set(res.settings);
      this.useRag.set(res.settings.use_rag_default);
      this.styleMode.set(res.settings.style_mode_default);
      this.automationMode.set(res.settings.automation_mode_default);
      if (res.metadata_tag_options?.length) {
        this.metadataTagOptions.set(res.metadata_tag_options);
      }
      if (res.settings.active_workspace_path) {
        this.workspacePath.set(res.settings.active_workspace_path);
      }
    } catch {
      // offline preview mode
    }
  }

  async loadModelCatalog(): Promise<void> {
    try {
      const res = await this.api.getModelCatalog();
      this.modelCatalog.set(res.catalog);
    } catch {
      // offline
    }
  }

  async refreshOllamaCliStatus(): Promise<void> {
    try {
      this.ollamaCli.set(await this.api.getOllamaCliStatus());
    } catch {
      // offline
    }
  }

  async installOllama(): Promise<void> {
    this.isInstallingOllama.set(true);
    try {
      if (this.backendOnline()) {
        this.isLogDrawerOpen.set(true);
        const res = await this.api.installLocalOllama();
        if (res.status === 'already_installed') {
          this.notify('ok', 'Ollama is already installed.');
        } else if (res.status === 'manual_required') {
          this.notify('info', res.message || 'Download Ollama from https://ollama.com/download.');
        } else {
          this.notify('info', 'Installing Ollama in background. Check Console Drawer for progress.');
        }
        await this.refreshOllamaCliStatus();
      } else {
        const res = await this.tauri.installOllama();
        this.serviceActionMessage.set({ kind: res.ok ? 'ok' : 'err', text: res.message });
        this.notify(res.ok ? 'ok' : 'err', res.message);
        await this.refreshEnvironment();
      }
    } catch (e) {
      this.notify('err', `Ollama install failed: ${e}`);
    } finally {
      this.isInstallingOllama.set(false);
    }
  }

  async toggleAutoModelSelection(enabled: boolean): Promise<void> {
    await this.saveRuntimeSettings({ auto_model_selection: enabled });
    await this.refreshRecommendation();
  }

  async refreshRecommendation(): Promise<void> {
    try {
      const installed = this.ollamaProbe()?.models.map((m) => m.name);
      const rec = await this.api.recommendModel({
        task: this.activeView() === 'plot' ? 'plot' : 'prose',
        genre: this.selectedGenre(),
        use_uncensored: this.useUncensoredModel(),
        installed_models: installed,
      });
      this.recommendedModel.set(rec);
    } catch {
      // offline
    }
  }

  toggleModelSelection(modelId: string): void {
    this.selectedModelsToPull.update((curr) =>
      curr.includes(modelId) ? curr.filter((x) => x !== modelId) : [...curr, modelId]
    );
  }

  isModelSelected(modelId: string): boolean {
    return this.selectedModelsToPull().includes(modelId);
  }

  isModelInstalled(modelId: string): boolean {
    const installed = this.ollamaProbe()?.models || [];
    const target = modelId.toLowerCase();
    return installed.some((m) => {
      const name = m.name.toLowerCase();
      return name === target || name.startsWith(target + ':') || target.startsWith(name.split(':')[0] + ':');
    });
  }

  async pullSelectedModels(): Promise<void> {
    const list = this.selectedModelsToPull();
    if (!list.length) {
      this.notify('info', 'Select one or more models using the checkboxes first.');
      return;
    }
    try {
      await this.api.pullOllamaModelBatch(list, this.runtimeSettings().ollama_base_url);
      this.isLogDrawerOpen.set(true);
      this.notify('info', `Queued ${list.length} model(s) for download.`);
    } catch (e) {
      this.notify('err', `Batch pull failed: ${e}`);
    }
  }

  async addCustomModel(): Promise<void> {
    const id = this.newModelId().trim();
    if (!id) {
      this.notify('info', 'Enter an Ollama tag or hf.co GGUF repository reference.');
      return;
    }
    try {
      const tags = this.newModelTags()
        .split(',')
        .map((t) => t.trim())
        .filter(Boolean);
      const res = await this.api.addCustomModel({
        id,
        display_name: this.newModelName().trim() || id,
        role: this.newModelRole(),
        ram_tier: this.newModelTier(),
        params: 'Custom',
        size_gb: 0,
        censored: this.newModelCensored(),
        description: this.newModelDesc().trim() || 'User-added custom model.',
        tags: tags.length ? tags : ['custom'],
      });
      this.modelCatalog.set(res.catalog);
      this.newModelId.set('');
      this.newModelName.set('');
      this.newModelTags.set('');
      this.newModelDesc.set('');
      this.notify('ok', `Added '${id}' to your installable catalog.`);
    } catch (e) {
      this.notify('err', `Could not add custom model: ${e}`);
    }
  }

  async removeCustomModel(modelId: string): Promise<void> {
    try {
      const res = await this.api.removeCustomModel(modelId);
      this.modelCatalog.set(res.catalog);
      this.notify('info', `Removed '${modelId}'.`);
    } catch (e) {
      this.notify('err', `Remove failed: ${e}`);
    }
  }

  async saveRuntimeSettings(patch?: Partial<RuntimeSettings>): Promise<void> {
    const payload = patch || this.runtimeSettings();
    try {
      const res = await this.api.updateRuntimeSettings(payload);
      this.runtimeSettings.set(res.settings);
      this.notify('ok', 'Settings saved and applied to agents.');
      await this.refreshHealthStatus();
    } catch (e) {
      this.notify('err', `Could not save settings: ${e}`);
    }
  }

  async applyRamTier(tier: RamTier): Promise<void> {
    await this.saveRuntimeSettings({ ram_tier: tier });
    this.notify('info', `Applied ${tier === '8gb' ? '8 GB Ultra-Lite' : '16-32 GB Balanced'} targeted model preset.`);
  }

  setLlmServerType(type: LlmServerType): void {
    this.llmServerType.set(type);
    this.saveLocalPref('omniscribe-llm-server-type', type);
  }

  async startOllama(): Promise<void> {
    this.isStartingOllama.set(true);
    try {
      const res = await this.tauri.startOllamaServer();
      this.serviceActionMessage.set({ kind: res.ok ? 'ok' : 'err', text: res.message });
      this.notify(res.ok ? 'ok' : 'err', res.message);
      await this.refreshEnvironment();
    } catch (e) {
      this.notify('err', `Could not start Ollama: ${e}`);
    } finally {
      this.isStartingOllama.set(false);
    }
  }

  async probeOllama(): Promise<void> {
    const url = this.runtimeSettings().ollama_base_url.trim() || this.llmServerMeta().placeholder;
    this.saveLocalPref('omniscribe-llm-url', url);
    this.isProbingOllama.set(true);
    try {
      if (this.backendOnline() && this.llmServerType() === 'ollama') {
        const res = await this.api.probeOllama(url);
        this.ollamaProbe.set(res);
        this.lastProbeProvider.set('ollama');
        if (res.reachable) {
          this.notify('ok', `Connected to ${res.url} (${res.latency_ms} ms, ${res.models.length} models).`);
        } else {
          this.notify('err', `Host unreachable: ${res.error}`);
        }
      } else if (this.tauri.isTauri) {
        const nativeRes = await this.tauri.probeLlmEndpoint(url, this.llmServerType());
        this.lastProbeProvider.set(nativeRes.provider);
        this.ollamaProbe.set({
          reachable: nativeRes.reachable,
          url: nativeRes.url,
          latency_ms: nativeRes.latency_ms,
          error: nativeRes.error || undefined,
          models: nativeRes.models,
        });
        if (nativeRes.reachable) {
          this.runtimeSettings.update((curr) => ({ ...curr, ollama_base_url: nativeRes.url }));
          this.saveLocalPref('omniscribe-llm-url', nativeRes.url);
          this.notify(
            'ok',
            `Connected to ${nativeRes.url} via ${nativeRes.provider} (${nativeRes.latency_ms} ms, ${nativeRes.models.length} models).`
          );
        } else {
          this.notify('err', `Host unreachable: ${nativeRes.error || 'Check server type, URL/host, and firewall.'}`);
        }
      } else if (this.backendOnline()) {
        const res = await this.api.probeOllama(url);
        this.ollamaProbe.set(res);
        this.lastProbeProvider.set('ollama');
        if (res.reachable) {
          this.notify('ok', `Connected to ${res.url} (${res.latency_ms} ms, ${res.models.length} models).`);
        } else {
          this.notify('err', `Host unreachable: ${res.error}`);
        }
      } else {
        this.notify('info', 'Start the Backend Gateway or run the desktop app to probe LLM servers directly.');
      }
    } catch (e) {
      this.notify('err', `Probe failed: ${e}`);
    } finally {
      this.isProbingOllama.set(false);
    }
  }

  async pullModel(modelName: string): Promise<void> {
    const target = modelName.trim();
    if (!target) return;
    const host = this.runtimeSettings().ollama_base_url;
    try {
      if (this.backendOnline()) {
        await this.api.pullOllamaModel(target, host);
        this.isLogDrawerOpen.set(true);
        this.notify('info', `Downloading '${target}' on ${host}...`);
      } else {
        const res = await this.tauri.pullOllamaModelCli(target, host);
        this.notify(res.ok ? 'info' : 'err', res.message);
      }
    } catch (e) {
      this.notify('err', `Pull failed: ${e}`);
    }
  }

  async switchStorageTarget(mode: 'docker' | 'local'): Promise<void> {
    try {
      const data = await this.api.switchStorageMode(mode);
      this.serviceHealth.set(data);
      this.notify('ok', `Storage switched to ${mode === 'docker' ? 'Docker Services' : 'Local SQLite Lite'}.`);
    } catch (e) {
      this.notify('err', `Storage switch failed: ${e}`);
    }
  }

  updateSettingField<K extends keyof RuntimeSettings>(key: K, value: RuntimeSettings[K]): void {
    this.runtimeSettings.update((curr) => ({ ...curr, [key]: value }));
    if (key === 'ollama_base_url' && typeof value === 'string') {
      this.saveLocalPref('omniscribe-llm-url', value);
    }
  }

  // --- WebSocket Multiplexer ---
  private connectWebSocketStreams(): void {
    try {
      this.ws = new WebSocket(this.api.wsUrl);
      this.ws.onmessage = (event) => {
        const envelope = JSON.parse(event.data);
        const data = JSON.parse(envelope.payload);
        if (envelope.channel === 'omniscribe:chat_stream') {
          this.chatMessages.update((msgs) => [...msgs, data]);
          this.activeTasksCount.update((c) => Math.max(0, c - 1));
        } else if (envelope.channel === 'omniscribe:telemetry_stream') {
          this.telemetryLogs.update((logs) => [data, ...logs.slice(0, 149)]);
          if (typeof data.progress === 'number') {
            this.overallProgress.set(Math.round(data.progress * 100));
          }
        }
      };
      this.ws.onclose = () => {
        this.reconnectTimer = setTimeout(() => this.connectWebSocketStreams(), 4000);
      };
    } catch {
      // offline
    }
  }

  // --- Workspace (Zettlr / Markdown / Plain Text) ---
  async loadWorkspace(): Promise<void> {
    const path = this.workspacePath().trim();
    if (!path) {
      this.notify('info', 'Enter a folder path containing .md or .txt chapters (Zettlr / Obsidian / plain folder).');
      return;
    }
    this.isLoadingWorkspace.set(true);
    try {
      const res = await this.api.listWorkspaceChapters(path);
      this.workspaceChapters.set(res.chapters);
      this.workspaceAppHint.set(res.app_hint);
      this.notify('ok', `Loaded ${res.chapter_count} chapter(s) from ${res.app_hint}.`);
    } catch (e) {
      this.notify('err', `Could not open folder: ${e}`);
    } finally {
      this.isLoadingWorkspace.set(false);
    }
  }

  async openWorkspaceChapter(meta: WorkspaceChapterMeta): Promise<void> {
    try {
      const res = await this.api.readWorkspaceChapter(this.workspacePath(), meta.relative_path);
      this.activeChapterPath.set(res.relative_path);
      this.chapterId.set(res.title);
      this.activeChapterFrontmatter.set(res.frontmatter);
      this.activeChapterBackups.set(res.backups);
      this.paragraphs.set(
        res.paragraphs.map((p, idx) => ({
          paragraph_index: idx,
          version: 1,
          original: p,
          edited: p,
        }))
      );
    } catch (e) {
      this.notify('err', `Failed reading chapter: ${e}`);
    }
  }

  async saveActiveChapterWithBackup(): Promise<void> {
    const rel = this.activeChapterPath();
    if (!rel) {
      this.notify('info', 'Open a chapter from a workspace folder first.');
      return;
    }
    this.isSavingChapter.set(true);
    try {
      const content = this.paragraphs().map((p) => p.edited.trim()).filter(Boolean).join('\n\n') + '\n';
      const res = await this.api.writeWorkspaceChapter({
        workspace_path: this.workspacePath(),
        relative_path: rel,
        content,
        preserve_frontmatter: true,
      });
      this.activeChapterBackups.set(res.backups);
      this.notify('ok', `Saved '${rel}' (backup: ${res.backup_created}).`);
    } catch (e) {
      this.notify('err', `Save failed: ${e}`);
    } finally {
      this.isSavingChapter.set(false);
    }
  }

  async restoreChapterBackup(backupName?: string): Promise<void> {
    const rel = this.activeChapterPath();
    if (!rel) return;
    try {
      const res = await this.api.undoWorkspaceChapter({
        workspace_path: this.workspacePath(),
        relative_path: rel,
        backup_name: backupName,
      });
      this.activeChapterBackups.set(res.backups);
      this.paragraphs.set(
        res.paragraphs.map((p, idx) => ({
          paragraph_index: idx,
          version: 1,
          original: p,
          edited: p,
        }))
      );
      this.notify('ok', `Restored backup: ${res.restored_from}`);
    } catch (e) {
      this.notify('err', `Restore failed: ${e}`);
    }
  }

  async buildPlotTillNow(): Promise<void> {
    if (!this.workspacePath().trim()) {
      this.notify('info', 'Load a local novel folder first.');
      return;
    }
    this.isLoadingWorkspace.set(true);
    try {
      const res = await this.api.summarizePlotTillNow({
        workspace_path: this.workspacePath(),
        max_chapters: 15,
        use_uncensored: this.useUncensoredModel(),
      });
      this.plotTillNowText.set(res.plot_till_now);
      this.notify('ok', `Analyzed ${res.chapters_analyzed} chapter(s) to build Plot Till Now.`);
    } catch (e) {
      this.notify('err', `Summary failed: ${e}`);
    } finally {
      this.isLoadingWorkspace.set(false);
    }
  }

  async polishChapterParallel(): Promise<void> {
    this.isPolishing.set(true);
    this.overallProgress.set(12);
    try {
      const res = await this.api.polishChapter({
        project_id: this.projectId(),
        chapter_id: this.chapterId(),
        paragraphs: this.paragraphs().map((p) => p.edited),
        instruction: this.editInstruction(),
        genre_tag: this.selectedGenre(),
        use_uncensored_model: this.useUncensoredModel(),
        author_agent_id: this.useUncensoredModel() ? 'nyx_unfiltered' : 'grandmaster_lin',
        use_rag: this.useRag(),
        style_mode: this.styleMode(),
      });
      if (res.paragraphs) {
        this.paragraphs.set(res.paragraphs);
        this.notify('ok', 'Chapter polished with anti-cliche rules and version snapshots.');
      }
    } catch (e) {
      this.notify('err', `Polish failed: ${e}`);
    } finally {
      this.isPolishing.set(false);
      this.overallProgress.set(100);
    }
  }

  async undoParagraph(pIndex: number): Promise<void> {
    try {
      const restored = await this.api.undoParagraph({
        project_id: this.projectId(),
        chapter_id: this.chapterId(),
        paragraph_index: pIndex,
      });
      this.paragraphs.update((list) =>
        list.map((item) =>
          item.paragraph_index === pIndex
            ? { ...item, edited: restored.content, version: restored.restored_version }
            : item
        )
      );
    } catch {
      this.paragraphs.update((list) =>
        list.map((item) =>
          item.paragraph_index === pIndex
            ? { ...item, edited: item.original, version: Math.max(1, item.version - 1) }
            : item
        )
      );
    }
  }

  // --- Dynamic Crawler & Ingest ---
  async runCrawlInspect(): Promise<void> {
    const url = this.crawlUrl().trim();
    if (!url) {
      this.notify('info', 'Enter a novel profile or TOC URL first.');
      return;
    }
    this.isInspectingCrawl.set(true);
    try {
      const info = await this.api.inspectCrawlUrl({
        project_id: this.projectId(),
        url,
        use_firecrawl: this.crawlUseFirecrawl(),
        use_flaresolverr: this.crawlUseFlaresolverr(),
      });
      this.crawlInspect.set(info);
      if (info.ok) {
        this.crawlRangeStart.set(Math.min(info.total_chapters || 1, info.already_crawled + 1));
        this.crawlRangeEnd.set(info.total_chapters || 1);
        this.notify(
          'ok',
          `Found ${info.total_chapters} chapters (${info.already_crawled} already crawled, ${info.new_chapters} new).`
        );
      } else {
        this.notify('err', `Inspect failed: ${info.error || 'Blocked or unreachable'}`);
      }
    } catch (e) {
      this.notify('err', `Inspect error: ${e}`);
    } finally {
      this.isInspectingCrawl.set(false);
    }
  }

  async runCrawlDag(): Promise<void> {
    const url = this.crawlUrl().trim();
    if (!url) {
      this.notify('info', 'Enter a novel profile or chapter URL.');
      return;
    }
    this.isCrawling.set(true);
    this.isLogDrawerOpen.set(true);
    try {
      const job = await this.api.crawlNovelDag({
        project_id: this.projectId(),
        url,
        max_chapters: this.crawlMaxChapters(),
        crawl_mode: this.crawlMode(),
        range_start: this.crawlMode() === 'range' ? this.crawlRangeStart() : null,
        range_end: this.crawlMode() === 'range' ? this.crawlRangeEnd() : null,
        use_firecrawl: this.crawlUseFirecrawl(),
        use_flaresolverr: this.crawlUseFlaresolverr(),
        translate_if_raw: this.crawlTranslateRaw(),
        use_uncensored: this.useUncensoredModel(),
        index_in_rag: this.useRag(),
        use_ai_selector_plan: this.crawlUseAiPlan(),
      });
      this.activeCrawlJob.set(job);
      if (job.status === 'completed') {
        this.notify('ok', `Crawled ${job.new_chapters} new chapter(s), skipped ${job.skipped_duplicates} duplicate(s).`);
      } else {
        this.notify('err', `Crawl stopped cleanly: ${job.failure_reason || 'Failed'}`);
      }
      await Promise.allSettled([this.refreshLibrary(), this.refreshCrawlJobs(), this.refreshRagHistory()]);
    } catch (e) {
      this.notify('err', `Crawl error: ${e}`);
    } finally {
      this.isCrawling.set(false);
    }
  }

  async runDirectoryIngest(): Promise<void> {
    const dir = this.ingestDirPath().trim();
    if (!dir) return;
    this.isIngestingDir.set(true);
    try {
      const res = await this.api.ingestDirectory({
        project_id: this.projectId(),
        directory_path: dir,
        explicit_genre: this.selectedGenre(),
        auto_translate_raws: this.ingestAutoTranslate(),
        index_in_rag: this.useRag(),
        use_uncensored: this.useUncensoredModel(),
      });
      this.notify('ok', `Ingested ${res.new_chapters} new file(s), skipped ${res.skipped_duplicates} duplicate(s).`);
      await Promise.allSettled([this.refreshLibrary(), this.refreshRagHistory()]);
    } catch (e) {
      this.notify('err', `Directory ingest failed: ${e}`);
    } finally {
      this.isIngestingDir.set(false);
    }
  }

  async runPasteIngest(): Promise<void> {
    if (!this.pasteText().trim()) return;
    this.isIngestingPaste.set(true);
    try {
      const res = await this.api.ingestPaste({
        project_id: this.projectId(),
        title: this.pasteTitle().trim() || 'Pasted Notes',
        raw_text: this.pasteText(),
        explicit_genre: this.selectedGenre(),
        metadata_tag_override: this.pasteTagOverride() || null,
        translate_if_raw: this.crawlTranslateRaw(),
        use_uncensored: this.useUncensoredModel(),
        index_in_rag: this.useRag(),
      });
      this.notify('ok', `Ingested ${res.sections_ingested} section(s), skipped ${res.skipped_duplicates} duplicate(s).`);
      this.pasteText.set('');
      await Promise.allSettled([this.refreshLibrary(), this.refreshRagHistory()]);
    } catch (e) {
      this.notify('err', `Paste ingest failed: ${e}`);
    } finally {
      this.isIngestingPaste.set(false);
    }
  }

  async runRagSearch(): Promise<void> {
    if (!this.ragQueryText().trim()) return;
    try {
      const res = await this.api.queryRag({
        project_id: this.projectId(),
        query: this.ragQueryText(),
        metadata_tags: this.ragFilterTag() ? [this.ragFilterTag()] : [],
      });
      this.ragHits.set(res.results);
    } catch (e) {
      this.notify('err', `RAG query failed: ${e}`);
    }
  }

  async refreshLibrary(): Promise<void> {
    try {
      this.libraryNovels.set(await this.api.listLibrary(this.projectId()));
    } catch {
      // ignore offline
    }
  }

  async refreshRagHistory(): Promise<void> {
    try {
      const [hist, bk] = await Promise.all([
        this.api.getRagHistory(this.projectId()),
        this.api.listRagBackups(),
      ]);
      this.ragHistory.set(hist);
      this.ragBackups.set(bk.backups);
      this.ragBackupsDir.set(bk.backups_dir);
    } catch {
      // ignore offline
    }
  }

  async createRagSnapshot(): Promise<void> {
    this.isWorkingRagBackup.set(true);
    try {
      const res = await this.api.createRagBackup(this.projectId());
      this.notify('ok', `Saved backup '${res.name}' (${res.novels} novels, ${res.chapters} ch, ${res.chunks} chunks).`);
      await this.refreshRagHistory();
    } catch (e) {
      this.notify('err', `Backup failed: ${e}`);
    } finally {
      this.isWorkingRagBackup.set(false);
    }
  }

  async exportRagToFile(): Promise<void> {
    this.isWorkingRagBackup.set(true);
    try {
      const bundle = await this.api.exportRagJson(this.projectId());
      const blob = new Blob([JSON.stringify(bundle, null, 2)], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `omniscribe-rag-${this.projectId()}-${new Date().toISOString().slice(0, 10)}.json`;
      a.click();
      URL.revokeObjectURL(url);
      this.notify('ok', 'Exported RAG database JSON backup.');
    } catch (e) {
      this.notify('err', `Export failed: ${e}`);
    } finally {
      this.isWorkingRagBackup.set(false);
    }
  }

  async importRagFromFile(event: Event): Promise<void> {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    if (!file) return;
    this.isWorkingRagBackup.set(true);
    try {
      const text = await file.text();
      const bundle = JSON.parse(text) as Record<string, unknown>;
      const res = await this.api.restoreRagBackup({ bundle });
      this.notify(
        'ok',
        `Restored ${res.novels_restored} novel(s), ${res.chapters_restored} chapter(s), ${res.chunks_restored} chunk(s) (skipped ${res.chapters_skipped} dupes).`
      );
      await Promise.allSettled([this.refreshLibrary(), this.refreshRagHistory()]);
    } catch (e) {
      this.notify('err', `Import failed: ${e}`);
    } finally {
      input.value = '';
      this.isWorkingRagBackup.set(false);
    }
  }

  async restoreRagFromSnapshot(backupName: string): Promise<void> {
    this.isWorkingRagBackup.set(true);
    try {
      const res = await this.api.restoreRagBackup({ backup_name: backupName });
      this.notify(
        'ok',
        `Restored '${backupName}': +${res.chapters_restored} ch, ${res.chunks_restored} chunks (${res.chapters_skipped} skipped).`
      );
      await Promise.allSettled([this.refreshLibrary(), this.refreshRagHistory()]);
    } catch (e) {
      this.notify('err', `Restore failed: ${e}`);
    } finally {
      this.isWorkingRagBackup.set(false);
    }
  }

  async deleteNovelFromRag(novelId: string): Promise<void> {
    try {
      await this.api.deleteIngestedNovel(novelId);
      this.notify('info', 'Removed novel and its indexed chunks from database.');
      await Promise.allSettled([this.refreshLibrary(), this.refreshRagHistory()]);
    } catch (e) {
      this.notify('err', `Delete failed: ${e}`);
    }
  }

  async refreshCrawlJobs(): Promise<void> {
    try {
      this.crawlJobs.set(await this.api.listCrawlJobs(this.projectId()));
    } catch {
      // ignore
    }
  }

  // --- Plotline DAG Designer ---
  async runPlotDag(): Promise<void> {
    if (!this.plotCommand().trim()) return;
    this.isRunningPlotDag.set(true);
    this.isLogDrawerOpen.set(true);
    try {
      const dag = await this.api.createPlotDag({
        project_id: this.projectId(),
        command: this.plotCommand(),
        genre_tag: this.selectedGenre(),
        horizon_chapters: this.plotHorizon(),
        filler_ratio: this.plotFillerRatio(),
        include_fillers: this.plotIncludeFillers(),
        automation_mode: this.automationMode(),
        use_rag: this.useRag(),
        style_mode: this.styleMode(),
        use_uncensored: this.useUncensoredModel(),
        existing_plot_summary: this.plotTillNowText(),
      });
      this.activePlotDag.set(dag);
      this.notify('ok', `Plot DAG ${dag.status} (${dag.horizon_chapters} chapters).`);
      await this.refreshPlotDags();
    } catch (e) {
      this.notify('err', `Plot DAG error: ${e}`);
    } finally {
      this.isRunningPlotDag.set(false);
    }
  }

  async executeApprovedDag(dag: PlotDag): Promise<void> {
    this.isRunningPlotDag.set(true);
    try {
      const updated = await this.api.executePlotDag({
        dag_id: dag.dag_id,
        genre_tag: this.selectedGenre(),
        use_uncensored: this.useUncensoredModel(),
        existing_plot_summary: this.plotTillNowText(),
      });
      this.activePlotDag.set(updated);
      this.notify('ok', 'DAG execution completed.');
      await this.refreshPlotDags();
    } catch (e) {
      this.notify('err', `Execute failed: ${e}`);
    } finally {
      this.isRunningPlotDag.set(false);
    }
  }

  async choosePlotOption(optionId: string): Promise<void> {
    const dag = this.activePlotDag();
    if (!dag) return;
    try {
      await this.api.selectPlotOption(dag.dag_id, optionId);
      this.activePlotDag.update((curr) => (curr ? { ...curr, selected_option_id: optionId } : curr));
      this.notify('ok', `Selected branch option '${optionId}'.`);
    } catch (e) {
      this.notify('err', `Could not select option: ${e}`);
    }
  }

  async refreshPlotDags(): Promise<void> {
    try {
      this.savedPlotDags.set(await this.api.listPlotDags(this.projectId()));
    } catch {
      // ignore
    }
  }

  // --- Multi-Agent Council ---
  async loadAgents(): Promise<void> {
    try {
      this.agents.set(await this.api.listAgents());
    } catch {
      // ignore
    }
  }

  async sendChatMessage(): Promise<void> {
    const msg = this.chatInput().trim();
    if (!msg) return;

    this.chatMessages.update((msgs) => [
      ...msgs,
      {
        sender_id: 'author',
        sender_name: 'Author',
        content: msg,
        timestamp: new Date().toLocaleTimeString(),
      },
    ]);
    this.chatInput.set('');
    this.activeTasksCount.update((c) => c + 1);

    try {
      await this.api.sendChat({
        session_id: this.projectId(),
        message: msg,
        genre: this.selectedGenre(),
        use_rag: this.useRag(),
        style_mode: this.styleMode(),
        use_uncensored: this.useUncensoredModel(),
      });
    } catch (e) {
      this.activeTasksCount.update((c) => Math.max(0, c - 1));
      this.notify('err', `Chat dispatch failed: ${e}`);
    }
  }

  async rateAgent(rating: 'good' | 'bad', agentId: string): Promise<void> {
    this.chatInput.set(`/rate ${rating} ${agentId}`);
    await this.sendChatMessage();
  }

  insertMention(agentId: string): void {
    this.chatInput.update((curr) => `${curr ? curr + ' ' : ''}@${agentId} `);
  }

  traitEntries(traits: Record<string, number>): Array<{ key: string; value: number }> {
    return Object.entries(traits)
      .slice(0, 6)
      .map(([key, value]) => ({ key, value: Math.round(value * 100) }));
  }

  clearLogs(): void {
    this.telemetryLogs.set([]);
  }
}
