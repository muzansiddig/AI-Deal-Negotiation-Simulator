import type { ReactNode } from "react";
import { NavLink, useNavigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  BarChart3,
  BookOpen,
  Briefcase,
  Building2,
  CheckSquare,
  Contact2,
  FileSearch,
  Inbox,
  LayoutDashboard,
  LogOut,
  Plug,
  ShieldCheck,
  Target,
  Users,
} from "lucide-react";
import { apiRequest } from "@/lib/apiClient";
import { useAuthStore } from "@/lib/authStore";
import type { OrganizationDetailResponse } from "@/lib/types";
import { Badge, Button, Select } from "./ui";

export function AppLayout({ children }: { children: ReactNode }) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { user, organizations, activeOrganizationId, setActiveOrganizationId, clearSession } =
    useAuthStore();

  const { data: orgDetail } = useQuery({
    queryKey: ["org-current", activeOrganizationId],
    queryFn: () => apiRequest<OrganizationDetailResponse>("/organizations/current"),
    enabled: Boolean(activeOrganizationId),
  });

  const permissions = new Set(orgDetail?.permissions || []);

  const handleOrgSwitch = (nextOrgId: string) => {
    setActiveOrganizationId(nextOrgId);
    queryClient.invalidateQueries();
  };

  const handleSignOut = () => {
    clearSession();
    queryClient.clear();
    navigate("/auth");
  };

  const navItems = [
    { to: "/", label: "Overview", icon: LayoutDashboard, visible: true },
    { to: "/inbox", label: "Unified Inbox", icon: Inbox, visible: permissions.has("conversation:read") },
    { to: "/customers", label: "Customers (CRM)", icon: Contact2, visible: permissions.has("conversation:read") },
    { to: "/leads", label: "Leads Pipeline", icon: Target, visible: permissions.has("deal:read") },
    { to: "/deals", label: "Deals & Negotiations", icon: Briefcase, visible: permissions.has("deal:read") },
    { to: "/approvals", label: "Approval Center", icon: CheckSquare, visible: permissions.has("conversation:read") },
    { to: "/knowledge", label: "Knowledge Base", icon: BookOpen, visible: permissions.has("conversation:read") },
    { to: "/channels", label: "Social Channels", icon: Plug, visible: permissions.has("org:read") },
    { to: "/analytics", label: "Analytics & Telemetry", icon: BarChart3, visible: permissions.has("org:read") },
    { to: "/team", label: "Team & Invitations", icon: Users, visible: permissions.has("member:read") },
    { to: "/settings", label: "Organization & Policies", icon: ShieldCheck, visible: permissions.has("policy:read") },
    { to: "/audit", label: "Security & Audit Logs", icon: FileSearch, visible: permissions.has("audit:read") },
  ].filter((item) => item.visible);

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 md:grid md:grid-cols-[260px_1fr]">
      <aside className="flex flex-col border-b border-slate-800 bg-slate-900/70 p-4 md:border-b-0 md:border-r">
        <div className="mb-6 flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-500 to-teal-500 text-white shadow">
            <Building2 className="h-5 w-5" />
          </div>
          <div>
            <div className="text-sm font-bold tracking-tight">NexaNegotiation</div>
            <div className="text-xs text-slate-400">Multi-Tenant SaaS</div>
          </div>
        </div>

        <div className="mb-5">
          <label className="mb-1.5 block text-xs font-medium text-slate-400">
            Active Organization
          </label>
          <Select
            value={activeOrganizationId || ""}
            onChange={(e) => handleOrgSwitch(e.target.value)}
          >
            {organizations.map((org) => (
              <option key={org.id} value={org.id}>
                {org.name} ({org.role})
              </option>
            ))}
          </Select>
          {orgDetail && (
            <div className="mt-2 flex flex-wrap gap-1.5">
              <Badge variant="info">{orgDetail.organization.role}</Badge>
              <Badge>{orgDetail.organization.plan_tier}</Badge>
            </div>
          )}
        </div>

        <nav className="flex flex-1 flex-col gap-1">
          {navItems.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.to === "/"}
                className={({ isActive }) =>
                  `flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition ${
                    isActive
                      ? "bg-indigo-600/20 text-indigo-300 border border-indigo-500/40"
                      : "text-slate-300 hover:bg-slate-800/70 border border-transparent"
                  }`
                }
              >
                <Icon className="h-4 w-4" />
                {item.label}
              </NavLink>
            );
          })}
        </nav>

        <div className="mt-6 border-t border-slate-800 pt-4">
          <div className="mb-2 truncate text-xs font-medium text-slate-200">{user?.full_name}</div>
          <div className="mb-3 truncate text-xs text-slate-400">{user?.email}</div>
          <Button variant="ghost" size="sm" className="w-full" onClick={handleSignOut}>
            <LogOut className="h-3.5 w-3.5" />
            Sign Out
          </Button>
        </div>
      </aside>

      <main className="p-6 md:p-8">{children}</main>
    </div>
  );
}
