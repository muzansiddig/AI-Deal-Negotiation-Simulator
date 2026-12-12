import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { BarChart3, Bot, MessageSquare, Scale, ShieldAlert } from "lucide-react";
import { apiRequest } from "@/lib/apiClient";
import { useAuthStore } from "@/lib/authStore";
import type { AnalyticsOverview } from "@/lib/types";
import { Badge, Card, Select } from "@/components/ui";

function KeyValueList({ data, emptyLabel }: { data: Record<string, number>; emptyLabel: string }) {
  const entries = Object.entries(data);
  if (entries.length === 0) {
    return <div className="text-xs text-slate-500">{emptyLabel}</div>;
  }
  return (
    <div className="space-y-1.5">
      {entries.map(([key, value]) => (
        <div key={key} className="flex items-center justify-between text-xs">
          <span className="text-slate-300">{key}</span>
          <span className="font-mono font-semibold text-slate-100">{value}</span>
        </div>
      ))}
    </div>
  );
}

export function AnalyticsPage() {
  const orgId = useAuthStore((s) => s.activeOrganizationId);
  const [days, setDays] = useState("30");
  const [provider, setProvider] = useState("");

  const { data, isLoading, error } = useQuery({
    queryKey: ["analytics-overview", orgId, days, provider],
    queryFn: () => {
      const qs = new URLSearchParams({ days });
      if (provider) qs.set("provider", provider);
      return apiRequest<AnalyticsOverview>(`/analytics/overview?${qs.toString()}`);
    },
    enabled: Boolean(orgId),
  });

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-4 md:flex-row md:items-center">
        <div>
          <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2">
            <BarChart3 className="h-6 w-6 text-indigo-400" />
            Persisted Analytics &amp; Observability
          </h1>
          <p className="mt-1 text-sm text-slate-400">
            All metrics are aggregated directly from RLS-isolated PostgreSQL records. Live and simulated negotiations are strictly segregated.
          </p>
        </div>

        <div className="flex items-center gap-3">
          <Select value={days} onChange={(e) => setDays(e.target.value)} className="w-36">
            <option value="7">Last 7 days</option>
            <option value="30">Last 30 days</option>
            <option value="90">Last 90 days</option>
            <option value="365">Last 365 days</option>
          </Select>
          <Select value={provider} onChange={(e) => setProvider(e.target.value)} className="w-40">
            <option value="">All Channels</option>
            <option value="WEB">WEB</option>
            <option value="TELEGRAM">TELEGRAM</option>
            <option value="WHATSAPP">WHATSAPP</option>
            <option value="INSTAGRAM">INSTAGRAM</option>
          </Select>
        </div>
      </div>

      {isLoading && <div className="text-sm text-slate-400">Aggregating persisted tenant metrics...</div>}
      {error && (
        <div className="rounded-lg border border-rose-500/40 bg-rose-950/40 p-4 text-sm text-rose-200">
          {(error as Error).message}
        </div>
      )}

      {data && (
        <>
          <div className="grid gap-4 md:grid-cols-4">
            <Card className="p-4">
              <div className="flex items-center justify-between text-xs text-slate-400">
                <span>Conversations</span>
                <MessageSquare className="h-4 w-4 text-indigo-400" />
              </div>
              <div className="mt-2 text-2xl font-bold">{data.communication.total_conversations}</div>
              <div className="mt-1 text-xs text-slate-500">
                {data.communication.total_messages} total messages
              </div>
            </Card>

            <Card className="p-4">
              <div className="flex items-center justify-between text-xs text-slate-400">
                <span>Leads &amp; Pipeline</span>
                <Scale className="h-4 w-4 text-teal-400" />
              </div>
              <div className="mt-2 text-2xl font-bold">{data.crm_and_leads.total_leads}</div>
              <div className="mt-1 text-xs text-slate-500">
                Avg score: {data.crm_and_leads.avg_lead_score ?? "N/A"} · $
                {data.crm_and_leads.total_pipeline_value.toLocaleString()}
              </div>
            </Card>

            <Card className="p-4">
              <div className="flex items-center justify-between text-xs text-slate-400">
                <span>Negotiations (Live / Sim)</span>
                <Scale className="h-4 w-4 text-amber-400" />
              </div>
              <div className="mt-2 text-2xl font-bold">
                {data.negotiation.live_sessions_total} / {data.negotiation.simulation_sessions_total}
              </div>
              <div className="mt-1 text-xs text-slate-500">
                {data.negotiation.total_rounds} rounds · Avg utility:{" "}
                {data.negotiation.avg_final_utility ?? "N/A"}
              </div>
            </Card>

            <Card className="p-4">
              <div className="flex items-center justify-between text-xs text-slate-400">
                <span>AI Calls &amp; Security</span>
                <Bot className="h-4 w-4 text-purple-400" />
              </div>
              <div className="mt-2 text-2xl font-bold">{data.ai_and_governance.total_ai_calls}</div>
              <div className="mt-1 text-xs text-slate-500">
                Injections blocked: {data.ai_and_governance.prompt_injections_detected} · Cost: $
                {data.ai_and_governance.total_estimated_cost_usd.toFixed(4)}
              </div>
            </Card>
          </div>

          <div className="grid gap-4 md:grid-cols-2">
            <Card className="p-5 space-y-4">
              <h2 className="text-sm font-semibold text-slate-200">Communication &amp; Webhook Health</h2>
              <div className="grid gap-4 sm:grid-cols-2">
                <div>
                  <div className="mb-2 text-xs font-medium text-slate-400">By Conversation Status</div>
                  <KeyValueList data={data.communication.conversations_by_status} emptyLabel="No conversations in window." />
                </div>
                <div>
                  <div className="mb-2 text-xs font-medium text-slate-400">By Channel Provider</div>
                  <KeyValueList data={data.communication.conversations_by_provider} emptyLabel="No conversations in window." />
                </div>
              </div>
              <div className="border-t border-slate-800 pt-3">
                <div className="mb-2 text-xs font-medium text-slate-400">Webhook Events</div>
                <KeyValueList data={data.communication.webhook_events_by_status} emptyLabel="No webhook events recorded." />
              </div>
            </Card>

            <Card className="p-5 space-y-4">
              <h2 className="text-sm font-semibold text-slate-200">
                Negotiation Intelligence (Segregated)
              </h2>
              <div className="grid gap-4 sm:grid-cols-2">
                <div>
                  <div className="mb-2 flex items-center gap-1.5 text-xs font-medium text-slate-400">
                    <span>LIVE Sessions</span>
                    <Badge variant="success">LIVE</Badge>
                  </div>
                  <KeyValueList data={data.negotiation.live_sessions_by_state} emptyLabel="No live sessions." />
                </div>
                <div>
                  <div className="mb-2 flex items-center gap-1.5 text-xs font-medium text-slate-400">
                    <span>SIMULATION Sessions</span>
                    <Badge variant="warning">SIM</Badge>
                  </div>
                  <KeyValueList data={data.negotiation.simulation_sessions_by_state} emptyLabel="No simulations." />
                </div>
              </div>
              <div className="border-t border-slate-800 pt-3 text-xs text-slate-400 flex flex-wrap gap-4">
                <span>Deals: {data.negotiation.total_deals}</span>
                <span>Evaluations: {data.negotiation.evaluations_count}</span>
                <span>
                  Constraint Compliance:{" "}
                  {data.negotiation.avg_constraint_compliance_rate !== null
                    ? `${(data.negotiation.avg_constraint_compliance_rate * 100).toFixed(1)}%`
                    : "N/A"}
                </span>
              </div>
            </Card>

            <Card className="p-5 space-y-3">
              <h2 className="text-sm font-semibold text-slate-200 flex items-center gap-2">
                <ShieldAlert className="h-4 w-4 text-amber-400" />
                AI Governance &amp; Human Approvals
              </h2>
              <div className="grid grid-cols-2 gap-3 text-xs">
                <div className="rounded border border-slate-800 bg-slate-900/50 p-3">
                  <div className="text-slate-400">Tokens (In / Out)</div>
                  <div className="mt-1 font-mono text-sm font-semibold">
                    {data.ai_and_governance.total_input_tokens} / {data.ai_and_governance.total_output_tokens}
                  </div>
                </div>
                <div className="rounded border border-slate-800 bg-slate-900/50 p-3">
                  <div className="text-slate-400">Avg AI Latency</div>
                  <div className="mt-1 font-mono text-sm font-semibold">
                    {data.ai_and_governance.avg_latency_ms !== null
                      ? `${data.ai_and_governance.avg_latency_ms} ms`
                      : "N/A"}
                  </div>
                </div>
              </div>
              <div>
                <div className="mb-2 text-xs font-medium text-slate-400">
                  Approvals Breakdown (Rate:{" "}
                  {data.ai_and_governance.approval_rate !== null
                    ? `${(data.ai_and_governance.approval_rate * 100).toFixed(1)}%`
                    : "N/A"}
                  )
                </div>
                <KeyValueList data={data.ai_and_governance.approvals_by_status} emptyLabel="No approvals in window." />
              </div>
            </Card>

            <Card className="p-5 space-y-3">
              <h2 className="text-sm font-semibold text-slate-200">Connected Channels &amp; CRM</h2>
              <div className="text-xs text-slate-400">
                Total persisted customers: <strong className="text-slate-100">{data.crm_and_leads.total_customers}</strong>
              </div>
              <div>
                <div className="mb-2 text-xs font-medium text-slate-400">Leads by Status</div>
                <KeyValueList data={data.crm_and_leads.leads_by_status} emptyLabel="No leads in window." />
              </div>
              <div className="border-t border-slate-800 pt-3">
                <div className="mb-2 text-xs font-medium text-slate-400">Connected Accounts</div>
                {data.channels.length === 0 ? (
                  <div className="text-xs text-slate-500">No connected accounts yet.</div>
                ) : (
                  <div className="space-y-1 text-xs">
                    {data.channels.map((ch) => (
                      <div key={`${ch.provider}-${ch.status}`} className="flex justify-between">
                        <span>
                          {ch.provider} ({ch.status})
                        </span>
                        <span className="font-mono font-semibold">{ch.count}</span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </Card>
          </div>
        </>
      )}
    </div>
  );
}
