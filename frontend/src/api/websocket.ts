import type { WsChannel } from "../types";
import { useAuthStore } from "../stores/authStore";

type MessageHandler = (data: any, channel: string) => void;

const WS_BASE = import.meta.env.VITE_WS_BASE || "ws://localhost:8000/ws";

class WsConnectionManager {
  private ws: WebSocket | null = null;
  private handlers = new Map<string, Set<MessageHandler>>();
  private reconnectAttempts = 0;
  private maxReconnect = 10;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private _connected = false;

  get connected() {
    return this._connected;
  }

  connect() {
    if (this.ws?.readyState === WebSocket.OPEN) return;

    const token = useAuthStore.getState().accessToken;
    const url = token ? `${WS_BASE}?token=${token}` : WS_BASE;
    this.ws = new WebSocket(url);

    this.ws.onopen = () => {
      this._connected = true;
      this.reconnectAttempts = 0;
      console.log("[WS] connected");
    };

    this.ws.onmessage = (event) => {
      try {
        const msg = JSON.parse(event.data);
        const channel = msg.channel as string;
        const payload = msg.payload ?? msg;

        for (const [prefix, handlers] of this.handlers) {
          if (channel.startsWith(prefix)) {
            handlers.forEach((h) => {
              try { h(payload, channel); } catch {}
            });
          }
        }
      } catch {}
    };

    this.ws.onclose = (event) => {
      this._connected = false;
      if (event.code === 4401) {
        console.warn("[WS] auth failed (4401), not reconnecting");
        return;
      }
      this.attemptReconnect();
    };

    this.ws.onerror = () => {
      this._connected = false;
    };
  }

  subscribe(channel: WsChannel | string, handler: MessageHandler) {
    if (!this.handlers.has(channel)) {
      this.handlers.set(channel, new Set());
    }
    this.handlers.get(channel)!.add(handler);
    return () => {
      this.handlers.get(channel)?.delete(handler);
    };
  }

  disconnect() {
    if (this.reconnectTimer) clearTimeout(this.reconnectTimer);
    this.ws?.close();
    this.ws = null;
    this._connected = false;
  }

  private attemptReconnect() {
    if (this.reconnectAttempts >= this.maxReconnect) return;
    const delay = Math.min(1000 * 2 ** this.reconnectAttempts, 30000);
    this.reconnectAttempts++;
    this.reconnectTimer = setTimeout(() => this.connect(), delay);
  }
}

export const wsManager = new WsConnectionManager();
