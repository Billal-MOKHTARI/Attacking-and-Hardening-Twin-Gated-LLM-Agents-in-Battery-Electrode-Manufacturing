import { useEffect, useRef, useState } from "react";
import { sessionToken } from "./api";

/** Subscribe to a backend WebSocket channel; reconnects automatically. */
export function useChannel(path: string | null, onMessage: (msg: any) => void, hz = 5) {
  const cb = useRef(onMessage);
  cb.current = onMessage;
  const [connected, setConnected] = useState(false);
  useEffect(() => {
    if (!path) return;
    let ws: WebSocket | null = null;
    let closed = false;
    let retry: number | undefined;
    const open = () => {
      const proto = location.protocol === "https:" ? "wss" : "ws";
      ws = new WebSocket(`${proto}://${location.host}${path}?token=${encodeURIComponent(sessionToken())}&hz=${hz}`);
      ws.onopen = () => setConnected(true);
      ws.onclose = () => {
        setConnected(false);
        if (!closed) retry = window.setTimeout(open, 1500);
      };
      ws.onerror = () => ws?.close();
      ws.onmessage = (e) => {
        try { cb.current(JSON.parse(e.data)); } catch { /* ignore malformed */ }
      };
    };
    open();
    const ping = window.setInterval(() => { if (ws?.readyState === 1) ws.send(JSON.stringify({ type: "ping" })); }, 20000);
    return () => {
      closed = true;
      window.clearTimeout(retry);
      window.clearInterval(ping);
      ws?.close();
    };
  }, [path, hz]);
  return connected;
}
