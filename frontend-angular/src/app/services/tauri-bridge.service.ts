import { Injectable } from '@angular/core';
import type {
  EnvironmentReport,
  LlmServerType,
  NativeActionResult,
  NativeLlmProbeResult,
  ServiceLogSnapshot,
} from '../models';

interface TauriGlobal {
  core?: {
    invoke<T>(cmd: string, args?: Record<string, unknown>): Promise<T>;
  };
  dialog?: {
    open(options?: {
      directory?: boolean;
      multiple?: boolean;
      title?: string;
    }): Promise<string | string[] | null>;
  };
}

@Injectable({ providedIn: 'root' })
export class TauriBridgeService {
  private get tauri(): TauriGlobal | null {
    if (typeof window === 'undefined') return null;
    const win = window as unknown as { __TAURI__?: TauriGlobal };
    return win.__TAURI__ ?? null;
  }

  get isTauri(): boolean {
    return Boolean(this.tauri?.core?.invoke);
  }

  private async invoke<T>(cmd: string, args?: Record<string, unknown>): Promise<T> {
    const api = this.tauri?.core;
    if (!api?.invoke) {
      throw new Error('Desktop shell controls require the packaged OmniScribe Studio app.');
    }
    return api.invoke<T>(cmd, args);
  }

  async detectEnvironment(composeDir?: string): Promise<EnvironmentReport | null> {
    if (!this.isTauri) return null;
    return this.invoke<EnvironmentReport>('detect_environment', {
      composeDir: composeDir?.trim() || null,
    });
  }

  async probeLlmEndpoint(
    baseUrl: string,
    serverType: LlmServerType = 'auto'
  ): Promise<NativeLlmProbeResult> {
    if (!this.isTauri) {
      return {
        reachable: false,
        url: baseUrl,
        latency_ms: 0,
        provider: 'browser',
        error: 'Direct native probing is only available inside the desktop app. Start the local backend gateway to test endpoints from a browser.',
        models: [],
      };
    }
    return this.invoke<NativeLlmProbeResult>('probe_llm_endpoint', {
      baseUrl: baseUrl.trim(),
      serverType,
    });
  }

  async startOllamaServer(): Promise<NativeActionResult> {
    if (!this.isTauri) {
      return {
        ok: false,
        message: 'Run `ollama serve` in your terminal or use the packaged desktop app.',
        output: '',
      };
    }
    return this.invoke<NativeActionResult>('start_ollama_server');
  }

  async startDockerServices(composeDir?: string): Promise<NativeActionResult> {
    if (!this.isTauri) {
      return {
        ok: false,
        message: 'Docker controls require the desktop app. Run `docker compose up -d` in your terminal.',
        output: '',
      };
    }
    return this.invoke<NativeActionResult>('start_docker_services', {
      composeDir: composeDir?.trim() || null,
    });
  }

  async stopDockerServices(composeDir?: string): Promise<NativeActionResult> {
    if (!this.isTauri) {
      return {
        ok: false,
        message: 'Docker controls require the desktop app. Run `docker compose down` in your terminal.',
        output: '',
      };
    }
    return this.invoke<NativeActionResult>('stop_docker_services', {
      composeDir: composeDir?.trim() || null,
    });
  }

  async startLocalBackend(projectDir?: string): Promise<NativeActionResult> {
    if (!this.isTauri) {
      return {
        ok: false,
        message: 'Run `scripts\\launch_desktop.bat` or `uv run uvicorn core_gateway.main:app --port 8000`.',
        output: '',
      };
    }
    return this.invoke<NativeActionResult>('start_local_backend', {
      projectDir: projectDir?.trim() || null,
    });
  }

  async installOllama(): Promise<NativeActionResult> {
    if (!this.isTauri) {
      return {
        ok: false,
        message: 'Download Ollama from https://ollama.com/download or start the local backend gateway first.',
        output: '',
      };
    }
    return this.invoke<NativeActionResult>('install_ollama');
  }

  async pullOllamaModelCli(model: string, host?: string): Promise<NativeActionResult> {
    if (!this.isTauri) {
      return {
        ok: false,
        message: `Run \`ollama pull ${model}\` or start the backend gateway first.`,
        output: '',
      };
    }
    return this.invoke<NativeActionResult>('pull_ollama_model_cli', {
      model: model.trim(),
      host: host?.trim() || null,
    });
  }

  async readServiceLog(kind: 'docker' | 'backend'): Promise<ServiceLogSnapshot> {
    if (!this.isTauri) {
      return { kind, path: '', content: '' };
    }
    return this.invoke<ServiceLogSnapshot>('read_service_log', { kind });
  }

  async clearServiceLog(kind: 'docker' | 'backend'): Promise<NativeActionResult> {
    if (!this.isTauri) {
      return { ok: true, message: 'No local desktop log.', output: '' };
    }
    return this.invoke<NativeActionResult>('clear_service_log', { kind });
  }

  async pickDirectory(title = 'Select Folder'): Promise<string | null> {
    const opener = this.tauri?.dialog?.open;
    if (!opener) return null;
    try {
      const result = await opener({ directory: true, multiple: false, title });
      if (typeof result === 'string' && result.trim()) return result;
      if (Array.isArray(result) && typeof result[0] === 'string') return result[0];
      return null;
    } catch {
      return null;
    }
  }
}
