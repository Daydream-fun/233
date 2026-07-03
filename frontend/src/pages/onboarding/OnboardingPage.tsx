import { useState, useEffect } from "react";
import { useNavigate } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { api } from "../../api/client";

export function OnboardingPage() {
  const { t } = useTranslation("auth");
  const { t: tc } = useTranslation("common");
  const [step, setStep] = useState(0);
  const [apiKey, setApiKey] = useState("");
  const [secret, setSecret] = useState("");
  const [passphrase, setPassphrase] = useState("");
  const [sandbox, setSandbox] = useState(false);
  const [verifying, setVerifying] = useState(false);
  const [verifyError, setVerifyError] = useState("");
  const [verifySuccess, setVerifySuccess] = useState(false);
  const [starting, setStarting] = useState(false);
  const navigate = useNavigate();

  const STEPS = [
    {
      title: t("onboarding.welcome_title"),
      description: t("onboarding.welcome_desc"),
      icon: "rocket_launch",
    },
    {
      title: t("onboarding.api_config_title"),
      description: t("onboarding.api_config_desc"),
      icon: "key",
    },
    {
      title: t("onboarding.system_check_title"),
      description: t("onboarding.system_check_desc"),
      icon: "check_circle",
    },
  ];

  const handleVerify = async () => {
    setVerifying(true);
    setVerifyError("");
    try {
      const res = await api.verifyKeys({ api_key: apiKey, secret, passphrase, sandbox });
      if (res.valid) {
        setVerifySuccess(true);
        await api.updateConfig({
          exchange_api_keys: { exchange: "okx", api_key: apiKey, secret, passphrase },
        } as any);
      } else {
        setVerifyError(res.error || t("onboarding.verify_failed"));
      }
    } catch (err: any) {
      setVerifyError(err.message || t("onboarding.verify_failed"));
    } finally {
      setVerifying(false);
    }
  };

  const handleNext = async () => {
    if (step < STEPS.length - 1) {
      setStep(step + 1);
    } else {
      setStarting(true);
      try {
        await api.startSystem();
      } catch {}
      navigate("/", { replace: true });
    }
  };

  const handleSkip = () => {
    navigate("/", { replace: true });
  };

  return (
    <div className="flex items-center justify-center h-screen bg-background text-on-surface">
      <div className="w-full max-w-lg flex flex-col gap-6">
        <div className="flex items-center gap-3 justify-center">
          {STEPS.map((_, i) => (
            <div
              key={i}
              className={`h-1 flex-1 ${
                i <= step ? "bg-primary" : "bg-outline-variant"
              }`}
            />
          ))}
        </div>

        <div className="bg-surface-container border border-outline-variant p-6 flex flex-col gap-4">
          <div className="flex items-center gap-3">
            <span className="material-symbols-outlined text-primary text-[24px]">
              {STEPS[step].icon}
            </span>
            <span className="font-data-lg text-data-lg font-bold text-primary">
              {STEPS[step].title}
            </span>
          </div>
          <span className="font-body-md text-body-md text-on-surface-variant">
            {STEPS[step].description}
          </span>

          {step === 1 && (
            <div className="flex flex-col gap-3 mt-2">
              <input
                type="text"
                placeholder={t("onboarding.api_key_placeholder")}
                value={apiKey}
                onChange={(e) => setApiKey(e.target.value)}
                className="bg-surface-container-low border border-outline-variant px-3 py-2 font-data-sm text-data-sm text-on-surface placeholder:text-on-surface-variant"
              />
              <input
                type="password"
                placeholder={t("onboarding.secret_key_placeholder")}
                value={secret}
                onChange={(e) => setSecret(e.target.value)}
                className="bg-surface-container-low border border-outline-variant px-3 py-2 font-data-sm text-data-sm text-on-surface placeholder:text-on-surface-variant"
              />
              <input
                type="password"
                placeholder={t("onboarding.passphrase_placeholder")}
                value={passphrase}
                onChange={(e) => setPassphrase(e.target.value)}
                className="bg-surface-container-low border border-outline-variant px-3 py-2 font-data-sm text-data-sm text-on-surface placeholder:text-on-surface-variant"
              />
              <label className="flex items-center gap-2 font-data-sm text-data-sm text-on-surface-variant">
                <input
                  type="checkbox"
                  checked={sandbox}
                  onChange={(e) => setSandbox(e.target.checked)}
                  className="accent-primary"
                />
                {t("onboarding.sandbox_mode")}
              </label>
              <button
                onClick={handleVerify}
                disabled={verifying || !apiKey || !secret || !passphrase}
                className="px-4 py-2 border border-primary text-primary font-data-sm text-data-sm hover:bg-primary hover:text-on-primary transition-colors disabled:opacity-50"
              >
                {verifying ? t("onboarding.verifying") : t("onboarding.verify")}
              </button>
              {verifyError && (
                <span className="font-data-sm text-data-sm text-kill">{verifyError}</span>
              )}
              {verifySuccess && (
                <span className="font-data-sm text-data-sm text-secondary">{t("onboarding.verify_success")}</span>
              )}
            </div>
          )}

          {step === 2 && (
            <div className="flex flex-col gap-2 mt-2">
              <StartupCheckDisplay />
            </div>
          )}

          <div className="flex justify-between mt-4">
            <button
              onClick={handleSkip}
              className="px-4 py-2 border border-outline-variant text-on-surface-variant font-data-sm text-data-sm hover:bg-surface-container-high"
            >
              {tc("skip")}
            </button>
            <button
              onClick={handleNext}
              disabled={starting}
              className="px-4 py-2 bg-primary text-on-primary font-data-sm text-data-sm hover:bg-primary/80 disabled:opacity-50"
            >
              {starting ? tc("starting") : step === STEPS.length - 1 ? tc("start") : tc("next")}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

function StartupCheckDisplay() {
  const { t } = useTranslation("auth");
  const [status, setStatus] = useState<any>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api.getStatus().then((s) => {
      setStatus(s);
      setLoading(false);
    }).catch(() => setLoading(false));
  }, []);

  if (loading) {
    return <span className="font-data-sm text-data-sm text-on-surface-variant">{t("onboarding.checking_system")}</span>;
  }

  if (!status) {
    return <span className="font-data-sm text-data-sm text-kill">{t("onboarding.system_check_failed")}</span>;
  }

  return (
    <div className="flex flex-col gap-1">
      <span className="font-data-sm text-data-sm text-secondary">
        {t("onboarding.kernel")}: {status.kernel_status}
      </span>
      <span className="font-data-sm text-data-sm text-on-surface-variant">
        {t("onboarding.memory")}: {status.memory_usage}
      </span>
    </div>
  );
}
