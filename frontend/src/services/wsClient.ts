/** Multiplexed WebSocket transport for /ws/live with 3-retry exponential backoff. */

import type { WsEnvelope } from "../types/contracts";
import { getSessionToken } from "./apiClient";

export interface WsClientHandlers {
  onOpen: () => void;
  onServerEvent: (envelope: WsEnvelope) => void;
  onAudioData: (buffer: ArrayBuffer) => void;
  onReconnecting: (attempt: number) => void;
  onDisconnected: (exhaustedRetries: boolean) => void;
}

const BACKOFF_MS = [1000, 2000, 4000] as const;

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
  private retryAttempt = 0;
  private retryTimer: number | null = null;

  constructor(handlers: WsClientHandlers) {
    this.handlers = handlers;
  }

  connect(): void {
    this.manualClose = false;
    this.clearRetryTimer();
    this.openSocket();
  }

  private openSocket(): void {
    const socket = new WebSocket(buildWsLiveUrl());
    socket.binaryType = "arraybuffer";
    this.ws = socket;

    socket.onopen = () => {
      this.retryAttempt = 0;
      this.handlers.onOpen();
    };

    socket.onmessage = (event: MessageEvent<ArrayBuffer | string>) => {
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
      this.ws = null;
      if (this.manualClose || event.code === 4401) {
        this.handlers.onDisconnected(false);
        return;
      }
      if (this.retryAttempt < BACKOFF_MS.length) {
        const delay = BACKOFF_MS[this.retryAttempt];
        this.retryAttempt += 1;
        this.handlers.onReconnecting(this.retryAttempt);
        this.retryTimer = window.setTimeout(() => {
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
    this.manualClose = true;
    this.clearRetryTimer();
    if (this.ws) {
      this.sendEvent("SESSION_STOP", {});
      this.ws.close(1000, "User stopped session");
      this.ws = null;
    }
  }

  private clearRetryTimer(): void {
    if (this.retryTimer !== null) {
      window.clearTimeout(this.retryTimer);
      this.retryTimer = null;
    }
  }
}
