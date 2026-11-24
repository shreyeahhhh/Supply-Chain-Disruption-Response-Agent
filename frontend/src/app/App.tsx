import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { Compass } from "lucide-react";
import { ApiError } from "@/api/client";
import { RequireCapability, RequireIdentity } from "@/auth/guards";
import { IdentityProvider } from "@/auth/IdentityProvider";
import { AppShell } from "@/components/layout/AppShell";
import { EmptyState, Panel, ToastProvider } from "@/components/ui";
import { IdentifyPage } from "@/features/identity/IdentifyPage";
import { StagePage } from "@/features/shared/StagePage";
import { SystemPage } from "@/features/system/SystemPage";
import { OverviewRoute } from "@/features/overview/OverviewRoute";
import { ApprovalsPage } from "@/features/approvals/ApprovalsPage";
import { CaseListPage } from "@/features/cases/CaseListPage";
import { NewDisruptionPage } from "@/features/cases/NewDisruptionPage";
import { EvidenceProvider } from "@/features/evidence/EvidenceProvider";
import { CaseWorkspacePage } from "@/features/workspace/CaseWorkspacePage";
import { KnowledgePage } from "@/features/knowledge/KnowledgePage";
import { AskPage } from "@/features/ask/AskPage";
import { ActivityPage } from "@/features/activity/ActivityPage";
import { NAV_ITEMS, type NavItem } from "./navigation";

export function makeQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: 15_000,
        refetchOnWindowFocus: false,
        // never retry client errors (401/403/404/409/422): they are answers, not glitches
        retry: (count, error) => !(error instanceof ApiError && error.status >= 400 && error.status < 500) && count < 2,
      },
    },
  });
}

/** Every navigation page is built (Stage 5 completes the set); StagePage remains for any future placeholder. */
const BUILT: Record<string, () => JSX.Element | null> = {
  system: SystemPage, overview: OverviewRoute, cases: CaseListPage, new: NewDisruptionPage, approvals: ApprovalsPage,
  knowledge: KnowledgePage, ask: AskPage, activity: ActivityPage,
};

function pageFor(item: NavItem) {
  const Built = BUILT[item.key];
  return (
    <RequireCapability capability={item.capability} pageLabel={item.label}>
      {Built ? <Built /> : <StagePage item={item} />}
    </RequireCapability>
  );
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/identify" element={<IdentifyPage />} />
      <Route element={<RequireIdentity><AppShell /></RequireIdentity>}>
        {NAV_ITEMS.map((item) => (
          <Route key={item.key} path={item.path} element={pageFor(item)} />
        ))}
        <Route path="/cases/:runId" element={
          <RequireCapability capability="cases:read" pageLabel="Case"><CaseWorkspacePage /></RequireCapability>} />
        <Route path="*" element={
          <Panel><EmptyState icon={<Compass size={20} />} title="Page not found">
            The page you requested does not exist.
          </EmptyState></Panel>} />
      </Route>
    </Routes>
  );
}

export function App({ queryClient = makeQueryClient() }: { queryClient?: QueryClient }) {
  return (
    <QueryClientProvider client={queryClient}>
      <ToastProvider>
        <BrowserRouter>
          <IdentityProvider>
            <EvidenceProvider>
              <AppRoutes />
            </EvidenceProvider>
          </IdentityProvider>
        </BrowserRouter>
      </ToastProvider>
    </QueryClientProvider>
  );
}
