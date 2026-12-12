import type { ReactNode } from "react";
import { NavLink, useNavigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import {
  BarChart3,
  BookOpen,
  Briefcase,
  Building2,
  CheckSquare,
  Contact2,
  FileSearch,
  Globe,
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
import { setAppLanguage, type SupportedLanguage } from "@/i18n";
import { labelEnum } from "@/lib/labels";
import { Badge, Button, Select } from "./ui";

export function AppLayout({ children }: { children: ReactNode }) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { t, i18n } = useTranslation();
  const currentLang: SupportedLanguage = i18n.language === "ar" ? "ar" : "en";
  const { user, organizations, activeOrganizationId, refreshToken, setActiveOrganizationId, clearSession } =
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

  const handleSignOut = async () => {
    if (refreshToken) {
      try {
        await apiRequest("/auth/logout", {
          method: "POST",
          body: JSON.stringify({ refresh_token: refreshToken }),
        });
      } catch {
        // Always proceed with local sign-out even if network/token already expired
      }
    }
    clearSession();
    queryClient.clear();
    navigate("/auth");
  };

  const toggleLanguage = () => {
    setAppLanguage(currentLang === "ar" ? "en" : "ar");
  };

  const navItems = [
    { to: "/", label: t("nav.overview"), icon: LayoutDashboard, visible: true },
    { to: "/inbox", label: t("nav.inbox"), icon: Inbox, visible: permissions.has("conversation:read") },
    { to: "/customers", label: t("nav.customers"), icon: Contact2, visible: permissions.has("conversation:read") },
    { to: "/leads", label: t("nav.leads"), icon: Target, visible: permissions.has("deal:read") },
    { to: "/deals", label: t("nav.deals"), icon: Briefcase, visible: permissions.has("deal:read") },
    { to: "/approvals", label: t("nav.approvals"), icon: CheckSquare, visible: permissions.has("conversation:read") },
    { to: "/knowledge", label: t("nav.knowledge"), icon: BookOpen, visible: permissions.has("conversation:read") },
    { to: "/channels", label: t("nav.channels"), icon: Plug, visible: permissions.has("org:read") },
    { to: "/analytics", label: t("nav.analytics"), icon: BarChart3, visible: permissions.has("org:read") },
    { to: "/team", label: t("nav.team"), icon: Users, visible: permissions.has("member:read") },
    { to: "/settings", label: t("nav.settings"), icon: ShieldCheck, visible: permissions.has("policy:read") },
    { to: "/audit", label: t("nav.audit"), icon: FileSearch, visible: permissions.has("audit:read") },
  ].filter((item) => item.visible);

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 md:grid md:grid-cols-[260px_1fr]">
      <aside className="flex flex-col border-b border-slate-800 bg-slate-900/70 p-4 md:border-b-0 md:border-e">
        <div className="mb-5 flex items-center justify-between gap-2">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-500 to-teal-500 text-white shadow">
              <Building2 className="h-5 w-5" aria-hidden="true" />
            </div>
            <div>
              <div className="text-sm font-bold tracking-tight">{t("brand.name")}</div>
              <div className="text-xs text-slate-400">{t("brand.subtitle")}</div>
            </div>
          </div>
        </div>

        <div className="mb-4">
          <Button
            type="button"
            variant="ghost"
            size="sm"
            className="w-full justify-between"
            onClick={toggleLanguage}
            aria-label={t("nav.language")}
            data-testid="language-switcher"
          >
            <span className="inline-flex items-center gap-1.5">
              <Globe className="h-3.5 w-3.5" aria-hidden="true" />
              {t("nav.language")}
            </span>
            <span className="font-semibold text-indigo-300">
              {currentLang === "ar" ? t("nav.switchToEn") : t("nav.switchToAr")}
            </span>
          </Button>
        </div>

        <div className="mb-5">
          <label
            htmlFor="active-org-select"
            className="mb-1.5 block text-xs font-medium text-slate-400"
          >
            {t("nav.activeOrg")}
          </label>
          <Select
            id="active-org-select"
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
              <Badge variant="info">{labelEnum(t, "role", orgDetail.organization.role)}</Badge>
              <Badge>{labelEnum(t, "plan", orgDetail.organization.plan_tier)}</Badge>
            </div>
          )}
        </div>

        <nav aria-label="Primary" className="flex flex-1 flex-col gap-1">
          {navItems.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.to === "/"}
                className={({ isActive }) =>
                  `flex items-center gap-2.5 rounded-lg px-3 py-2 text-start text-sm font-medium transition ${
                    isActive
                      ? "bg-indigo-600/20 text-indigo-300 border border-indigo-500/40"
                      : "text-slate-300 hover:bg-slate-800/70 border border-transparent"
                  }`
                }
              >
                <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                {item.label}
              </NavLink>
            );
          })}
        </nav>

        <div className="mt-6 border-t border-slate-800 pt-4">
          <div className="mb-2 truncate text-xs font-medium text-slate-200">{user?.full_name}</div>
          <div className="mb-3 truncate text-xs text-slate-400">{user?.email}</div>
          <Button variant="ghost" size="sm" className="w-full" onClick={handleSignOut}>
            <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
            {t("nav.signOut")}
          </Button>
        </div>
      </aside>

      <main className="min-w-0 p-6 md:p-8">{children}</main>
    </div>
  );
}
