import { create } from "zustand";
import i18n from "../i18n";

type Language = "zh-CN" | "en-US";

interface I18nState {
  language: Language;
  setLanguage: (lng: Language) => void;
}

export const useI18nStore = create<I18nState>((set) => ({
  language: (i18n.language as Language) || "zh-CN",
  setLanguage: (lng: Language) => {
    i18n.changeLanguage(lng);
    set({ language: lng });
  },
}));