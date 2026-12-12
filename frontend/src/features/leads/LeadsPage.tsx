import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { apiRequest } from "@/lib/apiClient";
import { useAuthStore } from "@/lib/authStore";
import { labelEnum } from "@/lib/labels";
import type { LeadStatus, PaginatedCustomers, PaginatedLeads } from "@/lib/types";
import { Alert, Badge, Button, Card, Input, Select } from "@/components/ui";

const LEAD_STATUSES: LeadStatus[] = [
  "NEW",
  "CONTACTED",
  "QUALIFIED",
  "UNQUALIFIED",
  "PROPOSAL",
  "NEGOTIATION",
  "WON",
  "LOST",
];

export function LeadsPage() {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const orgId = useAuthStore((s) => s.activeOrganizationId);
  const [customerId, setCustomerId] = useState("");
  const [estimatedValue, setEstimatedValue] = useState("25000");
  const [timelineDays, setTimelineDays] = useState("30");
  const [budget, setBudget] = useState(true);
  const [dm, setDm] = useState(true);
  const [need, setNeed] = useState(true);
  const [feedback, setFeedback] = useState<{ type: "error" | "success"; text: string } | null>(null);

  const leadsQuery = useQuery({
    queryKey: ["leads", orgId],
    queryFn: () => apiRequest<PaginatedLeads>("/leads"),
    enabled: Boolean(orgId),
  });
  const customersQuery = useQuery({
    queryKey: ["customers-for-leads", orgId],
    queryFn: () => apiRequest<PaginatedCustomers>("/customers?limit=100"),
    enabled: Boolean(orgId),
  });

  const createMutation = useMutation({
    mutationFn: () =>
      apiRequest("/leads", {
        method: "POST",
        body: JSON.stringify({
          customer_id: customerId,
          estimated_value: Number(estimatedValue) || 0,
          timeline_days: Number(timelineDays) || undefined,
          has_confirmed_budget: budget,
          is_decision_maker: dm,
          has_clear_need: need,
        }),
      }),
    onSuccess: () => {
      setFeedback({ type: "success", text: t("leads.createdSuccess") });
      queryClient.invalidateQueries({ queryKey: ["leads"] });
    },
    onError: (err) => setFeedback({ type: "error", text: (err as Error).message }),
  });

  const statusMutation = useMutation({
    mutationFn: ({ id, status }: { id: string; status: LeadStatus }) =>
      apiRequest(`/leads/${id}`, {
        method: "PATCH",
        body: JSON.stringify({ status }),
      }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["leads"] }),
    onError: (err) => setFeedback({ type: "error", text: (err as Error).message }),
  });

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">{t("leads.title")}</h1>
        <p className="text-sm text-slate-400">{t("leads.subtitle")}</p>
      </div>

      {feedback && <Alert variant={feedback.type} message={feedback.text} />}

      <Card className="space-y-3">
        <h2 className="text-sm font-semibold text-white">{t("leads.createTitle")}</h2>
        <div className="grid gap-3 sm:grid-cols-3">
          <Select
            aria-label="Lead customer"
            value={customerId}
            onChange={(e) => setCustomerId(e.target.value)}
          >
            <option value="">Select Contact...</option>
            {(customersQuery.data?.items || []).map((c) => (
              <option key={c.id} value={c.id}>
                {c.display_name}
              </option>
            ))}
          </Select>
          <Input
            type="number"
            placeholder="Estimated Value (USD)"
            value={estimatedValue}
            onChange={(e) => setEstimatedValue(e.target.value)}
          />
          <Input
            type="number"
            placeholder="Purchase Timeline (days)"
            value={timelineDays}
            onChange={(e) => setTimelineDays(e.target.value)}
          />
        </div>
        <div className="flex flex-wrap gap-4 text-xs text-slate-300">
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={budget} onChange={(e) => setBudget(e.target.checked)} />
            Confirmed Budget (+25)
          </label>
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={dm} onChange={(e) => setDm(e.target.checked)} />
            Decision Maker (+20)
          </label>
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={need} onChange={(e) => setNeed(e.target.checked)} />
            Clear Business Need (+20)
          </label>
        </div>
        <Button
          disabled={!customerId || createMutation.isPending}
          onClick={() => createMutation.mutate()}
        >
          {t("leads.createBtn")}
        </Button>
      </Card>

      <div className="space-y-3">
        {(leadsQuery.data?.items || []).map((lead) => (
          <Card key={lead.id} className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h3 className="text-base font-bold text-white">{lead.customer_name}</h3>
                <p className="text-xs text-slate-400">
                  {lead.currency} {Number(lead.estimated_value).toLocaleString()}
                </p>
              </div>
              <div className="flex items-center gap-2">
                <Badge variant={lead.qualification_score >= 60 ? "success" : "warning"}>
                  {lead.qualification_score}/100
                </Badge>
                <Select
                  aria-label={`Lead status for ${lead.customer_name}`}
                  className="w-40"
                  value={lead.status}
                  onChange={(e) =>
                    statusMutation.mutate({ id: lead.id, status: e.target.value as LeadStatus })
                  }
                >
                  {LEAD_STATUSES.map((s) => (
                    <option key={s} value={s}>
                      {labelEnum(t, "status", s)}
                    </option>
                  ))}
                </Select>
              </div>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {(lead.score_breakdown || []).map((b) => (
                <Badge key={b.criterion} variant={b.points > 0 ? "info" : "default"}>
                  {b.criterion.replace(/_/g, " ")}: +{b.points}
                </Badge>
              ))}
            </div>
          </Card>
        ))}

        {!leadsQuery.isLoading && !leadsQuery.data?.items.length && (
          <p className="text-sm text-slate-400">{t("leads.noLeads")}</p>
        )}
      </div>
    </div>
  );
}
