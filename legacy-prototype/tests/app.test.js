import test from 'node:test';
import assert from 'node:assert/strict';
import { Readable, Writable } from 'node:stream';

// Use isolated in-memory SQLite DB for end-to-end integration tests
process.env.DB_PATH = ':memory:';

const { handleRequest } = await import('../server.js');

function inject({ method = 'GET', url = '/', body = null, token = null }) {
  return new Promise((resolve, reject) => {
    const payload = body !== null ? (typeof body === 'string' ? body : JSON.stringify(body)) : '';
    const req = new Readable({
      read() {
        if (payload) this.push(payload);
        this.push(null);
      }
    });
    req.method = method;
    req.url = url;
    req.headers = {
      host: 'localhost:3000',
      ...(payload ? { 'content-type': 'application/json' } : {}),
      ...(token ? { authorization: `Bearer ${token}` } : {})
    };

    const chunks = [];
    const headers = {};
    let statusCode = 200;

    const res = new Writable({
      write(chunk, _enc, cb) {
        chunks.push(Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk));
        cb();
      }
    });
    res.writeHead = (code, hdrs = {}) => {
      statusCode = code;
      for (const [k, v] of Object.entries(hdrs)) headers[k.toLowerCase()] = v;
      return res;
    };
    res.setHeader = (k, v) => {
      headers[k.toLowerCase()] = v;
    };
    res.on('finish', () => {
      const text = Buffer.concat(chunks).toString('utf8');
      resolve({
        status: statusCode,
        headers,
        text,
        json() {
          return JSON.parse(text);
        }
      });
    });
    res.on('error', reject);
    Promise.resolve(handleRequest(req, res)).catch(reject);
  });
}

test('Static frontend & public health/workflow validator endpoints respond cleanly', async () => {
  const html = await inject({ url: '/' });
  assert.equal(html.status, 200);
  assert.ok(html.text.includes('AI Deal & Negotiation Simulator'));

  const health = await inject({ url: '/api/health' });
  assert.equal(health.status, 200);
  assert.equal(health.json().database, 'sqlite (node:sqlite)');

  const wfVal = await inject({ url: '/api/workflows/validate' });
  assert.equal(wfVal.status, 200);
  assert.equal(wfVal.json().allValid, true);
  assert.equal(wfVal.json().workflows.length, 6);
});

test('Multi-account auth enforces authentication and strict per-user SQLite data isolation', async () => {
  const unauth = await inject({ url: '/api/deals' });
  assert.equal(unauth.status, 401);

  // Register User A & User B
  const regA = await inject({
    method: 'POST',
    url: '/api/auth/register',
    body: { name: 'User A', email: 'usera@test.local', password: 'Password123!' }
  });
  assert.equal(regA.status, 201);
  const tokenA = regA.json().token;

  const regB = await inject({
    method: 'POST',
    url: '/api/auth/register',
    body: { name: 'User B', email: 'userb@test.local', password: 'Password123!' }
  });
  assert.equal(regB.status, 201);
  const tokenB = regB.json().token;

  // User A creates a private deal
  const created = await inject({
    method: 'POST',
    url: '/api/deals',
    token: tokenA,
    body: { title: 'Confidential Deal A', counterparty: 'Secret Corp', offeredPrice: 80000, targetPrice: 95000, walkAwayPrice: 82000 }
  });
  assert.equal(created.status, 201);
  const dealId = created.json().deal.id;

  // User B must NOT be able to access User A's deal
  const crossRead = await inject({ url: `/api/deals/${dealId}`, token: tokenB });
  assert.equal(crossRead.status, 404);
});

test('Full E2E product flow: login -> evaluate -> human approvals -> simulate -> strategy comparison -> analytics', async () => {
  const login = await inject({
    method: 'POST',
    url: '/api/auth/login',
    body: { email: 'admin@deal-sim.local', password: 'Demo1234!' }
  });
  assert.equal(login.status, 200);
  const token = login.json().token;

  // Load deal from Scenario Template
  const scenRes = await inject({
    method: 'POST',
    url: '/api/deals/from-scenario',
    token,
    body: { scenarioId: 'scen_saas_renewal' }
  });
  assert.equal(scenRes.status, 201);
  const dealId = scenRes.json().deal.id;

  // Evaluate with Human Approval Gate enabled
  const evalRes = await inject({
    method: 'POST',
    url: `/api/deals/${dealId}/evaluate`,
    token,
    body: { requireApproval: true, scheduleFollowUp: true, channels: { json: true, telegram: true, email: true } }
  });
  assert.equal(evalRes.status, 200);
  const evalBody = evalRes.json();
  assert.equal(evalBody.evaluation.agentTrace.length, 6);
  assert.ok(evalBody.queuedApprovals.length >= 2, 'External actions must queue for human approval');

  // Approve first pending external action & reject second
  const apr1 = evalBody.queuedApprovals[0];
  const apr2 = evalBody.queuedApprovals[1];
  const approvedRes = await inject({ method: 'POST', url: `/api/approvals/${apr1.id}/approve`, token, body: {} });
  assert.equal(approvedRes.status, 200);
  assert.equal(approvedRes.json().approval.status, 'approved');

  const rejectedRes = await inject({ method: 'POST', url: `/api/approvals/${apr2.id}/reject`, token, body: { note: 'Hold off' } });
  assert.equal(rejectedRes.status, 200);
  assert.equal(rejectedRes.json().approval.status, 'rejected');

  // Run 2 negotiation simulation rounds with custom counterparty traits
  const r1 = await inject({
    method: 'POST',
    url: `/api/deals/${dealId}/simulate`,
    token,
    body: {
      counterpartyProfile: { persona: 'custom', aggressiveness: 60, flexibility: 65, budgetStrictness: 55, patienceRounds: 6 },
      userOffer: 91000,
      message: 'Proposing $91,000 with annual upfront payment and 2-year rate protection.'
    }
  });
  assert.equal(r1.status, 200);
  assert.equal(r1.json().turn.round, 1);

  const r2 = await inject({
    method: 'POST',
    url: `/api/deals/${dealId}/simulate`,
    token,
    body: {
      counterpartyProfile: { persona: 'custom', aggressiveness: 60, flexibility: 65, budgetStrictness: 55, patienceRounds: 6 },
      userOffer: 87000,
      message: 'We can meet at $87,000 if signed this week.'
    }
  });
  assert.equal(r2.status, 200);
  assert.equal(r2.json().behaviorAnalytics.totalRounds, 2);

  // Compare 4 strategies
  const compRes = await inject({
    method: 'POST',
    url: `/api/deals/${dealId}/compare-strategies`,
    token,
    body: { counterpartyProfile: { persona: 'tough_procurement' } }
  });
  assert.equal(compRes.status, 200);
  assert.equal(compRes.json().comparison.strategies.length, 4);

  // Analytics & KPIs report reflects everything persisted in SQLite
  const analyticsRes = await inject({ url: '/api/analytics', token });
  assert.equal(analyticsRes.status, 200);
  const analytics = analyticsRes.json();
  assert.ok(analytics.summary.totalNegotiationRounds >= 2);
  assert.ok(analytics.approvalStats.approved >= 1);
  assert.ok(analytics.approvalStats.rejected >= 1);
  assert.ok(analytics.strategyLeaderboard.length === 4);
});
