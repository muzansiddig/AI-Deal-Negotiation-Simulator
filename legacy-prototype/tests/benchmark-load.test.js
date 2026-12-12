import test from 'node:test';
import assert from 'node:assert/strict';
import { performance } from 'node:perf_hooks';
import { evaluateDealDeterministic } from '../src/deal-engine.js';
import { compareNegotiationStrategies } from '../src/simulator.js';

/**
 * 12 Ground-Truth Reference Scenarios for measuring recommendation accuracy
 */
const REFERENCE_BENCHMARK = [
  // ACCEPT cases (at or near target, healthy margin, no BATNA breach)
  { id: 'ref_1', deal: { role: 'seller', offeredPrice: 98000, targetPrice: 100000, walkAwayPrice: 82000, costBasis: 40000, minMarginPercent: 40, paymentTerms: 'Annual Upfront' }, expected: 'ACCEPT' },
  { id: 'ref_2', deal: { role: 'seller', offeredPrice: 105000, targetPrice: 100000, walkAwayPrice: 85000, costBasis: 45000, minMarginPercent: 35, paymentTerms: 'Net-30' }, expected: 'ACCEPT' },
  { id: 'ref_3', deal: { role: 'buyer', offeredPrice: 100000, targetPrice: 102000, walkAwayPrice: 120000, paymentTerms: 'Net-30' }, expected: 'ACCEPT' },

  // COUNTER cases (negotiable gap inside or near ZOPA)
  { id: 'ref_4', deal: { role: 'seller', offeredPrice: 86000, targetPrice: 100000, walkAwayPrice: 82000, costBasis: 42000, minMarginPercent: 35, paymentTerms: 'Net-30', urgency: 'medium' }, expected: 'COUNTER' },
  { id: 'ref_5', deal: { role: 'buyer', offeredPrice: 120000, targetPrice: 100000, walkAwayPrice: 125000, paymentTerms: 'Net-30', urgency: 'low' }, expected: 'COUNTER' },
  { id: 'ref_6', deal: { role: 'seller', offeredPrice: 79000, targetPrice: 95000, walkAwayPrice: 82000, costBasis: 38000, minMarginPercent: 35, paymentTerms: 'Net-30', urgency: 'low' }, expected: 'COUNTER' },

  // ESCALATE cases (BATNA or margin breach paired with high urgency / executive policy triggers)
  { id: 'ref_7', deal: { role: 'seller', offeredPrice: 77000, targetPrice: 96000, walkAwayPrice: 82000, costBasis: 42000, minMarginPercent: 40, paymentTerms: 'Net-60', urgency: 'high' }, expected: 'ESCALATE' },
  { id: 'ref_8', deal: { role: 'buyer', offeredPrice: 136000, targetPrice: 110000, walkAwayPrice: 125000, paymentTerms: 'Annual Upfront', urgency: 'high' }, expected: 'ESCALATE' },
  { id: 'ref_9', deal: { role: 'seller', offeredPrice: 74000, targetPrice: 90000, walkAwayPrice: 78000, costBasis: 52000, minMarginPercent: 35, paymentTerms: 'Net-30', urgency: 'medium' }, expected: 'ESCALATE' },

  // WALK_AWAY cases (severe BATNA breach > 15% beyond walk-away limit)
  { id: 'ref_10', deal: { role: 'seller', offeredPrice: 52000, targetPrice: 100000, walkAwayPrice: 82000, costBasis: 48000, minMarginPercent: 35, paymentTerms: 'Net-90' }, expected: 'WALK_AWAY' },
  { id: 'ref_11', deal: { role: 'buyer', offeredPrice: 185000, targetPrice: 110000, walkAwayPrice: 130000, paymentTerms: 'Annual Upfront' }, expected: 'WALK_AWAY' },
  { id: 'ref_12', deal: { role: 'seller', offeredPrice: 40000, targetPrice: 90000, walkAwayPrice: 75000, costBasis: 45000, minMarginPercent: 30, paymentTerms: 'Net-60' }, expected: 'WALK_AWAY' }
];

test('Reference Benchmark Accuracy achieves >= 90% exact verdict match across 12 labeled deals', () => {
  let correct = 0;
  const mismatches = [];

  for (const item of REFERENCE_BENCHMARK) {
    const result = evaluateDealDeterministic(item.deal);
    if (result.verdict === item.expected) {
      correct += 1;
    } else {
      mismatches.push({ id: item.id, expected: item.expected, got: result.verdict, score: result.score });
    }
  }

  const accuracyPct = Math.round((correct / REFERENCE_BENCHMARK.length) * 100);
  console.log(`  [Benchmark Accuracy] ${correct}/${REFERENCE_BENCHMARK.length} exact matches (${accuracyPct}%)`);
  assert.ok(
    accuracyPct >= 90,
    `Benchmark accuracy ${accuracyPct}% below 90% threshold. Mismatches: ${JSON.stringify(mismatches)}`
  );
});

test('Performance & Stress Test: 200 deal evaluations + 50 strategy comparisons within strict latency SLA', () => {
  const evalLatencies = [];
  const tStart = performance.now();

  for (let i = 0; i < 200; i++) {
    const t0 = performance.now();
    const res = evaluateDealDeterministic({
      title: `Stress Deal #${i}`,
      counterparty: `Corp ${i}`,
      role: i % 2 === 0 ? 'seller' : 'buyer',
      offeredPrice: 70000 + (i % 40) * 1000,
      targetPrice: 95000,
      walkAwayPrice: i % 2 === 0 ? 80000 : 110000,
      costBasis: 40000,
      paymentTerms: i % 3 === 0 ? 'Net-60' : 'Net-30'
    });
    assert.ok(res.verdict && typeof res.score === 'number');
    evalLatencies.push(performance.now() - t0);
  }

  for (let j = 0; j < 50; j++) {
    const comp = compareNegotiationStrategies(
      {
        id: `stress_${j}`,
        role: j % 2 === 0 ? 'seller' : 'buyer',
        offeredPrice: 76000,
        targetPrice: 96000,
        walkAwayPrice: j % 2 === 0 ? 82000 : 112000,
        costBasis: 42000
      },
      { persona: 'custom', aggressiveness: 40 + (j % 50), flexibility: 35 + (j % 50), budgetStrictness: 60, patienceRounds: 6 }
    );
    assert.equal(comp.strategies.length, 4);
  }

  const totalMs = performance.now() - tStart;
  evalLatencies.sort((a, b) => a - b);
  const p95 = evalLatencies[Math.floor(evalLatencies.length * 0.95)];

  console.log(`  [Stress Test] 200 evaluations + 50 strategy matrices completed in ${totalMs.toFixed(1)}ms (p95 eval latency: ${p95.toFixed(3)}ms)`);
  assert.ok(totalMs < 2500, `Stress test took too long: ${totalMs}ms`);
  assert.ok(p95 < 15, `p95 evaluation latency too high: ${p95}ms`);
});
