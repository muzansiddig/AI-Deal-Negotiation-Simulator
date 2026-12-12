import { sanitizePromptInput } from './security.js';

const PAYMENT_TERM_TVM_PCT = {
  'annual upfront': 3.5,
  '50% upfront / 50% delivery': 1.5,
  'net-15': 1.0,
  'net-30': 0.0,
  'net-45': -1.25,
  'net-60': -2.5,
  'net-90': -4.5
};

function round2(n) {
  return Math.round((Number(n) || 0) * 100) / 100;
}

function roundMoney(n) {
  const num = Number(n) || 0;
  if (Math.abs(num) >= 10000) return Math.round(num / 50) * 50;
  return Math.round(num);
}

export function formatMoney(amount, currency = 'USD') {
  const num = Number(amount) || 0;
  try {
    return new Intl.NumberFormat('en-US', {
      style: 'currency',
      currency: currency || 'USD',
      maximumFractionDigits: 0
    }).format(num);
  } catch {
    return `$${Math.round(num).toLocaleString('en-US')}`;
  }
}

/**
 * Stage 1: Deal Intake & Normalization
 */
export function normalizeDealIntake(raw = {}) {
  const role = raw.role === 'buyer' ? 'buyer' : 'seller';
  const offeredPrice = Math.max(0, Number(raw.offeredPrice) || 0);
  const targetPrice = Math.max(1, Number(raw.targetPrice) || offeredPrice || 1);
  const defaultWalkAway = role === 'seller' ? round2(targetPrice * 0.85) : round2(targetPrice * 1.15);
  const walkAwayPrice = Math.max(0, Number(raw.walkAwayPrice ?? defaultWalkAway));

  const costBasis =
    raw.costBasis !== undefined && raw.costBasis !== null && raw.costBasis !== ''
      ? Math.max(0, Number(raw.costBasis) || 0)
      : role === 'seller'
        ? round2(targetPrice * 0.45)
        : 0;

  const contractMonths = Math.max(1, Number(raw.contractMonths) || 12);
  const timelineDays = Math.max(1, Number(raw.timelineDays) || 14);
  const urgency = ['low', 'medium', 'high'].includes(raw.urgency) ? raw.urgency : 'medium';
  const maxDiscountPercent = Math.max(0, Math.min(80, Number(raw.maxDiscountPercent ?? 15)));
  const minMarginPercent = Math.max(0, Math.min(95, Number(raw.minMarginPercent ?? (role === 'seller' ? 25 : 0))));
  const notesCheck = sanitizePromptInput(raw.notes || '');

  return {
    id: raw.id || null,
    title: String(raw.title || 'Untitled Deal').trim(),
    counterparty: String(raw.counterparty || 'Unknown Counterparty').trim(),
    contactName: String(raw.contactName || '').trim(),
    contactEmail: String(raw.contactEmail || '').trim(),
    contactRole: String(raw.contactRole || 'Decision Maker').trim(),
    role,
    currency: String(raw.currency || 'USD').trim().toUpperCase(),
    offeredPrice,
    targetPrice,
    walkAwayPrice,
    costBasis,
    contractMonths,
    paymentTerms: String(raw.paymentTerms || 'Net-30').trim(),
    maxDiscountPercent,
    minMarginPercent,
    timelineDays,
    urgency,
    notes: notesCheck.sanitized,
    rawNotesSecurity: {
      injectionDetected: notesCheck.detected,
      riskScore: notesCheck.riskScore,
      matchedPatterns: notesCheck.matchedPatterns
    }
  };
}

/**
 * Stage 2: Financial Analysis
 */
export function analyzeFinancials(intake) {
  const isSeller = intake.role === 'seller';
  const termsKey = intake.paymentTerms.toLowerCase();
  const baseTvmPct = PAYMENT_TERM_TVM_PCT[termsKey] ?? 0;
  // Upfront billing helps seller cash-flow (+), extended Net-60 helps buyer cash-flow (+)
  const paymentTermsAdjustmentPercent = isSeller ? baseTvmPct : -baseTvmPct;
  const paymentTermsCashImpact = round2((intake.offeredPrice * paymentTermsAdjustmentPercent) / 100);
  const effectiveNetValue = round2(intake.offeredPrice + paymentTermsCashImpact);

  const contractYears = round2(intake.contractMonths / 12);
  const tcvOffered = round2(intake.offeredPrice * contractYears);
  const tcvTarget = round2(intake.targetPrice * contractYears);

  // Discount % (seller) or Premium over Target % (buyer)
  const varianceFromTargetPercent = isSeller
    ? round2(((intake.targetPrice - intake.offeredPrice) / intake.targetPrice) * 100)
    : round2(((intake.offeredPrice - intake.targetPrice) / intake.targetPrice) * 100);

  const grossProfitAtOffer = isSeller ? round2(effectiveNetValue - intake.costBasis) : round2(intake.walkAwayPrice - effectiveNetValue);
  const grossMarginAtOfferPercent =
    isSeller && effectiveNetValue > 0 ? round2((grossProfitAtOffer / effectiveNetValue) * 100) : null;

  const grossProfitAtTarget = isSeller ? round2(intake.targetPrice - intake.costBasis) : round2(intake.walkAwayPrice - intake.targetPrice);
  const grossMarginAtTargetPercent =
    isSeller && intake.targetPrice > 0 ? round2((grossProfitAtTarget / intake.targetPrice) * 100) : null;

  const grossMarginAtWalkAwayPercent =
    isSeller && intake.walkAwayPrice > 0
      ? round2(((intake.walkAwayPrice - intake.costBasis) / intake.walkAwayPrice) * 100)
      : null;

  return {
    nominalOffered: intake.offeredPrice,
    nominalTarget: intake.targetPrice,
    nominalWalkAway: intake.walkAwayPrice,
    costBasis: intake.costBasis,
    contractMonths: intake.contractMonths,
    contractYears,
    tcvOffered,
    tcvTarget,
    paymentTermsAdjustmentPercent,
    paymentTermsCashImpact,
    effectiveNetValue,
    varianceFromTargetPercent,
    gapToTarget: round2(intake.targetPrice - intake.offeredPrice),
    gapToWalkAway: round2(isSeller ? intake.offeredPrice - intake.walkAwayPrice : intake.walkAwayPrice - intake.offeredPrice),
    grossProfitAtOffer,
    grossMarginAtOfferPercent,
    grossProfitAtTarget,
    grossMarginAtTargetPercent,
    grossMarginAtWalkAwayPercent
  };
}

/**
 * Stage 3: BATNA & ZOPA Analysis
 */
export function computeBatnaZopa(intake, financials, counterpartyReservationPrice = null) {
  const isSeller = intake.role === 'seller';
  const ourBatna = intake.walkAwayPrice;

  // Estimate counterparty's hidden reservation price if not explicitly supplied
  const estimatedCounterpartyBatna =
    counterpartyReservationPrice !== null && Number.isFinite(Number(counterpartyReservationPrice))
      ? Number(counterpartyReservationPrice)
      : isSeller
        ? round2(intake.offeredPrice * 1.18)
        : round2(intake.offeredPrice * 0.84);

  let zopaExists;
  let zopaMin;
  let zopaMax;

  if (isSeller) {
    // Seller minimum = ourBatna; Buyer maximum = estimatedCounterpartyBatna
    zopaExists = estimatedCounterpartyBatna >= ourBatna;
    zopaMin = round2(Math.min(ourBatna, estimatedCounterpartyBatna));
    zopaMax = round2(Math.max(ourBatna, estimatedCounterpartyBatna));
  } else {
    // Buyer maximum = ourBatna; Seller minimum = estimatedCounterpartyBatna
    zopaExists = ourBatna >= estimatedCounterpartyBatna;
    zopaMin = round2(Math.min(estimatedCounterpartyBatna, ourBatna));
    zopaMax = round2(Math.max(estimatedCounterpartyBatna, ourBatna));
  }

  const zopaWidth = zopaExists ? round2(zopaMax - zopaMin) : 0;
  const zopaMidpoint = zopaExists ? round2((zopaMin + zopaMax) / 2) : ourBatna;
  const ourSurplusAtOffer = round2(
    isSeller ? financials.effectiveNetValue - ourBatna : ourBatna - financials.effectiveNetValue
  );
  const ourSurplusAtTarget = round2(isSeller ? intake.targetPrice - ourBatna : ourBatna - intake.targetPrice);

  return {
    ourBatna,
    estimatedCounterpartyBatna,
    exists: zopaExists,
    min: zopaMin,
    max: zopaMax,
    width: zopaWidth,
    midpoint: zopaMidpoint,
    ourSurplusAtOffer,
    ourSurplusAtTarget
  };
}

/**
 * Stage 4: Negotiation Constraints Verification
 */
export function evaluateConstraints(intake, financials, batnaZopa) {
  const isSeller = intake.role === 'seller';
  const hardViolations = [];
  const warnings = [];

  // 1. Walk-away (BATNA) boundary check
  const breachesBatna = isSeller
    ? intake.offeredPrice < intake.walkAwayPrice
    : intake.offeredPrice > intake.walkAwayPrice;
  if (breachesBatna) {
    hardViolations.push({
      code: 'WALK_AWAY_BREACH',
      severity: 'high',
      message: isSeller
        ? `Offer (${formatMoney(intake.offeredPrice, intake.currency)}) is below Seller BATNA floor (${formatMoney(intake.walkAwayPrice, intake.currency)}).`
        : `Offer (${formatMoney(intake.offeredPrice, intake.currency)}) exceeds Buyer BATNA ceiling (${formatMoney(intake.walkAwayPrice, intake.currency)}).`
    });
  }

  // 2. Minimum Gross Margin check (Seller)
  if (isSeller && intake.costBasis > 0 && financials.grossMarginAtOfferPercent !== null) {
    if (financials.grossMarginAtOfferPercent < intake.minMarginPercent) {
      hardViolations.push({
        code: 'MIN_MARGIN_VIOLATION',
        severity: 'high',
        message: `Effective gross margin (${financials.grossMarginAtOfferPercent}%) is below minimum policy floor (${intake.minMarginPercent}%).`
      });
    }
  }

  // 3. Max Discount / Premium Policy check
  if (financials.varianceFromTargetPercent > intake.maxDiscountPercent) {
    warnings.push({
      code: 'MAX_DISCOUNT_EXCEEDED',
      severity: 'medium',
      message: `${isSeller ? 'Requested discount' : 'Vendor premium'} (${financials.varianceFromTargetPercent}%) exceeds standard threshold (${intake.maxDiscountPercent}%).`
    });
  }

  // 4. Payment terms cash-flow drag
  if (financials.paymentTermsAdjustmentPercent <= -2.0) {
    warnings.push({
      code: 'PAYMENT_TERMS_POLICY',
      severity: 'medium',
      message: `Payment terms (${intake.paymentTerms}) create a ${financials.paymentTermsAdjustmentPercent}% cash-flow penalty (${formatMoney(financials.paymentTermsCashImpact, intake.currency)}).`
    });
  }

  // 5. Urgency & timeline compression
  if (intake.urgency === 'high' && intake.timelineDays <= 7) {
    warnings.push({
      code: 'TIMELINE_PRESSURE',
      severity: 'medium',
      message: `Compressed ${intake.timelineDays}-day closing deadline with high urgency increases concession pressure.`
    });
  }

  // 6. Security warning if prompt injection was attempted in deal notes
  if (intake.rawNotesSecurity?.injectionDetected) {
    warnings.push({
      code: 'PROMPT_INJECTION_BLOCKED',
      severity: 'high',
      message: `Detected and neutralized prompt injection attempt in deal notes (${intake.rawNotesSecurity.matchedPatterns.join(', ')}).`
    });
  }

  const requiresExecutiveApproval =
    hardViolations.length > 0 || warnings.some((w) => w.code === 'MAX_DISCOUNT_EXCEEDED');

  return {
    passed: hardViolations.length === 0,
    hardViolations,
    warnings,
    requiresExecutiveApproval
  };
}

/**
 * Stage 5: Counteroffer Generation & Strategic Decision
 */
export function generateCounterofferPackage(intake, financials, batnaZopa, constraints, kbHits = []) {
  const isSeller = intake.role === 'seller';
  const offer = intake.offeredPrice;
  const target = intake.targetPrice;
  const walkAway = intake.walkAwayPrice;
  const currency = intake.currency;

  // Enforce minimum viable price respecting both BATNA and minMarginPercent
  const marginFloorPrice =
    isSeller && intake.costBasis > 0 && intake.minMarginPercent < 95
      ? roundMoney(intake.costBasis / (1 - intake.minMarginPercent / 100))
      : walkAway;
  const strictFloorOrCeiling = isSeller ? Math.max(walkAway, marginFloorPrice) : walkAway;

  // Normalized deal quality position: 1.0 = at/better than target, 0.0 = at walk-away, <0 = violates BATNA
  const span = Math.max(Math.abs(target - strictFloorOrCeiling), Math.max(target, 1) * 0.08);
  const rawPosition = isSeller
    ? (financials.effectiveNetValue - strictFloorOrCeiling) / span
    : (strictFloorOrCeiling - financials.effectiveNetValue) / span;

  const urgencyPenalty = intake.urgency === 'high' ? -4 : intake.urgency === 'low' ? 3 : 0;
  const constraintPenalty = constraints.hardViolations.length * 10 + constraints.warnings.length * 3;
  const rawScore = 54 + rawPosition * 38 + urgencyPenalty - constraintPenalty * 0.45;
  const score = Math.round(Math.max(5, Math.min(98, rawScore)));

  // Verdict logic aligned cleanly with BATNA, constraints, and urgency
  let verdict = 'COUNTER';
  const severeBreachRatio = isSeller
    ? (strictFloorOrCeiling - offer) / Math.max(strictFloorOrCeiling, 1)
    : (offer - strictFloorOrCeiling) / Math.max(strictFloorOrCeiling, 1);

  if (constraints.passed && rawPosition >= 0.8 && score >= 78) {
    verdict = 'ACCEPT';
  } else if (severeBreachRatio > 0.15 || (!batnaZopa.exists && severeBreachRatio > 0.1) || score < 16) {
    verdict = 'WALK_AWAY';
  } else if (!constraints.passed && (intake.urgency === 'high' || constraints.hardViolations.length >= 2)) {
    verdict = 'ESCALATE';
  } else {
    verdict = 'COUNTER';
  }

  // Strategic counter-offer respecting strict floor/ceiling
  let recommendedCounterOffer;
  if (verdict === 'ACCEPT') {
    recommendedCounterOffer = offer;
  } else if (isSeller) {
    const targetAnchor = Math.max(strictFloorOrCeiling, offer + Math.max(0, target - offer) * 0.72);
    recommendedCounterOffer = Math.max(strictFloorOrCeiling, roundMoney(targetAnchor));
  } else {
    const targetAnchor = Math.min(strictFloorOrCeiling, offer - Math.max(0, offer - target) * 0.72);
    recommendedCounterOffer = Math.min(strictFloorOrCeiling, roundMoney(targetAnchor));
  }

  // Diminishing 3-round concession schedule
  const r1 = recommendedCounterOffer;
  const r2 = isSeller
    ? Math.max(strictFloorOrCeiling, roundMoney(strictFloorOrCeiling + (r1 - strictFloorOrCeiling) * 0.45))
    : Math.min(strictFloorOrCeiling, roundMoney(strictFloorOrCeiling - (strictFloorOrCeiling - r1) * 0.45));
  const r3 = roundMoney(strictFloorOrCeiling);

  const concessionPlan = [
    {
      round: 1,
      offer: r1,
      condition: isSeller
        ? 'Require Annual Upfront billing (+3.5% cash-flow value) or 24-month commitment.'
        : 'Require full implementation/onboarding included plus 2-year renewal cap.'
    },
    {
      round: 2,
      offer: r2,
      condition: isSeller
        ? 'Require signature within 7 business days and trim non-core add-ons.'
        : 'Offer expedited signature before quarter-end with locked SLA credits.'
    },
    {
      round: 3,
      offer: r3,
      condition: 'Final BATNA & margin guardrail — escalate or walk away if refused.'
    }
  ];

  const riskLevel = score >= 74 && constraints.passed ? 'LOW' : score >= 45 ? 'MEDIUM' : 'HIGH';
  const confidence = Math.round(
    Math.max(70, Math.min(96, 78 + kbHits.length * 3 + (batnaZopa.exists ? 6 : -4)))
  );

  const valueTradeOffs = isSeller
    ? [
        'Switch to Annual Upfront billing to recover +3.5% effective deal value.',
        'Extend contract term to 24 months in exchange for a 5% loyalty discount.',
        'Phase optional seats/modules into Month 4 to meet counterparty Q1 budget cap.'
      ]
    : [
        'Offer multi-year lock-in in exchange for 10-12% unit price reduction.',
        'Trade flexible quarterly milestones for waived onboarding and training fees.',
        'Anchor against competing vendor benchmark to test counterparty floor.'
      ];

  const strengths = [];
  if (batnaZopa.exists) {
    strengths.push(
      `Positive ZOPA identified (${formatMoney(batnaZopa.min, currency)} – ${formatMoney(batnaZopa.max, currency)}; width ${formatMoney(batnaZopa.width, currency)}).`
    );
  }
  if (financials.grossMarginAtOfferPercent !== null && financials.grossMarginAtOfferPercent >= intake.minMarginPercent) {
    strengths.push(`Gross margin at current offer (${financials.grossMarginAtOfferPercent}%) satisfies policy floor (${intake.minMarginPercent}%).`);
  }
  if (kbHits.length > 0) {
    strengths.push(`Backed by ${kbHits.length} Knowledge Base playbook(s): ${kbHits.map((k) => k.title).join(', ')}.`);
  }
  if (strengths.length === 0) {
    strengths.push('Strict BATNA and margin guardrails protect commercial profitability.');
  }

  const risks = [
    ...constraints.hardViolations.map((v) => v.message),
    ...constraints.warnings.map((w) => w.message)
  ];
  if (risks.length === 0) {
    risks.push('Monitor legal redlines and deliverable scope to prevent post-signature margin drift.');
  }

  const tactics = [
    `Anchor Round 1 at ${formatMoney(recommendedCounterOffer, currency)} backed by ROI and benchmark justification.`,
    valueTradeOffs[0],
    'Use diminishing concessions across rounds to signal proximity to your BATNA boundary.',
    `Confirm decision-maker alignment with ${intake.contactName || intake.counterparty} before final concessions.`
  ];

  const summary =
    verdict === 'ACCEPT'
      ? `Strong commercial alignment (${score}/100). Effective net value (${formatMoney(financials.effectiveNetValue, currency)}) clears target and margin guardrails. Recommend accepting and locking ${intake.paymentTerms} terms.`
      : verdict === 'WALK_AWAY'
        ? `Unfavorable economics (${score}/100). Current offer (${formatMoney(offer, currency)}) materially violates BATNA (${formatMoney(strictFloorOrCeiling, currency)}). Recommend holding firm at ${formatMoney(recommendedCounterOffer, currency)} or activating alternative options.`
        : verdict === 'ESCALATE'
          ? `Executive escalation required (${score}/100). High urgency combined with policy/BATNA constraint breach requires leadership approval or structured scope restructuring at ${formatMoney(recommendedCounterOffer, currency)}.`
          : `Negotiable value gap (${score}/100). Effective net value is ${formatMoney(financials.effectiveNetValue, currency)} vs. target ${formatMoney(target, currency)}. Recommend countering at ${formatMoney(recommendedCounterOffer, currency)} with paired value trade-offs.`;

  const greeting = intake.contactName ? `Hi ${intake.contactName},` : `Hi ${intake.counterparty} Team,`;
  const counterOfferEmail = {
    subject:
      verdict === 'ACCEPT'
        ? `Ready to Finalize — ${intake.title}`
        : `Updated Commercial Proposal — ${intake.title}`,
    body: `${greeting}

Thank you for sharing your latest terms on ${intake.title}. We appreciate the collaboration with ${intake.counterparty}.

${
  verdict === 'ACCEPT'
    ? `We are aligned to proceed at ${formatMoney(offer, currency)} under ${intake.paymentTerms} terms for ${intake.contractMonths} months. Please send the final order form for signature.`
    : `To align scope, SLA commitments, and ${intake.paymentTerms} terms, we propose moving forward at ${formatMoney(recommendedCounterOffer, currency)} paired with ${
        isSeller
          ? 'annual upfront billing or a 24-month commitment'
          : 'included onboarding, SLA protection, and a 2-year rate cap'
      }.`
}

Let's connect for a brief 30-minute alignment call to finalize details and close smoothly.

Best regards,
Deal Negotiation Desk`
  };

  return {
    intake,
    financials,
    batnaZopa,
    constraints,
    score,
    verdict,
    confidence,
    riskLevel,
    recommendedCounterOffer,
    zopa: { exists: batnaZopa.exists, min: batnaZopa.min, max: batnaZopa.max },
    marginImpactPercent: financials.varianceFromTargetPercent,
    summary,
    strengths,
    risks,
    tactics,
    valueTradeOffs,
    concessionPlan,
    counterOfferEmail,
    nextMeetingProposal: {
      title: `Negotiation Alignment Call — ${intake.counterparty}`,
      durationMinutes: 30,
      suggestedOffsetHours: 24,
      agenda: `Review ${verdict === 'ACCEPT' ? 'final sign-off' : `counter-offer (${formatMoney(recommendedCounterOffer, currency)})`}, ${intake.paymentTerms} terms, and closing schedule.`
    }
  };
}

export function evaluateDealDeterministic(rawDeal, kbHits = [], counterpartyReservationPrice = null) {
  const intake = normalizeDealIntake(rawDeal);
  const financials = analyzeFinancials(intake);
  const batnaZopa = computeBatnaZopa(intake, financials, counterpartyReservationPrice);
  const constraints = evaluateConstraints(intake, financials, batnaZopa);
  return generateCounterofferPackage(intake, financials, batnaZopa, constraints, kbHits);
}
