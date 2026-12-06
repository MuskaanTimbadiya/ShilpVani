/** Multiplexed WebSocket transport for /ws/live with keepalive ping and 3-retry exponential backoff. */

import type { WsEnvelope } from "../types/contracts";
import { getSessionToken } from "./apiClient";

export interface WsClientHandlers {
  onOpen: () => void;
  onServerEvent: (envelope: WsEnvelope) => void;
  onAudioData: (buffer: ArrayBuffer) => void;
  onReconnecting: (attempt: number) => void;
  onDisconnected: (exhaustedRetries: boolean) => void;
  onEnsureSession?: () => Promise<boolean>;
}

const BACKOFF_MS = [1000, 2000, 4000] as const;
const HEARTBEAT_INTERVAL_MS = 20000;

export function buildWsLiveUrl(): string {
  const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  const base = `${protocol}//${window.location.host}/ws/live`;
  const token = getSessionToken();
  return token ? `${base}?token=${encodeURIComponent(token)}` : base;
}

export class LiveWsClient {
  private ws: WebSocket | null = null;
  private handlers: WsClientHandlers;
  private manualClose = false;
  private hasOpened = false;
  private retryAttempt = 0;
  private retryTimer: number | null = null;
  private pingTimer: number | null = null;
  private generation = 0;

  constructor(handlers: WsClientHandlers) {
    this.handlers = handlers;
  }

  connect(): void {
    this.generation += 1;
    this.manualClose = false;
    this.hasOpened = false;
    this.retryAttempt = 0;
    this.clearRetryTimer();
    this.clearPingTimer();
    this.closeActiveSocket(1000, "Replacing voice connection");
    this.openSocket();
  }

  private closeActiveSocket(code: number, reason: string): void {
    const existing = this.ws;
    this.ws = null;
    if (existing) {
      try {
        existing.close(code, reason);
      } catch {
        // Ignore close errors on already-closing sockets.
      }
    }
  }

  private startHeartbeat(socket: WebSocket): void {
    this.clearPingTimer();
    this.pingTimer = window.setInterval(() => {
      if (this.ws !== socket || socket.readyState !== WebSocket.OPEN) {
        this.clearPingTimer();
        return;
      }
      this.sendEvent("PING", { client_ts: new Date().toISOString() });
    }, HEARTBEAT_INTERVAL_MS);
  }

  private openSocket(): void {
    const activeGen = this.generation;
    this.hasOpened = false;
    const socket = new WebSocket(buildWsLiveUrl());
    socket.binaryType = "arraybuffer";
    this.ws = socket;

    socket.onopen = () => {
      if (this.ws !== socket || this.manualClose || activeGen !== this.generation) {
        return;
      }
      this.hasOpened = true;
      this.retryAttempt = 0;
      this.startHeartbeat(socket);
      this.handlers.onOpen();
    };

    socket.onmessage = (event: MessageEvent<ArrayBuffer | string>) => {
      if (this.ws !== socket || activeGen !== this.generation) {
        return;
      }
      if (event.data instanceof ArrayBuffer) {
        this.handlers.onAudioData(event.data);
        return;
      }
      if (typeof event.data === "string") {
        try {
          const parsed = JSON.parse(event.data) as WsEnvelope;
          if (parsed && typeof parsed.type === "string") {
            this.handlers.onServerEvent(parsed);
          }
        } catch {
          // Ignore malformed non-JSON messages safely.
        }
      }
    };

    socket.onclose = (event: CloseEvent) => {
      if (this.ws !== socket || activeGen !== this.generation) {
        return;
      }
      this.ws = null;
      this.clearPingTimer();
      const authRejected = event.code === 4401;
      if (this.manualClose || (authRejected && !this.handlers.onEnsureSession)) {
        this.handlers.onDisconnected(false);
        return;
      }
      if (this.retryAttempt < BACKOFF_MS.length) {
        const delay = BACKOFF_MS[this.retryAttempt];
        this.retryAttempt += 1;
        this.handlers.onReconnecting(this.retryAttempt);
        this.retryTimer = window.setTimeout(() => {
          if (this.manualClose || activeGen !== this.generation) {
            return;
          }
          if (this.handlers.onEnsureSession && (authRejected || !this.hasOpened)) {
            void this.handlers.onEnsureSession().then((ok) => {
              if (this.manualClose || activeGen !== this.generation) {
                return;
              }
              if (!ok) {
                this.handlers.onDisconnected(true);
                return;
              }
              this.openSocket();
            });
            return;
          }
          this.openSocket();
        }, delay);
      } else {
        this.handlers.onDisconnected(true);
      }
    };
  }

  sendEvent(type: string, payload: Record<string, unknown> = {}): boolean {
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN) {
      return false;
    }
    this.ws.send(
      JSON.stringify({
        type,
        payload,
        ts: new Date().toISOString(),
      })
    );
    return true;
  }

  sendAudio(pcmBuffer: ArrayBuffer): void {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(pcmBuffer);
    }
  }

  disconnect(): void {
    this.generation += 1;
    this.manualClose = true;
    this.clearRetryTimer();
    this.clearPingTimer();
    if (this.ws) {
      this.sendEvent("SESSION_STOP", {});
      this.closeActiveSocket(1000, "User stopped session");
    }
  }

  private clearRetryTimer(): void {
    if (this.retryTimer !== null) {
      window.clearTimeout(this.retryTimer);
      this.retryTimer = null;
    }
  }

  private clearPingTimer(): void {
    if (this.pingTimer !== null) {
      window.clearInterval(this.pingTimer);
      this.pingTimer = null;
    }
  }
}
