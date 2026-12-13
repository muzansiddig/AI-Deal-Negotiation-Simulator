import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import {
  Building2,
  CheckCircle2,
  Globe,
  LogIn,
  Play,
  RotateCcw,
  Send,
  ShieldAlert,
  Sparkles,
  XCircle,
} from "lucide-react";
import {
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { apiRequest } from "@/lib/apiClient";
import { setAppLanguage, type SupportedLanguage } from "@/i18n";
import { Alert, Badge, Button, Card, Input } from "@/components/ui";

interface DemoScenarioMeta {
  seed: number;
  code: string;
  title_en: string;
  title_ar: string;
  summary_en: string;
  summary_ar: string;
}

interface DemoAgentMeta {
  id: string;
  label_en: string;
  label_ar: string;
  description_en: string;
  description_ar: string;
}

interface DemoDomainIssue {
  key: string;
  label_en: string;
  label_ar: string;
  values: string[];
}

interface DemoBuyerProfile {
  weights: number[];
  evals: number[][];
  reservation: number;
}

interface DemoTurn {
  turn: number;
  actor: "ai" | "human" | "buyer_ai" | "supplier_ai";
  agent_name?: string;
  kind: "offer" | "accept" | "walk";
  bid: number[] | null;
  terms: Record<string, string> | null;
  text: string;
  your_utility: number | null;
  their_utility?: number | null;
}

interface DemoDebrief {
  agreed: boolean;
  deal_terms: Record<string, string> | null;
  my_utility: number | null;
  their_utility: number | null;
  your_reservation: number;
  their_reservation: number;
  pareto_distance: number | null;
  value_left_on_table: number | null;
  missed_deal?: boolean;
  nash_reference: {
    your_utility: number;
    their_utility: number;
    terms: Record<string, string>;
  } | null;
  pareto_frontier: Array<{
    your_utility: number;
    their_utility: number;
    terms: Record<string, string>;
  }>;
  feasible_points: Array<{ your_utility: number; their_utility: number }>;
  insights: string[];
}

interface DemoSessionState {
  seed: number;
  opponent_agent: string;
  max_steps: number;
  lang: SupportedLanguage;
  domain: DemoDomainIssue[];
  your_profile: DemoBuyerProfile;
  prior_human_bids: number[][];
  turns: DemoTurn[];
  current_offer: DemoTurn | null;
  steps_used: number;
  steps_remaining: number;
  done: boolean;
  agreed: boolean;
  injection_blocked: boolean;
  injection_notice?: string;
  debrief: DemoDebrief | null;
}

interface AutoMatchResponse {
  seed: number;
  agent_a: string;
  agent_b: string;
  max_steps: number;
  domain: DemoDomainIssue[];
  agreed: boolean;
  steps: number;
  turns: DemoTurn[];
  debrief: DemoDebrief;
}

function pct(val: number | null | undefined): string {
  if (val === null || val === undefined || Number.isNaN(val)) return "—";
  return `${Math.round(val * 100)}%`;
}

export function PublicDemoPage() {
  const { t, i18n } = useTranslation();
  const lang: SupportedLanguage = i18n.language === "ar" ? "ar" : "en";

  const [scenarios, setScenarios] = useState<DemoScenarioMeta[]>([]);
  const [agents, setAgents] = useState<DemoAgentMeta[]>([]);
  const [seed, setSeed] = useState<number>(901);
  const [opponentAgent, setOpponentAgent] = useState<string>("NexaAgent");
  const [maxSteps, setMaxSteps] = useState<number>(20);

  const [session, setSession] = useState<DemoSessionState | null>(null);
  const [autoMatch, setAutoMatch] = useState<AutoMatchResponse | null>(null);
  const [draftBid, setDraftBid] = useState<number[]>([0, 0, 0, 0]);
  const [messageText, setMessageText] = useState<string>("");
  const [loading, setLoading] = useState<boolean>(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const startSession = async (
    nextSeed = seed,
    nextOpponent = opponentAgent,
    nextSteps = maxSteps,
    nextLang = lang,
  ) => {
    setLoading(true);
    setErrorMsg(null);
    setAutoMatch(null);
    try {
      const res = await apiRequest<DemoSessionState>("/demo/start", {
        method: "POST",
        skipAuth: true,
        body: JSON.stringify({
          seed: nextSeed,
          opponent_agent: nextOpponent,
          max_steps: nextSteps,
          lang: nextLang,
        }),
      });
      setSession(res);
      // Pre-select the buyer's highest-utility option for each issue as a smart opening draft
      const bestIndices = res.your_profile.evals.map((row) => {
        let bestIdx = 0;
        let bestVal = -1;
        row.forEach((v, idx) => {
          if (v > bestVal) {
            bestVal = v;
            bestIdx = idx;
          }
        });
        return bestIdx;
      });
      setDraftBid(bestIndices);
      setMessageText("");
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to initialize simulator");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const meta = await apiRequest<{ scenarios: DemoScenarioMeta[]; agents: DemoAgentMeta[] }>(
          "/demo/scenarios",
          { skipAuth: true },
        );
        if (!active) return;
        setScenarios(meta.scenarios);
        setAgents(meta.agents);
      } catch {
        // Non-fatal: defaults remain usable
      }
      if (active) {
        await startSession(901, "NexaAgent", 20, lang);
      }
    })();
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const submitAction = async (action: "offer" | "accept" | "walk") => {
    if (!session || session.done) return;
    setLoading(true);
    setErrorMsg(null);
    try {
      const res = await apiRequest<DemoSessionState>("/demo/step", {
        method: "POST",
        skipAuth: true,
        body: JSON.stringify({
          seed: session.seed,
          opponent_agent: session.opponent_agent,
          max_steps: session.max_steps,
          lang,
          prior_human_bids: session.prior_human_bids,
          action,
          bid: action === "offer" ? draftBid : undefined,
          message_text: messageText.trim() ? messageText.trim() : undefined,
        }),
      });
      setSession(res);
      if (!res.injection_blocked) {
        setMessageText("");
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Action failed");
    } finally {
      setLoading(false);
    }
  };

  const runAutoMatch = async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const res = await apiRequest<AutoMatchResponse>("/demo/auto-match", {
        method: "POST",
        skipAuth: true,
        body: JSON.stringify({
          seed,
          agent_a: "NexaAgent",
          agent_b: opponentAgent,
          max_steps: Math.max(maxSteps, 20),
          lang,
        }),
      });
      setAutoMatch(res);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Auto-match failed");
    } finally {
      setLoading(false);
    }
  };

  const draftUtility = useMemo(() => {
    if (!session) return 0;
    return session.your_profile.weights.reduce((acc, w, idx) => {
      const valIdx = draftBid[idx] ?? 0;
      const evalRow = session.your_profile.evals[idx] ?? [];
      return acc + w * (evalRow[valIdx] ?? 0);
    }, 0);
  }, [session, draftBid]);

  const activeDebrief = autoMatch ? autoMatch.debrief : session?.debrief ?? null;
  const activeTurns = autoMatch ? autoMatch.turns : session?.turns ?? [];
  const activeDomain = autoMatch ? autoMatch.domain : session?.domain ?? [];

  const issueLabelMap = useMemo(() => {
    const map: Record<string, string> = {};
    for (const iss of activeDomain) {
      map[iss.key] = lang === "ar" ? iss.label_ar : iss.label_en;
    }
    return map;
  }, [activeDomain, lang]);

  const selectedScenario = scenarios.find((s) => s.seed === seed);
  const selectedAgentMeta = agents.find((a) => a.id === opponentAgent);

  const frontierChartData = useMemo(() => {
    if (!activeDebrief) return [];
    return activeDebrief.pareto_frontier.map((p) => ({
      x: Math.round(p.your_utility * 100),
      y: Math.round(p.their_utility * 100),
    }));
  }, [activeDebrief]);

  const feasibleChartData = useMemo(() => {
    if (!activeDebrief) return [];
    return activeDebrief.feasible_points.map((p) => ({
      x: Math.round(p.your_utility * 100),
      y: Math.round(p.their_utility * 100),
    }));
  }, [activeDebrief]);

  const nashChartData = useMemo(() => {
    if (!activeDebrief?.nash_reference) return [];
    return [
      {
        x: Math.round(activeDebrief.nash_reference.your_utility * 100),
        y: Math.round(activeDebrief.nash_reference.their_utility * 100),
      },
    ];
  }, [activeDebrief]);

  const dealChartData = useMemo(() => {
    if (!activeDebrief?.agreed || activeDebrief.my_utility === null || activeDebrief.their_utility === null) {
      return [];
    }
    return [
      {
        x: Math.round(activeDebrief.my_utility * 100),
        y: Math.round(activeDebrief.their_utility * 100),
      },
    ];
  }, [activeDebrief]);

  const actorLabel = (turn: DemoTurn) => {
    if (turn.actor === "human") return t("demo.actorYou");
    if (turn.actor === "ai") return t("demo.actorAi");
    if (turn.actor === "buyer_ai") return t("demo.actorBuyerAi");
    return t("demo.actorSupplierAi");
  };

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      <header className="border-b border-slate-800 bg-slate-900/80 backdrop-blur">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-500 to-teal-500 text-white">
              <Building2 className="h-5 w-5" aria-hidden="true" />
            </div>
            <div>
              <h1 className="text-base font-bold text-white">{t("brand.name")}</h1>
              <p className="text-xs text-slate-400">{t("brand.subtitle")}</p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={() => setAppLanguage(lang === "ar" ? "en" : "ar")}
              aria-label={t("nav.language")}
              data-testid="demo-language-switcher"
            >
              <Globe className="h-4 w-4" aria-hidden="true" />
              {lang === "ar" ? t("nav.switchToEn") : t("nav.switchToAr")}
            </Button>
            <Link
              to="/auth"
              className="inline-flex items-center gap-1.5 rounded-lg border border-indigo-500/40 bg-indigo-500/15 px-3 py-1.5 text-xs font-medium text-indigo-200 transition hover:bg-indigo-500/25"
            >
              <LogIn className="h-3.5 w-3.5" aria-hidden="true" />
              {t("demo.backToAuth")}
            </Link>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-7xl space-y-6 px-4 py-6 sm:px-6">
        <section className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-2xl font-bold text-white">{t("demo.title")}</h2>
            <Badge variant="info">Nexa Engine v2</Badge>
          </div>
          <p className="max-w-3xl text-sm text-slate-400">{t("demo.subtitle")}</p>
        </section>

        {/* Configuration Bar */}
        <Card className="space-y-4">
          <div className="grid gap-3 md:grid-cols-3">
            <div>
              <label htmlFor="demo-scenario" className="mb-1 block text-xs font-medium text-slate-300">
                {t("demo.scenarioLabel")}
              </label>
              <select
                id="demo-scenario"
                aria-label={t("demo.scenarioLabel")}
                value={seed}
                onChange={(e) => {
                  const next = Number(e.target.value);
                  setSeed(next);
                  void startSession(next, opponentAgent, maxSteps, lang);
                }}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-indigo-500 focus:outline-none"
              >
                {scenarios.map((s) => (
                  <option key={s.seed} value={s.seed}>
                    {lang === "ar" ? s.title_ar : s.title_en}
                  </option>
                ))}
              </select>
              {selectedScenario && (
                <p className="mt-1 text-xs text-slate-400">
                  {lang === "ar" ? selectedScenario.summary_ar : selectedScenario.summary_en}
                </p>
              )}
            </div>

            <div>
              <label htmlFor="demo-opponent" className="mb-1 block text-xs font-medium text-slate-300">
                {t("demo.opponentLabel")}
              </label>
              <select
                id="demo-opponent"
                aria-label={t("demo.opponentLabel")}
                value={opponentAgent}
                onChange={(e) => {
                  const next = e.target.value;
                  setOpponentAgent(next);
                  void startSession(seed, next, maxSteps, lang);
                }}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-indigo-500 focus:outline-none"
              >
                {agents.map((a) => (
                  <option key={a.id} value={a.id}>
                    {lang === "ar" ? a.label_ar : a.label_en}
                  </option>
                ))}
              </select>
              {selectedAgentMeta && (
                <p className="mt-1 text-xs text-slate-400">
                  {lang === "ar" ? selectedAgentMeta.description_ar : selectedAgentMeta.description_en}
                </p>
              )}
            </div>

            <div>
              <label htmlFor="demo-horizon" className="mb-1 block text-xs font-medium text-slate-300">
                {t("demo.horizonLabel")}
              </label>
              <select
                id="demo-horizon"
                aria-label={t("demo.horizonLabel")}
                value={maxSteps}
                onChange={(e) => {
                  const next = Number(e.target.value);
                  setMaxSteps(next);
                  void startSession(seed, opponentAgent, next, lang);
                }}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-indigo-500 focus:outline-none"
              >
                {[12, 20, 40].map((steps) => (
                  <option key={steps} value={steps}>
                    {t("demo.turnsOption", { count: steps })}
                  </option>
                ))}
              </select>
              <div className="mt-2 flex flex-wrap gap-2">
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  disabled={loading}
                  onClick={() => void startSession(seed, opponentAgent, maxSteps, lang)}
                >
                  <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                  {t("demo.startNew")}
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="primary"
                  disabled={loading}
                  onClick={() => void runAutoMatch()}
                  data-testid="demo-auto-match-btn"
                >
                  <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
                  {loading && autoMatch ? t("demo.runningAutoMatch") : t("demo.watchAutoMatch")}
                </Button>
              </div>
            </div>
          </div>
        </Card>

        {errorMsg && <Alert variant="error" message={errorMsg} />}

        {session?.injection_blocked && session.injection_notice && (
          <div className="flex items-start gap-2.5 rounded-xl border border-amber-500/40 bg-amber-500/10 p-4 text-sm text-amber-200">
            <ShieldAlert className="mt-0.5 h-5 w-5 shrink-0 text-amber-400" aria-hidden="true" />
            <span>{session.injection_notice}</span>
          </div>
        )}

        <div className="grid gap-6 lg:grid-cols-12">
          {/* Interactive Offer Builder */}
          <div className="space-y-4 lg:col-span-5">
            {session && !autoMatch && (
              <Card className="space-y-4">
                <div className="flex items-center justify-between gap-2">
                  <h3 className="text-base font-semibold text-white">{t("demo.yourOfferTitle")}</h3>
                  <Badge variant={session.done ? (session.agreed ? "success" : "warning") : "info"}>
                    {session.done
                      ? session.agreed
                        ? t("demo.outcomeAgreed")
                        : t("demo.outcomeNoDeal")
                      : `${t("demo.turnsLeft")}: ${session.steps_remaining}`}
                  </Badge>
                </div>

                {/* Utility & BATNA Strip */}
                <div className="grid grid-cols-3 gap-2 text-center">
                  <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-2.5">
                    <div className="text-[11px] text-slate-400">{t("demo.yourUtility")}</div>
                    <div
                      className={`mt-0.5 text-lg font-bold ${
                        draftUtility >= session.your_profile.reservation ? "text-emerald-400" : "text-rose-400"
                      }`}
                    >
                      {pct(draftUtility)}
                    </div>
                  </div>
                  <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-2.5">
                    <div className="text-[11px] text-slate-400">{t("demo.yourFloor")}</div>
                    <div className="mt-0.5 text-lg font-bold text-amber-300">
                      {pct(session.your_profile.reservation)}
                    </div>
                  </div>
                  <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-2.5">
                    <div className="text-[11px] text-slate-400">{t("demo.counterpartyOfferValue")}</div>
                    <div className="mt-0.5 text-lg font-bold text-indigo-300">
                      {pct(session.current_offer?.your_utility)}
                    </div>
                  </div>
                </div>

                {draftUtility < session.your_profile.reservation && !session.done && (
                  <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 px-3 py-2 text-xs text-amber-200">
                    {t("demo.belowFloorWarning")}
                  </div>
                )}

                {/* Multi-Issue Selectors */}
                <div className="space-y-3">
                  {session.domain.map((issue, issueIdx) => {
                    const weightPct = Math.round((session.your_profile.weights[issueIdx] ?? 0) * 100);
                    const evalRow = session.your_profile.evals[issueIdx] ?? [];
                    return (
                      <div key={issue.key} className="space-y-1.5">
                        <div className="flex items-center justify-between text-xs">
                          <span className="font-medium text-slate-200">
                            {lang === "ar" ? issue.label_ar : issue.label_en}
                          </span>
                          <span className="text-slate-400">{weightPct}%</span>
                        </div>
                        <div className="grid grid-cols-5 gap-1.5">
                          {issue.values.map((val, valIdx) => {
                            const selected = draftBid[issueIdx] === valIdx;
                            const prefScore = Math.round((evalRow[valIdx] ?? 0) * 100);
                            return (
                              <button
                                key={val}
                                type="button"
                                disabled={session.done || loading}
                                onClick={() => {
                                  const next = [...draftBid];
                                  next[issueIdx] = valIdx;
                                  setDraftBid(next);
                                }}
                                className={`rounded-lg border px-1.5 py-2 text-center text-xs transition ${
                                  selected
                                    ? "border-indigo-400 bg-indigo-500/25 font-semibold text-white"
                                    : "border-slate-800 bg-slate-950 text-slate-300 hover:border-slate-700"
                                } disabled:opacity-50`}
                              >
                                <div>{val}</div>
                                <div className="text-[10px] text-slate-400">{prefScore}%</div>
                              </button>
                            );
                          })}
                        </div>
                      </div>
                    );
                  })}
                </div>

                {/* Optional message to test prompt-injection guardrail */}
                <div>
                  <label htmlFor="demo-message" className="mb-1 block text-xs font-medium text-slate-300">
                    {t("demo.optionalMessageLabel")}
                  </label>
                  <Input
                    id="demo-message"
                    value={messageText}
                    disabled={session.done || loading}
                    onChange={(e) => setMessageText(e.target.value)}
                    placeholder={t("demo.optionalMessagePlaceholder")}
                  />
                </div>

                <div className="flex flex-wrap gap-2">
                  <Button
                    type="button"
                    variant="primary"
                    disabled={session.done || loading}
                    onClick={() => void submitAction("offer")}
                    className="flex-1"
                    data-testid="demo-send-offer-btn"
                  >
                    <Send className="h-4 w-4" aria-hidden="true" />
                    {t("demo.sendOffer")}
                  </Button>
                  <Button
                    type="button"
                    variant="secondary"
                    disabled={session.done || loading || !session.current_offer}
                    onClick={() => void submitAction("accept")}
                    data-testid="demo-accept-btn"
                  >
                    <CheckCircle2 className="h-4 w-4 text-emerald-400" aria-hidden="true" />
                    {t("demo.acceptOffer")}
                  </Button>
                  <Button
                    type="button"
                    variant="danger"
                    disabled={session.done || loading}
                    onClick={() => void submitAction("walk")}
                    data-testid="demo-walk-btn"
                  >
                    <XCircle className="h-4 w-4" aria-hidden="true" />
                    {t("demo.walkAway")}
                  </Button>
                </div>

                {!session.done && (
                  <p className="text-xs text-slate-500">{t("demo.hiddenNotice")}</p>
                )}
              </Card>
            )}

            {autoMatch && (
              <Card className="space-y-3">
                <div className="flex items-center justify-between">
                  <h3 className="text-base font-semibold text-white">{t("demo.watchAutoMatch")}</h3>
                  <Badge variant={autoMatch.agreed ? "success" : "warning"}>
                    {autoMatch.agreed ? t("demo.outcomeAgreed") : t("demo.outcomeNoDeal")}
                  </Badge>
                </div>
                <p className="text-xs text-slate-400">
                  {autoMatch.agent_a} vs {autoMatch.agent_b} • {autoMatch.steps} steps
                </p>
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  onClick={() => void startSession(seed, opponentAgent, maxSteps, lang)}
                >
                  <Play className="h-3.5 w-3.5" aria-hidden="true" />
                  {t("demo.startNew")}
                </Button>
              </Card>
            )}
          </div>

          {/* Transcript & Post-Session Debrief */}
          <div className="space-y-4 lg:col-span-7">
            <Card className="space-y-3">
              <h3 className="text-base font-semibold text-white">{t("demo.timelineTitle")}</h3>
              <div className="max-h-80 space-y-2.5 overflow-y-auto pe-1">
                {activeTurns.map((turn) => {
                  const isMine = turn.actor === "human" || turn.actor === "buyer_ai";
                  return (
                    <div
                      key={`${turn.turn}-${turn.actor}`}
                      className={`rounded-xl border p-3 ${
                        isMine
                          ? "border-indigo-500/30 bg-indigo-500/10"
                          : "border-slate-800 bg-slate-950/70"
                      }`}
                    >
                      <div className="mb-1 flex flex-wrap items-center justify-between gap-2 text-xs">
                        <span className="font-semibold text-slate-200">
                          #{turn.turn} · {actorLabel(turn)}
                        </span>
                        <div className="flex items-center gap-2">
                          {turn.your_utility !== null && (
                            <span className="text-slate-400">
                              {t("demo.yourUtility")}: <strong className="text-white">{pct(turn.your_utility)}</strong>
                            </span>
                          )}
                          <Badge
                            variant={
                              turn.kind === "accept" ? "success" : turn.kind === "walk" ? "warning" : "default"
                            }
                          >
                            {turn.kind === "accept"
                              ? t("demo.actionAccept")
                              : turn.kind === "walk"
                                ? t("demo.actionWalk")
                                : t("demo.actionOffer")}
                          </Badge>
                        </div>
                      </div>
                      <p className="text-sm text-slate-200">{turn.text}</p>
                      {turn.terms && (
                        <div className="mt-2 flex flex-wrap gap-1.5">
                          {Object.entries(turn.terms).map(([k, v]) => (
                            <span
                              key={k}
                              className="rounded-md border border-slate-700/70 bg-slate-900 px-2 py-0.5 text-[11px] text-slate-300"
                            >
                              {issueLabelMap[k] ?? k}: <strong>{v}</strong>
                            </span>
                          ))}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            </Card>

            {/* Post-Session Debrief (ONLY rendered when session has concluded) */}
            {activeDebrief && (
              <Card className="space-y-4 border-teal-500/30" data-testid="demo-debrief-card">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 className="text-base font-semibold text-white">{t("demo.debriefTitle")}</h3>
                  <Badge variant={activeDebrief.agreed ? "success" : "warning"}>
                    {activeDebrief.agreed ? t("demo.outcomeAgreed") : t("demo.outcomeNoDeal")}
                  </Badge>
                </div>

                <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                  <div className="rounded-lg border border-slate-800 bg-slate-950 p-3">
                    <div className="text-xs text-slate-400">{t("demo.yourFinalScore")}</div>
                    <div className="mt-1 text-xl font-bold text-emerald-400">
                      {pct(activeDebrief.my_utility)}
                    </div>
                  </div>
                  <div className="rounded-lg border border-slate-800 bg-slate-950 p-3">
                    <div className="text-xs text-slate-400">{t("demo.theirFinalScore")}</div>
                    <div className="mt-1 text-xl font-bold text-indigo-400">
                      {pct(activeDebrief.their_utility)}
                    </div>
                  </div>
                  <div className="rounded-lg border border-slate-800 bg-slate-950 p-3">
                    <div className="text-xs text-slate-400">{t("demo.valueLeft")}</div>
                    <div className="mt-1 text-xl font-bold text-amber-300">
                      {pct(activeDebrief.value_left_on_table)}
                    </div>
                  </div>
                  <div className="rounded-lg border border-slate-800 bg-slate-950 p-3">
                    <div className="text-xs text-slate-400">{t("demo.paretoDistance")}</div>
                    <div className="mt-1 text-xl font-bold text-teal-300">
                      {activeDebrief.pareto_distance !== null
                        ? activeDebrief.pareto_distance.toFixed(3)
                        : "—"}
                    </div>
                  </div>
                </div>

                {/* Coaching Insights */}
                <div className="space-y-1.5">
                  <h4 className="text-xs font-semibold uppercase tracking-wide text-slate-400">
                    {t("demo.coachingInsights")}
                  </h4>
                  <ul className="space-y-1.5 text-sm text-slate-200">
                    {activeDebrief.insights.map((line, idx) => (
                      <li key={idx} className="rounded-lg border border-slate-800 bg-slate-950/70 px-3 py-2">
                        {line}
                      </li>
                    ))}
                  </ul>
                </div>

                {/* Pareto Frontier & Joint Outcome Chart */}
                <figure role="region" aria-label={t("demo.paretoChartTitle")} className="space-y-2">
                  <figcaption>
                    <div className="text-sm font-medium text-white">{t("demo.paretoChartTitle")}</div>
                    <div className="text-xs text-slate-400">{t("demo.paretoChartSubtitle")}</div>
                  </figcaption>
                  <div className="h-64 w-full rounded-xl border border-slate-800 bg-slate-950 p-2">
                    <ResponsiveContainer width="100%" height="100%">
                      <ScatterChart margin={{ top: 10, right: 16, bottom: 16, left: 0 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                        <XAxis
                          type="number"
                          dataKey="x"
                          domain={[0, 100]}
                          name={t("demo.chartYourAxis")}
                          unit="%"
                          stroke="#94a3b8"
                          fontSize={11}
                        />
                        <YAxis
                          type="number"
                          dataKey="y"
                          domain={[0, 100]}
                          name={t("demo.chartTheirAxis")}
                          unit="%"
                          stroke="#94a3b8"
                          fontSize={11}
                        />
                        <Tooltip
                          cursor={{ strokeDasharray: "3 3" }}
                          contentStyle={{
                            backgroundColor: "#0f172a",
                            borderColor: "#334155",
                            borderRadius: "8px",
                            fontSize: "12px",
                          }}
                        />
                        <Legend wrapperStyle={{ fontSize: "11px" }} />
                        <Scatter name={t("demo.legendFeasible")} data={feasibleChartData} fill="#475569" />
                        <Scatter
                          name={t("demo.legendFrontier")}
                          data={frontierChartData}
                          fill="#14b8a6"
                          line={{ stroke: "#14b8a6", strokeWidth: 2 }}
                        />
                        <Scatter name={t("demo.legendNash")} data={nashChartData} fill="#f59e0b" />
                        {dealChartData.length > 0 && (
                          <Scatter name={t("demo.legendDeal")} data={dealChartData} fill="#6366f1" />
                        )}
                      </ScatterChart>
                    </ResponsiveContainer>
                  </div>
                </figure>
              </Card>
            )}
          </div>
        </div>
      </main>
    </div>
  );
}
