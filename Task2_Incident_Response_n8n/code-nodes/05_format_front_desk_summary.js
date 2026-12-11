// =====================================================================
// n8n Code node: "Format Front-Desk Summary"
// Mode: Run Once for All Items
//
// Turns the validated decision into a short, plain-language summary that a
// non-technical front-desk agent can read and act on in under 30 seconds.
// `summary` is the text to read; the other fields repeat the key facts as
// separate columns (handy in n8n's Table view or for a later Slack/email step).
// =====================================================================

const SEVERITY_BADGE = { high: '🔴 HIGH', medium: '🟠 MEDIUM', low: '🟢 LOW' };
const URGENCY_TEXT = {
  new: 'just started',
  ongoing: 'ongoing',
  prolonged: 'going on for a long time',
};
const STATUS_ICON = { pass: '✔', adjusted: '✎', warn: '!', fail: '✖' };

function minutesText(m) {
  if (m === null || m === undefined || m === '') return 'unknown time';
  if (m >= 120) return `${Math.round(m / 60)} hours`;
  return `${m} min`;
}

function usersText(v) {
  if (v.users_affected_estimate === null || v.users_affected_estimate === undefined) {
    return v.users_affected ? `customers affected: ${v.users_affected}` : 'number of customers unknown';
  }
  if (v.users_affected_estimate >= 10000) return 'possibly all customers affected';
  return `about ${v.users_affected_estimate} customer${v.users_affected_estimate === 1 ? '' : 's'} affected`;
}

function formatSummary(v) {
  if (!v || !v.ok) {
    const text = [
      '⚠️ COULD NOT COMPLETE THE ROUTING',
      '',
      (v && v.error) || 'Something went wrong while checking the incident.',
      '👉 Please contact your support lead / incident manager directly and share what customers reported.',
    ].join('\n');
    return { summary: text, severity: v ? v.severity : '', team_to_contact: '', on_call_contact: '', escalation_channel: '' };
  }

  const p = v.primary;
  const lines = [];
  lines.push(`${SEVERITY_BADGE[v.severity] || v.severity} SEVERITY · ${URGENCY_TEXT[v.urgency] || v.urgency} (${minutesText(v.minutes_since_start)}) · ${usersText(v)}`);
  lines.push('');
  lines.push(`👉 CONTACT: ${p.team}`);
  lines.push(`   On-call:  ${p.on_call_contact}`);
  lines.push(`   Channel:  ${p.escalation_channel}`);
  lines.push('');
  lines.push('✅ DO THIS FIRST');
  lines.push(`   ${v.first_action}`);
  if (v.secondary) {
    lines.push('');
    lines.push(`➕ ALSO LOOP IN: ${v.secondary.team} (${v.secondary.escalation_channel}, ${v.secondary.on_call_contact})`);
    if (v.secondary_reason) lines.push(`   Why: ${v.secondary_reason}`);
  }
  if (v.next_steps && v.next_steps.length) {
    lines.push('');
    lines.push('➡️ THEN');
    v.next_steps.forEach((step, i) => lines.push(`   ${i + 1}. ${step}`));
  }
  lines.push('');
  lines.push(`📋 MESSAGE TO POST IN ${p.escalation_channel}`);
  lines.push(`   "${v.message_to_team}"`);
  lines.push('');
  lines.push('💬 WHAT TO TELL CUSTOMERS');
  lines.push(`   "${v.customer_reply}"`);
  lines.push('');
  lines.push(`🧭 Why this team: ${v.why}`);
  if (v.source === 'rule_based_fallback') {
    lines.push('⚠️ The AI agent was not available, so this team was chosen by matching symptoms in the Team Directory. Double-check with your lead.');
  }
  lines.push('');
  lines.push(`Checks: ${v.checks.map((c) => `${STATUS_ICON[c.status] || '-'} ${c.name}`).join(' · ')}`);
  if (v.redaction_note) lines.push(`🔒 ${v.redaction_note}`);

  return {
    summary: lines.join('\n'),
    severity: v.severity,
    urgency: v.urgency,
    team_to_contact: p.team,
    on_call_contact: p.on_call_contact,
    escalation_channel: p.escalation_channel,
    additional_team: v.secondary ? v.secondary.team : '',
    first_action: v.first_action,
    message_to_team: v.message_to_team,
    customer_reply: v.customer_reply,
    decided_by: v.source === 'ai_agent' ? 'AI agent (validated)' : 'rule-based fallback',
    validation_details: v.checks.map((c) => `${STATUS_ICON[c.status] || '-'} ${c.name}: ${c.detail}`).join(' | '),
  };
}

// ---- n8n entry point (skipped when this file is loaded by the unit tests) ----
if (typeof $input !== 'undefined') {
  return $input.all().map((item) => ({ json: formatSummary(item.json) }));
}
if (typeof module !== 'undefined' && module.exports) {
  module.exports = { formatSummary };
}
