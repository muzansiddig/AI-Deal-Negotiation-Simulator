import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Line,
  LineChart,
  ReferenceArea,
  ReferenceLine,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
  ZAxis,
} from "recharts";
import type {
  DealIssueItem,
  NegotiationRoundItem,
  StrategyCandidateItem,
  ZopaInfo,
} from "@/lib/types";
import { Badge, Card, Select } from "@/components/ui";

interface NegotiationChartsProps {
  issues: DealIssueItem[];
  rounds: NegotiationRoundItem[];
  strategies: StrategyCandidateItem[];
  zopa: ZopaInfo;
  batnaUtility: number;
  currency: string;
}

function computeIssueUtilityPoint(issue: DealIssueItem, x: number): number {
  const target = Number(issue.target_value);
  const res = Number(issue.reservation_value);
  if (!Number.isFinite(target) || !Number.isFinite(res) || target === res) {
    return 0.5;
  }
  const raw =
    issue.direction === "LOWER_IS_BETTER"
      ? (res - x) / (res - target)
      : (x - res) / (target - res);
  const clamped = Math.max(0, Math.min(1, raw));

  if (issue.utility_curve === "NONLINEAR") {
    const exp = Number((issue.curve_params?.exponent as number | undefined) ?? 1.5);
    return Number(Math.pow(clamped, Math.max(0.2, exp)).toFixed(3));
  }
  if (issue.utility_curve === "THRESHOLD") {
    const threshold = Number((issue.curve_params?.threshold as number | undefined) ?? (res + target) / 2);
    const passes = issue.direction === "LOWER_IS_BETTER" ? x <= threshold : x >= threshold;
    return passes ? 1 : 0;
  }
  return Number(clamped.toFixed(3));
}

export function NegotiationCharts({
  issues,
  rounds,
  strategies,
  zopa,
  batnaUtility,
  currency,
}: NegotiationChartsProps) {
  const { t } = useTranslation();
  const [selectedIssueKey, setSelectedIssueKey] = useState<string>(issues[0]?.issue_key || "");

  const activeIssue =
    issues.find((i) => i.issue_key === selectedIssueKey) || issues[0] || null;

  // (a) Pareto Frontier data: concession_cost vs our_utility
  const paretoData = useMemo(
    () =>
      strategies.map((s) => ({
        name: s.label,
        strategy_type: s.strategy_type,
        concessionCost: Number(s.concession_cost.toFixed(3)),
        utility: Number(s.our_utility.toFixed(3)),
        constraintSafe: s.constraint_safe,
        requiresApproval: s.requires_human_approval,
      })),
    [strategies],
  );

  // (b) Concession Timeline per round
  const timelineData = useMemo(
    () =>
      rounds.map((r) => ({
        round: `R${r.round_number}`,
        roundNumber: r.round_number,
        actor: r.actor,
        utility: r.utility_score !== null ? Number(Number(r.utility_score).toFixed(3)) : null,
        feasible: r.is_feasible,
      })),
    [rounds],
  );

  // (c) Utility Curve per Issue
  const utilityCurveData = useMemo(() => {
    if (!activeIssue) return [];
    if (activeIssue.issue_type === "CATEGORICAL") {
      const scores = (activeIssue.curve_params?.scores || {}) as Record<string, number>;
      return Object.entries(scores).map(([label, score]) => ({
        xLabel: label,
        utility: Number(score),
      }));
    }
    const target = Number(activeIssue.target_value);
    const res = Number(activeIssue.reservation_value);
    const lo = Math.min(target, res);
    const hi = Math.max(target, res);
    if (!Number.isFinite(lo) || !Number.isFinite(hi) || lo === hi) return [];
    const steps = 10;
    const points = [];
    for (let i = 0; i <= steps; i++) {
      const val = lo + ((hi - lo) * i) / steps;
      points.push({
        xVal: Number(val.toFixed(2)),
        xLabel: String(Number(val.toFixed(2))),
        utility: computeIssueUtilityPoint(activeIssue, val),
      });
    }
    return points;
  }, [activeIssue]);

  // (d) ZOPA & BATNA Band summary data
  const primaryNumericIssue = useMemo(
    () => issues.find((i) => i.issue_type === "NUMERIC") || null,
    [issues],
  );
  const zopaBandData = useMemo(() => {
    const items: Array<{ label: string; value: number; kind: string }> = [
      { label: "BATNA Utility", value: Number(batnaUtility.toFixed(3)), kind: "batna" },
    ];
    if (rounds.length > 0) {
      const latest = rounds[rounds.length - 1];
      if (latest.utility_score !== null) {
        items.push({
          label: `Latest (R${latest.round_number})`,
          value: Number(Number(latest.utility_score).toFixed(3)),
          kind: latest.is_feasible ? "feasible" : "infeasible",
        });
      }
    }
    if (strategies.length > 0) {
      const bestSafe = strategies.filter((s) => s.constraint_safe).sort((a, b) => b.our_utility - a.our_utility)[0];
      if (bestSafe) {
        items.push({
          label: "Best Safe Strategy",
          value: Number(bestSafe.our_utility.toFixed(3)),
          kind: "strategy",
        });
      }
    }
    return items;
  }, [batnaUtility, rounds, strategies]);

  return (
    <section aria-label={t("negotiation.charts.sectionTitle")} className="space-y-4">
      <h2 className="text-base font-semibold text-white">{t("negotiation.charts.sectionTitle")}</h2>

      <div className="grid gap-5 lg:grid-cols-2">
        {/* (a) Pareto Frontier of Candidate Strategies */}
        <Card className="space-y-3">
          <figure role="region" aria-label={t("negotiation.charts.paretoTitle")} className="space-y-2">
            <div>
              <h3 className="text-sm font-semibold text-white">{t("negotiation.charts.paretoTitle")}</h3>
              <figcaption className="text-xs text-slate-400">
                {t("negotiation.charts.paretoSubtitle")}
              </figcaption>
            </div>
            {paretoData.length === 0 ? (
              <p className="text-xs text-slate-400">{t("negotiation.charts.noDataYet")}</p>
            ) : (
              <>
                <div dir="ltr" className="h-56 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <ScatterChart margin={{ top: 12, right: 16, bottom: 12, left: 0 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                      <XAxis
                        type="number"
                        dataKey="concessionCost"
                        name="Concession Cost"
                        domain={[0, 1]}
                        stroke="#94a3b8"
                        fontSize={11}
                      />
                      <YAxis
                        type="number"
                        dataKey="utility"
                        name="Our Utility U(x)"
                        domain={[0, 1]}
                        stroke="#94a3b8"
                        fontSize={11}
                      />
                      <ZAxis range={[80, 140]} />
                      <Tooltip
                        cursor={{ strokeDasharray: "3 3" }}
                        contentStyle={{ backgroundColor: "#0f172a", borderColor: "#334155", fontSize: 12 }}
                      />
                      <ReferenceLine y={batnaUtility} stroke="#f59e0b" strokeDasharray="4 4" />
                      <Scatter name="Strategies" data={paretoData}>
                        {paretoData.map((entry) => (
                          <Cell
                            key={entry.strategy_type}
                            fill={entry.constraintSafe ? "#14b8a6" : "#f59e0b"}
                          />
                        ))}
                      </Scatter>
                    </ScatterChart>
                  </ResponsiveContainer>
                </div>
                <details className="text-xs text-slate-300">
                  <summary className="cursor-pointer text-indigo-300 hover:underline">
                    {t("negotiation.charts.accessibleDataSummary")}
                  </summary>
                  <table className="mt-2 w-full text-start text-xs">
                    <thead>
                      <tr className="border-b border-slate-800 text-slate-400">
                        <th className="py-1">Strategy</th>
                        <th className="py-1">Concession</th>
                        <th className="py-1">U(x)</th>
                        <th className="py-1">Policy Safe</th>
                      </tr>
                    </thead>
                    <tbody>
                      {paretoData.map((p) => (
                        <tr key={p.strategy_type} className="border-b border-slate-900">
                          <td className="py-1">{p.name}</td>
                          <td className="py-1 font-mono">{p.concessionCost}</td>
                          <td className="py-1 font-mono">{p.utility}</td>
                          <td className="py-1">{p.constraintSafe ? "Yes" : "No"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </details>
              </>
            )}
          </figure>
        </Card>

        {/* (b) Concession Timeline per Round */}
        <Card className="space-y-3">
          <figure role="region" aria-label={t("negotiation.charts.timelineTitle")} className="space-y-2">
            <div>
              <h3 className="text-sm font-semibold text-white">{t("negotiation.charts.timelineTitle")}</h3>
              <figcaption className="text-xs text-slate-400">
                {t("negotiation.charts.timelineSubtitle")}
              </figcaption>
            </div>
            {timelineData.length === 0 ? (
              <p className="text-xs text-slate-400">{t("negotiation.charts.noDataYet")}</p>
            ) : (
              <>
                <div dir="ltr" className="h-56 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart data={timelineData} margin={{ top: 12, right: 16, bottom: 12, left: 0 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                      <XAxis dataKey="round" stroke="#94a3b8" fontSize={11} />
                      <YAxis domain={[0, 1]} stroke="#94a3b8" fontSize={11} />
                      <Tooltip
                        contentStyle={{ backgroundColor: "#0f172a", borderColor: "#334155", fontSize: 12 }}
                      />
                      <ReferenceLine y={batnaUtility} stroke="#f59e0b" strokeDasharray="4 4" />
                      <Line
                        type="monotone"
                        dataKey="utility"
                        name="Utility U(x)"
                        stroke="#818cf8"
                        strokeWidth={2.5}
                        dot={{ r: 4 }}
                        connectNulls
                      />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
                <details className="text-xs text-slate-300">
                  <summary className="cursor-pointer text-indigo-300 hover:underline">
                    {t("negotiation.charts.accessibleDataSummary")}
                  </summary>
                  <table className="mt-2 w-full text-start text-xs">
                    <thead>
                      <tr className="border-b border-slate-800 text-slate-400">
                        <th className="py-1">Round</th>
                        <th className="py-1">Actor</th>
                        <th className="py-1">U(x)</th>
                        <th className="py-1">Feasible</th>
                      </tr>
                    </thead>
                    <tbody>
                      {timelineData.map((r) => (
                        <tr key={r.round} className="border-b border-slate-900">
                          <td className="py-1">{r.round}</td>
                          <td className="py-1">{r.actor}</td>
                          <td className="py-1 font-mono">{r.utility ?? "N/A"}</td>
                          <td className="py-1">{r.feasible ? "Yes" : "No"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </details>
              </>
            )}
          </figure>
        </Card>

        {/* (c) Utility Curve per Issue */}
        <Card className="space-y-3">
          <figure role="region" aria-label={t("negotiation.charts.utilityCurveTitle")} className="space-y-2">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div>
                <h3 className="text-sm font-semibold text-white">
                  {t("negotiation.charts.utilityCurveTitle")}
                </h3>
                <figcaption className="text-xs text-slate-400">
                  {t("negotiation.charts.utilityCurveSubtitle")}
                </figcaption>
              </div>
              {issues.length > 0 && (
                <Select
                  aria-label="Select negotiation issue for utility curve"
                  className="w-44"
                  value={activeIssue?.issue_key || ""}
                  onChange={(e) => setSelectedIssueKey(e.target.value)}
                >
                  {issues.map((iss) => (
                    <option key={iss.id} value={iss.issue_key}>
                      {iss.label} ({iss.utility_curve})
                    </option>
                  ))}
                </Select>
              )}
            </div>

            {utilityCurveData.length === 0 ? (
              <p className="text-xs text-slate-400">{t("negotiation.charts.noDataYet")}</p>
            ) : (
              <>
                <div dir="ltr" className="h-56 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    {activeIssue?.issue_type === "CATEGORICAL" ? (
                      <BarChart data={utilityCurveData} margin={{ top: 12, right: 16, bottom: 12, left: 0 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                        <XAxis dataKey="xLabel" stroke="#94a3b8" fontSize={11} />
                        <YAxis domain={[0, 1]} stroke="#94a3b8" fontSize={11} />
                        <Tooltip
                          contentStyle={{ backgroundColor: "#0f172a", borderColor: "#334155", fontSize: 12 }}
                        />
                        <Bar dataKey="utility" name="Utility u(x)" fill="#2dd4bf" radius={[4, 4, 0, 0]} />
                      </BarChart>
                    ) : (
                      <AreaChart data={utilityCurveData} margin={{ top: 12, right: 16, bottom: 12, left: 0 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                        <XAxis dataKey="xLabel" stroke="#94a3b8" fontSize={11} />
                        <YAxis domain={[0, 1]} stroke="#94a3b8" fontSize={11} />
                        <Tooltip
                          contentStyle={{ backgroundColor: "#0f172a", borderColor: "#334155", fontSize: 12 }}
                        />
                        <Area
                          type="monotone"
                          dataKey="utility"
                          name="Utility u(x)"
                          stroke="#2dd4bf"
                          fill="#14b8a6"
                          fillOpacity={0.22}
                        />
                      </AreaChart>
                    )}
                  </ResponsiveContainer>
                </div>
                <details className="text-xs text-slate-300">
                  <summary className="cursor-pointer text-indigo-300 hover:underline">
                    {t("negotiation.charts.accessibleDataSummary")}
                  </summary>
                  <table className="mt-2 w-full text-start text-xs">
                    <thead>
                      <tr className="border-b border-slate-800 text-slate-400">
                        <th className="py-1">{activeIssue?.label}</th>
                        <th className="py-1">u(x)</th>
                      </tr>
                    </thead>
                    <tbody>
                      {utilityCurveData.map((pt) => (
                        <tr key={pt.xLabel} className="border-b border-slate-900">
                          <td className="py-1 font-mono">{pt.xLabel}</td>
                          <td className="py-1 font-mono">{pt.utility}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </details>
              </>
            )}
          </figure>
        </Card>

        {/* (d) ZOPA & BATNA Band */}
        <Card className="space-y-3">
          <figure role="region" aria-label={t("negotiation.charts.zopaBandTitle")} className="space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 className="text-sm font-semibold text-white">
                  {t("negotiation.charts.zopaBandTitle")}
                </h3>
                <figcaption className="text-xs text-slate-400">
                  {t("negotiation.charts.zopaBandSubtitle")}
                </figcaption>
              </div>
              <Badge
                variant={
                  zopa.status === "CALCULATED"
                    ? "success"
                    : zopa.status === "INSUFFICIENT_DATA"
                      ? "warning"
                      : "default"
                }
              >
                {zopa.status}
              </Badge>
            </div>

            {primaryNumericIssue && (
              <div className="flex flex-wrap gap-3 text-xs text-slate-300">
                <span>
                  Target: <strong className="font-mono text-emerald-300">{String(primaryNumericIssue.target_value)} {currency}</strong>
                </span>
                <span>
                  Reservation: <strong className="font-mono text-amber-300">{String(primaryNumericIssue.reservation_value)} {currency}</strong>
                </span>
                {zopa.single_issue_range && (
                  <span>
                    ZOPA:{" "}
                    <strong className="font-mono text-teal-300">
                      {zopa.single_issue_range.min} – {zopa.single_issue_range.max} {currency}
                    </strong>
                  </span>
                )}
              </div>
            )}

            <div dir="ltr" className="h-48 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={zopaBandData} layout="vertical" margin={{ top: 8, right: 16, bottom: 8, left: 20 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis type="number" domain={[0, 1]} stroke="#94a3b8" fontSize={11} />
                  <YAxis type="category" dataKey="label" width={110} stroke="#94a3b8" fontSize={11} />
                  <Tooltip
                    contentStyle={{ backgroundColor: "#0f172a", borderColor: "#334155", fontSize: 12 }}
                  />
                  <ReferenceArea x1={batnaUtility} x2={1} fill="#14b8a6" fillOpacity={0.08} />
                  <ReferenceLine x={batnaUtility} stroke="#f59e0b" strokeDasharray="4 4" />
                  <Bar dataKey="value" name="Utility" radius={[0, 4, 4, 0]}>
                    {zopaBandData.map((entry) => (
                      <Cell
                        key={entry.label}
                        fill={
                          entry.kind === "batna"
                            ? "#f59e0b"
                            : entry.kind === "infeasible"
                              ? "#f43f5e"
                              : "#6366f1"
                        }
                      />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
            <details className="text-xs text-slate-300">
              <summary className="cursor-pointer text-indigo-300 hover:underline">
                {t("negotiation.charts.accessibleDataSummary")}
              </summary>
              <p className="mt-1.5 text-slate-300">{zopa.explanation}</p>
              <table className="mt-2 w-full text-start text-xs">
                <thead>
                  <tr className="border-b border-slate-800 text-slate-400">
                    <th className="py-1">Benchmark</th>
                    <th className="py-1">Utility Score</th>
                  </tr>
                </thead>
                <tbody>
                  {zopaBandData.map((row) => (
                    <tr key={row.label} className="border-b border-slate-900">
                      <td className="py-1">{row.label}</td>
                      <td className="py-1 font-mono">{row.value}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </details>
          </figure>
        </Card>
      </div>
    </section>
  );
}
