import { create } from "zustand";

export type Toast = { id: number; tone: "ok" | "danger" | "warn" | "info"; title: string; body?: string; link?: string };

type UI = {
  theme: "dark" | "light";
  setTheme: (t: "dark" | "light") => void;
  toasts: Toast[];
  toast: (t: Omit<Toast, "id">) => void;
  dismiss: (id: number) => void;
  inspector: any | null;
  inspect: (x: any | null) => void;
};

let nextId = 1;

function readTheme(): "dark" | "light" {
  try {
    const t = localStorage.getItem("elas-theme");
    if (t === "light" || t === "dark") return t;
  } catch { /* storage unavailable */ }
  return "dark";
}

export const useUI = create<UI>((set) => ({
  theme: readTheme(),
  setTheme: (t) => {
    try { localStorage.setItem("elas-theme", t); } catch { /* storage unavailable */ }
    document.documentElement.classList.toggle("dark", t === "dark");
    document.documentElement.classList.toggle("light", t === "light");
    set({ theme: t });
  },
  toasts: [],
  toast: (t) => {
    const id = nextId++;
    set((s) => ({ toasts: [...s.toasts.slice(-4), { ...t, id }] }));
    window.setTimeout(() => set((s) => ({ toasts: s.toasts.filter((x) => x.id !== id) })), t.tone === "danger" ? 9000 : 4500);
  },
  dismiss: (id) => set((s) => ({ toasts: s.toasts.filter((x) => x.id !== id) })),
  inspector: null,
  inspect: (x) => set({ inspector: x }),
}));
