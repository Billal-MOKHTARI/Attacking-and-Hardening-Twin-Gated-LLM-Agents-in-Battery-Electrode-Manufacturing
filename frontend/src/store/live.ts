import { create } from "zustand";

/** Live values shared between pages: the simulated clock and the latest experiment events. */
type Live = {
  clock: { t: number | null; source: string | null };
  setClock: (t: number | null, source: string | null) => void;
  expEvents: any[];
  pushExpEvent: (e: any) => void;
};

export const useLive = create<Live>((set) => ({
  clock: { t: null, source: null },
  setClock: (t, source) => set({ clock: { t, source } }),
  expEvents: [],
  pushExpEvent: (e) => set((s) => ({ expEvents: [e, ...s.expEvents].slice(0, 200) })),
}));
