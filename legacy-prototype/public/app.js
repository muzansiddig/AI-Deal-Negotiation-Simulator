const I18N = {
  ar: {
    appTitle: 'AI Deal & Negotiation Simulator',
    appSubtitle: 'محرك صفقات مالي + محاكاة تفاوض ذكية + موافقات بشرية + SQLite + n8n',
    authSub: 'منصة محاكاة وتقييم الصفقات — قاعدة بيانات SQLite وحسابات متعددة',
    loginBtn: 'تسجيل الدخول',
    registerBtn: 'إنشاء حساب جديد',
    logoutBtn: 'خروج',
    newDealBtn: '+ صفقة جديدة',
    kpiDeals: 'إجمالي الصفقات',
    kpiPipeline: 'قيمة المحفظة المستهدفة',
    kpiAvgScore: 'متوسط التقييم',
    kpiApprovals: 'موافقات بانتظار القرار',
    kpiResults: 'تقارير JSON',
    tabEvaluator: 'محرك الصفقات والتقييم',
    tabSimulator: 'المحاكاة ومقارنة الاستراتيجيات',
    tabApprovals: 'الموافقات الخارجية',
    tabAnalytics: 'التقارير ومؤشرات الأداء',
    tabAgents: 'الوكلاء (CRM، التقويم، المحتوى)',
    tabKb: 'قاعدة المعرفة (KB)',
    tabWorkflows: 'مدقق n8n والإشعارات',
    tabSettings: 'الإعدادات',
    dealsListTitle: 'الصفقات النشطة',
    loadScenarioBtn: '+ سيناريو',
    runEvaluationBtn: '⚡ تقييم الصفقة وتشغيل الوكلاء',
    compareStrategiesBtn: '📊 مقارنة نتائج 4 استراتيجيات',
    approvalsTitle: 'قائمة الموافقات البشرية قبل العمليات الخارجية',
    approvalsHint: 'لا يتم إرسال أي بريد أو رسالة Telegram أو دعوة تقويم خارجية قبل موافقتك الصريحة.'
  },
  en: {
    appTitle: 'AI Deal & Negotiation Simulator',
    appSubtitle: 'Financial Deal Engine + Custom Simulator + Human Approvals + SQLite + n8n',
    authSub: 'Enterprise Deal Negotiation Platform — Persistent SQLite & Multi-Account',
    loginBtn: 'Sign In',
    registerBtn: 'Create Account',
    logoutBtn: 'Sign Out',
    newDealBtn: '+ New Deal',
    kpiDeals: 'Total Deals',
    kpiPipeline: 'Target Pipeline',
    kpiAvgScore: 'Avg Deal Score',
    kpiApprovals: 'Pending Approvals',
    kpiResults: 'JSON Reports',
    tabEvaluator: 'Deal Engine & Evaluator',
    tabSimulator: 'Simulator & Strategy Matrix',
    tabApprovals: 'External Approvals',
    tabAnalytics: 'Reports & KPIs',
    tabAgents: 'Sub-Agents (CRM, Calendar, Content)',
    tabKb: 'Knowledge Base',
    tabWorkflows: 'n8n Validator & Logs',
    tabSettings: 'Settings',
    dealsListTitle: 'Active Deals',
    loadScenarioBtn: '+ Scenario',
    runEvaluationBtn: '⚡ Run Deal Engine & Agents',
    compareStrategiesBtn: '📊 Compare 4 Strategies',
    approvalsTitle: 'Human-in-the-Loop External Approvals Queue',
    approvalsHint: 'No external Email, Telegram alert, Calendar invite, or n8n webhook fires without explicit approval.'
  }
};

const state = {
  lang: 'ar',
  authMode: 'login',
  user: null,
  dashboard: null,
  selectedDealId: null,
  simDealId: null,
  suggestedCoachOffer: null
};

const $ = (id) => document.getElementById(id);

function escapeHtml(str) {
  return String(str ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');
}

function formatMoney(amount, currency = 'USD') {
  const num = Number(amount) || 0;
  try {
    return new Intl.NumberFormat('en-US', { style: 'currency', currency: currency || 'USD', maximumFractionDigits: 0 }).format(num);
  } catch {
    return `$${Math.round(num).toLocaleString('en-US')}`;
  }
}

function formatDate(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString(state.lang === 'ar' ? 'ar-EG' : 'en-US', { dateStyle: 'medium', timeStyle: 'short' });
}

function showToast(msg) {
  const el = $('toast');
  el.textContent = msg;
  el.classList.remove('hidden');
  clearTimeout(showToast._timer);
  showToast._timer = setTimeout(() => el.classList.add('hidden'), 3400);
}

async function api(url, options = {}) {
  const res = await fetch(url, {
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
    ...options
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    if (res.status === 401 && !url.startsWith('/api/auth/')) {
      showAuthOverlay();
    }
    throw new Error(data.error || `Request failed (${res.status})`);
  }
  return data;
}

function applyLanguage() {
  const dict = I18N[state.lang];
  document.documentElement.lang = state.lang;
  document.documentElement.dir = state.lang === 'ar' ? 'rtl' : 'ltr';
  $('langToggleBtn').textContent = state.lang === 'ar' ? 'English' : 'العربية';
  document.querySelectorAll('[data-i18n]').forEach((el) => {
    const key = el.getAttribute('data-i18n');
    if (dict[key]) el.textContent = dict[key];
  });
}

function switchTab(tabName) {
  document.querySelectorAll('.tab').forEach((btn) => btn.classList.toggle('active', btn.dataset.tab === tabName));
  document.querySelectorAll('.tab-panel').forEach((panel) => panel.classList.toggle('active', panel.id === `panel-${tabName}`));
}

function showAuthOverlay() {
  $('authOverlay').classList.remove('hidden');
  $('appShell').classList.add('hidden');
}

function showAppShell() {
  $('authOverlay').classList.add('hidden');
  $('appShell').classList.remove('hidden');
}

async function bootstrapAuth() {
  const me = await api('/api/auth/me');
  if (me.authenticated && me.user) {
    state.user = me.user;
    showAppShell();
    await refreshDashboard();
  } else {
    showAuthOverlay();
  }
}

async function refreshDashboard() {
  const data = await api('/api/dashboard');
  state.dashboard = data;
  state.user = data.user;
  if (!state.selectedDealId || !data.deals.some((d) => d.id === state.selectedDealId)) {
    state.selectedDealId = data.deals[0]?.id || null;
  }
  if (!state.simDealId || !data.deals.some((d) => d.id === state.simDealId)) {
    state.simDealId = data.deals[0]?.id || null;
  }
  renderAll();
}

function renderAll() {
  if (!state.dashboard) return;
  const { user, kpis, analytics, deals, scenarios, approvals, kb, contacts, calendar, notifications, results, workflows, config } = state.dashboard;

  $('currentUserName').textContent = `${user.name} (${user.email})`;
  const activeEngine =
    config.aiProvider === 'local'
      ? 'Local Deal Engine'
      : config.hasOpenaiKey
        ? `OpenAI (${config.openaiModel})`
        : config.hasGeminiKey
          ? `Gemini (${config.geminiModel})`
          : 'Deal Engine + Guardrails';
  $('engineStatusText').textContent = activeEngine;

  $('kpiTotalDeals').textContent = kpis.totalDeals;
  $('kpiPipeline').textContent = formatMoney(kpis.totalPipeline, 'USD');
  $('kpiAvgScore').textContent = kpis.evaluatedDeals ? `${kpis.avgScore}/100` : '—';
  $('kpiPendingApprovals').textContent = kpis.pendingApprovalsCount;
  $('approvalsTabBadge').textContent = kpis.pendingApprovalsCount;
  $('kpiResultsCount').textContent = kpis.savedResultsCount;

  // Scenario quick select
  $('quickScenarioSelect').innerHTML = (scenarios || [])
    .map((s) => `<option value="${escapeHtml(s.id)}">${escapeHtml(s.name)} (${s.role.toUpperCase()})</option>`)
    .join('');

  renderDealsList(deals);
  renderSelectedDeal(deals);
  renderSimulator(deals);
  renderApprovals(approvals);
  renderAnalytics(analytics);
  renderContacts(contacts);
  renderCalendar(calendar);
  renderContentDealSelect(deals);
  renderKnowledgeBase(kb);
  renderWorkflows(workflows);
  renderNotifications(notifications);
  renderResultFiles(results);
  renderSettings(config);
}

function renderDealsList(deals) {
  $('dealCountBadge').textContent = deals.length;
  const container = $('dealList');
  if (!deals.length) {
    container.innerHTML = `<p class="muted small">No deals yet.</p>`;
    return;
  }
  container.innerHTML = deals
    .map((d) => {
      const verdict = d.evaluation?.verdict;
      const cls = verdict === 'ACCEPT' ? 'good' : verdict === 'WALK_AWAY' ? 'danger' : verdict === 'ESCALATE' ? 'warn' : 'info';
      return `
        <div class="deal-item ${d.id === state.selectedDealId ? 'active' : ''}" data-deal-id="${escapeHtml(d.id)}">
          <div class="deal-item-title">${escapeHtml(d.title)}</div>
          <div class="deal-item-meta">
            <span>${escapeHtml(d.counterparty)} • ${d.role.toUpperCase()}</span>
            <strong>${formatMoney(d.offeredPrice, d.currency)}</strong>
          </div>
          <div class="deal-item-meta" style="margin-top:5px;">
            <span>Target: ${formatMoney(d.targetPrice, d.currency)}</span>
            ${verdict ? `<span class="badge ${cls}">${verdict} (${d.evaluation.score})</span>` : `<span class="badge">${escapeHtml(d.status)}</span>`}
          </div>
        </div>
      `;
    })
    .join('');

  container.querySelectorAll('.deal-item').forEach((item) => {
    item.addEventListener('click', () => {
      state.selectedDealId = item.dataset.dealId;
      renderDealsList(deals);
      renderSelectedDeal(deals);
    });
  });
}

function renderSelectedDeal(deals) {
  const deal = deals.find((d) => d.id === state.selectedDealId);
  if (!deal) {
    $('noDealSelected').classList.remove('hidden');
    $('dealWorkspace').classList.add('hidden');
    return;
  }
  $('noDealSelected').classList.add('hidden');
  $('dealWorkspace').classList.remove('hidden');

  $('dealMetaBadges').innerHTML = `
    <span class="badge info">${deal.role.toUpperCase()}</span>
    <span class="badge">${escapeHtml(deal.currency)}</span>
    <span class="badge">${deal.contractMonths || 12}m</span>
    <span class="badge ${deal.urgency === 'high' ? 'warn' : ''}">Urgency: ${escapeHtml(deal.urgency)}</span>
  `;
  $('detailTitle').textContent = deal.title;
  $('detailSubtitle').textContent = `${deal.counterparty} — ${deal.contactName || 'Stakeholder'} (${deal.contactEmail || 'No email'})`;
  $('detailOffered').textContent = formatMoney(deal.offeredPrice, deal.currency);
  $('detailTarget').textContent = formatMoney(deal.targetPrice, deal.currency);
  $('detailWalkAway').textContent = formatMoney(deal.walkAwayPrice, deal.currency);
  $('detailCostMargin').textContent = `${formatMoney(deal.costBasis, deal.currency)} / ${deal.minMarginPercent}%`;
  $('detailTerms').textContent = `${deal.paymentTerms} • ${deal.timelineDays}d`;
  $('detailNotes').textContent = deal.notes || '—';

  const ev = deal.evaluation;
  if (!ev) {
    $('evaluationContainer').classList.add('hidden');
    return;
  }
  $('evaluationContainer').classList.remove('hidden');
  $('evalScoreValue').textContent = ev.score;
  $('scoreRing').style.borderColor = ev.score >= 75 ? '#22c55e' : ev.score >= 48 ? '#6366f1' : '#ef4444';

  const vBadge = $('evalVerdictBadge');
  vBadge.textContent = ev.verdict;
  vBadge.className = `verdict-badge ${ev.verdict}`;
  $('evalEngineTag').textContent = `Engine: ${ev.engineUsed || 'deal-engine-local'} • ${formatDate(ev.evaluatedAt)}`;
  $('evalCounterOffer').textContent = formatMoney(ev.recommendedCounterOffer, deal.currency);
  $('evalRiskConfidence').textContent = `${ev.riskLevel} / ${ev.confidence}%`;
  $('evalSummary').textContent = ev.summary;

  const dlBtn = $('downloadEvalJsonBtn');
  if (ev.savedJsonFile?.downloadUrl) {
    dlBtn.href = ev.savedJsonFile.downloadUrl;
    dlBtn.classList.remove('hidden');
  } else {
    dlBtn.classList.add('hidden');
  }

  // Financial & BATNA/ZOPA grid
  const fin = ev.financials || {};
  const bz = ev.batnaZopa || {};
  $('financialEngineGrid').innerHTML = `
    <div class="fin-cell"><small>Effective Net Value (TVM)</small><strong>${formatMoney(fin.effectiveNetValue ?? deal.offeredPrice, deal.currency)}</strong></div>
    <div class="fin-cell"><small>Terms Cash Impact</small><strong>${fin.paymentTermsAdjustmentPercent ?? 0}% (${formatMoney(fin.paymentTermsCashImpact ?? 0, deal.currency)})</strong></div>
    <div class="fin-cell"><small>Gross Margin @ Offer</small><strong>${fin.grossMarginAtOfferPercent != null ? fin.grossMarginAtOfferPercent + '%' : 'N/A'}</strong></div>
    <div class="fin-cell"><small>TCV (Contract Total)</small><strong>${formatMoney(fin.tcvOffered ?? deal.offeredPrice, deal.currency)}</strong></div>
    <div class="fin-cell"><small>ZOPA Status</small><strong>${bz.exists ? `${formatMoney(bz.min, deal.currency)} – ${formatMoney(bz.max, deal.currency)}` : 'NO ZOPA'}</strong></div>
    <div class="fin-cell"><small>BATNA Surplus</small><strong>${formatMoney(bz.ourSurplusAtOffer ?? 0, deal.currency)}</strong></div>
  `;

  const hard = ev.constraints?.hardViolations || [];
  const warns = ev.constraints?.warnings || [];
  if (hard.length === 0 && warns.length === 0) {
    $('constraintsBox').innerHTML = `<div class="constraint-alert ok">✓ All BATNA, margin, discount, and security constraints passed.</div>`;
  } else {
    $('constraintsBox').innerHTML = [
      ...hard.map((h) => `<div class="constraint-alert hard">⛔ [${escapeHtml(h.code)}] ${escapeHtml(h.message)}</div>`),
      ...warns.map((w) => `<div class="constraint-alert soft">⚠ [${escapeHtml(w.code)}] ${escapeHtml(w.message)}</div>`)
    ].join('');
  }

  $('agentTraceList').innerHTML = (ev.agentTrace || [])
    .map((s) => {
      const cls = s.status === 'completed' ? 'good' : s.status === 'pending_approval' ? 'warn' : s.status === 'error' ? 'danger' : '';
      return `
        <div class="trace-item">
          <div class="trace-item-head">
            <strong>${escapeHtml(s.agent)}</strong>
            <span class="badge ${cls}">${escapeHtml(s.status)} • ${escapeHtml(s.workflow)} (${s.latencyMs}ms)</span>
          </div>
          <div class="trace-item-output">${escapeHtml(s.output)}</div>
        </div>
      `;
    })
    .join('');

  $('evalStrengths').innerHTML = (ev.strengths || []).map((x) => `<li>${escapeHtml(x)}</li>`).join('');
  $('evalRisks').innerHTML = (ev.risks || []).map((x) => `<li>${escapeHtml(x)}</li>`).join('');
  $('evalTactics').innerHTML = (ev.tactics || []).map((x) => `<li>${escapeHtml(x)}</li>`).join('');
  $('concessionTableBody').innerHTML = (ev.concessionPlan || [])
    .map((c) => `<tr><td>#${c.round}</td><td><strong>${formatMoney(c.offer, deal.currency)}</strong></td><td>${escapeHtml(c.condition)}</td></tr>`)
    .join('');
  $('evalEmailSubject').textContent = ev.counterOfferEmail?.subject || '';
  $('evalEmailBody').textContent = ev.counterOfferEmail?.body || '';
}

function getCustomProfileFromSliders() {
  return {
    persona: $('simPersonaSelect').value,
    aggressiveness: Number($('rngAgg').value),
    flexibility: Number($('rngFlex').value),
    budgetStrictness: Number($('rngStrict').value),
    patienceRounds: Number($('rngPatience').value)
  };
}

function renderOfferSvgChart(deal, rounds) {
  const wrap = $('offerChartWrap');
  if (!rounds || rounds.length === 0) {
    wrap.innerHTML = `<p class="muted small" style="margin:6px;">Send at least 1 negotiation round to visualize the offer convergence curve.</p>`;
    return;
  }
  const w = 640;
  const h = 175;
  const pad = 28;
  const allVals = [deal.walkAwayPrice, ...rounds.flatMap((r) => [r.userOffer, r.counterpartyOffer])];
  const minVal = Math.min(...allVals) * 0.96;
  const maxVal = Math.max(...allVals) * 1.04 || 1;
  const xStep = rounds.length > 1 ? (w - pad * 2) / (rounds.length - 1) : 0;
  const toY = (v) => h - pad - ((v - minVal) / Math.max(1, maxVal - minVal)) * (h - pad * 2);
  const toX = (i) => (rounds.length === 1 ? w / 2 : pad + i * xStep);

  const userPts = rounds.map((r, i) => `${toX(i)},${toY(r.userOffer)}`).join(' ');
  const cpPts = rounds.map((r, i) => `${toX(i)},${toY(r.counterpartyOffer)}`).join(' ');
  const batnaY = toY(deal.walkAwayPrice);

  wrap.innerHTML = `
    <svg viewBox="0 0 ${w} ${h}" role="img" aria-label="Offer Convergence Chart">
      <line x1="${pad}" y1="${batnaY}" x2="${w - pad}" y2="${batnaY}" stroke="#f59e0b" stroke-dasharray="5,5" stroke-width="1.5" />
      <text x="${pad + 4}" y="${Math.max(14, batnaY - 5)}" fill="#fde68a" font-size="11">BATNA (${formatMoney(deal.walkAwayPrice, deal.currency)})</text>
      ${rounds.length > 1 ? `<polyline fill="none" stroke="#818cf8" stroke-width="2.5" points="${userPts}" />` : ''}
      ${rounds.length > 1 ? `<polyline fill="none" stroke="#14b8a6" stroke-width="2.5" points="${cpPts}" />` : ''}
      ${rounds.map((r, i) => `
        <circle cx="${toX(i)}" cy="${toY(r.userOffer)}" r="4.5" fill="#818cf8" />
        <circle cx="${toX(i)}" cy="${toY(r.counterpartyOffer)}" r="4.5" fill="#14b8a6" />
        <text x="${toX(i)}" y="${h - 8}" fill="#94a3b8" font-size="10" text-anchor="middle">R${r.round}</text>
      `).join('')}
    </svg>
    <div class="deal-badges" style="margin:6px 0 0;">
      <span class="badge info">● Your Offer</span>
      <span class="badge good">● Counterparty Offer</span>
      <span class="badge warn">--- BATNA Walk-Away</span>
    </div>
  `;
}

function computeClientBehavior(deal, rounds) {
  if (!rounds.length) {
    return { gapReductionPercent: 0, userTotalConcession: 0, counterpartyTotalConcession: 0, convergenceTrend: 'not_started', predictedSettlementPrice: Math.round((deal.offeredPrice + deal.targetPrice) / 2) };
  }
  const isSeller = deal.role !== 'buyer';
  const first = rounds[0];
  const last = rounds[rounds.length - 1];
  const startGap = Math.max(1, Math.abs(first.userOffer - first.counterpartyOffer));
  const currentGap = Math.abs(last.userOffer - last.counterpartyOffer);
  const gapReductionPercent = Math.round(Math.max(0, Math.min(100, ((startGap - currentGap) / startGap) * 100)));
  const userTotalConcession = Math.round(isSeller ? Math.max(0, first.userOffer - last.userOffer) : Math.max(0, last.userOffer - first.userOffer));
  const counterpartyTotalConcession = Math.round(isSeller ? Math.max(0, last.counterpartyOffer - first.counterpartyOffer) : Math.max(0, first.counterpartyOffer - last.counterpartyOffer));
  return {
    gapReductionPercent,
    userTotalConcession,
    counterpartyTotalConcession,
    convergenceTrend: currentGap === 0 ? 'closed' : 'converging',
    predictedSettlementPrice: Math.round((last.userOffer + last.counterpartyOffer) / 2)
  };
}

function renderSimulator(deals) {
  $('simDealSelect').innerHTML = deals
    .map((d) => `<option value="${escapeHtml(d.id)}" ${d.id === state.simDealId ? 'selected' : ''}>${escapeHtml(d.title)}</option>`)
    .join('');

  const deal = deals.find((d) => d.id === state.simDealId) || deals[0];
  if (!deal) return;
  state.simDealId = deal.id;

  const sim = deal.simulation || { rounds: [], currentOffer: deal.offeredPrice, dealProbability: 58, status: 'active' };
  const rounds = sim.rounds || [];
  $('simProbValue').textContent = `${sim.dealProbability || 58}%`;
  $('simProbFill').style.width = `${sim.dealProbability || 58}%`;
  $('simCounterOffer').textContent = formatMoney(sim.currentOffer ?? deal.offeredPrice, deal.currency);
  $('simTargetOffer').textContent = formatMoney(deal.targetPrice, deal.currency);
  $('simStatusBadge').textContent = String(sim.status || 'active').toUpperCase();
  $('simStatusBadge').className = `badge ${sim.status === 'accepted' ? 'good' : sim.status === 'rejected' ? 'danger' : 'info'}`;

  if (!$('simUserOffer').value) {
    $('simUserOffer').value = deal.evaluation?.recommendedCounterOffer || deal.targetPrice;
  }

  const last = rounds[rounds.length - 1];
  if (last?.coachTip) {
    $('simCoachText').textContent = last.coachTip;
    state.suggestedCoachOffer = last.suggestedNextOffer;
    $('applyCoachOfferBtn').classList.remove('hidden');
  } else {
    $('simCoachText').textContent = 'أرسل عرضك الأول مع مبررات القيمة أو شرط مقايضة لبدء التفاوض.';
    $('applyCoachOfferBtn').classList.add('hidden');
  }

  const feed = $('simChatFeed');
  if (!rounds.length) {
    feed.innerHTML = `
      <div class="chat-bubble counterparty">
        <div class="chat-bubble-meta"><strong>${escapeHtml(deal.counterparty)}</strong><span>Opening: ${formatMoney(deal.offeredPrice, deal.currency)}</span></div>
        <div>${escapeHtml(deal.notes || `We propose ${formatMoney(deal.offeredPrice, deal.currency)} under ${deal.paymentTerms} terms.`)}</div>
      </div>
    `;
  } else {
    feed.innerHTML = rounds
      .map(
        (r) => `
        <div class="chat-bubble user">
          <div class="chat-bubble-meta"><strong>You — Round ${r.round}</strong><span>Offer: ${formatMoney(r.userOffer, deal.currency)}</span></div>
          <div>${escapeHtml(r.userMessage)}</div>
        </div>
        <div class="chat-bubble counterparty">
          <div class="chat-bubble-meta"><strong>${escapeHtml(deal.counterparty)}</strong><span>Counter: ${formatMoney(r.counterpartyOffer, deal.currency)}</span></div>
          <div>${escapeHtml(r.counterpartyReply)}</div>
        </div>
      `
      )
      .join('');
    feed.scrollTop = feed.scrollHeight;
  }

  // Behavior Analytics & Chart
  const beh = computeClientBehavior(deal, rounds);
  $('behaviorTrendBadge').textContent = beh.convergenceTrend.toUpperCase();
  $('behaviorMetricsGrid').innerHTML = `
    <div class="fin-cell"><small>Rounds Played</small><strong>${rounds.length}</strong></div>
    <div class="fin-cell"><small>Gap Reduction</small><strong>${beh.gapReductionPercent}%</strong></div>
    <div class="fin-cell"><small>Your Concessions</small><strong>${formatMoney(beh.userTotalConcession, deal.currency)}</strong></div>
    <div class="fin-cell"><small>Counterparty Moves</small><strong>${formatMoney(beh.counterpartyTotalConcession, deal.currency)}</strong></div>
    <div class="fin-cell"><small>Predicted Settlement</small><strong>${formatMoney(beh.predictedSettlementPrice, deal.currency)}</strong></div>
  `;
  renderOfferSvgChart(deal, rounds);

  // Saved Strategy Comparison
  if (deal.strategyComparison) {
    renderStrategyComparison(deal.strategyComparison, deal.currency);
  } else {
    $('strategyComparisonCard').classList.add('hidden');
  }
}

function renderStrategyComparison(comp, currency = 'USD') {
  $('strategyComparisonCard').classList.remove('hidden');
  $('bestStrategyBadge').textContent = `Winner: ${comp.bestStrategyName}`;
  $('strategySummaryText').textContent = comp.summary;
  $('strategyMatrixBody').innerHTML = (comp.strategies || [])
    .map(
      (s) => `
      <tr class="${s.strategyId === comp.bestStrategyId ? 'winner-row' : ''}">
        <td><strong>${escapeHtml(s.strategyName)}</strong><br><small class="muted">${escapeHtml(s.description)}</small></td>
        <td><span class="badge ${s.outcome === 'accepted' ? 'good' : 'danger'}">${escapeHtml(s.outcome.toUpperCase())}</span></td>
        <td><strong>${formatMoney(s.finalPrice, currency)}</strong></td>
        <td>${formatMoney(s.surplusVsBatna, currency)}</td>
        <td>${s.grossMarginPercent != null ? s.grossMarginPercent + '%' : 'N/A'}</td>
        <td>${s.roundsTaken}</td>
        <td><strong>${s.compositeScore}/100</strong></td>
      </tr>
    `
    )
    .join('');
}

function renderApprovals(approvals) {
  const container = $('approvalsList');
  if (!approvals.length) {
    container.innerHTML = `<p class="muted small">لا توجد عمليات خارجية بانتظار الموافقة حالياً. شغّل تقييم أي صفقة مع تفعيل بوابة الموافقة.</p>`;
    return;
  }
  container.innerHTML = approvals
    .map((a) => {
      const cls = a.status === 'approved' ? 'good' : a.status === 'rejected' ? 'danger' : 'warn';
      const preview = a.payload?.subject || a.payload?.title || a.payload?.text || JSON.stringify(a.payload);
      return `
        <div class="stack-item">
          <div class="stack-item-body">
            <div class="stack-item-title">
              <span class="badge ${cls}">${escapeHtml(a.status.toUpperCase())}</span>
              <span class="badge info">${escapeHtml(a.actionType.toUpperCase())}</span>
              ${escapeHtml(a.dealTitle)}
            </div>
            <div class="stack-item-sub">Target: ${escapeHtml(a.target)} • ${formatDate(a.createdAt)}</div>
            <div class="stack-item-sub">${escapeHtml(String(preview).slice(0, 220))}</div>
          </div>
          ${
            a.status === 'pending'
              ? `<div class="approval-actions">
                  <button class="btn btn-good btn-sm" data-approve-id="${escapeHtml(a.id)}" type="button">✓ موافقة وتنفيذ</button>
                  <button class="btn btn-danger-ghost btn-sm" data-reject-id="${escapeHtml(a.id)}" type="button">✕ رفض</button>
                 </div>`
              : `<small class="muted">${escapeHtml(a.decisionNote || '')}</small>`
          }
        </div>
      `;
    })
    .join('');

  container.querySelectorAll('[data-approve-id]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      await api(`/api/approvals/${encodeURIComponent(btn.dataset.approveId)}/approve`, { method: 'POST', body: JSON.stringify({}) });
      showToast('Approved & executed external action');
      await refreshDashboard();
    });
  });

  container.querySelectorAll('[data-reject-id]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      await api(`/api/approvals/${encodeURIComponent(btn.dataset.rejectId)}/reject`, { method: 'POST', body: JSON.stringify({}) });
      showToast('External action rejected');
      await refreshDashboard();
    });
  });
}

function renderAnalytics(analytics) {
  if (!analytics) return;
  const s = analytics.summary;
  $('analyticsKpiGrid').innerHTML = `
    <article class="kpi-card"><span class="kpi-label">Win Rate %</span><strong class="kpi-value">${s.winRatePercent}%</strong></article>
    <article class="kpi-card"><span class="kpi-label">Estimated BATNA Surplus</span><strong class="kpi-value">${formatMoney(s.estimatedSurplus)}</strong></article>
    <article class="kpi-card"><span class="kpi-label">Logged Negotiation Rounds</span><strong class="kpi-value">${s.totalNegotiationRounds}</strong></article>
    <article class="kpi-card"><span class="kpi-label">Avg Gap Reduction</span><strong class="kpi-value">${s.avgGapReductionPercent}%</strong></article>
    <article class="kpi-card"><span class="kpi-label">Prompt Injections Blocked</span><strong class="kpi-value">${s.injectionAlertsBlocked}</strong></article>
  `;

  const vd = analytics.verdictDistribution || {};
  const ap = analytics.approvalStats || {};
  $('verdictDistGrid').innerHTML = `
    <div class="fin-cell"><small>ACCEPT</small><strong>${vd.ACCEPT || 0}</strong></div>
    <div class="fin-cell"><small>COUNTER</small><strong>${vd.COUNTER || 0}</strong></div>
    <div class="fin-cell"><small>ESCALATE</small><strong>${vd.ESCALATE || 0}</strong></div>
    <div class="fin-cell"><small>WALK_AWAY</small><strong>${vd.WALK_AWAY || 0}</strong></div>
    <div class="fin-cell"><small>Approvals Approved</small><strong>${ap.approved || 0}</strong></div>
    <div class="fin-cell"><small>Approvals Pending</small><strong>${ap.pending || 0}</strong></div>
  `;

  const lb = analytics.strategyLeaderboard || [];
  $('strategyLeaderboardList').innerHTML = lb.length
    ? lb
        .map(
          (item) => `
        <div class="stack-item">
          <div class="stack-item-body">
            <div class="stack-item-title">${escapeHtml(item.strategyName)}</div>
            <div class="stack-item-sub">Runs: ${item.runs} • Wins: ${item.wins} (${item.winRatePercent}%)</div>
          </div>
          <span class="badge good">Avg ${item.avgScore}/100</span>
        </div>
      `
        )
        .join('')
    : `<p class="muted small">Run "Compare 4 Strategies" in the Simulator tab to populate the Strategy Leaderboard.</p>`;

  const rounds = analytics.recentRounds || [];
  $('roundsAuditBody').innerHTML = rounds.length
    ? rounds
        .map(
          (r) => `
        <tr>
          <td>${escapeHtml(r.dealTitle)}</td>
          <td>#${r.round}</td>
          <td>${formatMoney(r.userOffer, r.currency)}</td>
          <td>${formatMoney(r.counterpartyOffer, r.currency)}</td>
          <td>${r.dealProbability}%</td>
          <td><span class="badge ${r.status === 'accepted' ? 'good' : r.status === 'rejected' ? 'danger' : 'info'}">${escapeHtml(r.status)}</span></td>
          <td>${formatDate(r.timestamp)}</td>
        </tr>
      `
        )
        .join('')
    : `<tr><td colspan="7" class="muted">No negotiation rounds recorded yet.</td></tr>`;
}

function renderContacts(contacts) {
  $('contactsList').innerHTML = contacts
    .map(
      (c) => `
      <div class="stack-item">
        <div class="stack-item-body">
          <div class="stack-item-title">${escapeHtml(c.name)} <span class="badge">${escapeHtml(c.company)}</span></div>
          <div class="stack-item-sub">${escapeHtml(c.role)} • ${escapeHtml(c.email || 'No email')}</div>
        </div>
        <button class="btn btn-danger-ghost btn-sm" data-del-contact="${escapeHtml(c.id)}" type="button">✕</button>
      </div>
    `
    )
    .join('');
  $('contactsList').querySelectorAll('[data-del-contact]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      await api(`/api/contacts/${encodeURIComponent(btn.dataset.delContact)}`, { method: 'DELETE' });
      refreshDashboard();
    });
  });
}

function renderCalendar(events) {
  $('calendarList').innerHTML = events
    .map(
      (e) => `
      <div class="stack-item">
        <div class="stack-item-body">
          <div class="stack-item-title">${escapeHtml(e.title)}</div>
          <div class="stack-item-sub">${formatDate(e.startTime)} • ${e.durationMinutes} min • ${escapeHtml(e.attendee)}</div>
        </div>
        <button class="btn btn-danger-ghost btn-sm" data-del-event="${escapeHtml(e.id)}" type="button">✕</button>
      </div>
    `
    )
    .join('');
  $('calendarList').querySelectorAll('[data-del-event]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      await api(`/api/calendar/${encodeURIComponent(btn.dataset.delEvent)}`, { method: 'DELETE' });
      refreshDashboard();
    });
  });
}

function renderContentDealSelect(deals) {
  $('contentDealSelect').innerHTML = deals.map((d) => `<option value="${escapeHtml(d.id)}">${escapeHtml(d.title)}</option>`).join('');
}

function renderKnowledgeBase(kb) {
  $('kbBadge').textContent = kb.length;
  $('kbList').innerHTML = kb
    .map(
      (k) => `
      <div class="stack-item">
        <div class="stack-item-body">
          <div class="stack-item-title">${escapeHtml(k.title)} <span class="badge info">${escapeHtml(k.category)}</span></div>
          <div class="stack-item-sub">${escapeHtml(k.content)}</div>
        </div>
        <button class="btn btn-danger-ghost btn-sm" data-del-kb="${escapeHtml(k.id)}" type="button">✕</button>
      </div>
    `
    )
    .join('');
  $('kbList').querySelectorAll('[data-del-kb]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      await api(`/api/kb/${encodeURIComponent(btn.dataset.delKb)}`, { method: 'DELETE' });
      refreshDashboard();
    });
  });
}

function renderWorkflows(workflows) {
  $('workflowsGrid').innerHTML = workflows
    .map(
      (w) => `
      <article class="workflow-card">
        <div class="card-header" style="margin-bottom:0;">
          <strong>${escapeHtml(w.workflowName)}</strong>
          <span class="badge ${w.valid ? 'good' : 'danger'}">${w.valid ? 'PASSED' : 'ISSUES'} • ${w.nodeCount} nodes</span>
        </div>
        <div class="muted small">${escapeHtml(w.filename)} • ${escapeHtml(w.category)}</div>
        <div class="check-list">
          ${(w.checks || []).map((c) => `<div class="check-row ${c.passed ? 'pass' : 'fail'}">${c.passed ? '✓' : '✕'} ${escapeHtml(c.name)}: ${escapeHtml(c.detail)}</div>`).join('')}
        </div>
        <a class="btn btn-secondary btn-sm" href="${w.downloadUrl}" download>⬇ Download ${escapeHtml(w.filename)}</a>
      </article>
    `
    )
    .join('');
}

function renderNotifications(notifications) {
  $('notificationsList').innerHTML = notifications.length
    ? notifications
        .map(
          (n) => `
        <div class="stack-item">
          <div class="stack-item-body">
            <div class="stack-item-title"><span class="badge ${n.status === 'delivered' ? 'good' : n.status === 'pending_approval' ? 'warn' : 'danger'}">${escapeHtml(n.channel.toUpperCase())} • ${escapeHtml(n.status)}</span> ${escapeHtml(n.dealTitle)}</div>
            <div class="stack-item-sub">${escapeHtml(n.recipient)} • ${formatDate(n.timestamp)}</div>
            <div class="stack-item-sub">${escapeHtml(String(n.message || '').slice(0, 170))}</div>
          </div>
          ${n.downloadUrl ? `<a class="btn btn-ghost btn-sm" href="${n.downloadUrl}" download>JSON</a>` : ''}
        </div>
      `
        )
        .join('')
    : `<p class="muted small">No notifications yet.</p>`;
}

function renderResultFiles(results) {
  $('resultsFilesList').innerHTML = results.length
    ? results
        .map(
          (r) => `
        <div class="stack-item">
          <div class="stack-item-body">
            <div class="stack-item-title">${escapeHtml(r.filename)}</div>
            <div class="stack-item-sub">${(r.sizeBytes / 1024).toFixed(1)} KB • ${formatDate(r.createdAt)}</div>
          </div>
          <a class="btn btn-secondary btn-sm" href="${r.downloadUrl}" download>⬇ JSON</a>
        </div>
      `
        )
        .join('')
    : `<p class="muted small">No saved JSON reports yet.</p>`;
}

function renderSettings(cfg) {
  $('cfgProvider').value = cfg.aiProvider || 'auto';
  $('cfgRequireApproval').checked = cfg.requireApprovalForExternal !== false;
  $('cfgAutoSaveJson').checked = cfg.autoSaveJson !== false;
  $('optRequireApproval').checked = cfg.requireApprovalForExternal !== false;
  $('cfgOpenaiModel').value = cfg.openaiModel || 'gpt-4o-mini';
  $('cfgGeminiModel').value = cfg.geminiModel || 'gemini-2.5-flash';
  $('openaiKeyStatus').textContent = cfg.hasOpenaiKey ? `(Saved: ${cfg.openaiKeyPreview})` : '(Not set)';
  $('geminiKeyStatus').textContent = cfg.hasGeminiKey ? `(Saved: ${cfg.geminiKeyPreview})` : '(Not set)';
  $('telegramTokenStatus').textContent = cfg.hasTelegramBotToken ? `(Saved: ${cfg.telegramTokenPreview})` : '(Not set)';
  $('cfgTelegramChatId').value = cfg.telegramChatId || '';
  $('cfgNotifyEmail').value = cfg.notifyEmail || '';
  $('cfgEmailWebhook').value = cfg.emailWebhookUrl || '';
  $('cfgN8nWebhook').value = cfg.n8nWebhookUrl || '';
}

function wireEvents() {
  // Auth controls
  const setAuthMode = (mode) => {
    state.authMode = mode;
    $('authNameGroup').classList.toggle('hidden', mode === 'login');
    $('authTabLogin').className = `btn btn-sm ${mode === 'login' ? 'btn-primary' : 'btn-ghost'}`;
    $('authTabRegister').className = `btn btn-sm ${mode === 'register' ? 'btn-primary' : 'btn-ghost'}`;
    $('authSubmitBtn').textContent = mode === 'login' ? I18N[state.lang].loginBtn : I18N[state.lang].registerBtn;
  };
  $('authTabLogin').addEventListener('click', () => setAuthMode('login'));
  $('authTabRegister').addEventListener('click', () => setAuthMode('register'));

  $('authForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    try {
      const endpoint = state.authMode === 'login' ? '/api/auth/login' : '/api/auth/register';
      await api(endpoint, {
        method: 'POST',
        body: JSON.stringify({
          name: $('authName').value,
          email: $('authEmail').value,
          password: $('authPassword').value
        })
      });
      showAppShell();
      await refreshDashboard();
      showToast('Signed in successfully');
    } catch (err) {
      showToast(err.message);
    }
  });

  const quickDemoLogin = async (email) => {
    await api('/api/auth/login', { method: 'POST', body: JSON.stringify({ email, password: 'Demo1234!' }) });
    showAppShell();
    await refreshDashboard();
    showToast(`Signed in as ${email}`);
  };
  $('demoAdminBtn').addEventListener('click', () => quickDemoLogin('admin@deal-sim.local'));
  $('demoAnalystBtn').addEventListener('click', () => quickDemoLogin('analyst@deal-sim.local'));
  $('logoutBtn').addEventListener('click', async () => {
    await api('/api/auth/logout', { method: 'POST' });
    state.user = null;
    state.dashboard = null;
    showAuthOverlay();
  });

  $('langToggleBtn').addEventListener('click', () => {
    state.lang = state.lang === 'ar' ? 'en' : 'ar';
    applyLanguage();
    renderAll();
  });

  document.querySelectorAll('.tab').forEach((btn) => btn.addEventListener('click', () => switchTab(btn.dataset.tab)));

  // Scenario quick load
  $('loadScenarioBtn').addEventListener('click', async () => {
    const scenarioId = $('quickScenarioSelect').value;
    const { deal } = await api('/api/deals/from-scenario', { method: 'POST', body: JSON.stringify({ scenarioId }) });
    state.selectedDealId = deal.id;
    state.simDealId = deal.id;
    showToast(`Loaded scenario: ${deal.title}`);
    await refreshDashboard();
  });

  // New Deal modal
  const openModal = () => $('newDealModal').classList.remove('hidden');
  const closeModal = () => $('newDealModal').classList.add('hidden');
  $('openNewDealBtn').addEventListener('click', openModal);
  $('closeNewDealBtn').addEventListener('click', closeModal);
  $('cancelNewDealBtn').addEventListener('click', closeModal);

  $('newDealForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    const { deal } = await api('/api/deals', {
      method: 'POST',
      body: JSON.stringify({
        title: $('ndTitle').value,
        counterparty: $('ndCounterparty').value,
        contactName: $('ndContactName').value,
        contactEmail: $('ndContactEmail').value,
        role: $('ndRole').value,
        offeredPrice: Number($('ndOffered').value),
        targetPrice: Number($('ndTarget').value),
        walkAwayPrice: Number($('ndWalkAway').value),
        costBasis: Number($('ndCostBasis').value),
        minMarginPercent: Number($('ndMinMargin').value),
        maxDiscountPercent: Number($('ndMaxDiscount').value),
        currency: $('ndCurrency').value,
        paymentTerms: $('ndTerms').value,
        urgency: $('ndUrgency').value,
        contractMonths: Number($('ndMonths').value) || 12,
        notes: $('ndNotes').value
      })
    });
    state.selectedDealId = deal.id;
    state.simDealId = deal.id;
    closeModal();
    e.target.reset();
    showToast(`Created: ${deal.title}`);
    await refreshDashboard();
  });

  // Evaluate Deal
  $('runEvaluationBtn').addEventListener('click', async () => {
    if (!state.selectedDealId) return;
    const btn = $('runEvaluationBtn');
    btn.disabled = true;
    try {
      const res = await api(`/api/deals/${encodeURIComponent(state.selectedDealId)}/evaluate`, {
        method: 'POST',
        body: JSON.stringify({
          requireApproval: $('optRequireApproval').checked,
          scheduleFollowUp: $('optSchedule').checked,
          channels: { json: $('optJson').checked, telegram: $('optTelegram').checked, email: $('optEmail').checked }
        })
      });
      const pendingCount = res.queuedApprovals?.length || 0;
      showToast(`Verdict: ${res.evaluation.verdict} (${res.evaluation.score}/100)${pendingCount ? ` — ${pendingCount} queued for approval` : ''}`);
      await refreshDashboard();
    } catch (err) {
      showToast(err.message);
    } finally {
      btn.disabled = false;
    }
  });

  $('deleteDealBtn').addEventListener('click', async () => {
    if (!state.selectedDealId) return;
    await api(`/api/deals/${encodeURIComponent(state.selectedDealId)}`, { method: 'DELETE' });
    state.selectedDealId = null;
    await refreshDashboard();
  });

  $('goToSimBtn').addEventListener('click', () => {
    state.simDealId = state.selectedDealId;
    renderSimulator(state.dashboard.deals);
    switchTab('simulator');
  });

  $('copyEmailBtn').addEventListener('click', async () => {
    await navigator.clipboard.writeText(`${$('evalEmailSubject').textContent}\n\n${$('evalEmailBody').textContent}`).catch(() => {});
    showToast('Copied counter-offer email');
  });

  // Simulator persona presets -> sliders sync
  const syncSliders = (p) => {
    if (!p) return;
    $('rngAgg').value = p.aggressiveness; $('valAgg').textContent = p.aggressiveness;
    $('rngFlex').value = p.flexibility; $('valFlex').textContent = p.flexibility;
    $('rngStrict').value = p.budgetStrictness; $('valStrict').textContent = p.budgetStrictness;
    $('rngPatience').value = p.patienceRounds; $('valPatience').textContent = p.patienceRounds;
  };
  $('simPersonaSelect').addEventListener('change', (e) => {
    syncSliders(state.dashboard?.personas?.[e.target.value]);
  });
  [
    ['rngAgg', 'valAgg'],
    ['rngFlex', 'valFlex'],
    ['rngStrict', 'valStrict'],
    ['rngPatience', 'valPatience']
  ].forEach(([rng, val]) => {
    $(rng).addEventListener('input', () => {
      $(val).textContent = $(rng).value;
      $('simPersonaSelect').value = 'custom';
    });
  });

  $('simDealSelect').addEventListener('change', (e) => {
    state.simDealId = e.target.value;
    const deal = state.dashboard?.deals?.find((d) => d.id === state.simDealId);
    if (deal) $('simUserOffer').value = deal.evaluation?.recommendedCounterOffer || deal.targetPrice;
    renderSimulator(state.dashboard.deals);
  });

  $('applyCoachOfferBtn').addEventListener('click', () => {
    if (state.suggestedCoachOffer != null) $('simUserOffer').value = state.suggestedCoachOffer;
  });

  $('simForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    if (!state.simDealId) return;
    $('simSendBtn').disabled = true;
    try {
      await api(`/api/deals/${encodeURIComponent(state.simDealId)}/simulate`, {
        method: 'POST',
        body: JSON.stringify({
          counterpartyProfile: getCustomProfileFromSliders(),
          userOffer: Number($('simUserOffer').value),
          message: $('simUserMessage').value
        })
      });
      $('simUserMessage').value = '';
      await refreshDashboard();
    } catch (err) {
      showToast(err.message);
    } finally {
      $('simSendBtn').disabled = false;
    }
  });

  $('compareStrategiesBtn').addEventListener('click', async () => {
    if (!state.simDealId) return;
    const btn = $('compareStrategiesBtn');
    btn.disabled = true;
    try {
      const { comparison } = await api(`/api/deals/${encodeURIComponent(state.simDealId)}/compare-strategies`, {
        method: 'POST',
        body: JSON.stringify({ counterpartyProfile: getCustomProfileFromSliders() })
      });
      const deal = state.dashboard?.deals?.find((d) => d.id === state.simDealId);
      renderStrategyComparison(comparison, deal?.currency || 'USD');
      showToast(`Best strategy: ${comparison.bestStrategyName}`);
      await refreshDashboard();
    } catch (err) {
      showToast(err.message);
    } finally {
      btn.disabled = false;
    }
  });

  $('resetSimBtn').addEventListener('click', async () => {
    if (!state.simDealId) return;
    await api(`/api/deals/${encodeURIComponent(state.simDealId)}/simulate`, {
      method: 'POST',
      body: JSON.stringify({ reset: true, counterpartyProfile: getCustomProfileFromSliders() })
    });
    showToast('Simulation reset');
    await refreshDashboard();
  });

  // Export Analytics Report JSON
  $('exportAnalyticsBtn').addEventListener('click', () => {
    if (!state.dashboard?.analytics) return;
    const blob = new Blob([JSON.stringify(state.dashboard.analytics, null, 2)], { type: 'application/json' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = `deal-analytics-report-${Date.now()}.json`;
    a.click();
  });

  // Contacts, Calendar, Content, KB, Settings
  $('contactForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    await api('/api/contacts', { method: 'POST', body: JSON.stringify({ name: $('cntName').value, company: $('cntCompany').value, role: $('cntRole').value, email: $('cntEmail').value }) });
    e.target.reset();
    await refreshDashboard();
  });

  $('evtStart').value = new Date(Date.now() + 86400000).toISOString().slice(0, 16);
  $('calendarForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    await api('/api/calendar', { method: 'POST', body: JSON.stringify({ title: $('evtTitle').value, attendee: $('evtAttendee').value, startTime: new Date($('evtStart').value).toISOString(), durationMinutes: Number($('evtDuration').value) }) });
    $('evtTitle').value = ''; $('evtAttendee').value = '';
    await refreshDashboard();
  });

  $('contentStudioForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    const data = await api('/api/agents/content', { method: 'POST', body: JSON.stringify({ dealId: $('contentDealSelect').value, contentType: $('contentTypeSelect').value, instructions: $('contentInstructions').value }) });
    $('generatedContentBox').textContent = data.content;
    showToast(`Generated via ${data.engineUsed}`);
  });
  $('copyGeneratedContentBtn').addEventListener('click', async () => {
    await navigator.clipboard.writeText($('generatedContentBox').textContent).catch(() => {});
    showToast('Copied');
  });

  $('kbFileInput').addEventListener('change', async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    if (!$('kbTitle').value) $('kbTitle').value = file.name.replace(/\.[^.]+$/, '');
    $('kbContent').value = (await file.text()).slice(0, 8000);
  });
  $('kbForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    await api('/api/kb', { method: 'POST', body: JSON.stringify({ title: $('kbTitle').value, category: $('kbCategory').value, tags: $('kbTags').value, content: $('kbContent').value }) });
    e.target.reset();
    await refreshDashboard();
  });

  $('settingsForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    await api('/api/config', {
      method: 'PUT',
      body: JSON.stringify({
        aiProvider: $('cfgProvider').value,
        requireApprovalForExternal: $('cfgRequireApproval').checked,
        autoSaveJson: $('cfgAutoSaveJson').checked,
        openaiModel: $('cfgOpenaiModel').value,
        geminiModel: $('cfgGeminiModel').value,
        openaiApiKey: $('cfgOpenaiKey').value.trim() || '__KEEP__',
        geminiApiKey: $('cfgGeminiKey').value.trim() || '__KEEP__',
        telegramBotToken: $('cfgTelegramToken').value.trim() || '__KEEP__',
        telegramChatId: $('cfgTelegramChatId').value.trim(),
        notifyEmail: $('cfgNotifyEmail').value.trim(),
        emailWebhookUrl: $('cfgEmailWebhook').value.trim(),
        n8nWebhookUrl: $('cfgN8nWebhook').value.trim()
      })
    });
    $('cfgOpenaiKey').value = ''; $('cfgGeminiKey').value = ''; $('cfgTelegramToken').value = '';
    showToast('Settings saved');
    await refreshDashboard();
  });
}

applyLanguage();
wireEvents();
bootstrapAuth().catch((err) => showToast(err.message));
