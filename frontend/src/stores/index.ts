import { create } from "zustand";
import type { HmmState, ObiData, RiskData, NlpData, RlParams, StrategyAgent, LogEntry, ExecutionEntry, SystemConfig, SystemStatus, MacroIndicator, WalkForwardWindow, PpoTrainingStatus, OrderBookData } from "../types";
import { wsManager } from "../api/websocket";
import { useAlertStore } from "./alertStore";

interface HmmStore {
  state: HmmState | null;
  setState: (s: HmmState) => void;
}
export const useHmmStore = create<HmmStore>((set) => ({
  state: null,
  setState: (s) => set({ state: s }),
}));

interface ObiStore {
  data: ObiData | null;
  setData: (d: ObiData) => void;
}
export const useObiStore = create<ObiStore>((set) => ({
  data: null,
  setData: (d) => set({ data: d }),
}));

interface RiskStore {
  data: RiskData | null;
  setData: (d: RiskData) => void;
}
export const useRiskStore = create<RiskStore>((set) => ({
  data: null,
  setData: (d) => set({ data: d }),
}));

interface NlpStore {
  data: NlpData | null;
  setData: (d: NlpData) => void;
}
export const useNlpStore = create<NlpStore>((set) => ({
  data: null,
  setData: (d) => set({ data: d }),
}));

interface RlStore {
  params: RlParams | null;
  ppoStatus: PpoTrainingStatus | null;
  windows: WalkForwardWindow[];
  setParams: (p: RlParams) => void;
  setPpoStatus: (s: PpoTrainingStatus) => void;
  setWindows: (w: WalkForwardWindow[]) => void;
}
export const useRlStore = create<RlStore>((set) => ({
  params: null,
  ppoStatus: null,
  windows: [],
  setParams: (p) => set({ params: p }),
  setPpoStatus: (s) => set({ ppoStatus: s }),
  setWindows: (w) => set({ windows: w }),
}));

interface StrategyStore {
  agents: StrategyAgent[];
  setAgents: (a: StrategyAgent[]) => void;
  toggleAgent: (id: string) => void;
}
export const useStrategyStore = create<StrategyStore>((set, get) => ({
  agents: [],
  setAgents: (a) => set({ agents: a }),
  toggleAgent: (id) =>
    set({
      agents: get().agents.map((a) =>
        a.id === id ? { ...a, enabled: !a.enabled } : a
      ),
    }),
}));

interface LogStore {
  logs: LogEntry[];
  executions: ExecutionEntry[];
  maxLogs: number;
  addLog: (l: LogEntry) => void;
  addExecution: (e: ExecutionEntry) => void;
  clearLogs: () => void;
}
export const useLogStore = create<LogStore>((set, get) => ({
  logs: [],
  executions: [],
  maxLogs: 500,
  addLog: (l) => {
    const { logs, maxLogs } = get();
    const next = [...logs, l];
    if (next.length > maxLogs) next.shift();
    set({ logs: next });
  },
  addExecution: (e) => set({ executions: [...get().executions, e] }),
  clearLogs: () => set({ logs: [] }),
}));

interface ConfigStore {
  config: SystemConfig | null;
  status: SystemStatus | null;
  setConfig: (c: SystemConfig) => void;
  setStatus: (s: SystemStatus) => void;
}
export const useConfigStore = create<ConfigStore>((set) => ({
  config: null,
  status: null,
  setConfig: (c) => set({ config: c }),
  setStatus: (s) => set({ status: s }),
}));

interface MacroStore {
  data: MacroIndicator | null;
  setData: (d: MacroIndicator) => void;
}
export const useMacroStore = create<MacroStore>((set) => ({
  data: null,
  setData: (d) => set({ data: d }),
}));

interface OrderBookStore {
  books: Record<string, OrderBookData>;
  updateBook: (b: OrderBookData) => void;
}
export const useOrderBookStore = create<OrderBookStore>((set, get) => ({
  books: {},
  updateBook: (b) => set({ books: { ...get().books, [b.symbol]: b } }),
}));

export function initWsSubscriptions() {
  wsManager.subscribe("hmm:", (d, ch) => {
    if (ch === "hmm:macro_data") {
      useMacroStore.getState().setData(d);
    } else {
      useHmmStore.getState().setState(d);
    }
  });
  wsManager.subscribe("strategy:", (d, ch) => {
    if (ch === "strategy:obi") {
      useObiStore.getState().setData(d);
    } else if (ch === "strategy:risk") {
      useRiskStore.getState().setData(d);
    } else {
      if (d.obi !== undefined) useObiStore.getState().setData(d);
      if (d.margin_ratio !== undefined) useRiskStore.getState().setData(d);
    }
  });
  wsManager.subscribe("rl:", (d) => {
    if (d.hmm_smoothing_coefficient !== undefined) useRlStore.getState().setParams(d);
    if (d.current_window !== undefined) useRlStore.getState().setPpoStatus(d);
    if (Array.isArray(d)) useRlStore.getState().setWindows(d);
  });
  wsManager.subscribe("nlp:", (d) => useNlpStore.getState().setData(d));
  wsManager.subscribe("ob:", (d) => {
    if (d.symbol) useOrderBookStore.getState().updateBook(d);
  });
  wsManager.subscribe("system:", (d) => {
    if (d.level) useLogStore.getState().addLog(d);
    if (d.symbol && d.side) useLogStore.getState().addExecution(d);
  });
  wsManager.subscribe("system:alert", (d) => {
    useAlertStore.getState().addAlert({
      level: d.level || "INFO",
      message: d.message || "",
      source: d.source || "system",
      timestamp: d.timestamp || Date.now() / 1000,
      module: d.source,
    });
  });
}