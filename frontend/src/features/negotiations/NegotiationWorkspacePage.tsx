import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { apiRequest } from "@/lib/apiClient";
import { useAuthStore } from "@/lib/authStore";
import { labelEnum } from "@/lib/labels";
import type { NegotiationWorkspaceData } from "@/lib/types";
import { Alert, Badge, Button, Card, Input, Select } from "@/components/ui";
import { NegotiationCharts } from "./NegotiationCharts";

function formatTermsBadges(terms: Record<string, unknown>): Array<[string, string]> {
  return Object.entries(terms || {}).map(([k, v]) => [
    k.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase()),
    typeof v === "string" ? v.replace(/_/g, " ") : String(v),
  ]);
}

export function NegotiationWorkspacePage() {
  const { sessionId } = useParams<{ sessionId: string }>();
  const queryClient = useQueryClient();
  const { t } = useTranslation();
  const orgId = useAuthStore((s) => s.activeOrganizationId);

  const [termsDraft, setTermsDraft] = useState<Record<string, string>>({});
  const [actor, setActor] = useState<"OUR_TEAM" | "COUNTERPARTY">("OUR_TEAM");
  const [messageText, setMessageText] = useState("");
  const [rejectReason, setRejectReason] = useState("");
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
        body: JSON.stringify({
          expected_version: wsQuery.data!.session.version,
          reason: rejectReason.trim() || "Declined by reviewer",
        }),
      }),
    onSuccess: () => {
      setRejectReason("");
      setFeedback({ type: "success", text: "Negotiation declined and summary updated." });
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
            <Badge variant={session.mode === "SIMULATION" ? "warning" : "info"}>
              {labelEnum(t, "mode", session.mode)}
            </Badge>
            <Badge variant={session.state === "ACCEPTED" ? "success" : "default"}>
              {labelEnum(t, "status", session.state)}
            </Badge>
          </div>
          <p className="mt-1 text-xs text-slate-400">
            {deal.customer_name} • {t("negotiation.walkAwayBaseline")}:{" "}
            {Math.round(Number(session.batna_utility) * 100)}% • {t("negotiation.roundsLabel")}:{" "}
            {rounds.length}/{session.max_rounds}
          </p>
        </div>

        {!isTerminal && rounds.length > 0 && (
          <div className="flex flex-wrap items-center gap-2">
            <Input
              className="w-52 text-xs"
              placeholder={t("negotiation.rejectReasonPlaceholder")}
              value={rejectReason}
              onChange={(e) => setRejectReason(e.target.value)}
            />
            <Button variant="secondary" size="sm" onClick={() => acceptMutation.mutate()}>
              {t("negotiation.acceptLatest")}
            </Button>
            <Button variant="danger" size="sm" onClick={() => rejectMutation.mutate()}>
              {t("negotiation.rejectWalkAway")}
            </Button>
          </div>
        )}
      </div>

      {feedback && <Alert variant={feedback.type} message={feedback.text} />}

      {/* Agreement Range Card */}
      <Card>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold text-white">{t("negotiation.zopaTitle")}</h2>
          <Badge
            variant={
              zopa.status === "CALCULATED"
                ? "success"
                : zopa.status === "INSUFFICIENT_DATA"
                  ? "info"
                  : "default"
            }
          >
            {zopa.status === "CALCULATED"
              ? "Overlap Available"
              : zopa.status === "NO_ZOPA"
                ? "No Overlap"
                : session.mode === "SIMULATION" && !isTerminal
                  ? "Hidden During Practice"
                  : "Counterparty Limit Unknown"}
          </Badge>
        </div>
        <p className="mt-2 text-xs text-slate-300">
          {session.mode === "SIMULATION" && !isTerminal
            ? t("negotiation.zopaHiddenPractice")
            : zopa.explanation}
        </p>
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
                <h2 className="text-sm font-semibold text-white">{t("negotiation.submitOffer")}</h2>
                {session.mode === "LIVE" && (
                  <Select
                    aria-label="Offer actor"
                    className="w-44"
                    value={actor}
                    onChange={(e) => setActor(e.target.value as "OUR_TEAM" | "COUNTERPARTY")}
                  >
                    <option value="OUR_TEAM">{labelEnum(t, "actor", "OUR_TEAM")}</option>
                    <option value="COUNTERPARTY">{labelEnum(t, "actor", "COUNTERPARTY")}</option>
                  </Select>
                )}
              </div>

              <div className="grid gap-3 sm:grid-cols-2">
                {deal.issues.map((iss) => {
                  const scores = (iss.curve_params?.scores || {}) as Record<string, number>;
                  return (
                    <div key={iss.id}>
                      <label htmlFor={`issue-${iss.issue_key}`} className="mb-1 block text-xs text-slate-300">
                        {iss.label} ({Math.round(Number(iss.weight) * 100)}%)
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
                              {opt.replace(/_/g, " ")}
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
                placeholder="Commercial note or rationale..."
                value={messageText}
                onChange={(e) => setMessageText(e.target.value)}
              />
              <Button
                disabled={submitOfferMutation.isPending}
                onClick={() => submitOfferMutation.mutate()}
              >
                {session.mode === "SIMULATION"
                  ? "Submit Offer & Get Practice Reply"
                  : t("negotiation.submitOffer")}
              </Button>
            </Card>
          )}

          {/* Round-by-Round Timeline */}
          <Card className="space-y-3">
            <h2 className="text-sm font-semibold text-white">{t("negotiation.roundHistory")}</h2>
            {!rounds.length ? (
              <p className="text-xs text-slate-400">{t("negotiation.noRounds")}</p>
            ) : (
              <div className="space-y-3">
                {rounds.map((r) => (
                  <div
                    key={r.id}
                    className="rounded-lg border border-slate-800 bg-slate-950/70 p-3 text-xs space-y-2"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <strong className="text-white">#{r.round_number}</strong>
                        <Badge variant={r.actor === "OUR_TEAM" ? "info" : "warning"}>
                          {labelEnum(t, "actor", r.actor)}
                        </Badge>
                        <Badge>{r.action_type.replace(/_/g, " ").toLowerCase()}</Badge>
                      </div>
                      {r.utility_score !== null && (
                        <Badge variant={r.is_feasible ? "success" : "warning"}>
                          {t("negotiation.overallScore")}: {Math.round(Number(r.utility_score) * 100)}%
                        </Badge>
                      )}
                    </div>
                    {r.message_text && <p className="text-slate-300">{r.message_text}</p>}
                    {Object.keys(r.terms || {}).length > 0 && (
                      <div className="flex flex-wrap gap-1.5">
                        {formatTermsBadges(r.terms).map(([k, v]) => (
                          <span
                            key={k}
                            className="rounded border border-slate-800 bg-slate-900 px-2 py-0.5 text-[11px] text-indigo-300"
                          >
                            {k}: <strong className="text-slate-100">{v}</strong>
                          </span>
                        ))}
                      </div>
                    )}
                    {r.constraint_violations.length > 0 && (
                      <div className="space-y-1">
                        {r.constraint_violations.map((v, i) => (
                          <div key={i} className="text-amber-300">
                            ⚠ {v.message}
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

        {/* Right Column: Candidate Strategies & Evaluation Summary */}
        <div className="space-y-5">
          {evaluation && (
            <Card className="space-y-3 border-emerald-500/40">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-semibold text-white">{t("negotiation.deterministicEval")}</h2>
                <Badge variant="success">{t("negotiation.codeVerified")}</Badge>
              </div>
              <div className="grid grid-cols-2 gap-2 text-xs">
                {Object.entries(evaluation.deterministic_metrics).map(([k, v]) => (
                  <div key={k} className="rounded bg-slate-950/80 p-2">
                    <div className="text-[11px] text-slate-400">
                      {k.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase())}
                    </div>
                    <div className="font-bold text-white">{String(v ?? "—")}</div>
                  </div>
                ))}
              </div>
            </Card>
          )}

          {strategies.length > 0 && (
            <Card className="space-y-3">
              <h2 className="text-sm font-semibold text-white">{t("negotiation.recommendedStrategies")}</h2>
              <div className="space-y-2.5">
                {strategies.map((s) => (
                  <div
                    key={s.strategy_type}
                    className="rounded-lg border border-slate-800 bg-slate-950/70 p-3 text-xs space-y-1.5"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <strong className="text-white">{s.label}</strong>
                      <Badge variant={s.constraint_safe ? "success" : "warning"}>
                        {Math.round(s.our_utility * 100)}%
                      </Badge>
                    </div>
                    <p className="text-slate-400">{s.rationale}</p>
                    <div className="flex flex-wrap gap-1.5">
                      {formatTermsBadges(s.proposed_terms).map(([k, v]) => (
                        <span
                          key={k}
                          className="rounded border border-slate-800 bg-slate-900 px-2 py-0.5 text-[11px] text-teal-300"
                        >
                          {k}: <strong className="text-slate-100">{v}</strong>
                        </span>
                      ))}
                    </div>
                    <div className="flex items-center justify-between pt-1">
                      <span className="text-[10px] text-slate-400">
                        {s.requires_human_approval
                          ? t("negotiation.requiresApproval")
                          : t("negotiation.withinAutoPolicy")}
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
