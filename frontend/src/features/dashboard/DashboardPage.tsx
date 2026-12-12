import { useQuery } from "@tanstack/react-query";
import { apiRequest } from "@/lib/apiClient";
import { useAuthStore } from "@/lib/authStore";
import type { MemberItem, OrganizationDetailResponse, PaginatedAuditLogs } from "@/lib/types";
import { Alert, Badge, Card } from "@/components/ui";

export function DashboardPage() {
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
    return <p className="text-sm text-slate-400">Loading tenant workspace...</p>;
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
        <p className="text-sm text-slate-400">
          Milestone 1 Multi-Tenant Workspace — Live PostgreSQL + RLS Persisted State
        </p>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Card>
          <div className="text-xs text-slate-400">Subscription Plan</div>
          <div className="mt-1 text-xl font-bold text-white">{org.plan_tier}</div>
          <div className="mt-1 text-xs text-slate-400">
            Limit: {org.usage_limits.max_members ?? "—"} members / {org.usage_limits.max_channels ?? "—"} channels
          </div>
        </Card>
        <Card>
          <div className="text-xs text-slate-400">Active Members</div>
          <div className="mt-1 text-xl font-bold text-white">{memberCount}</div>
          <div className="mt-1 text-xs text-slate-400">Your Role: {org.role}</div>
        </Card>
        <Card>
          <div className="text-xs text-slate-400">AI Autonomy Mode</div>
          <div className="mt-1 text-lg font-bold text-indigo-300">{policy.autonomy_mode}</div>
          <div className="mt-1 text-xs text-slate-400">Tone: {policy.approved_tone}</div>
        </Card>
        <Card>
          <div className="text-xs text-slate-400">Pricing Guardrails</div>
          <div className="mt-1 text-xl font-bold text-teal-300">
            Max {policy.max_discount_pct}% Disc.
          </div>
          <div className="mt-1 text-xs text-slate-400">
            Min Margin: {policy.min_margin_pct}% | Approval &gt; {policy.require_human_approval_above_discount_pct}%
          </div>
        </Card>
      </div>

      <Card>
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-base font-semibold text-white">Recent Persisted Audit Events</h2>
          <Badge variant="info">Tenant-Scoped RLS</Badge>
        </div>
        {!canReadAudit ? (
          <p className="text-sm text-slate-400">
            Audit logs require Manager, Admin, or Owner permissions.
          </p>
        ) : auditQuery.isLoading ? (
          <p className="text-sm text-slate-400">Loading audit trail...</p>
        ) : !auditQuery.data?.items.length ? (
          <p className="text-sm text-slate-400">No audit events recorded yet.</p>
        ) : (
          <div className="divide-y divide-slate-800">
            {auditQuery.data.items.map((ev) => (
              <div key={ev.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5 text-sm">
                <div>
                  <span className="font-medium text-indigo-300">{ev.action}</span>
                  <span className="mx-2 text-slate-600">•</span>
                  <span className="text-slate-300">{ev.resource_type}</span>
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
