import type { ReactNode } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useAuthStore } from "@/lib/authStore";
import { AppLayout } from "@/components/AppLayout";
import { AuthPage } from "@/features/auth/AuthPage";
import { PublicDemoPage } from "@/features/demo/PublicDemoPage";
import { DashboardPage } from "@/features/dashboard/DashboardPage";
import { InboxPage } from "@/features/inbox/InboxPage";
import { CustomersPage } from "@/features/customers/CustomersPage";
import { LeadsPage } from "@/features/leads/LeadsPage";
import { DealsPage } from "@/features/deals/DealsPage";
import { NegotiationWorkspacePage } from "@/features/negotiations/NegotiationWorkspacePage";
import { KnowledgeBasePage } from "@/features/knowledge/KnowledgeBasePage";
import { ApprovalsPage } from "@/features/approvals/ApprovalsPage";
import { ChannelsPage } from "@/features/channels/ChannelsPage";
import { AnalyticsPage } from "@/features/analytics/AnalyticsPage";
import { TeamPage } from "@/features/team/TeamPage";
import { PolicySettingsPage } from "@/features/settings/PolicySettingsPage";
import { AuditLogsPage } from "@/features/audit/AuditLogsPage";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: { retry: 1, staleTime: 10_000 },
  },
});

function ProtectedRoute({ children }: { children: ReactNode }) {
  const token = useAuthStore((s) => s.accessToken);
  if (!token) return <Navigate to="/auth" replace />;
  return <AppLayout>{children}</AppLayout>;
}

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <Routes>
          <Route path="/auth" element={<AuthPage />} />
          <Route path="/demo" element={<PublicDemoPage />} />
          <Route path="/" element={<ProtectedRoute><DashboardPage /></ProtectedRoute>} />
          <Route path="/inbox" element={<ProtectedRoute><InboxPage /></ProtectedRoute>} />
          <Route path="/customers" element={<ProtectedRoute><CustomersPage /></ProtectedRoute>} />
          <Route path="/leads" element={<ProtectedRoute><LeadsPage /></ProtectedRoute>} />
          <Route path="/deals" element={<ProtectedRoute><DealsPage /></ProtectedRoute>} />
          <Route path="/negotiations/:sessionId" element={<ProtectedRoute><NegotiationWorkspacePage /></ProtectedRoute>} />
          <Route path="/approvals" element={<ProtectedRoute><ApprovalsPage /></ProtectedRoute>} />
          <Route path="/knowledge" element={<ProtectedRoute><KnowledgeBasePage /></ProtectedRoute>} />
          <Route path="/channels" element={<ProtectedRoute><ChannelsPage /></ProtectedRoute>} />
          <Route path="/analytics" element={<ProtectedRoute><AnalyticsPage /></ProtectedRoute>} />
          <Route path="/team" element={<ProtectedRoute><TeamPage /></ProtectedRoute>} />
          <Route path="/settings" element={<ProtectedRoute><PolicySettingsPage /></ProtectedRoute>} />
          <Route path="/audit" element={<ProtectedRoute><AuditLogsPage /></ProtectedRoute>} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  );
}

export default App;
