import { useState } from "react";
import { useNavigate, useLocation } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { useAuthStore } from "../../stores/authStore";
import { api } from "../../api/client";
import { InsetInput } from "../../components/shared/InsetInput";
import { PasswordChangeModal } from "../../components/shared/PasswordChangeModal";

export function LoginPage() {
  const { t } = useTranslation("auth");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [showPasswordChange, setShowPasswordChange] = useState(false);
  const setTokens = useAuthStore((s) => s.setTokens);
  const navigate = useNavigate();
  const location = useLocation();
  const from = (location.state as any)?.from || "/";

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const res = await api.login(username, password);
      setTokens(res.access_token, res.refresh_token, res.must_change_password);
      if (res.role) useAuthStore.getState().setRole(res.role);
      if (res.must_change_password) {
        setShowPasswordChange(true);
      } else {
        navigate(from, { replace: true });
      }
    } catch (err: any) {
      setError(err.message || t("login.failed"));
    } finally {
      setLoading(false);
    }
  };

  const handlePasswordChanged = () => {
    setShowPasswordChange(false);
    navigate(from, { replace: true });
  };

  return (
    <div className="flex items-center justify-center h-screen bg-background text-on-surface">
      <div className="w-full max-w-sm flex flex-col gap-6">
        <div className="flex flex-col items-center gap-2">
          <span className="font-data-lg text-data-lg font-bold text-primary tracking-tighter">{t("login.title")}</span>
          <span className="font-data-sm text-data-sm text-on-surface-variant">{t("login.subtitle")}</span>
        </div>
        <form onSubmit={handleSubmit} className="flex flex-col gap-4 bg-surface-container border border-outline-variant p-6">
          <InsetInput label={t("login.username")} value={username} type="text" onChange={setUsername} />
          <InsetInput label={t("login.password")} value={password} type="password" onChange={setPassword} />
          {error && <span className="font-data-sm text-data-sm text-kill">{error}</span>}
          <button
            type="submit"
            disabled={loading}
            className="px-4 py-2 border border-primary text-primary font-data-sm text-data-sm hover:bg-primary hover:text-on-primary transition-colors disabled:opacity-50"
          >
            {loading ? t("login.submitting") : t("login.submit")}
          </button>
        </form>
      </div>
      <PasswordChangeModal
        open={showPasswordChange}
        onClose={handlePasswordChanged}
        forced={true}
      />
    </div>
  );
}
