import { db, getAllRoundsLog, getApprovals, getDeals } from './db.js';
import { analyzeRoundBehavior } from './simulator.js';

export function computeUserAnalytics(userId) {
  const deals = getDeals(userId);
  const approvals = getApprovals(userId);
  const roundsLog = getAllRoundsLog(userId, 200);

  const evaluated = deals.filter((d) => d.evaluation);
  const closedWon = deals.filter((d) => d.status === 'closed_won');
  const atRisk = deals.filter((d) => d.status === 'at_risk');

  const avgScore = evaluated.length
    ? Math.round(evaluated.reduce((s, d) => s + (d.evaluation.score || 0), 0) / evaluated.length)
    : 0;

  const totalTargetPipeline = Math.round(deals.reduce((s, d) => s + (Number(d.targetPrice) || 0), 0));
  const totalClosedValue = Math.round(closedWon.reduce((s, d) => s + (Number(d.offeredPrice) || 0), 0));

  // Total BATNA surplus captured on closed or evaluated deals
  const estimatedSurplus = Math.round(
    deals.reduce((sum, d) => {
      const price = d.status === 'closed_won' ? d.offeredPrice : d.evaluation?.recommendedCounterOffer;
      if (!price) return sum;
      const surplus = d.role === 'seller' ? price - d.walkAwayPrice : d.walkAwayPrice - price;
      return sum + Math.max(0, surplus);
    }, 0)
  );

  const verdictDistribution = { ACCEPT: 0, COUNTER: 0, WALK_AWAY: 0, ESCALATE: 0 };
  let injectionAlerts = 0;

  for (const d of evaluated) {
    const v = d.evaluation.verdict;
    if (v in verdictDistribution) verdictDistribution[v] += 1;
    if (d.evaluation.intake?.rawNotesSecurity?.injectionDetected) injectionAlerts += 1;
  }
  for (const r of roundsLog) {
    if (r.injectionDetected) injectionAlerts += 1;
  }

  // Average gap reduction across simulated deals
  const simulatedDeals = deals.filter((d) => d.simulation?.rounds?.length > 0);
  const avgGapReduction = simulatedDeals.length
    ? Math.round(
        simulatedDeals.reduce((sum, d) => sum + analyzeRoundBehavior(d, d.simulation.rounds).gapReductionPercent, 0) /
          simulatedDeals.length
      )
    : 0;

  const approvalStats = {
    pending: approvals.filter((a) => a.status === 'pending').length,
    approved: approvals.filter((a) => a.status === 'approved').length,
    rejected: approvals.filter((a) => a.status === 'rejected').length
  };

  // Strategy leaderboard from saved comparisons
  const compRows = db.prepare('SELECT result_json FROM strategy_comparisons WHERE user_id = ?').all(userId);
  const stratAgg = {};
  for (const row of compRows) {
    const parsed = JSON.parse(row.result_json);
    for (const s of parsed.strategies || []) {
      if (!stratAgg[s.strategyId]) {
        stratAgg[s.strategyId] = { strategyId: s.strategyId, strategyName: s.strategyName, runs: 0, wins: 0, totalScore: 0 };
      }
      stratAgg[s.strategyId].runs += 1;
      stratAgg[s.strategyId].totalScore += s.compositeScore || 0;
      if (parsed.bestStrategyId === s.strategyId) stratAgg[s.strategyId].wins += 1;
    }
  }
  const strategyLeaderboard = Object.values(stratAgg)
    .map((s) => ({
      ...s,
      avgScore: Math.round(s.totalScore / Math.max(1, s.runs)),
      winRatePercent: Math.round((s.wins / Math.max(1, s.runs)) * 100)
    }))
    .sort((a, b) => b.avgScore - a.avgScore);

  const winRatePercent = deals.length > 0 ? Math.round((closedWon.length / deals.length) * 100) : 0;

  return {
    generatedAt: new Date().toISOString(),
    summary: {
      totalDeals: deals.length,
      evaluatedDeals: evaluated.length,
      closedWonDeals: closedWon.length,
      atRiskDeals: atRisk.length,
      winRatePercent,
      avgDealScore: avgScore,
      totalTargetPipeline,
      totalClosedValue,
      estimatedSurplus,
      totalNegotiationRounds: roundsLog.length,
      avgGapReductionPercent: avgGapReduction,
      injectionAlertsBlocked: injectionAlerts
    },
    verdictDistribution,
    approvalStats,
    strategyLeaderboard,
    recentRounds: roundsLog.slice(0, 30)
  };
}
