import { create } from "zustand";

interface AuthState {
  accessToken: string | null;
  refreshToken: string | null;
  mustChangePassword: boolean;
  role: string | null;
  setTokens: (access: string, refresh: string, mustChangePassword?: boolean) => void;
  setRole: (role: string) => void;
  clearTokens: () => void;
  isAuthenticated: () => boolean;
}

export const useAuthStore = create<AuthState>((set, get) => ({
  accessToken: null,
  refreshToken: null,
  mustChangePassword: false,
  role: null,
  setTokens: (access, refresh, mustChangePassword = false) =>
    set({ accessToken: access, refreshToken: refresh, mustChangePassword }),
  setRole: (role) => set({ role }),
  clearTokens: () =>
    set({ accessToken: null, refreshToken: null, mustChangePassword: false, role: null }),
  isAuthenticated: () => get().accessToken !== null,
}));
