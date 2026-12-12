import {
  addCalendarEvent,
  appendNotification,
  createApproval,
  decideApproval,
  getApprovalById,
  getRawConfig,
  saveResultJsonFile
} from './db.js';
import { formatMoney } from './deal-engine.js';

export async function executeApprovedExternalAction(userId, approvalId, decisionNote = '') {
  const approval = getApprovalById(userId, approvalId);
  if (!approval) throw new Error('Approval item not found');
  if (approval.status !== 'pending') throw new Error(`Approval already ${approval.status}`);

  const config = getRawConfig(userId);
  const { actionType, payload, dealId, dealTitle } = approval;
  let dispatchResult = null;

  if (actionType === 'telegram') {
    if (config.telegramBotToken && config.telegramChatId) {
      try {
        const res = await fetch(
          `https://api.telegram.org/bot${encodeURIComponent(config.telegramBotToken)}/sendMessage`,
          {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ chat_id: config.telegramChatId, text: payload.text })
          }
        );
        if (!res.ok) throw new Error(`Telegram HTTP ${res.status}`);
        dispatchResult = appendNotification(userId, {
          channel: 'telegram',
          dealId,
          dealTitle,
          status: 'delivered',
          recipient: `Chat ${config.telegramChatId}`,
          message: payload.text
        });
      } catch (err) {
        dispatchResult = appendNotification(userId, {
          channel: 'telegram',
          dealId,
          dealTitle,
          status: 'failed',
          recipient: `Chat ${config.telegramChatId}`,
          message: err.message
        });
      }
    } else {
      dispatchResult = appendNotification(userId, {
        channel: 'telegram',
        dealId,
        dealTitle,
        status: 'simulated',
        recipient: 'Telegram (Approved — add Bot Token in Settings for live push)',
        message: payload.text
      });
    }
  } else if (actionType === 'email') {
    if (config.emailWebhookUrl) {
      try {
        const res = await fetch(config.emailWebhookUrl, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload)
        });
        if (!res.ok) throw new Error(`Email webhook HTTP ${res.status}`);
        dispatchResult = appendNotification(userId, {
          channel: 'email',
          dealId,
          dealTitle,
          status: 'delivered',
          recipient: payload.to,
          message: `${payload.subject} — Sent via approved Email/n8n webhook.`
        });
      } catch (err) {
        dispatchResult = appendNotification(userId, {
          channel: 'email',
          dealId,
          dealTitle,
          status: 'failed',
          recipient: payload.to,
          message: err.message
        });
      }
    } else {
      dispatchResult = appendNotification(userId, {
        channel: 'email',
        dealId,
        dealTitle,
        status: 'simulated',
        recipient: payload.to,
        message: `[Approved] ${payload.subject}\n\n${payload.body}`
      });
    }
  } else if (actionType === 'calendar') {
    const event = addCalendarEvent(userId, {
      dealId,
      title: payload.title,
      attendee: payload.attendee,
      startTime: payload.startTime,
      durationMinutes: payload.durationMinutes,
      agenda: payload.agenda,
      source: 'Calendar Agent (Human Approved)'
    });
    dispatchResult = appendNotification(userId, {
      channel: 'calendar',
      dealId,
      dealTitle,
      status: 'delivered',
      recipient: payload.attendee,
      message: `Scheduled approved meeting "${event.title}" (${event.durationMinutes} min).`
    });
  } else if (actionType === 'n8n_webhook') {
    if (config.n8nWebhookUrl) {
      try {
        const res = await fetch(config.n8nWebhookUrl, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload)
        });
        if (!res.ok) throw new Error(`n8n webhook HTTP ${res.status}`);
        dispatchResult = appendNotification(userId, {
          channel: 'n8n',
          dealId,
          dealTitle,
          status: 'delivered',
          recipient: config.n8nWebhookUrl,
          message: 'Forwarded approved deal report to n8n Supervisor Webhook.'
        });
      } catch (err) {
        dispatchResult = appendNotification(userId, {
          channel: 'n8n',
          dealId,
          dealTitle,
          status: 'failed',
          recipient: config.n8nWebhookUrl,
          message: err.message
        });
      }
    }
  }

  const updatedApproval = decideApproval(userId, approvalId, 'approved', decisionNote || 'Approved by user');
  return { approval: updatedApproval, notification: dispatchResult };
}

export async function dispatchDealNotifications({ userId, deal, evaluation, agentTrace, config, channels, requireApproval }) {
  const mustApprove = requireApproval ?? config.requireApprovalForExternal !== false;
  const requested = {
    json: channels?.json !== false && config.autoSaveJson !== false,
    telegram: channels?.telegram !== false,
    email: channels?.email !== false,
    n8n: Boolean(config.n8nWebhookUrl) && channels?.n8n !== false
  };

  const notifications = [];
  const queuedApprovals = [];
  let savedJsonFile = null;

  const fullReport = {
    reportVersion: '2.0',
    generatedAt: new Date().toISOString(),
    deal: {
      id: deal.id,
      title: deal.title,
      counterparty: deal.counterparty,
      role: deal.role,
      currency: deal.currency,
      offeredPrice: deal.offeredPrice,
      targetPrice: deal.targetPrice,
      walkAwayPrice: deal.walkAwayPrice,
      costBasis: deal.costBasis,
      paymentTerms: deal.paymentTerms,
      timelineDays: deal.timelineDays
    },
    evaluation,
    agentTrace
  };

  // 1. Local JSON export is safe/internal -> always executes immediately
  if (requested.json) {
    const saved = saveResultJsonFile(deal.id, fullReport);
    savedJsonFile = {
      filename: saved.filename,
      downloadUrl: `/api/results/${encodeURIComponent(saved.filename)}`
    };
    notifications.push(
      appendNotification(userId, {
        channel: 'json',
        dealId: deal.id,
        dealTitle: deal.title,
        status: 'delivered',
        recipient: saved.filename,
        message: `Saved structured JSON report (${evaluation.verdict}, score ${evaluation.score}/100).`,
        downloadUrl: savedJsonFile.downloadUrl
      })
    );
  }

  const summaryText = `🤝 AI Deal Decision: ${evaluation.verdict} (${evaluation.score}/100)
Deal: ${deal.title} (${deal.counterparty})
Offer: ${formatMoney(deal.offeredPrice, deal.currency)} | Counter: ${formatMoney(evaluation.recommendedCounterOffer, deal.currency)}
Risk: ${evaluation.riskLevel}
Summary: ${evaluation.summary}`;

  // 2. Telegram (External -> Human Approval Gate!)
  if (requested.telegram) {
    const approval = createApproval(userId, {
      dealId: deal.id,
      dealTitle: deal.title,
      actionType: 'telegram',
      target: config.telegramChatId ? `Telegram Chat ${config.telegramChatId}` : 'Telegram Bot Channel',
      payload: { text: summaryText }
    });
    if (mustApprove) {
      queuedApprovals.push(approval);
      notifications.push(
        appendNotification(userId, {
          channel: 'telegram',
          dealId: deal.id,
          dealTitle: deal.title,
          status: 'pending_approval',
          recipient: approval.target,
          message: 'Queued in Human Approval Gate before external Telegram dispatch.'
        })
      );
    } else {
      const exec = await executeApprovedExternalAction(userId, approval.id, 'Auto-approved by user setting');
      if (exec.notification) notifications.push(exec.notification);
    }
  }

  // 3. Email (External -> Human Approval Gate!)
  if (requested.email) {
    const recipient = config.notifyEmail || deal.contactEmail || 'deals@example.com';
    const emailPayload = {
      to: recipient,
      subject: evaluation.counterOfferEmail?.subject || `[Deal Verdict: ${evaluation.verdict}] ${deal.title}`,
      body: evaluation.counterOfferEmail?.body || summaryText,
      verdict: evaluation.verdict,
      score: evaluation.score
    };
    const approval = createApproval(userId, {
      dealId: deal.id,
      dealTitle: deal.title,
      actionType: 'email',
      target: recipient,
      payload: emailPayload
    });
    if (mustApprove) {
      queuedApprovals.push(approval);
      notifications.push(
        appendNotification(userId, {
          channel: 'email',
          dealId: deal.id,
          dealTitle: deal.title,
          status: 'pending_approval',
          recipient,
          message: `Queued "${emailPayload.subject}" in Human Approval Gate before sending.`
        })
      );
    } else {
      const exec = await executeApprovedExternalAction(userId, approval.id, 'Auto-approved by user setting');
      if (exec.notification) notifications.push(exec.notification);
    }
  }

  // 4. n8n Webhook (External -> Human Approval Gate!)
  if (requested.n8n) {
    const approval = createApproval(userId, {
      dealId: deal.id,
      dealTitle: deal.title,
      actionType: 'n8n_webhook',
      target: config.n8nWebhookUrl,
      payload: fullReport
    });
    if (mustApprove) {
      queuedApprovals.push(approval);
    } else {
      const exec = await executeApprovedExternalAction(userId, approval.id, 'Auto-approved by user setting');
      if (exec.notification) notifications.push(exec.notification);
    }
  }

  return { notifications, queuedApprovals, savedJsonFile };
}
