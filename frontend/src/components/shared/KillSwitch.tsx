import { useState } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../../api/client";

export function KillSwitch() {
  const { t } = useTranslation("common");
  const [confirming, setConfirming] = useState(false);

  const handleClick = () => {
    if (!confirming) {
      setConfirming(true);
      setTimeout(() => setConfirming(false), 3000);
      return;
    }
    api.killSwitch().catch(() => {});
    setConfirming(false);
  };

  return (
    <button
      onClick={handleClick}
      className={`font-data-md text-data-md font-bold px-4 py-1.5 uppercase tracking-widest border transition-colors ${
        confirming
          ? "bg-kill text-white border-red-800 shadow-[inset_0_0_10px_rgba(0,0,0,0.5)]"
          : "bg-kill/80 text-white border-kill hover:bg-kill"
      }`}
    >
      {confirming ? t("kill_switch.confirm") : t("kill_switch.title")}
    </button>
  );
}
