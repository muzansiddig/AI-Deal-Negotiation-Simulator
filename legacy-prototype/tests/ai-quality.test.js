import test from 'node:test';
import assert from 'node:assert/strict';
import { evaluateDealWithAI, generateDealContent, simulateNegotiationTurn } from '../src/ai-engine.js';
import { SCENARIO_TEMPLATES, compareNegotiationStrategies } from '../src/simulator.js';

const LOCAL_CONFIG = { aiProvider: 'local' };

test('AI Deal Evaluation output meets strict schema & quality standards across all 5 scenarios', async () => {
  for (const scen of SCENARIO_TEMPLATES) {
    const result = await evaluateDealWithAI(scen, [], LOCAL_CONFIG);

    assert.ok(Number.isInteger(result.score) && result.score >= 0 && result.score <= 100);
    assert.ok(['ACCEPT', 'COUNTER', 'WALK_AWAY', 'ESCALATE'].includes(result.verdict));
    assert.ok(['LOW', 'MEDIUM', 'HIGH'].includes(result.riskLevel));
    assert.ok(result.confidence >= 50 && result.confidence <= 100);
    assert.ok(typeof result.summary === 'string' && result.summary.length > 40);
    assert.ok(Array.isArray(result.strengths) && result.strengths.length >= 1);
    assert.ok(Array.isArray(result.risks) && result.risks.length >= 1);
    assert.ok(Array.isArray(result.tactics) && result.tactics.length >= 3);
    assert.equal(result.concessionPlan.length, 3);
    assert.ok(result.counterOfferEmail?.subject?.length > 5);
    assert.ok(result.counterOfferEmail?.body?.length > 60);
  }
});

test('Content Creator produces distinct, relevant artifacts for all 3 document types', async () => {
  const deal = SCENARIO_TEMPLATES[0];
  const email = await generateDealContent({ contentType: 'counter_offer_email', deal, instructions: '', config: LOCAL_CONFIG });
  const brief = await generateDealContent({ contentType: 'executive_brief', deal, instructions: '', config: LOCAL_CONFIG });
  const terms = await generateDealContent({ contentType: 'term_sheet', deal, instructions: '', config: LOCAL_CONFIG });

  assert.ok(email.content.includes('Subject:'));
  assert.ok(brief.content.includes('Executive Deal Brief'));
  assert.ok(terms.content.includes('Term Sheet'));
  assert.notEqual(email.content, brief.content);
});

test('Live Simulator & Strategy Comparison produce valid behavior analytics and ranked strategies', async () => {
  const deal = SCENARIO_TEMPLATES[0];
  const turn = await simulateNegotiationTurn({
    deal,
    userMessage: 'We can offer $89,000 if you switch to annual upfront billing and a 2-year term.',
    userOffer: 89000,
    counterpartyProfile: { persona: 'custom', aggressiveness: 65, flexibility: 60, budgetStrictness: 55, patienceRounds: 6 },
    history: [],
    kbHits: [],
    config: LOCAL_CONFIG
  });

  assert.equal(turn.round, 1);
  assert.ok(turn.counterpartyReply.length > 20);
  assert.ok(turn.coachTip.length > 20);
  assert.ok(turn.behaviorAnalytics.totalRounds === 1);

  const comp = compareNegotiationStrategies(deal, { persona: 'collaborative_partner' });
  assert.equal(comp.strategies.length, 4);
  assert.equal(comp.bestStrategyId, comp.strategies[0].strategyId);
  assert.ok(comp.strategies[0].compositeScore >= comp.strategies[3].compositeScore);
});
