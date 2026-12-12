import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { apiRequest } from "@/lib/apiClient";
import { useAuthStore } from "@/lib/authStore";
import { labelEnum } from "@/lib/labels";
import type { MemberItem, OrganizationDetailResponse, PaginatedAuditLogs } from "@/lib/types";
import { Alert, Card } from "@/components/ui";

export function DashboardPage() {
  const { t } = useTranslation();
  const orgId = useAuthStore((s) => s.activeOrganizationId);

  const orgQuery = useQuery({
    queryKey: ["org-current", orgId],
    queryFn: () => apiRequest<OrganizationDetailResponse>("/organizations/current"),
    enabled: Boolean(orgId),
  });

  const membersQuery = useQuery({
    queryKey: ["members", orgId],
    queryFn: () => apiRequest<MemberItem[]>("/members"),
    enabled: Boolean(orgId),
  });

  const canReadAudit = orgQuery.data?.permissions.includes("audit:read") ?? false;
  const auditQuery = useQuery({
    queryKey: ["audit-recent", orgId],
    queryFn: () => apiRequest<PaginatedAuditLogs>("/audit/logs?limit=5"),
    enabled: Boolean(orgId) && canReadAudit,
  });

  if (orgQuery.isLoading) {
    return <p className="text-sm text-slate-400">{t("common.loading")}</p>;
  }
  if (orgQuery.error) {
    return <Alert variant="error" message={(orgQuery.error as Error).message} />;
  }

  const org = orgQuery.data!.organization;
  const policy = orgQuery.data!.policy;
  const memberCount = membersQuery.data?.length ?? 0;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">{org.name}</h1>
        <p className="text-sm text-slate-400">{t("dashboard.subtitle")}</p>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Card>
          <div className="text-xs text-slate-400">{t("dashboard.plan")}</div>
          <div className="mt-1 text-xl font-bold text-white">
            {labelEnum(t, "plan", org.plan_tier)}
          </div>
          <div className="mt-1 text-xs text-slate-400">
            {t("dashboard.membersLimit", {
              members: org.usage_limits.max_members ?? "—",
              channels: org.usage_limits.max_channels ?? "—",
            })}
          </div>
        </Card>
        <Card>
          <div className="text-xs text-slate-400">{t("dashboard.activeMembers")}</div>
          <div className="mt-1 text-xl font-bold text-white">{memberCount}</div>
          <div className="mt-1 text-xs text-slate-400">
            {t("dashboard.yourRole")}: {labelEnum(t, "role", org.role)}
          </div>
        </Card>
        <Card>
          <div className="text-xs text-slate-400">{t("dashboard.autonomyMode")}</div>
          <div className="mt-1 text-lg font-bold text-indigo-300">
            {labelEnum(t, "autonomy", policy.autonomy_mode)}
          </div>
          <div className="mt-1 text-xs text-slate-400">
            {t("dashboard.tone")}: {policy.approved_tone.toLowerCase()}
          </div>
        </Card>
        <Card>
          <div className="text-xs text-slate-400">{t("dashboard.pricingGuardrails")}</div>
          <div className="mt-1 text-xl font-bold text-teal-300">
            {t("dashboard.maxDiscount", { pct: policy.max_discount_pct })}
          </div>
          <div className="mt-1 text-xs text-slate-400">
            {t("dashboard.minMarginApproval", {
              margin: policy.min_margin_pct,
              threshold: policy.require_human_approval_above_discount_pct,
            })}
          </div>
        </Card>
      </div>

      <Card>
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-base font-semibold text-white">{t("dashboard.recentActivity")}</h2>
        </div>
        {!canReadAudit ? (
          <p className="text-sm text-slate-400">{t("dashboard.auditRestricted")}</p>
        ) : auditQuery.isLoading ? (
          <p className="text-sm text-slate-400">{t("common.loading")}</p>
        ) : !auditQuery.data?.items.length ? (
          <p className="text-sm text-slate-400">{t("dashboard.noActivity")}</p>
        ) : (
          <div className="divide-y divide-slate-800">
            {auditQuery.data.items.map((ev) => (
              <div key={ev.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5 text-sm">
                <div>
                  <span className="font-medium text-indigo-300">
                    {labelEnum(t, "auditAction", ev.action)}
                  </span>
                  <span className="mx-2 text-slate-600">•</span>
                  <span className="text-slate-300">{ev.resource_type.replace(/_/g, " ")}</span>
                </div>
                <span className="text-xs text-slate-400">
                  {new Date(ev.created_at).toLocaleString()}
                </span>
              </div>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
}
