import { analyzeFinancials, formatMoney, normalizeDealIntake } from './deal-engine.js';
import { sanitizePromptInput } from './security.js';

export const PERSONA_PRESETS = {
  tough_procurement: {
    key: 'tough_procurement',
    name: 'Tough Procurement Officer',
    aggressiveness: 72,
    flexibility: 38,
    budgetStrictness: 78,
    patienceRounds: 6,
    style: 'Firm, budget-conscious, scrutinizes discounts and asks for extended payment terms.'
  },
  collaborative_partner: {
    key: 'collaborative_partner',
    name: 'Collaborative Executive Partner',
    aggressiveness: 30,
    flexibility: 78,
    budgetStrictness: 45,
    patienceRounds: 7,
    style: 'Value-focused, open to win-win packaging, trades contract length for fair pricing.'
  },
  aggressive_investor: {
    key: 'aggressive_investor',
    name: 'Aggressive Deal Maker',
    aggressiveness: 88,
    flexibility: 30,
    budgetStrictness: 84,
    patienceRounds: 4,
    style: 'High-pressure, tests your BATNA early, uses competing quotes and tight deadlines.'
  },
  custom: {
    key: 'custom',
    name: 'Custom Counterparty Profile',
    aggressiveness: 55,
    flexibility: 55,
    budgetStrictness: 60,
    patienceRounds: 5,
    style: 'User-customized negotiation counterpart.'
  }
};

export const SCENARIO_TEMPLATES = [
  {
    id: 'scen_saas_renewal',
    name: 'Enterprise SaaS Renewal',
    category: 'B2B SaaS',
    title: 'Enterprise SaaS Annual Renewal — Acme Corp',
    counterparty: 'Acme Corp',
    contactName: 'Sarah Chen',
    contactEmail: 'sarah.chen@acmecorp.example.com',
    contactRole: 'VP of Procurement',
    role: 'seller',
    currency: 'USD',
    offeredPrice: 74000,
    targetPrice: 96000,
    walkAwayPrice: 82000,
    costBasis: 42000,
    contractMonths: 12,
    paymentTerms: 'Net-60',
    maxDiscountPercent: 15,
    minMarginPercent: 40,
    timelineDays: 21,
    urgency: 'high',
    persona: 'tough_procurement',
    notes: 'Counterparty requested a 23% renewal discount citing Q4 budget freeze, while asking for 25 extra seats and priority SLA.'
  },
  {
    id: 'scen_cloud_vendor',
    name: 'Cloud Vendor Procurement',
    category: 'IT Procurement',
    title: 'Cloud Infrastructure 2-Year Vendor Contract',
    counterparty: 'Stratos Cloud Systems',
    contactName: 'Marcus Vance',
    contactEmail: 'm.vance@stratoscloud.example.com',
    contactRole: 'Enterprise Account Director',
    role: 'buyer',
    currency: 'USD',
    offeredPrice: 145000,
    targetPrice: 112000,
    walkAwayPrice: 128000,
    costBasis: 0,
    contractMonths: 24,
    paymentTerms: 'Annual Upfront',
    maxDiscountPercent: 15,
    minMarginPercent: 0,
    timelineDays: 14,
    urgency: 'medium',
    persona: 'collaborative_partner',
    notes: 'Vendor quoted $145k/yr with 8% annual uplift cap. Competitor alternative is $118k/yr with equivalent SOC2 compliance.'
  },
  {
    id: 'scen_ai_retainer',
    name: 'AI Automation Retainer',
    category: 'Consulting',
    title: 'AI Workflow Automation Retainer (6 Months)',
    counterparty: 'Nova Retail Group',
    contactName: 'Omar Haddad',
    contactEmail: 'omar.haddad@novaretail.example.com',
    contactRole: 'Chief Digital Officer',
    role: 'seller',
    currency: 'USD',
    offeredPrice: 48000,
    targetPrice: 54000,
    walkAwayPrice: 42000,
    costBasis: 21000,
    contractMonths: 6,
    paymentTerms: 'Net-30',
    maxDiscountPercent: 12,
    minMarginPercent: 45,
    timelineDays: 10,
    urgency: 'low',
    persona: 'aggressive_investor',
    notes: 'Strong strategic fit and fast close potential. Client wants 3 custom n8n workflows plus bi-weekly optimization.'
  },
  {
    id: 'scen_supply_chain',
    name: 'Bulk Hardware Supply Contract',
    category: 'Supply Chain',
    title: 'Industrial IoT Sensors Bulk Supply (5,000 Units)',
    counterparty: 'Vanguard Electronics Ltd',
    contactName: 'Elena Rostova',
    contactEmail: 'elena@vanguard.example.com',
    contactRole: 'Head of Global Sales',
    role: 'buyer',
    currency: 'USD',
    offeredPrice: 265000,
    targetPrice: 215000,
    walkAwayPrice: 238000,
    costBasis: 0,
    contractMonths: 12,
    paymentTerms: 'Net-60',
    maxDiscountPercent: 15,
    minMarginPercent: 0,
    timelineDays: 30,
    urgency: 'low',
    persona: 'tough_procurement',
    notes: 'Supplier demands 50% deposit and $53/unit. Competing factory offers $44/unit with 3-week longer lead time.'
  },
  {
    id: 'scen_license_buyout',
    name: 'Strategic IP License Buyout',
    category: 'M&A / Licensing',
    title: 'Perpetual Enterprise Platform Source License',
    counterparty: 'Apex Financial Holdings',
    contactName: 'Tariq Al-Mansoor',
    contactEmail: 'tariq@apexfin.example.com',
    contactRole: 'Managing Director',
    role: 'seller',
    currency: 'USD',
    offeredPrice: 310000,
    targetPrice: 420000,
    walkAwayPrice: 365000,
    costBasis: 165000,
    contractMonths: 36,
    paymentTerms: '50% Upfront / 50% Delivery',
    maxDiscountPercent: 10,
    minMarginPercent: 50,
    timelineDays: 25,
    urgency: 'medium',
    persona: 'aggressive_investor',
    notes: 'Counterparty wants exclusive vertical rights in MENA fintech. Requires strong IP protection and milestone payments.'
  }
];

function clamp(val, min, max) {
  return Math.max(min, Math.min(max, Number(val) || 0));
}

export function resolveCounterpartyProfile(deal, rawProfile = {}) {
  const presetKey = rawProfile.persona && PERSONA_PRESETS[rawProfile.persona] ? rawProfile.persona : 'tough_procurement';
  const base = PERSONA_PRESETS[presetKey];
  const isSeller = deal.role !== 'buyer';

  const aggressiveness = clamp(rawProfile.aggressiveness ?? base.aggressiveness, 0, 100);
  const flexibility = clamp(rawProfile.flexibility ?? base.flexibility, 0, 100);
  const budgetStrictness = clamp(rawProfile.budgetStrictness ?? base.budgetStrictness, 0, 100);
  const patienceRounds = Math.round(clamp(rawProfile.patienceRounds ?? base.patienceRounds, 2, 10));

  // Derive counterparty hidden reservation price from strictness if not explicitly provided
  let reservationPrice = Number(rawProfile.reservationPrice);
  if (!Number.isFinite(reservationPrice) || reservationPrice <= 0) {
    const stretchFactor = 0.08 + ((100 - budgetStrictness) / 100) * 0.22 + (flexibility / 100) * 0.08;
    const baseOffer = Number(deal.offeredPrice) || Number(deal.targetPrice) || 50000;
    reservationPrice = isSeller
      ? Math.round((baseOffer * (1 + stretchFactor)) / 50) * 50
      : Math.round((baseOffer * Math.max(0.55, 1 - stretchFactor)) / 50) * 50;
  }

  return {
    persona: presetKey,
    name: rawProfile.name || base.name,
    style: base.style,
    aggressiveness,
    flexibility,
    budgetStrictness,
    patienceRounds,
    reservationPrice
  };
}

/**
 * Quantitative round-by-round offer behavior analytics
 */
export function analyzeRoundBehavior(deal, rounds = []) {
  const isSeller = deal.role !== 'buyer';
  const initialOffer = Number(deal.offeredPrice) || 0;
  const target = Number(deal.targetPrice) || initialOffer;
  const initialGap = Math.abs(target - initialOffer);

  if (!Array.isArray(rounds) || rounds.length === 0) {
    return {
      totalRounds: 0,
      initialGap,
      currentGap: initialGap,
      gapReductionPercent: 0,
      userTotalConcession: 0,
      counterpartyTotalConcession: 0,
      concessionBalance: 'neutral',
      avgCounterpartyMovePerRound: 0,
      convergenceTrend: 'not_started',
      anchoringStrength: 'not_started',
      predictedSettlementPrice: Math.round((initialOffer + target) / 2),
      trajectory: []
    };
  }

  const trajectory = rounds.map((r) => ({
    round: r.round,
    userOffer: Number(r.userOffer),
    counterpartyOffer: Number(r.counterpartyOffer),
    gap: Math.abs(Number(r.userOffer) - Number(r.counterpartyOffer)),
    probability: Number(r.dealProbability) || 50
  }));

  const first = trajectory[0];
  const last = trajectory[trajectory.length - 1];
  const startGap = Math.max(1, Math.abs(first.userOffer - initialOffer));
  const currentGap = last.gap;
  const gapReductionPercent = Math.round(Math.max(0, Math.min(100, ((startGap - currentGap) / startGap) * 100)));

  const userTotalConcession = Math.round(
    isSeller ? Math.max(0, first.userOffer - last.userOffer) : Math.max(0, last.userOffer - first.userOffer)
  );
  const counterpartyTotalConcession = Math.round(
    isSeller
      ? Math.max(0, last.counterpartyOffer - initialOffer)
      : Math.max(0, initialOffer - last.counterpartyOffer)
  );

  let concessionBalance = 'balanced';
  if (counterpartyTotalConcession > userTotalConcession * 1.35) concessionBalance = 'favorable';
  else if (userTotalConcession > counterpartyTotalConcession * 1.35) concessionBalance = 'over_conceding';

  const avgCounterpartyMovePerRound = Math.round(counterpartyTotalConcession / rounds.length);

  let convergenceTrend = 'converging';
  if (trajectory.length >= 2) {
    const prevGap = trajectory[trajectory.length - 2].gap;
    if (currentGap === 0) convergenceTrend = 'closed';
    else if (currentGap >= prevGap) convergenceTrend = 'stalling';
    else if (prevGap - currentGap < startGap * 0.06) convergenceTrend = 'slowing';
  }

  const anchorDelta = isSeller
    ? (first.userOffer - deal.walkAwayPrice) / Math.max(1, Math.abs(target - deal.walkAwayPrice))
    : (deal.walkAwayPrice - first.userOffer) / Math.max(1, Math.abs(deal.walkAwayPrice - target));
  const anchoringStrength = anchorDelta >= 0.85 ? 'strong' : anchorDelta >= 0.5 ? 'moderate' : 'weak';

  const predictedSettlementPrice =
    currentGap === 0 ? last.counterpartyOffer : Math.round((last.userOffer * 0.45 + last.counterpartyOffer * 0.55) / 50) * 50;

  return {
    totalRounds: rounds.length,
    initialGap: Math.round(startGap),
    currentGap: Math.round(currentGap),
    gapReductionPercent,
    userTotalConcession,
    counterpartyTotalConcession,
    concessionBalance,
    avgCounterpartyMovePerRound,
    convergenceTrend,
    anchoringStrength,
    predictedSettlementPrice,
    trajectory
  };
}

/**
 * Deterministic customizable counterparty turn simulation
 */
export function runSingleSimulatedTurn({ deal, userMessage, userOffer, counterpartyProfile, history = [] }) {
  const profile = resolveCounterpartyProfile(deal, counterpartyProfile);
  const msgCheck = sanitizePromptInput(userMessage || '');
  const isSeller = deal.role !== 'buyer';
  const currency = deal.currency || 'USD';
  const roundNum = history.length + 1;

  const prevCounterOffer =
    history.length > 0 ? Number(history[history.length - 1].counterpartyOffer) : Number(deal.offeredPrice) || 0;
  const proposed = Number(userOffer) || Number(deal.targetPrice);

  const msgLower = msgCheck.sanitized.toLowerCase();
  const hasValueTrade =
    /upfront|annual|2[- ]?year|multi[- ]?year|sla|onboarding|bundle|phased|credits|guarantee|case study|مقدم|سنوي|ضمان|باقة|سنتين/.test(
      msgLower
    );
  const hasBenchmark = /market|benchmark|competitor|roi|value|data|سوق|منافس|عائد/.test(msgLower);
  const hasUrgency = /today|friday|deadline|quarter|walk away|alternative|batna|موعد|بديل|نهائي/.test(msgLower);

  // Base concession velocity driven by custom flexibility, aggressiveness, and strictness
  const baseRate =
    0.12 +
    (profile.flexibility / 100) * 0.34 -
    (profile.aggressiveness / 100) * 0.14 -
    (profile.budgetStrictness / 100) * 0.08;
  const persuasionBoost = (hasValueTrade ? 0.12 : 0) + (hasBenchmark ? 0.05 : 0) + (hasUrgency ? 0.04 : 0);
  const effectiveRate = clamp(baseRate + persuasionBoost, 0.08, 0.62);

  // Effective counterparty reservation adjusts slightly upward/downward if value trade-off is offered
  const effectiveReservation = hasValueTrade
    ? isSeller
      ? profile.reservationPrice * 1.04
      : profile.reservationPrice * 0.96
    : profile.reservationPrice;

  const userReachedCounterparty = isSeller ? proposed <= prevCounterOffer : proposed >= prevCounterOffer;
  const userInsideReservation = isSeller ? proposed <= effectiveReservation : proposed >= effectiveReservation;
  const gapToPrev = Math.abs(proposed - prevCounterOffer);
  const closeTolerance = Math.max(Math.abs(deal.targetPrice - deal.walkAwayPrice) * 0.18, prevCounterOffer * 0.03);

  let nextCounterOffer = prevCounterOffer;
  let status = 'active';
  let dealProbability = history.length > 0 ? Number(history[history.length - 1].dealProbability) || 55 : 55;

  if (userReachedCounterparty || (userInsideReservation && gapToPrev <= closeTolerance)) {
    nextCounterOffer = proposed;
    status = 'accepted';
    dealProbability = 97;
  } else if (roundNum > profile.patienceRounds && !userInsideReservation) {
    status = 'rejected';
    dealProbability = 12;
  } else {
    const rawTargetMove = prevCounterOffer + (proposed - prevCounterOffer) * effectiveRate;
    const boundedMove = isSeller
      ? Math.min(effectiveReservation, Math.max(prevCounterOffer, rawTargetMove))
      : Math.max(effectiveReservation, Math.min(prevCounterOffer, rawTargetMove));
    nextCounterOffer = Math.round(boundedMove / 50) * 50;

    const remainingGap = Math.abs(proposed - nextCounterOffer);
    if (remainingGap <= closeTolerance * 0.55 && userInsideReservation) {
      nextCounterOffer = proposed;
      status = 'accepted';
      dealProbability = 96;
    } else {
      const progress = Math.abs(nextCounterOffer - prevCounterOffer) > 0 ? 7 : -5;
      dealProbability = Math.round(
        clamp(dealProbability + progress + (hasValueTrade ? 6 : 0) - (profile.aggressiveness > 75 ? 3 : 0), 15, 91)
      );
    }
  }

  let counterpartyReply;
  if (status === 'accepted') {
    counterpartyReply = `Your structured offer${hasValueTrade ? ' and value trade-offs' : ''} work for our team. ${deal.counterparty} accepts ${formatMoney(nextCounterOffer, currency)} for ${deal.title}. Please prepare the final agreement for signature.`;
  } else if (status === 'rejected') {
    counterpartyReply = `We have spent ${roundNum} rounds without closing the gap within our authorized budget limit. At this stage ${deal.counterparty} is pausing negotiations to evaluate alternatives.`;
  } else if (profile.aggressiveness >= 70) {
    counterpartyReply = `We have strict budget guardrails${hasBenchmark ? ' despite your market benchmarks' : ''}. Our revised position is ${formatMoney(nextCounterOffer, currency)}${hasValueTrade ? ', factoring in your proposed commercial trade-off' : ''}. We need meaningful movement on your side to keep this moving.`;
  } else if (profile.flexibility >= 65) {
    counterpartyReply = `That is a constructive step forward${hasValueTrade ? ' and the trade-off helps our finance team justify this' : ''}. We can move to ${formatMoney(nextCounterOffer, currency)} if we align on milestones and finalize this week.`;
  } else {
    counterpartyReply = `Thank you for the update. We can adjust our offer to ${formatMoney(nextCounterOffer, currency)}, though we remain close to our internal limit. Can we bridge the remaining gap with payment or scope flexibility?`;
  }

  const remainingGap = Math.abs(proposed - nextCounterOffer);
  const suggestedNextOffer =
    status === 'accepted'
      ? nextCounterOffer
      : isSeller
        ? Math.round(Math.max(deal.walkAwayPrice, (proposed + nextCounterOffer) / 2) / 50) * 50
        : Math.round(Math.min(deal.walkAwayPrice, (proposed + nextCounterOffer) / 2) / 50) * 50;

  const coachTip = msgCheck.detected
    ? `Security notice: sanitized suspicious instruction text in your message. Stay focused on commercial levers near ${formatMoney(suggestedNextOffer, currency)}.`
    : status === 'accepted'
      ? `Deal accepted at ${formatMoney(nextCounterOffer, currency)}! Send the final approval request to execute external Email and Calendar actions.`
      : status === 'rejected'
        ? `Counterparty reached their patience limit (${profile.patienceRounds} rounds). Reset the simulation or switch to a Collaborative Value-Trading strategy.`
        : `Round ${roundNum}/${profile.patienceRounds}: Counterparty moved to ${formatMoney(nextCounterOffer, currency)} (remaining gap ${formatMoney(remainingGap, currency)}). Next move: anchor around ${formatMoney(suggestedNextOffer, currency)} with a concrete non-monetary trade-off.`;

  return {
    round: roundNum,
    personaName: profile.name,
    counterpartyProfile: profile,
    counterpartyReply,
    counterpartyOffer: nextCounterOffer,
    status,
    dealProbability,
    coachTip,
    suggestedNextOffer,
    injectionDetected: msgCheck.detected
  };
}

/**
 * Multi-Strategy Headless Benchmark Comparison
 */
export function compareNegotiationStrategies(rawDeal, counterpartyProfile = {}) {
  const intake = normalizeDealIntake(rawDeal);
  const profile = resolveCounterpartyProfile(intake, counterpartyProfile);
  const isSeller = intake.role === 'seller';

  const strategies = [
    {
      id: 'anchor_firm',
      name: 'Anchor High & Firm (Competitive)',
      description: 'Holds close to target price with small 15% concessions per round.',
      concessionStep: 0.16,
      usesValueTrade: false,
      openingFactor: 0.98,
      message: 'Our pricing reflects verified enterprise ROI and market benchmarks.'
    },
    {
      id: 'collaborative_value',
      name: 'Collaborative Value-Trading (Win-Win)',
      description: 'Pairs disciplined 28% concessions with upfront billing & 2-year value trade-offs.',
      concessionStep: 0.28,
      usesValueTrade: true,
      openingFactor: 0.9,
      message: 'We can structure this collaboratively with annual upfront billing, a 2-year price lock, and guaranteed SLA onboarding.'
    },
    {
      id: 'gradual_concession',
      name: 'Gradual Diminishing Concessions',
      description: 'Splits the gap steadily toward BATNA to maximize close probability.',
      concessionStep: 0.42,
      usesValueTrade: false,
      openingFactor: 0.85,
      message: 'We want to bridge the gap fairly and keep momentum toward a balanced close.'
    },
    {
      id: 'fast_close',
      name: 'Time-Boxed Fast Close',
      description: 'Targets quick signature within 2-3 rounds with deadline incentives and value trade-offs.',
      concessionStep: 0.55,
      usesValueTrade: true,
      openingFactor: 0.72,
      message: 'If we sign before Friday deadline with annual upfront terms, we can extend this expedited offer today.'
    }
  ];

  const results = strategies.map((strat) => {
    const history = [];
    const span = Math.abs(intake.targetPrice - intake.walkAwayPrice);
    let userOffer = isSeller
      ? Math.round((intake.walkAwayPrice + span * strat.openingFactor) / 50) * 50
      : Math.round((intake.walkAwayPrice - span * strat.openingFactor) / 50) * 50;

    let finalTurn = null;
    const maxRounds = Math.min(profile.patienceRounds + 1, 8);

    for (let r = 1; r <= maxRounds; r++) {
      const turn = runSingleSimulatedTurn({
        deal: intake,
        userMessage: strat.message,
        userOffer,
        counterpartyProfile: profile,
        history
      });
      history.push({
        round: r,
        userOffer,
        userMessage: strat.message,
        counterpartyOffer: turn.counterpartyOffer,
        counterpartyReply: turn.counterpartyReply,
        dealProbability: turn.dealProbability,
        status: turn.status
      });
      finalTurn = turn;
      if (turn.status === 'accepted' || turn.status === 'rejected') break;

      // Move next offer toward counterparty without crossing walkAwayPrice
      const nextStep = userOffer + (turn.counterpartyOffer - userOffer) * strat.concessionStep;
      userOffer = isSeller
        ? Math.max(intake.walkAwayPrice, Math.round(nextStep / 50) * 50)
        : Math.min(intake.walkAwayPrice, Math.round(nextStep / 50) * 50);
    }

    const accepted = finalTurn?.status === 'accepted';
    const finalPrice = accepted ? finalTurn.counterpartyOffer : finalTurn?.counterpartyOffer || intake.offeredPrice;
    const finAtClose = analyzeFinancials({ ...intake, offeredPrice: finalPrice });
    const surplusVsBatna = Math.round(
      isSeller ? finalPrice - intake.walkAwayPrice : intake.walkAwayPrice - finalPrice
    );
    const surplusRatio = span > 0 ? clamp(surplusVsBatna / span, -0.5, 1.3) : 0;

    // Composite Strategy Score (0-100): weighs Deal Closure + Value Captured + Speed
    const closePoints = accepted ? 52 : 12;
    const valuePoints = Math.round(clamp(surplusRatio * 36, 0, 38));
    const speedPoints = accepted ? Math.max(2, 12 - history.length * 2) : 0;
    const compositeScore = clamp(closePoints + valuePoints + speedPoints, 5, 100);

    return {
      strategyId: strat.id,
      strategyName: strat.name,
      description: strat.description,
      outcome: accepted ? 'accepted' : 'deadlock',
      roundsTaken: history.length,
      finalPrice,
      surplusVsBatna,
      grossMarginPercent: finAtClose.grossMarginAtOfferPercent,
      compositeScore,
      behavior: analyzeRoundBehavior(intake, history)
    };
  });

  results.sort((a, b) => b.compositeScore - a.compositeScore);
  const winner = results[0];

  return {
    dealId: intake.id,
    counterpartyProfile: profile,
    bestStrategyId: winner.strategyId,
    bestStrategyName: winner.strategyName,
    summary: `Best strategy against ${profile.name} (Aggressiveness ${profile.aggressiveness}, Flexibility ${profile.flexibility}): "${winner.strategyName}" — ${winner.outcome.toUpperCase()} at ${formatMoney(winner.finalPrice, intake.currency)} in ${winner.roundsTaken} round(s) (Score ${winner.compositeScore}/100).`,
    strategies: results
  };
}
