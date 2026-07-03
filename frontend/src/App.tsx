import { BrowserRouter, Routes, Route } from "react-router-dom";
import { AppShell } from "./components/layout/AppShell";
import { HudDashboard } from "./pages/hud/HudDashboard";
import { CommandCenter } from "./pages/command-center/CommandCenter";
import { ActivityLog } from "./pages/activity-log/ActivityLog";
import { SystemSettings } from "./pages/system-settings/SystemSettings";
import { PricingPage } from "./pages/pricing/PricingPage";
import { LoginPage } from "./pages/login/LoginPage";
import { AlertCenterPage } from "./pages/alerts/AlertCenterPage";
import { OnboardingPage } from "./pages/onboarding/OnboardingPage";
import { AuditLogPage } from "./pages/audit/AuditLogPage";
import { AuthGuard } from "./components/shared/AuthGuard";
import { ErrorBoundary } from "./components/shared/ErrorBoundary";
import { CriticalAlertModal } from "./components/shared/CriticalAlertModal";

export default function App() {
  return (
    <ErrorBoundary>
      <BrowserRouter>
        <AuthGuard>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route path="/onboarding" element={<OnboardingPage />} />
            <Route element={<AppShell />}>
              <Route path="/" element={<HudDashboard />} />
              <Route path="/command" element={<CommandCenter />} />
              <Route path="/pricing" element={<PricingPage />} />
              <Route path="/logs" element={<ActivityLog />} />
              <Route path="/settings" element={<SystemSettings />} />
              <Route path="/alerts" element={<AlertCenterPage />} />
              <Route path="/audit" element={<AuditLogPage />} />
            </Route>
          </Routes>
          <CriticalAlertModal />
        </AuthGuard>
      </BrowserRouter>
    </ErrorBoundary>
  );
}
