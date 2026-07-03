import { create } from "zustand";

export type AlertLevel = "CRITICAL" | "WARNING" | "INFO";

export interface AlertEntry {
  id: string;
  level: AlertLevel;
  message: string;
  source: string;
  timestamp: number;
  acknowledged: boolean;
  module?: string;
}

interface AlertStore {
  alerts: AlertEntry[];
  criticalModalOpen: boolean;
  currentCriticalAlert: AlertEntry | null;
  addAlert: (alert: Omit<AlertEntry, "id" | "acknowledged">) => void;
  dismissAlert: (id: string) => void;
  acknowledgeCritical: () => void;
  clearAll: () => void;
}

let _alertCounter = 0;

export const useAlertStore = create<AlertStore>((set) => ({
  alerts: [],
  criticalModalOpen: false,
  currentCriticalAlert: null,

  addAlert: (alert) => {
    const id = `alert_${Date.now()}_${++_alertCounter}`;
    const entry: AlertEntry = { ...alert, id, acknowledged: false };
    const isCritical = alert.level === "CRITICAL";

    set((state) => ({
      alerts: [entry, ...state.alerts].slice(0, 500),
      criticalModalOpen: isCritical ? true : state.criticalModalOpen,
      currentCriticalAlert: isCritical ? entry : state.currentCriticalAlert,
    }));
  },

  dismissAlert: (id) =>
    set((state) => ({
      alerts: state.alerts.filter((a) => a.id !== id),
    })),

  acknowledgeCritical: () =>
    set((state) => ({
      criticalModalOpen: false,
      currentCriticalAlert: null,
      alerts: state.alerts.map((a) =>
        a.level === "CRITICAL" && !a.acknowledged ? { ...a, acknowledged: true } : a
      ),
    })),

  clearAll: () =>
    set({ alerts: [], criticalModalOpen: false, currentCriticalAlert: null }),
}));