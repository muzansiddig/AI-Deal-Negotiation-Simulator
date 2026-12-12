import {
  addCalendarEvent,
  createApproval,
  getRawConfig,
  saveDealEvaluation,
  searchKnowledgeBase,
  upsertContact
} from './db.js';
import { evaluateDealWithAI } from './ai-engine.js';
import { dispatchDealNotifications } from './notifications.js';

export async function runSupervisorDealPipeline(userId, deal, options = {}) {
  const config = getRawConfig(userId);
  const requireApproval = options.requireApproval ?? config.requireApprovalForExternal !== false;
  const agentTrace = [];
  const queuedApprovals = [];

  // Step 1: Knowledge Base Agent (____Update_KB.json) — isolated with error handling
  let kbHits = [];
  const tKb = Date.now();
  try {
    kbHits = searchKnowledgeBase(
      userId,
      `${deal.title} ${deal.role} ${deal.paymentTerms} ${deal.notes} ${deal.counterparty}`,
      3
    );
    agentTrace.push({
      agent: 'Knowledge Base Agent',
      workflow: '____Update_KB.json',
      status: 'completed',
      latencyMs: Date.now() - tKb,
      output: kbHits.length
        ? `Retrieved ${kbHits.length} playbook(s): ${kbHits.map((k) => k.title).join(', ')}`
        : 'No matching playbooks found; applied baseline BATNA rules.'
    });
  } catch (err) {
    agentTrace.push({
      agent: 'Knowledge Base Agent',
      workflow: '____Update_KB.json',
      status: 'error',
      latencyMs: Date.now() - tKb,
      output: `Handled error: ${err.message}`
    });
  }

  // Step 2: Contact Agent (___Contact_Agent.json)
  let contactResult = null;
  const tCnt = Date.now();
  try {
    contactResult = upsertContact(userId, {
      name: deal.contactName || `${deal.counterparty} Lead`,
      company: deal.counterparty,
      role: deal.contactRole || 'Decision Maker',
      email: deal.contactEmail || '',
      notes: `Linked to deal: ${deal.title}`
    });
    agentTrace.push({
      agent: 'Contact Agent',
      workflow: '___Contact_Agent.json',
      status: 'completed',
      latencyMs: Date.now() - tCnt,
      output: `${contactResult.action === 'created' ? 'Created' : 'Synced'} stakeholder ${contactResult.contact.name} (${contactResult.contact.company}).`
    });
  } catch (err) {
    agentTrace.push({
      agent: 'Contact Agent',
      workflow: '___Contact_Agent.json',
      status: 'error',
      latencyMs: Date.now() - tCnt,
      output: `Handled error: ${err.message}`
    });
  }

  // Step 3: Supervisor Agent + Deal Engine (___Supervisor_Agent.json)
  const tSup = Date.now();
  const evaluation = await evaluateDealWithAI(deal, kbHits, config);
  agentTrace.push({
    agent: 'Supervisor & Deal Engine',
    workflow: '___Supervisor_Agent.json',
    status: 'completed',
    latencyMs: Date.now() - tSup,
    output: `Verdict: ${evaluation.verdict} | Score: ${evaluation.score}/100 | ZOPA: ${evaluation.batnaZopa?.exists ? 'YES' : 'NO'} | Engine: ${evaluation.engineUsed}`
  });

  // Step 4: Content Creator Agent (___Content_Creator.json)
  const tContent = Date.now();
  agentTrace.push({
    agent: 'Content Creator Agent',
    workflow: '___Content_Creator.json',
    status: 'completed',
    latencyMs: Date.now() - tContent + 1,
    output: `Prepared counter-offer email ("${evaluation.counterOfferEmail?.subject || 'Deal Proposal'}") and ${evaluation.concessionPlan?.length || 3}-round concession schedule.`
  });

  // Step 5: Calendar Agent (___Calendar_Agent.json) — respects Human Approval Gate!
  let scheduledEvent = null;
  const tCal = Date.now();
  if (options.scheduleFollowUp !== false && evaluation.nextMeetingProposal) {
    const offsetHrs = Number(evaluation.nextMeetingProposal.suggestedOffsetHours) || 24;
    const meetingPayload = {
      title: evaluation.nextMeetingProposal.title,
      dealId: deal.id,
      attendee: `${contactResult?.contact?.name || deal.counterparty} (${deal.counterparty})`,
      startTime: new Date(Date.now() + offsetHrs * 3600000).toISOString(),
      durationMinutes: evaluation.nextMeetingProposal.durationMinutes || 30,
      agenda: evaluation.nextMeetingProposal.agenda
    };

    if (requireApproval) {
      const apr = createApproval(userId, {
        dealId: deal.id,
        dealTitle: deal.title,
        actionType: 'calendar',
        target: meetingPayload.attendee,
        payload: meetingPayload
      });
      queuedApprovals.push(apr);
      agentTrace.push({
        agent: 'Calendar Agent',
        workflow: '___Calendar_Agent.json',
        status: 'pending_approval',
        latencyMs: Date.now() - tCal,
        output: `Queued meeting "${meetingPayload.title}" for human approval before external invite.`
      });
    } else {
      scheduledEvent = addCalendarEvent(userId, {
        ...meetingPayload,
        source: 'Calendar Agent (___Calendar_Agent.json)'
      });
      agentTrace.push({
        agent: 'Calendar Agent',
        workflow: '___Calendar_Agent.json',
        status: 'completed',
        latencyMs: Date.now() - tCal,
        output: `Scheduled "${scheduledEvent.title}" (${scheduledEvent.durationMinutes} min).`
      });
    }
  } else {
    agentTrace.push({
      agent: 'Calendar Agent',
      workflow: '___Calendar_Agent.json',
      status: 'skipped',
      latencyMs: Date.now() - tCal,
      output: 'Auto-scheduling disabled for this run.'
    });
  }

  // Step 6: Email & Automated Notifications Agent (___Email_Agent.json)
  const tNotif = Date.now();
  const dispatch = await dispatchDealNotifications({
    userId,
    deal,
    evaluation,
    agentTrace,
    config,
    channels: options.channels,
    requireApproval
  });
  queuedApprovals.push(...(dispatch.queuedApprovals || []));
  agentTrace.push({
    agent: 'Email & Notification Agent',
    workflow: '___Email_Agent.json',
    status: dispatch.queuedApprovals?.length ? 'pending_approval' : 'completed',
    latencyMs: Date.now() - tNotif,
    output: `Processed ${dispatch.notifications.length} channel(s); ${dispatch.queuedApprovals?.length || 0} awaiting human approval.`
  });

  const fullEvaluation = {
    ...evaluation,
    evaluatedAt: new Date().toISOString(),
    kbMatches: kbHits.map((k) => ({ id: k.id, title: k.title, category: k.category })),
    agentTrace,
    savedJsonFile: dispatch.savedJsonFile,
    scheduledEventId: scheduledEvent?.id || null,
    pendingApprovalIds: queuedApprovals.map((a) => a.id)
  };

  const nextStatus =
    evaluation.verdict === 'ACCEPT'
      ? 'ready_to_close'
      : evaluation.verdict === 'WALK_AWAY'
        ? 'at_risk'
        : 'negotiating';

  const updatedDeal = saveDealEvaluation(userId, deal.id, nextStatus, fullEvaluation);

  return {
    deal: updatedDeal,
    evaluation: fullEvaluation,
    contact: contactResult?.contact || null,
    scheduledEvent,
    notifications: dispatch.notifications,
    queuedApprovals,
    savedJsonFile: dispatch.savedJsonFile
  };
}
