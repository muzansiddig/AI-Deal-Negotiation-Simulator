import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { apiRequest } from "@/lib/apiClient";
import { useAuthStore } from "@/lib/authStore";
import type { PaginatedAuditLogs } from "@/lib/types";
import { Alert, Badge, Button, Card, Input } from "@/components/ui";

export function AuditLogsPage() {
  const orgId = useAuthStore((s) => s.activeOrganizationId);
  const [actionFilter, setActionFilter] = useState("");
  const [offset, setOffset] = useState(0);
  const limit = 25;

  const query = useQuery({
    queryKey: ["audit-logs", orgId, actionFilter, offset],
    queryFn: () => {
      const qs = new URLSearchParams({ limit: String(limit), offset: String(offset) });
      if (actionFilter.trim()) qs.set("action", actionFilter.trim());
      return apiRequest<PaginatedAuditLogs>(`/audit/logs?${qs.toString()}`);
    },
    enabled: Boolean(orgId),
  });

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-white">Security &amp; Audit Logs</h1>
          <p className="text-sm text-slate-400">
            Append-only tenant-isolated history of administrative and security events.
          </p>
        </div>
        <div className="w-64">
          <Input
            placeholder="Filter by exact action (e.g. policy.updated)"
            value={actionFilter}
            onChange={(e) => {
              setActionFilter(e.target.value);
              setOffset(0);
            }}
          />
        </div>
      </div>

      {query.error && <Alert variant="error" message={(query.error as Error).message} />}

      <Card className="overflow-x-auto p-0">
        <table className="w-full text-start text-sm">
          <thead className="border-b border-slate-800 bg-slate-900 text-xs text-slate-400">
            <tr>
              <th className="px-4 py-3">Timestamp</th>
              <th className="px-4 py-3">Action</th>
              <th className="px-4 py-3">Resource</th>
              <th className="px-4 py-3">Request ID</th>
              <th className="px-4 py-3">Metadata</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800">
            {query.isLoading ? (
              <tr>
                <td colSpan={5} className="px-4 py-6 text-center text-slate-400">
                  Loading audit logs...
                </td>
              </tr>
            ) : !query.data?.items.length ? (
              <tr>
                <td colSpan={5} className="px-4 py-6 text-center text-slate-400">
                  No audit events match your filter.
                </td>
              </tr>
            ) : (
              query.data.items.map((row) => (
                <tr key={row.id} className="hover:bg-slate-800/30">
                  <td className="whitespace-nowrap px-4 py-3 text-xs text-slate-400">
                    {new Date(row.created_at).toLocaleString()}
                  </td>
                  <td className="px-4 py-3">
                    <Badge variant="info">{row.action}</Badge>
                  </td>
                  <td className="px-4 py-3 text-xs text-slate-300">{row.resource_type}</td>
                  <td className="px-4 py-3 font-mono text-xs text-slate-400">
                    {row.request_id || "—"}
                  </td>
                  <td className="max-w-xs truncate px-4 py-3 font-mono text-xs text-slate-400">
                    {JSON.stringify(row.metadata)}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </Card>

      {query.data && (
        <div className="flex items-center justify-between text-xs text-slate-400">
          <span>Total events: {query.data.total}</span>
          <div className="flex gap-2">
            <Button
              size="sm"
              variant="ghost"
              disabled={offset === 0}
              onClick={() => setOffset((o) => Math.max(0, o - limit))}
            >
              Previous
            </Button>
            <Button
              size="sm"
              variant="ghost"
              disabled={offset + limit >= query.data.total}
              onClick={() => setOffset((o) => o + limit)}
            >
              Next
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
