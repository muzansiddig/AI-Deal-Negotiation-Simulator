import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { fileURLToPath } from 'node:url';
import { DatabaseSync } from 'node:sqlite';
import { SCENARIO_TEMPLATES } from './simulator.js';
import { normalizeDealIntake } from './deal-engine.js';
import { WORKFLOW_SPECS } from './workflow-validator.js';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
export const ROOT_DIR = path.resolve(__dirname, '..');
export const DATA_DIR = path.join(ROOT_DIR, 'data');
export const RESULTS_DIR = path.join(DATA_DIR, 'results');

function loadEnvFile() {
  const envPath = path.join(ROOT_DIR, '.env');
  if (!fs.existsSync(envPath)) return;
  const lines = fs.readFileSync(envPath, 'utf8').split(/\r?\n/);
  for (const raw of lines) {
    const line = raw.trim();
    if (!line || line.startsWith('#')) continue;
    const eq = line.indexOf('=');
    if (eq <= 0) continue;
    const key = line.slice(0, eq).trim();
    let val = line.slice(eq + 1).trim();
    if ((val.startsWith('"') && val.endsWith('"')) || (val.startsWith("'") && val.endsWith("'"))) {
      val = val.slice(1, -1);
    }
    if (!(key in process.env)) process.env[key] = val;
  }
}

loadEnvFile();
fs.mkdirSync(DATA_DIR, { recursive: true });
fs.mkdirSync(RESULTS_DIR, { recursive: true });

export function generateId(prefix = 'id') {
  return `${prefix}_${crypto.randomBytes(5).toString('hex')}`;
}

export function hashPassword(password) {
  const salt = crypto.randomBytes(16).toString('hex');
  const hash = crypto.scryptSync(String(password), salt, 64).toString('hex');
  return `${salt}:${hash}`;
}

export function verifyPassword(password, storedHash) {
  const [salt, key] = String(storedHash || '').split(':');
  if (!salt || !key) return false;
  const derived = crypto.scryptSync(String(password), salt, 64);
  const keyBuf = Buffer.from(key, 'hex');
  if (derived.length !== keyBuf.length) return false;
  return crypto.timingSafeEqual(derived, keyBuf);
}

const DB_PATH = process.env.DB_PATH || path.join(DATA_DIR, 'negotiator.db');
export const db = new DatabaseSync(DB_PATH);
db.exec('PRAGMA journal_mode = WAL; PRAGMA foreign_keys = ON;');

db.exec(`
  CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    email TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'negotiator',
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL
  );

  CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
  );

  CREATE TABLE IF NOT EXISTS deals (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    title TEXT NOT NULL,
    counterparty TEXT NOT NULL,
    contact_name TEXT DEFAULT '',
    contact_email TEXT DEFAULT '',
    contact_role TEXT DEFAULT 'Decision Maker',
    role TEXT NOT NULL DEFAULT 'seller',
    currency TEXT NOT NULL DEFAULT 'USD',
    offered_price REAL NOT NULL DEFAULT 0,
    target_price REAL NOT NULL DEFAULT 0,
    walk_away_price REAL NOT NULL DEFAULT 0,
    cost_basis REAL NOT NULL DEFAULT 0,
    contract_months INTEGER NOT NULL DEFAULT 12,
    payment_terms TEXT NOT NULL DEFAULT 'Net-30',
    max_discount_percent REAL NOT NULL DEFAULT 15,
    min_margin_percent REAL NOT NULL DEFAULT 25,
    timeline_days INTEGER NOT NULL DEFAULT 14,
    urgency TEXT NOT NULL DEFAULT 'medium',
    notes TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'draft',
    evaluation_json TEXT,
    simulation_profile_json TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
  );

  CREATE TABLE IF NOT EXISTS negotiation_rounds (
    id TEXT PRIMARY KEY,
    deal_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    round_number INTEGER NOT NULL,
    user_offer REAL NOT NULL,
    user_message TEXT NOT NULL,
    counterparty_offer REAL NOT NULL,
    counterparty_reply TEXT NOT NULL,
    coach_tip TEXT DEFAULT '',
    suggested_next_offer REAL DEFAULT 0,
    deal_probability INTEGER DEFAULT 50,
    status TEXT NOT NULL DEFAULT 'active',
    engine_used TEXT DEFAULT 'deal-engine-local',
    injection_detected INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    FOREIGN KEY (deal_id) REFERENCES deals(id) ON DELETE CASCADE,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
  );

  CREATE TABLE IF NOT EXISTS strategy_comparisons (
    id TEXT PRIMARY KEY,
    deal_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    best_strategy_id TEXT NOT NULL,
    result_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (deal_id) REFERENCES deals(id) ON DELETE CASCADE,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
  );

  CREATE TABLE IF NOT EXISTS approvals (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    deal_id TEXT,
    deal_title TEXT DEFAULT '',
    action_type TEXT NOT NULL,
    target TEXT DEFAULT '',
    payload_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    decision_note TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    decided_at TEXT,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
  );

  CREATE TABLE IF NOT EXISTS knowledge_base (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    title TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'Playbook',
    tags_json TEXT NOT NULL DEFAULT '[]',
    content TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
  );

  CREATE TABLE IF NOT EXISTS contacts (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    name TEXT NOT NULL,
    company TEXT NOT NULL,
    role TEXT DEFAULT 'Decision Maker',
    email TEXT DEFAULT '',
    relationship TEXT DEFAULT 'Active',
    notes TEXT DEFAULT '',
    updated_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
  );

  CREATE TABLE IF NOT EXISTS calendar_events (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    deal_id TEXT,
    title TEXT NOT NULL,
    attendee TEXT NOT NULL,
    start_time TEXT NOT NULL,
    duration_minutes INTEGER NOT NULL DEFAULT 30,
    agenda TEXT DEFAULT '',
    source TEXT DEFAULT 'Calendar Agent',
    created_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
  );

  CREATE TABLE IF NOT EXISTS notifications (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    deal_id TEXT,
    deal_title TEXT DEFAULT '',
    channel TEXT NOT NULL,
    status TEXT NOT NULL,
    recipient TEXT DEFAULT '',
    message TEXT DEFAULT '',
    download_url TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
  );

  CREATE TABLE IF NOT EXISTS app_config (
    user_id TEXT PRIMARY KEY,
    config_json TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
  );
`);

const DEFAULT_KB = [
  {
    title: 'Enterprise SaaS Pricing & Discount Guardrails',
    category: 'Pricing Playbook',
    tags: ['saas', 'discount', 'renewal', 'margin', 'seller'],
    content: 'Maximum standard discount without VP approval is 15%. Never concede price without securing a trade-off such as multi-year lock-in (24+ months), annual upfront billing (+3.5% cash-flow value), or seat expansion commitments.'
  },
  {
    title: 'BATNA & ZOPA Negotiation Rules',
    category: 'Strategy',
    tags: ['batna', 'zopa', 'walk-away', 'concessions', 'leverage'],
    content: 'Anchor near target price and shrink concession sizes each round (50% -> 25% -> 10%). Verify ZOPA before conceding payment terms. Escalate or walk away when counterparty remains beyond BATNA with zero trade-offs.'
  },
  {
    title: 'Payment Terms & Cash-Flow Valuation',
    category: 'Finance',
    tags: ['net-30', 'net-60', 'upfront', 'payment', 'cashflow'],
    content: 'Annual Upfront billing yields +3.5% effective deal value compared to Net-30; Net-60 imposes -2.5% cash-flow drag and Net-90 imposes -4.5%. Require upfront milestones on high-urgency deals.'
  },
  {
    title: 'Handling Tough Procurement Counterparties',
    category: 'Tactics',
    tags: ['procurement', 'buyer', 'vendor', 'counter-offer', 'sla'],
    content: 'Separate scope from price when procurement cites budget caps: offer phased rollout, trimmed add-ons, or a 2-year price freeze in exchange for signing before quarter-end.'
  }
];

function seedUserWorkspace(userId, scenariosCount = 3) {
  const now = new Date().toISOString();
  const insertDeal = db.prepare(`
    INSERT INTO deals (
      id, user_id, title, counterparty, contact_name, contact_email, contact_role,
      role, currency, offered_price, target_price, walk_away_price, cost_basis,
      contract_months, payment_terms, max_discount_percent, min_margin_percent,
      timeline_days, urgency, notes, status, evaluation_json, simulation_profile_json,
      created_at, updated_at
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?)
  `);

  const insertContact = db.prepare(`
    INSERT INTO contacts (id, user_id, name, company, role, email, relationship, notes, updated_at)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
  `);

  for (const scen of SCENARIO_TEMPLATES.slice(0, scenariosCount)) {
    const dealId = generateId('deal');
    const simProfile = JSON.stringify({ persona: scen.persona || 'tough_procurement' });
    insertDeal.run(
      dealId,
      userId,
      scen.title,
      scen.counterparty,
      scen.contactName,
      scen.contactEmail,
      scen.contactRole,
      scen.role,
      scen.currency,
      scen.offeredPrice,
      scen.targetPrice,
      scen.walkAwayPrice,
      scen.costBasis,
      scen.contractMonths,
      scen.paymentTerms,
      scen.maxDiscountPercent,
      scen.minMarginPercent,
      scen.timelineDays,
      scen.urgency,
      scen.notes,
      'draft',
      simProfile,
      now,
      now
    );
    insertContact.run(
      generateId('cnt'),
      userId,
      scen.contactName,
      scen.counterparty,
      scen.contactRole,
      scen.contactEmail,
      'Active',
      `Primary stakeholder for ${scen.title}`,
      now
    );
  }

  const insertKb = db.prepare(`
    INSERT INTO knowledge_base (id, user_id, title, category, tags_json, content, created_at)
    VALUES (?, ?, ?, ?, ?, ?, ?)
  `);
  for (const entry of DEFAULT_KB) {
    insertKb.run(generateId('kb'), userId, entry.title, entry.category, JSON.stringify(entry.tags), entry.content, now);
  }

  db.prepare(`
    INSERT INTO calendar_events (id, user_id, deal_id, title, attendee, start_time, duration_minutes, agenda, source, created_at)
    VALUES (?, ?, NULL, ?, ?, ?, ?, ?, ?, ?)
  `).run(
    generateId('evt'),
    userId,
    'Weekly Deal Pipeline & BATNA Review',
    'Internal Deal Desk',
    new Date(Date.now() + 86400000).toISOString(),
    30,
    'Review pending external approvals and active negotiation benchmarks.',
    'Calendar Agent',
    now
  );
}

function seedDefaultAccounts() {
  const existing = db.prepare('SELECT COUNT(*) as c FROM users').get();
  if (existing.c > 0) return;

  const now = new Date().toISOString();
  const adminId = 'usr_admin_demo';
  const analystId = 'usr_analyst_demo';

  db.prepare('INSERT INTO users (id, email, name, role, password_hash, created_at) VALUES (?, ?, ?, ?, ?, ?)').run(
    adminId,
    'admin@deal-sim.local',
    'Lead Negotiator (Demo)',
    'admin',
    hashPassword('Demo1234!'),
    now
  );
  seedUserWorkspace(adminId, 3);

  db.prepare('INSERT INTO users (id, email, name, role, password_hash, created_at) VALUES (?, ?, ?, ?, ?, ?)').run(
    analystId,
    'analyst@deal-sim.local',
    'Deal Analyst (Demo)',
    'analyst',
    hashPassword('Demo1234!'),
    now
  );
  seedUserWorkspace(analystId, 2);
}

seedDefaultAccounts();

// ---------- USERS & SESSIONS ----------
export function createUser({ email, name, password, role = 'negotiator' }) {
  const normEmail = String(email || '').trim().toLowerCase();
  const id = generateId('usr');
  const now = new Date().toISOString();
  db.prepare('INSERT INTO users (id, email, name, role, password_hash, created_at) VALUES (?, ?, ?, ?, ?, ?)').run(
    id,
    normEmail,
    String(name || normEmail.split('@')[0]).trim(),
    role,
    hashPassword(password),
    now
  );
  seedUserWorkspace(id, 2);
  return getUserById(id);
}

export function getUserByEmail(email) {
  return db.prepare('SELECT * FROM users WHERE email = ?').get(String(email || '').trim().toLowerCase()) || null;
}

export function getUserById(id) {
  const row = db.prepare('SELECT id, email, name, role, created_at FROM users WHERE id = ?').get(id);
  return row || null;
}

export function createSession(userId) {
  const token = crypto.randomBytes(24).toString('hex');
  const now = new Date();
  const expires = new Date(now.getTime() + 7 * 86400000);
  db.prepare('INSERT INTO sessions (token, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)').run(
    token,
    userId,
    now.toISOString(),
    expires.toISOString()
  );
  return { token, expiresAt: expires.toISOString() };
}

export function getSessionUser(token) {
  if (!token) return null;
  const row = db
    .prepare(
      `SELECT u.id, u.email, u.name, u.role, u.created_at, s.expires_at
       FROM sessions s JOIN users u ON s.user_id = u.id
       WHERE s.token = ?`
    )
    .get(token);
  if (!row) return null;
  if (new Date(row.expires_at).getTime() < Date.now()) {
    db.prepare('DELETE FROM sessions WHERE token = ?').run(token);
    return null;
  }
  return { id: row.id, email: row.email, name: row.name, role: row.role, createdAt: row.created_at };
}

export function deleteSession(token) {
  if (!token) return;
  db.prepare('DELETE FROM sessions WHERE token = ?').run(token);
}

// ---------- DEALS & ROUNDS ----------
function hydrateDeal(row) {
  if (!row) return null;
  const rounds = db
    .prepare('SELECT * FROM negotiation_rounds WHERE deal_id = ? ORDER BY round_number ASC')
    .all(row.id)
    .map((r) => ({
      id: r.id,
      round: r.round_number,
      userOffer: r.user_offer,
      userMessage: r.user_message,
      counterpartyOffer: r.counterparty_offer,
      counterpartyReply: r.counterparty_reply,
      coachTip: r.coach_tip,
      suggestedNextOffer: r.suggested_next_offer,
      dealProbability: r.deal_probability,
      status: r.status,
      engineUsed: r.engine_used,
      injectionDetected: Boolean(r.injection_detected),
      timestamp: r.created_at
    }));

  const simProfile = row.simulation_profile_json ? JSON.parse(row.simulation_profile_json) : { persona: 'tough_procurement' };
  const lastRound = rounds[rounds.length - 1];
  const latestComp = db
    .prepare('SELECT result_json FROM strategy_comparisons WHERE deal_id = ? ORDER BY created_at DESC LIMIT 1')
    .get(row.id);

  return {
    id: row.id,
    userId: row.user_id,
    title: row.title,
    counterparty: row.counterparty,
    contactName: row.contact_name,
    contactEmail: row.contact_email,
    contactRole: row.contact_role,
    role: row.role,
    currency: row.currency,
    offeredPrice: row.offered_price,
    targetPrice: row.target_price,
    walkAwayPrice: row.walk_away_price,
    costBasis: row.cost_basis,
    contractMonths: row.contract_months,
    paymentTerms: row.payment_terms,
    maxDiscountPercent: row.max_discount_percent,
    minMarginPercent: row.min_margin_percent,
    timelineDays: row.timeline_days,
    urgency: row.urgency,
    notes: row.notes,
    status: row.status,
    createdAt: row.created_at,
    updatedAt: row.updated_at,
    evaluation: row.evaluation_json ? JSON.parse(row.evaluation_json) : null,
    strategyComparison: latestComp ? JSON.parse(latestComp.result_json) : null,
    simulation: {
      profile: simProfile,
      persona: simProfile.persona || 'tough_procurement',
      rounds,
      currentOffer: lastRound ? lastRound.counterpartyOffer : row.offered_price,
      dealProbability: lastRound ? lastRound.dealProbability : 58,
      status: lastRound ? lastRound.status : 'active'
    }
  };
}

export function getDeals(userId) {
  const rows = db.prepare('SELECT * FROM deals WHERE user_id = ? ORDER BY updated_at DESC').all(userId);
  return rows.map(hydrateDeal);
}

export function getDealById(userId, dealId) {
  const row = db.prepare('SELECT * FROM deals WHERE id = ? AND user_id = ?').get(dealId, userId);
  return hydrateDeal(row);
}

export function createDeal(userId, payload) {
  const intake = normalizeDealIntake(payload);
  const id = generateId('deal');
  const now = new Date().toISOString();
  const simProfile = JSON.stringify({
    persona: payload.persona || 'tough_procurement',
    aggressiveness: payload.aggressiveness,
    flexibility: payload.flexibility,
    budgetStrictness: payload.budgetStrictness,
    patienceRounds: payload.patienceRounds
  });

  db.prepare(`
    INSERT INTO deals (
      id, user_id, title, counterparty, contact_name, contact_email, contact_role,
      role, currency, offered_price, target_price, walk_away_price, cost_basis,
      contract_months, payment_terms, max_discount_percent, min_margin_percent,
      timeline_days, urgency, notes, status, evaluation_json, simulation_profile_json,
      created_at, updated_at
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'draft', NULL, ?, ?, ?)
  `).run(
    id,
    userId,
    intake.title,
    intake.counterparty,
    intake.contactName,
    intake.contactEmail,
    intake.contactRole,
    intake.role,
    intake.currency,
    intake.offeredPrice,
    intake.targetPrice,
    intake.walkAwayPrice,
    intake.costBasis,
    intake.contractMonths,
    intake.paymentTerms,
    intake.maxDiscountPercent,
    intake.minMarginPercent,
    intake.timelineDays,
    intake.urgency,
    intake.notes,
    simProfile,
    now,
    now
  );
  return getDealById(userId, id);
}

export function saveDealEvaluation(userId, dealId, status, evaluation) {
  const now = new Date().toISOString();
  db.prepare('UPDATE deals SET status = ?, evaluation_json = ?, updated_at = ? WHERE id = ? AND user_id = ?').run(
    status,
    JSON.stringify(evaluation),
    now,
    dealId,
    userId
  );
  return getDealById(userId, dealId);
}

export function appendNegotiationRound(userId, dealId, roundData, profile) {
  const now = new Date().toISOString();
  const id = generateId('rnd');
  db.prepare(`
    INSERT INTO negotiation_rounds (
      id, deal_id, user_id, round_number, user_offer, user_message,
      counterparty_offer, counterparty_reply, coach_tip, suggested_next_offer,
      deal_probability, status, engine_used, injection_detected, created_at
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
  `).run(
    id,
    dealId,
    userId,
    roundData.round,
    roundData.userOffer,
    roundData.userMessage,
    roundData.counterpartyOffer,
    roundData.counterpartyReply,
    roundData.coachTip || '',
    roundData.suggestedNextOffer || 0,
    roundData.dealProbability || 50,
    roundData.status || 'active',
    roundData.engineUsed || 'deal-engine-local',
    roundData.injectionDetected ? 1 : 0,
    now
  );

  const nextDealStatus = roundData.status === 'accepted' ? 'closed_won' : roundData.status === 'rejected' ? 'at_risk' : 'negotiating';
  db.prepare(
    'UPDATE deals SET offered_price = ?, status = ?, simulation_profile_json = ?, updated_at = ? WHERE id = ? AND user_id = ?'
  ).run(roundData.counterpartyOffer, nextDealStatus, JSON.stringify(profile || {}), now, dealId, userId);

  return getDealById(userId, dealId);
}

export function resetNegotiationRounds(userId, dealId, profile) {
  const now = new Date().toISOString();
  db.prepare('DELETE FROM negotiation_rounds WHERE deal_id = ? AND user_id = ?').run(dealId, userId);
  db.prepare('UPDATE deals SET status = ?, simulation_profile_json = ?, updated_at = ? WHERE id = ? AND user_id = ?').run(
    'draft',
    JSON.stringify(profile || { persona: 'tough_procurement' }),
    now,
    dealId,
    userId
  );
  return getDealById(userId, dealId);
}

export function getAllRoundsLog(userId, limit = 100) {
  return db
    .prepare(
      `SELECT r.*, d.title as deal_title, d.counterparty, d.currency
       FROM negotiation_rounds r
       JOIN deals d ON r.deal_id = d.id
       WHERE r.user_id = ?
       ORDER BY r.created_at DESC LIMIT ?`
    )
    .all(userId, limit)
    .map((r) => ({
      id: r.id,
      dealId: r.deal_id,
      dealTitle: r.deal_title,
      counterparty: r.counterparty,
      currency: r.currency,
      round: r.round_number,
      userOffer: r.user_offer,
      userMessage: r.user_message,
      counterpartyOffer: r.counterparty_offer,
      counterpartyReply: r.counterparty_reply,
      dealProbability: r.deal_probability,
      status: r.status,
      injectionDetected: Boolean(r.injection_detected),
      timestamp: r.created_at
    }));
}

export function saveStrategyComparison(userId, dealId, comparison) {
  const id = generateId('cmp');
  const now = new Date().toISOString();
  db.prepare(
    'INSERT INTO strategy_comparisons (id, deal_id, user_id, best_strategy_id, result_json, created_at) VALUES (?, ?, ?, ?, ?, ?)'
  ).run(id, dealId, userId, comparison.bestStrategyId, JSON.stringify(comparison), now);
  return { id, ...comparison };
}

export function deleteDeal(userId, dealId) {
  const res = db.prepare('DELETE FROM deals WHERE id = ? AND user_id = ?').run(dealId, userId);
  return res.changes > 0;
}

// ---------- APPROVALS QUEUE ----------
export function createApproval(userId, { dealId, dealTitle, actionType, target, payload }) {
  const id = generateId('apr');
  const now = new Date().toISOString();
  db.prepare(`
    INSERT INTO approvals (id, user_id, deal_id, deal_title, action_type, target, payload_json, status, created_at)
    VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?)
  `).run(id, userId, dealId || null, dealTitle || '', actionType, target || '', JSON.stringify(payload || {}), now);
  return getApprovalById(userId, id);
}

export function getApprovalById(userId, id) {
  const row = db.prepare('SELECT * FROM approvals WHERE id = ? AND user_id = ?').get(id, userId);
  if (!row) return null;
  return {
    id: row.id,
    dealId: row.deal_id,
    dealTitle: row.deal_title,
    actionType: row.action_type,
    target: row.target,
    payload: JSON.parse(row.payload_json),
    status: row.status,
    decisionNote: row.decision_note,
    createdAt: row.created_at,
    decidedAt: row.decided_at
  };
}

export function getApprovals(userId) {
  return db
    .prepare('SELECT * FROM approvals WHERE user_id = ? ORDER BY created_at DESC LIMIT 80')
    .all(userId)
    .map((row) => ({
      id: row.id,
      dealId: row.deal_id,
      dealTitle: row.deal_title,
      actionType: row.action_type,
      target: row.target,
      payload: JSON.parse(row.payload_json),
      status: row.status,
      decisionNote: row.decision_note,
      createdAt: row.created_at,
      decidedAt: row.decided_at
    }));
}

export function decideApproval(userId, id, status, decisionNote = '') {
  const now = new Date().toISOString();
  db.prepare('UPDATE approvals SET status = ?, decision_note = ?, decided_at = ? WHERE id = ? AND user_id = ?').run(
    status,
    decisionNote,
    now,
    id,
    userId
  );
  return getApprovalById(userId, id);
}

// ---------- KNOWLEDGE BASE ----------
export function getKnowledgeBase(userId) {
  return db
    .prepare('SELECT * FROM knowledge_base WHERE user_id = ? ORDER BY created_at DESC')
    .all(userId)
    .map((r) => ({
      id: r.id,
      title: r.title,
      category: r.category,
      tags: JSON.parse(r.tags_json || '[]'),
      content: r.content,
      createdAt: r.created_at
    }));
}

export function addKnowledgeEntry(userId, { title, category, tags, content }) {
  const id = generateId('kb');
  const now = new Date().toISOString();
  const tagArr = Array.isArray(tags)
    ? tags.map((t) => String(t).trim().toLowerCase()).filter(Boolean)
    : String(tags || '')
        .split(',')
        .map((t) => t.trim().toLowerCase())
        .filter(Boolean);
  db.prepare(
    'INSERT INTO knowledge_base (id, user_id, title, category, tags_json, content, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)'
  ).run(id, userId, String(title || 'Playbook').trim(), String(category || 'Playbook').trim(), JSON.stringify(tagArr), String(content || '').trim(), now);
  return { id, title, category: category || 'Playbook', tags: tagArr, content, createdAt: now };
}

export function deleteKnowledgeEntry(userId, id) {
  return db.prepare('DELETE FROM knowledge_base WHERE id = ? AND user_id = ?').run(id, userId).changes > 0;
}

export function searchKnowledgeBase(userId, queryText, limit = 3) {
  const kb = getKnowledgeBase(userId);
  const tokens = String(queryText || '')
    .toLowerCase()
    .split(/[^a-z0-9\u0600-\u06FF]+/)
    .filter((w) => w.length > 2);
  if (tokens.length === 0) return kb.slice(0, limit);
  const scored = kb.map((entry) => {
    const haystack = `${entry.title} ${entry.category} ${(entry.tags || []).join(' ')} ${entry.content}`.toLowerCase();
    let score = 0;
    for (const tok of tokens) if (haystack.includes(tok)) score += 1;
    return { entry, score };
  });
  scored.sort((a, b) => b.score - a.score);
  const top = scored.filter((s) => s.score > 0).slice(0, limit).map((s) => s.entry);
  return top.length > 0 ? top : kb.slice(0, limit);
}

// ---------- CONTACTS ----------
export function getContacts(userId) {
  return db.prepare('SELECT * FROM contacts WHERE user_id = ? ORDER BY updated_at DESC').all(userId);
}

export function upsertContact(userId, payload) {
  const now = new Date().toISOString();
  const email = String(payload.email || '').trim().toLowerCase();
  const name = String(payload.name || '').trim() || payload.company || 'Stakeholder';
  const company = String(payload.company || 'Unknown').trim();

  const existing = email
    ? db.prepare('SELECT * FROM contacts WHERE user_id = ? AND LOWER(email) = ?').get(userId, email)
    : db.prepare('SELECT * FROM contacts WHERE user_id = ? AND LOWER(name) = ? AND LOWER(company) = ?').get(userId, name.toLowerCase(), company.toLowerCase());

  if (existing) {
    db.prepare(
      'UPDATE contacts SET name = ?, company = ?, role = ?, email = ?, relationship = ?, notes = ?, updated_at = ? WHERE id = ?'
    ).run(
      name || existing.name,
      company || existing.company,
      payload.role || existing.role,
      payload.email || existing.email,
      payload.relationship || existing.relationship,
      payload.notes || existing.notes,
      now,
      existing.id
    );
    return { contact: db.prepare('SELECT * FROM contacts WHERE id = ?').get(existing.id), action: 'updated' };
  }

  const id = generateId('cnt');
  db.prepare(
    'INSERT INTO contacts (id, user_id, name, company, role, email, relationship, notes, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)'
  ).run(id, userId, name, company, payload.role || 'Decision Maker', payload.email || '', payload.relationship || 'Active', payload.notes || '', now);
  return { contact: db.prepare('SELECT * FROM contacts WHERE id = ?').get(id), action: 'created' };
}

export function deleteContact(userId, id) {
  return db.prepare('DELETE FROM contacts WHERE id = ? AND user_id = ?').run(id, userId).changes > 0;
}

// ---------- CALENDAR ----------
export function getCalendarEvents(userId) {
  return db
    .prepare('SELECT * FROM calendar_events WHERE user_id = ? ORDER BY start_time DESC')
    .all(userId)
    .map((e) => ({
      id: e.id,
      dealId: e.deal_id,
      title: e.title,
      attendee: e.attendee,
      startTime: e.start_time,
      durationMinutes: e.duration_minutes,
      agenda: e.agenda,
      source: e.source,
      createdAt: e.created_at
    }));
}

export function addCalendarEvent(userId, payload) {
  const id = generateId('evt');
  const now = new Date().toISOString();
  db.prepare(
    'INSERT INTO calendar_events (id, user_id, deal_id, title, attendee, start_time, duration_minutes, agenda, source, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)'
  ).run(
    id,
    userId,
    payload.dealId || null,
    String(payload.title || 'Negotiation Call').trim(),
    String(payload.attendee || 'Counterparty').trim(),
    payload.startTime || new Date(Date.now() + 86400000).toISOString(),
    Math.max(15, Number(payload.durationMinutes) || 30),
    String(payload.agenda || '').trim(),
    String(payload.source || 'Calendar Agent').trim(),
    now
  );
  return getCalendarEvents(userId).find((e) => e.id === id);
}

export function deleteCalendarEvent(userId, id) {
  return db.prepare('DELETE FROM calendar_events WHERE id = ? AND user_id = ?').run(id, userId).changes > 0;
}

// ---------- NOTIFICATIONS ----------
export function getNotifications(userId) {
  return db
    .prepare('SELECT * FROM notifications WHERE user_id = ? ORDER BY created_at DESC LIMIT 100')
    .all(userId)
    .map((n) => ({
      id: n.id,
      dealId: n.deal_id,
      dealTitle: n.deal_title,
      channel: n.channel,
      status: n.status,
      recipient: n.recipient,
      message: n.message,
      downloadUrl: n.download_url,
      timestamp: n.created_at
    }));
}

export function appendNotification(userId, record) {
  const id = generateId('ntf');
  const now = new Date().toISOString();
  db.prepare(
    'INSERT INTO notifications (id, user_id, deal_id, deal_title, channel, status, recipient, message, download_url, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)'
  ).run(
    id,
    userId,
    record.dealId || null,
    record.dealTitle || '',
    record.channel,
    record.status,
    record.recipient || '',
    record.message || '',
    record.downloadUrl || '',
    now
  );
  return { id, timestamp: now, ...record };
}

// ---------- JSON RESULT FILES ----------
export function saveResultJsonFile(dealId, payload) {
  fs.mkdirSync(RESULTS_DIR, { recursive: true });
  const safeId = String(dealId || 'deal').replace(/[^a-zA-Z0-9_-]/g, '');
  const filename = `deal-result-${safeId}-${Date.now()}.json`;
  const filePath = path.join(RESULTS_DIR, filename);
  fs.writeFileSync(filePath, JSON.stringify(payload, null, 2), 'utf8');
  return { filename, filePath };
}

export function listResultJsonFiles() {
  fs.mkdirSync(RESULTS_DIR, { recursive: true });
  return fs
    .readdirSync(RESULTS_DIR)
    .filter((f) => f.endsWith('.json'))
    .map((filename) => {
      const full = path.join(RESULTS_DIR, filename);
      const stat = fs.statSync(full);
      return {
        filename,
        sizeBytes: stat.size,
        createdAt: stat.mtime.toISOString(),
        downloadUrl: `/api/results/${encodeURIComponent(filename)}`
      };
    })
    .sort((a, b) => b.createdAt.localeCompare(a.createdAt));
}

export function readResultJsonFile(filename) {
  const safeName = path.basename(filename);
  if (!safeName.endsWith('.json')) return null;
  const full = path.join(RESULTS_DIR, safeName);
  if (!fs.existsSync(full)) return null;
  return fs.readFileSync(full, 'utf8');
}

// ---------- CONFIG ----------
const DEFAULT_CONFIG = {
  aiProvider: 'auto',
  openaiApiKey: '',
  openaiModel: 'gpt-4o-mini',
  geminiApiKey: '',
  geminiModel: 'gemini-2.5-flash',
  telegramBotToken: '',
  telegramChatId: '',
  notifyEmail: '',
  emailWebhookUrl: '',
  n8nWebhookUrl: '',
  autoSaveJson: true,
  requireApprovalForExternal: true
};

export function getRawConfig(userId) {
  const row = db.prepare('SELECT config_json FROM app_config WHERE user_id = ?').get(userId);
  const stored = row ? JSON.parse(row.config_json) : {};
  return {
    ...DEFAULT_CONFIG,
    ...stored,
    openaiApiKey: stored.openaiApiKey || process.env.OPENAI_API_KEY || '',
    geminiApiKey: stored.geminiApiKey || process.env.GEMINI_API_KEY || '',
    telegramBotToken: stored.telegramBotToken || process.env.TELEGRAM_BOT_TOKEN || '',
    telegramChatId: stored.telegramChatId || process.env.TELEGRAM_CHAT_ID || '',
    notifyEmail: stored.notifyEmail || process.env.NOTIFY_EMAIL || '',
    emailWebhookUrl: stored.emailWebhookUrl || process.env.EMAIL_WEBHOOK_URL || '',
    n8nWebhookUrl: stored.n8nWebhookUrl || process.env.N8N_WEBHOOK_URL || ''
  };
}

function maskSecret(val) {
  if (!val) return '';
  if (val.length <= 8) return '••••';
  return `${val.slice(0, 4)}••••${val.slice(-4)}`;
}

export function getPublicConfig(userId) {
  const cfg = getRawConfig(userId);
  return {
    aiProvider: cfg.aiProvider,
    openaiModel: cfg.openaiModel,
    geminiModel: cfg.geminiModel,
    hasOpenaiKey: Boolean(cfg.openaiApiKey),
    openaiKeyPreview: maskSecret(cfg.openaiApiKey),
    hasGeminiKey: Boolean(cfg.geminiApiKey),
    geminiKeyPreview: maskSecret(cfg.geminiApiKey),
    hasTelegramBotToken: Boolean(cfg.telegramBotToken),
    telegramTokenPreview: maskSecret(cfg.telegramBotToken),
    telegramChatId: cfg.telegramChatId,
    notifyEmail: cfg.notifyEmail,
    emailWebhookUrl: cfg.emailWebhookUrl,
    n8nWebhookUrl: cfg.n8nWebhookUrl,
    autoSaveJson: cfg.autoSaveJson,
    requireApprovalForExternal: cfg.requireApprovalForExternal !== false
  };
}

export function updateConfig(userId, patch) {
  const row = db.prepare('SELECT config_json FROM app_config WHERE user_id = ?').get(userId);
  const current = row ? JSON.parse(row.config_json) : {};
  const next = { ...DEFAULT_CONFIG, ...current };

  if (patch.aiProvider && ['auto', 'openai', 'gemini', 'local'].includes(patch.aiProvider)) next.aiProvider = patch.aiProvider;
  if (typeof patch.openaiModel === 'string' && patch.openaiModel.trim()) next.openaiModel = patch.openaiModel.trim();
  if (typeof patch.geminiModel === 'string' && patch.geminiModel.trim()) next.geminiModel = patch.geminiModel.trim();
  if (typeof patch.openaiApiKey === 'string' && patch.openaiApiKey !== '__KEEP__') next.openaiApiKey = patch.openaiApiKey.trim();
  if (typeof patch.geminiApiKey === 'string' && patch.geminiApiKey !== '__KEEP__') next.geminiApiKey = patch.geminiApiKey.trim();
  if (typeof patch.telegramBotToken === 'string' && patch.telegramBotToken !== '__KEEP__') next.telegramBotToken = patch.telegramBotToken.trim();
  if (typeof patch.telegramChatId === 'string') next.telegramChatId = patch.telegramChatId.trim();
  if (typeof patch.notifyEmail === 'string') next.notifyEmail = patch.notifyEmail.trim();
  if (typeof patch.emailWebhookUrl === 'string') next.emailWebhookUrl = patch.emailWebhookUrl.trim();
  if (typeof patch.n8nWebhookUrl === 'string') next.n8nWebhookUrl = patch.n8nWebhookUrl.trim();
  if (typeof patch.autoSaveJson === 'boolean') next.autoSaveJson = patch.autoSaveJson;
  if (typeof patch.requireApprovalForExternal === 'boolean') next.requireApprovalForExternal = patch.requireApprovalForExternal;

  db.prepare(
    'INSERT INTO app_config (user_id, config_json, updated_at) VALUES (?, ?, ?) ON CONFLICT(user_id) DO UPDATE SET config_json = excluded.config_json, updated_at = excluded.updated_at'
  ).run(userId, JSON.stringify(next), new Date().toISOString());

  return getPublicConfig(userId);
}

// ---------- WORKFLOWS FILE DOWNLOAD ----------
export function readWorkflowFile(filename) {
  const allowed = WORKFLOW_SPECS.find((w) => w.filename === filename);
  if (!allowed) return null;
  const full = path.join(ROOT_DIR, allowed.filename);
  if (!fs.existsSync(full)) return null;
  return fs.readFileSync(full, 'utf8');
}
