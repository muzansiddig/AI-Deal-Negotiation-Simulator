import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { apiRequest } from "@/lib/apiClient";
import { useAuthStore } from "@/lib/authStore";
import { labelEnum } from "@/lib/labels";
import type { PaginatedAuditLogs } from "@/lib/types";
import { Alert, Badge, Button, Card, Input } from "@/components/ui";

export function AuditLogsPage() {
  const { t } = useTranslation();
  const orgId = useAuthStore((s) => s.activeOrganizationId);
  const [actionFilter, setActionFilter] = useState("");
  const [offset, setOffset] = useState(0);
  const limit = 20;

  const query = useQuery({
    queryKey: ["audit-logs", orgId, actionFilter, offset],
    queryFn: () => {
      const params = new URLSearchParams({ limit: String(limit), offset: String(offset) });
      if (actionFilter.trim()) params.set("action", actionFilter.trim());
      return apiRequest<PaginatedAuditLogs>(`/audit/logs?${params.toString()}`);
    },
    enabled: Boolean(orgId),
  });

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white">{t("audit.title")}</h1>
          <p className="text-sm text-slate-400">{t("audit.subtitle")}</p>
        </div>
        <div className="w-72">
          <Input
            placeholder={t("audit.filterPlaceholder")}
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
              <th className="px-4 py-3">{t("audit.timestamp")}</th>
              <th className="px-4 py-3">{t("audit.action")}</th>
              <th className="px-4 py-3">{t("audit.resource")}</th>
              <th className="px-4 py-3">{t("audit.details")}</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800">
            {query.isLoading ? (
              <tr>
                <td colSpan={4} className="px-4 py-6 text-center text-slate-400">
                  {t("common.loading")}
                </td>
              </tr>
            ) : !query.data?.items.length ? (
              <tr>
                <td colSpan={4} className="px-4 py-6 text-center text-slate-400">
                  {t("audit.empty")}
                </td>
              </tr>
            ) : (
              query.data.items.map((row) => {
                const summaryPairs = Object.entries(row.metadata || {})
                  .filter(([, v]) => v !== null && v !== "" && typeof v !== "object")
                  .slice(0, 3)
                  .map(([k, v]) => `${k.replace(/_/g, " ")}: ${String(v)}`)
                  .join(" • ");
                return (
                  <tr key={row.id} className="hover:bg-slate-800/30">
                    <td className="whitespace-nowrap px-4 py-3 text-xs text-slate-400">
                      {new Date(row.created_at).toLocaleString()}
                    </td>
                    <td className="px-4 py-3">
                      <Badge variant="info">{labelEnum(t, "auditAction", row.action)}</Badge>
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-300">
                      {row.resource_type.replace(/_/g, " ")}
                    </td>
                    <td className="max-w-xs truncate px-4 py-3 text-xs text-slate-400">
                      {summaryPairs || "—"}
                    </td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </Card>

      {query.data && (
        <div className="flex items-center justify-between text-xs text-slate-400">
          <span>{query.data.total}</span>
          <div className="flex gap-2">
            <Button
              size="sm"
              variant="ghost"
              disabled={offset === 0}
              onClick={() => setOffset((o) => Math.max(0, o - limit))}
            >
              {t("common.previous")}
            </Button>
            <Button
              size="sm"
              variant="ghost"
              disabled={offset + limit >= query.data.total}
              onClick={() => setOffset((o) => o + limit)}
            >
              {t("common.next")}
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
