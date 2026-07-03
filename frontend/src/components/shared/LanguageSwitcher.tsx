import { useI18nStore } from "../../stores/i18nStore";

export function LanguageSwitcher({ className }: { className?: string }) {
  const language = useI18nStore((s) => s.language);
  const setLanguage = useI18nStore((s) => s.setLanguage);

  return (
    <div className={`flex items-center gap-1 ${className ?? ""}`}>
      <button
        onClick={() => setLanguage("zh-CN")}
        className={`font-data-sm text-data-sm px-2 py-0.5 transition-colors ${
          language === "zh-CN"
            ? "text-primary border-b border-primary"
            : "text-on-surface-variant hover:text-on-surface"
        }`}
      >
        中文
      </button>
      <span className="text-outline-variant">|</span>
      <button
        onClick={() => setLanguage("en-US")}
        className={`font-data-sm text-data-sm px-2 py-0.5 transition-colors ${
          language === "en-US"
            ? "text-primary border-b border-primary"
            : "text-on-surface-variant hover:text-on-surface"
        }`}
      >
        EN
      </button>
    </div>
  );
}