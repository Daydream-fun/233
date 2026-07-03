import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useAuthStore } from "../../stores/authStore";
import { api } from "../../api/client";
import { InsetInput } from "./InsetInput";

interface Props {
  open: boolean;
  onClose: () => void;
  forced?: boolean;
}

export function PasswordChangeModal({ open, onClose, forced = false }: Props) {
  const { t } = useTranslation("auth");
  const [oldPassword, setOldPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  if (!open) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");

    if (newPassword.length < 8) {
      setError(t("password_change.min_length"));
      return;
    }
    if (newPassword === "admin") {
      setError(t("password_change.no_default"));
      return;
    }
    if (newPassword !== confirmPassword) {
      setError(t("password_change.mismatch"));
      return;
    }

    setLoading(true);
    try {
      await api.changePassword(oldPassword, newPassword);
      useAuthStore.getState().setTokens(
        useAuthStore.getState().accessToken!,
        useAuthStore.getState().refreshToken!,
        false
      );
      onClose();
    } catch (err: any) {
      setError(err.message || t("password_change.failed"));
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70">
      <div className="bg-surface-container border border-outline-variant w-full max-w-md p-6 flex flex-col gap-5">
        <div className="flex items-center justify-between border-b border-outline-variant pb-3">
          <h2 className="font-data-md text-data-md font-bold text-on-surface uppercase tracking-wider">
            {forced ? t("password_change.forced_title") : t("password_change.title")}
          </h2>
          {!forced && (
            <button onClick={onClose} className="text-on-surface-variant hover:text-on-surface">
              <span className="material-symbols-outlined text-[18px]">close</span>
            </button>
          )}
        </div>
        <form onSubmit={handleSubmit} className="flex flex-col gap-4">
          <InsetInput label={t("password_change.old_password")} value={oldPassword} type="password" onChange={setOldPassword} />
          <InsetInput label={t("password_change.new_password")} value={newPassword} type="password" onChange={setNewPassword} />
          <InsetInput label={t("password_change.confirm_password")} value={confirmPassword} type="password" onChange={setConfirmPassword} />
          {error && <span className="font-data-sm text-data-sm text-kill">{error}</span>}
          <button
            type="submit"
            disabled={loading}
            className="px-4 py-2 border border-primary text-primary font-data-sm text-data-sm hover:bg-primary hover:text-on-primary transition-colors disabled:opacity-50"
          >
            {loading ? t("password_change.submitting") : t("password_change.submit")}
          </button>
        </form>
      </div>
    </div>
  );
}
