import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { apiRequest } from "@/lib/apiClient";
import { useAuthStore } from "@/lib/authStore";
import type { NegotiationWorkspaceData } from "@/lib/types";
import { Alert, Badge, Button, Card, Input, Select } from "@/components/ui";
import { NegotiationCharts } from "./NegotiationCharts";

export function NegotiationWorkspacePage() {
  const { sessionId } = useParams<{ sessionId: string }>();
  const queryClient = useQueryClient();
  const { t } = useTranslation();
  const orgId = useAuthStore((s) => s.activeOrganizationId);

  const [termsDraft, setTermsDraft] = useState<Record<string, string>>({});
  const [actor, setActor] = useState<"OUR_TEAM" | "COUNTERPARTY">("OUR_TEAM");
  const [messageText, setMessageText] = useState("");
  const [feedback, setFeedback] = useState<{ type: "error" | "success"; text: string } | null>(null);

  const wsQuery = useQuery({
    queryKey: ["negotiation-workspace", orgId, sessionId],
    queryFn: () => apiRequest<NegotiationWorkspaceData>(`/negotiations/${sessionId}`),
    enabled: Boolean(orgId) && Boolean(sessionId),
    retry: false,
  });

  useEffect(() => {
    if (wsQuery.data && Object.keys(termsDraft).length === 0) {
      const defaults: Record<string, string> = {};
      for (const iss of wsQuery.data.deal.issues) {
        defaults[iss.issue_key] = String(iss.target_value);
      }
      setTermsDraft(defaults);
    }
  }, [wsQuery.data, termsDraft]);

  const submitOfferMutation = useMutation({
    mutationFn: () => {
      const parsedTerms: Record<string, unknown> = {};
      for (const iss of wsQuery.data!.deal.issues) {
        const raw = termsDraft[iss.issue_key];
        parsedTerms[iss.issue_key] = iss.issue_type === "NUMERIC" ? Number(raw) : raw;
      }
      return apiRequest(`/negotiations/${sessionId}/offers`, {
        method: "POST",
        body: JSON.stringify({
          actor,
          terms: parsedTerms,
          message_text: messageText,
          expected_version: wsQuery.data!.session.version,
        }),
      });
    },
    onSuccess: () => {
      setMessageText("");
      setFeedback({ type: "success", text: "Offer evaluated and persisted." });
      queryClient.invalidateQueries({ queryKey: ["negotiation-workspace", orgId, sessionId] });
    },
    onError: (err) => setFeedback({ type: "error", text: (err as Error).message }),
  });

  const acceptMutation = useMutation({
    mutationFn: () =>
      apiRequest(`/negotiations/${sessionId}/accept`, {
        method: "POST",
        body: JSON.stringify({ expected_version: wsQuery.data!.session.version }),
      }),
    onSuccess: () => {
      setFeedback({ type: "success", text: "Negotiation ACCEPTED & deterministic evaluation computed." });
      queryClient.invalidateQueries({ queryKey: ["negotiation-workspace", orgId, sessionId] });
    },
    onError: (err) => setFeedback({ type: "error", text: (err as Error).message }),
  });

  const rejectMutation = useMutation({
    mutationFn: () =>
      apiRequest(`/negotiations/${sessionId}/reject`, {
        method: "POST",
        body: JSON.stringify({ expected_version: wsQuery.data!.session.version, reason: "Walked away to BATNA" }),
      }),
    onSuccess: () => {
      setFeedback({ type: "success", text: "Negotiation REJECTED & evaluated." });
      queryClient.invalidateQueries({ queryKey: ["negotiation-workspace", orgId, sessionId] });
    },
    onError: (err) => setFeedback({ type: "error", text: (err as Error).message }),
  });

  if (wsQuery.error) {
    return (
      <div className="space-y-4">
        <Alert variant="error" message={(wsQuery.error as Error).message} />
        <Link
          to="/deals"
          className="inline-flex items-center rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs font-medium text-slate-200 hover:bg-slate-800"
        >
          Back to Deals Pipeline
        </Link>
      </div>
    );
  }
  if (wsQuery.isLoading || !wsQuery.data) {
    return <p className="text-sm text-slate-400">Loading negotiation workspace...</p>;
  }

  const { session, deal, rounds, zopa, strategies, evaluation } = wsQuery.data!;
  const isTerminal = ["ACCEPTED", "REJECTED", "DEADLOCK", "EXPIRED", "CANCELLED"].includes(session.state);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-2xl font-bold text-white">{deal.title}</h1>
            <Badge variant={session.mode === "SIMULATION" ? "warning" : "info"}>{session.mode}</Badge>
            <Badge variant={session.state === "ACCEPTED" ? "success" : "default"}>{session.state}</Badge>
            <Badge>v{session.version}</Badge>
          </div>
          <p className="mt-1 text-xs text-slate-400">
            Customer: {deal.customer_name} • BATNA Utility: {Number(session.batna_utility).toFixed(2)} •
            Rounds: {rounds.length}/{session.max_rounds}
          </p>
        </div>

        {!isTerminal && rounds.length > 0 && (
          <div className="flex gap-2">
            <Button variant="secondary" size="sm" onClick={() => acceptMutation.mutate()}>
              Accept Latest Feasible Offer
            </Button>
            <Button variant="danger" size="sm" onClick={() => rejectMutation.mutate()}>
              Reject / Walk Away
            </Button>
          </div>
        )}
      </div>

      {feedback && <Alert variant={feedback.type} message={feedback.text} />}

      {/* Honest ZOPA Card */}
      <Card>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold text-white">{t("negotiation.zopaTitle")}</h2>
          <Badge
            variant={
              zopa.status === "CALCULATED"
                ? "success"
                : zopa.status === "INSUFFICIENT_DATA"
                  ? "warning"
                  : "default"
            }
          >
            {zopa.status} ({zopa.source_basis})
          </Badge>
        </div>
        <p className="mt-2 text-xs text-slate-300">{zopa.explanation}</p>
      </Card>

      {/* Recharts Negotiation Visuals (Pareto Frontier, Concession Timeline, Issue Utility Curve, ZOPA/BATNA Band) */}
      <NegotiationCharts
        issues={deal.issues}
        rounds={rounds}
        strategies={strategies}
        zopa={zopa}
        batnaUtility={Number(session.batna_utility)}
        currency={deal.currency}
      />

      <div className="grid gap-6 lg:grid-cols-[1.1fr_0.9fr]">
        {/* Offer Composer & Timeline */}
        <div className="space-y-5">
          {!isTerminal && (
            <Card className="space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-semibold text-white">Submit Multi-Issue Offer</h2>
                {session.mode === "LIVE" && (
                  <Select
                    aria-label="Offer actor"
                    className="w-44"
                    value={actor}
                    onChange={(e) => setActor(e.target.value as "OUR_TEAM" | "COUNTERPARTY")}
                  >
                    <option value="OUR_TEAM">Actor: OUR_TEAM</option>
                    <option value="COUNTERPARTY">Actor: COUNTERPARTY</option>
                  </Select>
                )}
              </div>

              <div className="grid gap-3 sm:grid-cols-2">
                {deal.issues.map((iss) => {
                  const scores = (iss.curve_params?.scores || {}) as Record<string, number>;
                  return (
                    <div key={iss.id}>
                      <label htmlFor={`issue-${iss.issue_key}`} className="mb-1 block text-xs text-slate-300">
                        {iss.label} (w={Number(iss.weight).toFixed(2)})
                      </label>
                      {iss.issue_type === "CATEGORICAL" ? (
                        <Select
                          id={`issue-${iss.issue_key}`}
                          aria-label={iss.label}
                          value={termsDraft[iss.issue_key] || ""}
                          onChange={(e) =>
                            setTermsDraft((prev) => ({ ...prev, [iss.issue_key]: e.target.value }))
                          }
                        >
                          {Object.keys(scores).map((opt) => (
                            <option key={opt} value={opt}>
                              {opt} (u={scores[opt]})
                            </option>
                          ))}
                        </Select>
                      ) : (
                        <Input
                          id={`issue-${iss.issue_key}`}
                          type="number"
                          value={termsDraft[iss.issue_key] || ""}
                          onChange={(e) =>
                            setTermsDraft((prev) => ({ ...prev, [iss.issue_key]: e.target.value }))
                          }
                        />
                      )}
                    </div>
                  );
                })}
              </div>

              <Input
                placeholder="Commercial rationale / message..."
                value={messageText}
                onChange={(e) => setMessageText(e.target.value)}
              />
              <Button
                disabled={submitOfferMutation.isPending}
                onClick={() => submitOfferMutation.mutate()}
              >
                {session.mode === "SIMULATION"
                  ? "Submit Offer & Run Opponent Turn"
                  : "Record & Evaluate Offer"}
              </Button>
            </Card>
          )}

          {/* Round-by-Round Timeline */}
          <Card className="space-y-3">
            <h2 className="text-sm font-semibold text-white">Negotiation Round History</h2>
            {!rounds.length ? (
              <p className="text-xs text-slate-400">No rounds submitted yet.</p>
            ) : (
              <div className="space-y-3">
                {rounds.map((r) => (
                  <div
                    key={r.id}
                    className="rounded-lg border border-slate-800 bg-slate-950/70 p-3 text-xs space-y-2"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <strong className="text-white">Round #{r.round_number}</strong>
                        <Badge variant={r.actor === "OUR_TEAM" ? "info" : "warning"}>{r.actor}</Badge>
                        <Badge>{r.action_type}</Badge>
                      </div>
                      {r.utility_score !== null && (
                        <Badge variant={r.is_feasible ? "success" : "warning"}>
                          Utility U(x) = {Number(r.utility_score).toFixed(3)}
                        </Badge>
                      )}
                    </div>
                    {r.message_text && <p className="text-slate-300">{r.message_text}</p>}
                    {Object.keys(r.terms || {}).length > 0 && (
                      <div className="font-mono text-[11px] text-indigo-300">
                        Terms: {JSON.stringify(r.terms)}
                      </div>
                    )}
                    {r.constraint_violations.length > 0 && (
                      <div className="space-y-1">
                        {r.constraint_violations.map((v, i) => (
                          <div key={i} className="text-amber-300">
                            ⚠ [{v.code}] {v.message}
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </Card>
        </div>

        {/* Right Column: Candidate Strategies & Deterministic Evaluation */}
        <div className="space-y-5">
          {evaluation && (
            <Card className="space-y-3 border-emerald-500/40">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-semibold text-white">Deterministic Outcome Evaluation</h2>
                <Badge variant="success">Code-Verified Metrics</Badge>
              </div>
              <div className="grid grid-cols-2 gap-2 text-xs">
                {Object.entries(evaluation.deterministic_metrics).map(([k, v]) => (
                  <div key={k} className="rounded bg-slate-950/80 p-2">
                    <div className="text-[11px] text-slate-400">{k}</div>
                    <div className="font-bold text-white">{String(v ?? "N/A")}</div>
                  </div>
                ))}
              </div>
            </Card>
          )}

          {strategies.length > 0 && (
            <Card className="space-y-3">
              <h2 className="text-sm font-semibold text-white">Recommended Multi-Issue Strategies</h2>
              <div className="space-y-2.5">
                {strategies.map((s) => (
                  <div
                    key={s.strategy_type}
                    className="rounded-lg border border-slate-800 bg-slate-950/70 p-3 text-xs space-y-1.5"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <strong className="text-white">{s.label}</strong>
                      <Badge variant={s.constraint_safe ? "success" : "warning"}>
                        U(x) = {s.our_utility.toFixed(3)}
                      </Badge>
                    </div>
                    <p className="text-slate-400">{s.rationale}</p>
                    <div className="font-mono text-[11px] text-teal-300">
                      {JSON.stringify(s.proposed_terms)}
                    </div>
                    <div className="flex items-center justify-between pt-1">
                      <span className="text-[10px] text-slate-500">
                        {s.requires_human_approval ? "Requires human approval" : "Within auto policy"}
                      </span>
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => {
                          const next: Record<string, string> = {};
                          for (const [k, v] of Object.entries(s.proposed_terms)) next[k] = String(v);
                          setTermsDraft(next);
                        }}
                      >
                        Apply Terms
                      </Button>
                    </div>
                  </div>
                ))}
              </div>
            </Card>
          )}
        </div>
      </div>
    </div>
  );
}
