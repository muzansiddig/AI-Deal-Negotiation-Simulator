import test from 'node:test';
import assert from 'node:assert/strict';
import {
  analyzeFinancials,
  computeBatnaZopa,
  evaluateConstraints,
  evaluateDealDeterministic,
  normalizeDealIntake
} from '../src/deal-engine.js';

test('Financial Analysis computes exact TVM payment impact, TCV, and gross margin for Seller', () => {
  const intake = normalizeDealIntake({
    role: 'seller',
    offeredPrice: 100000,
    targetPrice: 120000,
    walkAwayPrice: 90000,
    costBasis: 50000,
    contractMonths: 24,
    paymentTerms: 'Annual Upfront'
  });

  const fin = analyzeFinancials(intake);
  assert.equal(fin.paymentTermsAdjustmentPercent, 3.5);
  assert.equal(fin.paymentTermsCashImpact, 3500);
  assert.equal(fin.effectiveNetValue, 103500);
  assert.equal(fin.tcvOffered, 200000);
  assert.equal(fin.grossProfitAtOffer, 53500);
  // 53500 / 103500 = 51.69%
  assert.equal(fin.grossMarginAtOfferPercent, 51.69);
  // (120000 - 100000) / 120000 = 16.67%
  assert.equal(fin.varianceFromTargetPercent, 16.67);
});

test('Financial Analysis flips payment term TVM sign correctly for Buyer vs Seller', () => {
  const sellerFin = analyzeFinancials(
    normalizeDealIntake({ role: 'seller', offeredPrice: 100000, targetPrice: 100000, paymentTerms: 'Net-60' })
  );
  const buyerFin = analyzeFinancials(
    normalizeDealIntake({ role: 'buyer', offeredPrice: 100000, targetPrice: 100000, paymentTerms: 'Net-60' })
  );

  // Net-60 hurts seller cash flow (-2.5%) and helps buyer cash flow (+2.5%)
  assert.equal(sellerFin.paymentTermsAdjustmentPercent, -2.5);
  assert.equal(sellerFin.effectiveNetValue, 97500);
  assert.equal(buyerFin.paymentTermsAdjustmentPercent, 2.5);
  assert.equal(buyerFin.effectiveNetValue, 102500);
});

test('BATNA & ZOPA detects positive ZOPA and non-existent ZOPA accurately', () => {
  const intakePos = normalizeDealIntake({ role: 'seller', offeredPrice: 90000, targetPrice: 110000, walkAwayPrice: 95000 });
  const finPos = analyzeFinancials(intakePos);
  const zopaPos = computeBatnaZopa(intakePos, finPos, 108000);
  assert.equal(zopaPos.exists, true);
  assert.equal(zopaPos.min, 95000);
  assert.equal(zopaPos.max, 108000);
  assert.equal(zopaPos.width, 13000);
  assert.equal(zopaPos.midpoint, 101500);

  const zopaNone = computeBatnaZopa(intakePos, finPos, 85000);
  assert.equal(zopaNone.exists, false);
  assert.equal(zopaNone.width, 0);
});

test('Negotiation Constraints detect WALK_AWAY_BREACH, MIN_MARGIN_VIOLATION, and MAX_DISCOUNT_EXCEEDED', () => {
  const intake = normalizeDealIntake({
    role: 'seller',
    offeredPrice: 60000,
    targetPrice: 100000,
    walkAwayPrice: 80000,
    costBasis: 50000,
    minMarginPercent: 30,
    maxDiscountPercent: 15,
    paymentTerms: 'Net-60'
  });
  const fin = analyzeFinancials(intake);
  const bz = computeBatnaZopa(intake, fin);
  const constraints = evaluateConstraints(intake, fin, bz);

  assert.equal(constraints.passed, false);
  const hardCodes = constraints.hardViolations.map((v) => v.code);
  const warnCodes = constraints.warnings.map((w) => w.code);
  assert.ok(hardCodes.includes('WALK_AWAY_BREACH'));
  assert.ok(hardCodes.includes('MIN_MARGIN_VIOLATION'));
  assert.ok(warnCodes.includes('MAX_DISCOUNT_EXCEEDED'));
  assert.ok(warnCodes.includes('PAYMENT_TERMS_POLICY'));
  assert.equal(constraints.requiresExecutiveApproval, true);
});

test('Counteroffer Generator always respects BATNA and produces monotonic concession steps', () => {
  const sellerEval = evaluateDealDeterministic({
    role: 'seller',
    offeredPrice: 70000,
    targetPrice: 100000,
    walkAwayPrice: 84000,
    costBasis: 45000,
    minMarginPercent: 40
  });
  assert.ok(sellerEval.recommendedCounterOffer >= 84000);
  const sOffers = sellerEval.concessionPlan.map((c) => c.offer);
  assert.ok(sOffers[0] >= sOffers[1] && sOffers[1] >= sOffers[2], 'Seller concessions must descend monotonically');
  assert.ok(sOffers[2] >= 84000, 'Final Seller concession must not breach BATNA');

  const buyerEval = evaluateDealDeterministic({
    role: 'buyer',
    offeredPrice: 145000,
    targetPrice: 110000,
    walkAwayPrice: 126000
  });
  assert.ok(buyerEval.recommendedCounterOffer <= 126000);
  const bOffers = buyerEval.concessionPlan.map((c) => c.offer);
  assert.ok(bOffers[0] <= bOffers[1] && bOffers[1] <= bOffers[2], 'Buyer concessions must ascend monotonically');
  assert.ok(bOffers[2] <= 126000, 'Final Buyer concession must not exceed walk-away ceiling');
});
