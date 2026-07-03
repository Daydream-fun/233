import { useState } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../../api/client";
import { InsetInput } from "./InsetInput";

interface Props {
  open: boolean;
  onClose: () => void;
  onVerified: () => void;
}

export function AddExchangeKeyModal({ open, onClose, onVerified }: Props) {
  const { t } = useTranslation("settings");
  const { t: tc } = useTranslation("common");
  const [apiKey, setApiKey] = useState("");
  const [secretKey, setSecretKey] = useState("");
  const [passphrase, setPassphrase] = useState("");
  const [sandbox, setSandbox] = useState(false);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  if (!open) return null;

  const handleVerify = async () => {
    setError("");
    if (!apiKey || !secretKey || !passphrase) {
      setError(t("api_keys.fill_all_fields"));
      return;
    }
    setLoading(true);
    try {
      const result = await api.verifyKeys({ api_key: apiKey, secret: secretKey, passphrase, sandbox });
      if (result.valid) {
        await api.updateConfig({
          exchange_api_keys: { exchange: "okx", api_key: apiKey, secret: secretKey, passphrase },
        } as any);
        onVerified();
        onClose();
      } else {
        setError(result.error || t("api_keys.verify_failed"));
      }
    } catch (err: any) {
      setError(err.message || t("api_keys.verify_failed_generic"));
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70">
      <div className="bg-surface-container border border-outline-variant w-full max-w-md p-6 flex flex-col gap-5">
        <div className="flex items-center justify-between border-b border-outline-variant pb-3">
          <h2 className="font-data-md text-data-md font-bold text-on-surface uppercase tracking-wider">{t("api_keys.modal_title")}</h2>
          <button onClick={onClose} className="text-on-surface-variant hover:text-on-surface">
            <span className="material-symbols-outlined text-[18px]">close</span>
          </button>
        </div>
        <div className="flex flex-col gap-4">
          <InsetInput label="API Key" value={apiKey} type="text" onChange={setApiKey} />
          <InsetInput label="Secret Key" value={secretKey} type="password" onChange={setSecretKey} />
          <InsetInput label="Passphrase" value={passphrase} type="password" onChange={setPassphrase} />
          <label className="flex items-center gap-3 cursor-pointer">
            <input
              type="checkbox"
              checked={sandbox}
              onChange={(e) => setSandbox(e.target.checked)}
              className="w-4 h-4 accent-primary-container"
            />
            <span className="font-data-sm text-data-sm text-on-surface">{t("api_keys.sandbox_mode")}</span>
          </label>
          {error && <span className="font-data-sm text-data-sm text-kill">{error}</span>}
          <button
            onClick={handleVerify}
            disabled={loading}
            className="px-4 py-2 border border-primary text-primary font-data-sm text-data-sm hover:bg-primary hover:text-on-primary transition-colors disabled:opacity-50"
          >
            {loading ? tc("verifying") : tc("verify")}
          </button>
        </div>
      </div>
    </div>
  );
}
