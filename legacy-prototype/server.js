import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  addCalendarEvent,
  addKnowledgeEntry,
  appendNegotiationRound,
  createDeal,
  createSession,
  createUser,
  decideApproval,
  deleteCalendarEvent,
  deleteContact,
  deleteDeal,
  deleteKnowledgeEntry,
  deleteSession,
  getAllRoundsLog,
  getApprovals,
  getCalendarEvents,
  getContacts,
  getDealById,
  getDeals,
  getKnowledgeBase,
  getNotifications,
  getPublicConfig,
  getRawConfig,
  getSessionUser,
  getUserByEmail,
  listResultJsonFiles,
  readResultJsonFile,
  readWorkflowFile,
  resetNegotiationRounds,
  saveStrategyComparison,
  searchKnowledgeBase,
  updateConfig,
  upsertContact,
  verifyPassword
} from './src/db.js';
import { generateDealContent, simulateNegotiationTurn } from './src/ai-engine.js';
import { runSupervisorDealPipeline } from './src/agents.js';
import { executeApprovedExternalAction } from './src/notifications.js';
import {
  PERSONA_PRESETS,
  SCENARIO_TEMPLATES,
  analyzeRoundBehavior,
  compareNegotiationStrategies,
  resolveCounterpartyProfile
} from './src/simulator.js';
import { computeUserAnalytics } from './src/analytics.js';
import { validateAllWorkflows, validateWorkflow } from './src/workflow-validator.js';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const PUBLIC_DIR = path.join(__dirname, 'public');
const PORT = Number(process.env.PORT) || 3000;
const SESSION_COOKIE = 'deal_sim_session';

const MIME_TYPES = {
  '.html': 'text/html; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.ico': 'image/x-icon'
};

function sendJson(res, statusCode, payload, extraHeaders = {}) {
  res.writeHead(statusCode, {
    'Content-Type': 'application/json; charset=utf-8',
    'Cache-Control': 'no-store',
    ...extraHeaders
  });
  res.end(JSON.stringify(payload));
}

function sendError(res, statusCode, message) {
  sendJson(res, statusCode, { error: message });
}

function parseCookies(cookieHeader = '') {
  const out = {};
  for (const part of String(cookieHeader || '').split(';')) {
    const idx = part.indexOf('=');
    if (idx > 0) {
      out[part.slice(0, idx).trim()] = decodeURIComponent(part.slice(idx + 1).trim());
    }
  }
  return out;
}

function extractToken(req) {
  const auth = req.headers?.authorization || '';
  if (auth.startsWith('Bearer ')) return auth.slice(7).trim();
  const cookies = parseCookies(req.headers?.cookie || '');
  return cookies[SESSION_COOKIE] || null;
}

function buildSessionCookie(token, maxAgeSec = 7 * 86400) {
  return `${SESSION_COOKIE}=${encodeURIComponent(token)}; Path=/; HttpOnly; SameSite=Lax; Max-Age=${maxAgeSec}`;
}

function readBody(req) {
  return new Promise((resolve, reject) => {
    let body = '';
    req.on('data', (chunk) => {
      body += chunk;
      if (body.length > 2 * 1024 * 1024) {
        reject(new Error('Request payload too large'));
        req.destroy();
      }
    });
    req.on('end', () => {
      if (!body.trim()) return resolve({});
      try {
        resolve(JSON.parse(body));
      } catch {
        reject(new Error('Invalid JSON body'));
      }
    });
    req.on('error', reject);
  });
}

function serveStatic(req, res, pathname) {
  const safePath = pathname === '/' ? '/index.html' : pathname;
  const resolved = path.resolve(PUBLIC_DIR, `.${safePath}`);
  if (!resolved.startsWith(PUBLIC_DIR) || !fs.existsSync(resolved) || fs.statSync(resolved).isDirectory()) {
    const fallback = path.join(PUBLIC_DIR, 'index.html');
    if (fs.existsSync(fallback)) {
      res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
      fs.createReadStream(fallback).pipe(res);
      return;
    }
    res.writeHead(404, { 'Content-Type': 'text/plain; charset=utf-8' });
    res.end('Not Found');
    return;
  }
  const ext = path.extname(resolved).toLowerCase();
  res.writeHead(200, { 'Content-Type': MIME_TYPES[ext] || 'application/octet-stream' });
  fs.createReadStream(resolved).pipe(res);
}

async function handleApi(req, res, urlObj) {
  const { pathname } = urlObj;
  const method = req.method || 'GET';

  // Public health & workflow inspection endpoints
  if (method === 'GET' && pathname === '/api/health') {
    return sendJson(res, 200, {
      status: 'ok',
      service: 'AI Deal & Negotiation Simulator',
      database: 'sqlite (node:sqlite)',
      nodeVersion: process.version,
      timestamp: new Date().toISOString()
    });
  }

  if (method === 'GET' && pathname === '/api/workflows/validate') {
    const reports = validateAllWorkflows();
    return sendJson(res, 200, {
      allValid: reports.every((r) => r.valid),
      workflows: reports
    });
  }

  const wfValidateOne = pathname.match(/^\/api\/workflows\/([^/]+)\/validate$/);
  if (wfValidateOne && method === 'GET') {
    const report = validateWorkflow(decodeURIComponent(wfValidateOne[1]));
    return sendJson(res, 200, { workflow: report });
  }

  const wfDownload = pathname.match(/^\/api\/workflows\/([^/]+)\/download$/);
  if (wfDownload && method === 'GET') {
    const filename = decodeURIComponent(wfDownload[1]);
    const content = readWorkflowFile(filename);
    if (!content) return sendError(res, 404, 'Workflow file not found');
    res.writeHead(200, {
      'Content-Type': 'application/json; charset=utf-8',
      'Content-Disposition': `attachment; filename="${path.basename(filename)}"`
    });
    res.end(content);
    return;
  }

  // ---------- AUTH ROUTES ----------
  if (method === 'POST' && pathname === '/api/auth/register') {
    const body = await readBody(req);
    const email = String(body.email || '').trim().toLowerCase();
    const password = String(body.password || '');
    if (!email || !email.includes('@')) return sendError(res, 400, 'Valid email is required.');
    if (password.length < 6) return sendError(res, 400, 'Password must be at least 6 characters.');
    if (getUserByEmail(email)) return sendError(res, 409, 'An account with this email already exists.');

    const user = createUser({ email, name: body.name || email.split('@')[0], password });
    const session = createSession(user.id);
    return sendJson(res, 201, { user, token: session.token }, { 'Set-Cookie': buildSessionCookie(session.token) });
  }

  if (method === 'POST' && pathname === '/api/auth/login') {
    const body = await readBody(req);
    const email = String(body.email || '').trim().toLowerCase();
    const password = String(body.password || '');
    const record = getUserByEmail(email);
    if (!record || !verifyPassword(password, record.password_hash)) {
      return sendError(res, 401, 'Invalid email or password.');
    }
    const session = createSession(record.id);
    const user = { id: record.id, email: record.email, name: record.name, role: record.role, createdAt: record.created_at };
    return sendJson(res, 200, { user, token: session.token }, { 'Set-Cookie': buildSessionCookie(session.token) });
  }

  if (method === 'POST' && pathname === '/api/auth/logout') {
    const token = extractToken(req);
    deleteSession(token);
    return sendJson(res, 200, { ok: true }, { 'Set-Cookie': buildSessionCookie('', 0) });
  }

  if (method === 'GET' && pathname === '/api/auth/me') {
    const user = getSessionUser(extractToken(req));
    return sendJson(res, 200, { authenticated: Boolean(user), user });
  }

  // ---------- REQUIRE AUTH FOR WORKSPACE ENDPOINTS ----------
  const user = getSessionUser(extractToken(req));
  if (!user) {
    return sendError(res, 401, 'Authentication required. Please sign in.');
  }

  // Dashboard aggregate
  if (method === 'GET' && pathname === '/api/dashboard') {
    const deals = getDeals(user.id);
    const analytics = computeUserAnalytics(user.id);
    return sendJson(res, 200, {
      user,
      kpis: {
        totalDeals: analytics.summary.totalDeals,
        evaluatedDeals: analytics.summary.evaluatedDeals,
        avgScore: analytics.summary.avgDealScore,
        totalPipeline: analytics.summary.totalTargetPipeline,
        kbCount: getKnowledgeBase(user.id).length,
        pendingApprovalsCount: analytics.approvalStats.pending,
        savedResultsCount: listResultJsonFiles().length
      },
      analytics,
      deals,
      scenarios: SCENARIO_TEMPLATES,
      personas: PERSONA_PRESETS,
      approvals: getApprovals(user.id),
      kb: getKnowledgeBase(user.id),
      contacts: getContacts(user.id),
      calendar: getCalendarEvents(user.id),
      notifications: getNotifications(user.id),
      results: listResultJsonFiles(),
      workflows: validateAllWorkflows(),
      config: getPublicConfig(user.id)
    });
  }

  // Analytics & Rounds Audit Log
  if (method === 'GET' && pathname === '/api/analytics') {
    return sendJson(res, 200, computeUserAnalytics(user.id));
  }
  if (method === 'GET' && pathname === '/api/rounds') {
    return sendJson(res, 200, { rounds: getAllRoundsLog(user.id, 150) });
  }
  if (method === 'GET' && pathname === '/api/scenarios') {
    return sendJson(res, 200, { scenarios: SCENARIO_TEMPLATES, personas: PERSONA_PRESETS });
  }

  // Deals CRUD
  if (method === 'GET' && pathname === '/api/deals') {
    return sendJson(res, 200, { deals: getDeals(user.id) });
  }
  if (method === 'POST' && pathname === '/api/deals') {
    const body = await readBody(req);
    if (!body.title || !body.counterparty) {
      return sendError(res, 400, 'Deal title and counterparty are required.');
    }
    const deal = createDeal(user.id, body);
    return sendJson(res, 201, { deal });
  }
  if (method === 'POST' && pathname === '/api/deals/from-scenario') {
    const body = await readBody(req);
    const scen = SCENARIO_TEMPLATES.find((s) => s.id === body.scenarioId);
    if (!scen) return sendError(res, 404, 'Scenario template not found.');
    const deal = createDeal(user.id, scen);
    return sendJson(res, 201, { deal });
  }

  // Deal actions
  const dealMatch = pathname.match(/^\/api\/deals\/([^/]+)(?:\/(evaluate|simulate|compare-strategies|behavior))?$/);
  if (dealMatch) {
    const dealId = decodeURIComponent(dealMatch[1]);
    const action = dealMatch[2] || null;
    const deal = getDealById(user.id, dealId);
    if (!deal) return sendError(res, 404, 'Deal not found.');

    if (!action && method === 'GET') return sendJson(res, 200, { deal });
    if (!action && method === 'DELETE') {
      deleteDeal(user.id, dealId);
      return sendJson(res, 200, { deleted: true });
    }

    if (action === 'evaluate' && method === 'POST') {
      const body = await readBody(req);
      const output = await runSupervisorDealPipeline(user.id, deal, {
        scheduleFollowUp: body.scheduleFollowUp !== false,
        requireApproval: body.requireApproval,
        channels: body.channels
      });
      return sendJson(res, 200, output);
    }

    if (action === 'simulate' && method === 'POST') {
      const body = await readBody(req);
      const profile = resolveCounterpartyProfile(deal, body.counterpartyProfile || { persona: body.persona });
      if (body.reset) {
        const updated = resetNegotiationRounds(user.id, dealId, profile);
        return sendJson(res, 200, { deal: updated, behaviorAnalytics: analyzeRoundBehavior(updated, []) });
      }

      if (!body.message || !String(body.message).trim()) {
        return sendError(res, 400, 'Negotiation message is required.');
      }

      const history = deal.simulation?.rounds || [];
      const kbHits = searchKnowledgeBase(user.id, `${deal.title} ${body.message} ${deal.notes}`, 2);
      const turn = await simulateNegotiationTurn({
        deal,
        userMessage: String(body.message).trim(),
        userOffer: Number(body.userOffer) || deal.targetPrice,
        counterpartyProfile: profile,
        history,
        kbHits,
        config: getRawConfig(user.id)
      });

      const roundRecord = {
        round: turn.round,
        userMessage: String(body.message).trim(),
        userOffer: Number(body.userOffer) || deal.targetPrice,
        counterpartyReply: turn.counterpartyReply,
        counterpartyOffer: turn.counterpartyOffer,
        coachTip: turn.coachTip,
        suggestedNextOffer: turn.suggestedNextOffer,
        dealProbability: turn.dealProbability,
        status: turn.status,
        engineUsed: turn.engineUsed,
        injectionDetected: turn.injectionDetected
      };

      const updatedDeal = appendNegotiationRound(user.id, dealId, roundRecord, profile);
      return sendJson(res, 200, {
        deal: updatedDeal,
        turn: roundRecord,
        behaviorAnalytics: analyzeRoundBehavior(updatedDeal, updatedDeal.simulation.rounds)
      });
    }

    if (action === 'compare-strategies' && method === 'POST') {
      const body = await readBody(req);
      const profile = resolveCounterpartyProfile(deal, body.counterpartyProfile || deal.simulation?.profile || {});
      const comparison = compareNegotiationStrategies(deal, profile);
      const saved = saveStrategyComparison(user.id, dealId, comparison);
      return sendJson(res, 200, { comparison: saved });
    }

    if (action === 'behavior' && method === 'GET') {
      return sendJson(res, 200, {
        behavior: analyzeRoundBehavior(deal, deal.simulation?.rounds || [])
      });
    }
  }

  // Human-in-the-loop Approvals Queue
  if (method === 'GET' && pathname === '/api/approvals') {
    return sendJson(res, 200, { approvals: getApprovals(user.id) });
  }
  const aprMatch = pathname.match(/^\/api\/approvals\/([^/]+)\/(approve|reject)$/);
  if (aprMatch && method === 'POST') {
    const aprId = decodeURIComponent(aprMatch[1]);
    const decision = aprMatch[2];
    const body = await readBody(req);
    if (decision === 'approve') {
      const result = await executeApprovedExternalAction(user.id, aprId, body.note || 'Approved via Deal Desk');
      return sendJson(res, 200, result);
    }
    const rejected = decideApproval(user.id, aprId, 'rejected', body.note || 'Rejected by user');
    if (!rejected) return sendError(res, 404, 'Approval item not found.');
    return sendJson(res, 200, { approval: rejected });
  }

  // Standalone Content Creator Agent
  if (method === 'POST' && pathname === '/api/agents/content') {
    const body = await readBody(req);
    const deal = body.dealId ? getDealById(user.id, body.dealId) : null;
    if (!deal) return sendError(res, 404, 'Please select a valid deal first.');
    const result = await generateDealContent({
      contentType: body.contentType || 'counter_offer_email',
      deal,
      instructions: body.instructions || '',
      config: getRawConfig(user.id)
    });
    return sendJson(res, 200, result);
  }

  // Knowledge Base
  if (method === 'GET' && pathname === '/api/kb') return sendJson(res, 200, { kb: getKnowledgeBase(user.id) });
  if (method === 'POST' && pathname === '/api/kb') {
    const body = await readBody(req);
    if (!body.title || !body.content) return sendError(res, 400, 'Playbook title and content are required.');
    return sendJson(res, 201, { entry: addKnowledgeEntry(user.id, body) });
  }
  const kbDel = pathname.match(/^\/api\/kb\/([^/]+)$/);
  if (kbDel && method === 'DELETE') {
    if (!deleteKnowledgeEntry(user.id, decodeURIComponent(kbDel[1]))) return sendError(res, 404, 'Entry not found.');
    return sendJson(res, 200, { deleted: true });
  }

  // Contacts
  if (method === 'GET' && pathname === '/api/contacts') return sendJson(res, 200, { contacts: getContacts(user.id) });
  if (method === 'POST' && pathname === '/api/contacts') {
    const body = await readBody(req);
    if (!body.name) return sendError(res, 400, 'Contact name is required.');
    return sendJson(res, 201, upsertContact(user.id, body));
  }
  const cntDel = pathname.match(/^\/api\/contacts\/([^/]+)$/);
  if (cntDel && method === 'DELETE') {
    if (!deleteContact(user.id, decodeURIComponent(cntDel[1]))) return sendError(res, 404, 'Contact not found.');
    return sendJson(res, 200, { deleted: true });
  }

  // Calendar
  if (method === 'GET' && pathname === '/api/calendar') return sendJson(res, 200, { calendar: getCalendarEvents(user.id) });
  if (method === 'POST' && pathname === '/api/calendar') {
    const body = await readBody(req);
    if (!body.title) return sendError(res, 400, 'Event title is required.');
    return sendJson(res, 201, { event: addCalendarEvent(user.id, body) });
  }
  const evtDel = pathname.match(/^\/api\/calendar\/([^/]+)$/);
  if (evtDel && method === 'DELETE') {
    if (!deleteCalendarEvent(user.id, decodeURIComponent(evtDel[1]))) return sendError(res, 404, 'Event not found.');
    return sendJson(res, 200, { deleted: true });
  }

  // Notifications & Results
  if (method === 'GET' && pathname === '/api/notifications') return sendJson(res, 200, { notifications: getNotifications(user.id) });
  if (method === 'GET' && pathname === '/api/results') return sendJson(res, 200, { results: listResultJsonFiles() });
  const resDownload = pathname.match(/^\/api\/results\/([^/]+)$/);
  if (resDownload && method === 'GET') {
    const filename = decodeURIComponent(resDownload[1]);
    const content = readResultJsonFile(filename);
    if (!content) return sendError(res, 404, 'Result JSON file not found');
    res.writeHead(200, {
      'Content-Type': 'application/json; charset=utf-8',
      'Content-Disposition': `attachment; filename="${path.basename(filename)}"`
    });
    res.end(content);
    return;
  }

  // Workflows & Config
  if (method === 'GET' && pathname === '/api/workflows') return sendJson(res, 200, { workflows: validateAllWorkflows() });
  if (method === 'GET' && pathname === '/api/config') return sendJson(res, 200, { config: getPublicConfig(user.id) });
  if (method === 'PUT' && pathname === '/api/config') {
    const body = await readBody(req);
    return sendJson(res, 200, { config: updateConfig(user.id, body) });
  }

  return sendError(res, 404, `API endpoint not found: ${method} ${pathname}`);
}

export async function handleRequest(req, res) {
  try {
    const urlObj = new URL(req.url || '/', `http://${req.headers?.host || 'localhost'}`);
    if (urlObj.pathname.startsWith('/api/')) {
      await handleApi(req, res, urlObj);
    } else {
      serveStatic(req, res, urlObj.pathname);
    }
  } catch (err) {
    sendError(res, 500, err.message || 'Internal server error');
  }
}

export function createServer() {
  return http.createServer(handleRequest);
}

const isMain = process.argv[1] && path.resolve(process.argv[1]) === __filename;
if (isMain) {
  const server = createServer();
  server.listen(PORT, () => {
    console.log(`\n🤝 AI Deal & Negotiation Simulator (SQLite + Multi-Account + Approvals)`);
    console.log(`🌐 Web App: http://localhost:${PORT}`);
    console.log(`🧪 Demo Login: admin@deal-sim.local / Demo1234! (or analyst@deal-sim.local / Demo1234!)\n`);
  });
}
