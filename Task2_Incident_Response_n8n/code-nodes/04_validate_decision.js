// =====================================================================
// n8n Code node: "Validate Decision"
// Mode: Run Once for All Items
// Input items: the rows of the Team Directory sheet (read again, directly)
// Also reads:  $('Parse Agent Decision') and $('Enrich Context')
//
// Simple, explainable logic (no second LLM) that checks the agent's answer:
//  1. DIRECTORY CHECK - the team must exist in the sheet; contact + channel
//     are always taken from the sheet row (the agent's copy is compared and
//     corrected if it differs). Contacts can never come from the model's imagination.
//  2. SEVERITY vs FIRST ACTION - high needs an immediate page/escalation,
//     medium needs the team notified now, low must not page anyone.
//  3. TONE vs URGENCY - new -> calm, ongoing -> firm, prolonged -> urgent
//     (a HIGH severity incident is never "calm" - at least firm).
// When a check fails, the value is replaced with a safe template and the
// summary says so. If the agent failed completely, a keyword-matching
// fallback still routes the incident using the sheet.
// =====================================================================

const LEVEL_RANK = { low: 0, medium: 1, high: 2 };
const STOPWORDS = new Set(('a an and are as at be but by can cannot customer customers do does error errors '
  + 'for from has have i in is it its it\'s of on or our page people shows showing site some the their them '
  + 'they this to up was were when with not no wrong get getting got still just very all any more says say '
  + 'saying see seeing users user shopnow front desk reported report reports').split(' '));

function norm(s) {
  return String(s || '').toLowerCase().replace(/[^a-z0-9#@.]+/g, ' ').trim();
}
function normTeam(s) {
  return String(s || '').toLowerCase().replace(/[^a-z0-9]+/g, '');
}
function stem(word) {
  return word.replace(/(ing|ed|es|s)$/, '');
}
function words(text) {
  return norm(text).split(' ').filter((w) => w.length > 2 && !STOPWORDS.has(w)).map(stem);
}

function cleanRows(rows) {
  return (rows || [])
    .map((r) => ({
      team: String(r.team || '').trim(),
      owns: String(r.owns || '').trim(),
      typical_symptoms_reported: String(r.typical_symptoms_reported || '').trim(),
      on_call_contact: String(r.on_call_contact || '').trim(),
      escalation_channel: String(r.escalation_channel || '').trim(),
    }))
    .filter((r) => r.team && (r.on_call_contact || r.escalation_channel));
}

function findTeam(rows, name) {
  const wanted = normTeam(name);
  if (!wanted) return null;
  return rows.find((r) => normTeam(r.team) === wanted)
    || rows.find((r) => normTeam(r.team).includes(wanted) || wanted.includes(normTeam(r.team)))
    || null;
}

function ruleBasedRoute(rows, incidentText) {
  const incidentWords = new Set(words(incidentText));
  let best = null;
  for (const row of rows) {
    const rowWords = new Set(words(`${row.owns} ${row.typical_symptoms_reported}`));
    let score = 0;
    for (const w of incidentWords) if (rowWords.has(w)) score += 1;
    if (!best || score > best.score) best = { row, score };
  }
  if (best && best.score > 0) return best;
  const platform = rows.find((r) => /sre|platform|infra/i.test(r.team));
  return platform ? { row: platform, score: 0 } : (rows[0] ? { row: rows[0], score: 0 } : null);
}

// ---------------------------------------------------------------- action level
const TICKET_PHRASE = /\b(?:raise|open|create|log|file|submit)\s+(?:a\s+)?(?:support\s+|jira\s+)?ticket\b/gi;
const PAGE_WORDS = /\b(page|paging|phone|call|ring)\b/i;
const NOTIFY_WORDS = /\b(post|message|notify|alert|escalat\w*|email|e-mail|contact|inform|reach out|ping|send|tag|loop in)\b/i;
const PASSIVE_WORDS = /\b(ticket|monitor|wait|watch|keep an eye|note|document|log it|no action|later|tomorrow|next business day)\b/i;
const IMMEDIATE_WORDS = /\b(now|immediately|right away|straight away|urgent(?:ly)?|asap)\b/i;
// "No need to page anyone" / "don't call the on-call" must NOT count as paging.
const NEGATED_PAGE = /\b(?:no need to|don'?t|do not|without|not|never|no)\s+(?:\w+\s+){0,2}?(?:page|paging|call|calling|phone|ring)\w*/gi;

function actionLevel(text) {
  const t = String(text || '').replace(NEGATED_PAGE, ' ');
  if (PAGE_WORDS.test(t)) return 3;
  const withoutTickets = t.replace(TICKET_PHRASE, ' ');
  if (NOTIFY_WORDS.test(withoutTickets)) return 2;
  if (PASSIVE_WORDS.test(t)) return 1;
  return 0;
}

function actionFits(severity, text) {
  const level = actionLevel(text);
  if (severity === 'high') {
    if (level === 3 || (level === 2 && IMMEDIATE_WORDS.test(text))) return { ok: true, level };
    return { ok: false, level, why: 'too passive for a HIGH severity incident - it needs an immediate escalation' };
  }
  if (severity === 'medium') {
    if (level >= 2) return { ok: true, level };
    return { ok: false, level, why: 'a MEDIUM incident needs the owning team notified now, not just logged or watched' };
  }
  if (level === 3) return { ok: false, level, why: 'paging someone is an over-reaction for a LOW severity incident' };
  if (level >= 1) return { ok: true, level };
  return { ok: false, level, why: 'the first action was not a clear instruction' };
}

function safeFirstAction(severity, row) {
  const contact = row.on_call_contact;
  const channel = row.escalation_channel;
  if (severity === 'high') {
    return `Right now: page the ${row.team} on-call engineer (${contact}) and post the message below in ${channel}. Don't wait for more reports.`;
  }
  if (severity === 'medium') {
    return `Post the message below in ${channel} now and email ${contact}. If nobody replies within 15 minutes, page the on-call.`;
  }
  return `Email ${contact} (or post in ${channel}) with the details below. No need to page anyone.`;
}

// ---------------------------------------------------------------- tone
const URGENT_MARKERS = /\b(urgent|asap|immediately|right now|critical|emergency)\b|!{2,}/i;

function expectedTone(urgency, severity) {
  const byUrgency = { new: 'calm', ongoing: 'firm', prolonged: 'urgent' }[urgency] || 'firm';
  if (severity === 'high' && byUrgency === 'calm') return 'firm';
  return byUrgency;
}

function toneFits(expected, declared, message) {
  const hasUrgent = URGENT_MARKERS.test(message || '');
  if (!message) return { ok: false, why: 'no message for the team was written' };
  if (declared && declared !== expected) return { ok: false, why: `tone was "${declared}" but the urgency calls for "${expected}"` };
  if (expected === 'urgent' && !hasUrgent) return { ok: false, why: 'a prolonged incident needs a clearly urgent message' };
  if (expected === 'calm' && hasUrgent) return { ok: false, why: 'the message sounds alarmist for a brand-new, unconfirmed incident' };
  if (expected === 'firm' && /!{2,}|\bemergency\b/i.test(message)) return { ok: false, why: 'the message is more alarmist than the urgency needs' };
  return { ok: true };
}

function templateMessage(tone, incident) {
  const what = [incident.error_summary, incident.specific_error ? `Error shown: "${incident.specific_error}".` : '']
    .filter(Boolean).join(' ').replace(/\s+/g, ' ').trim();
  const users = incident.users_affected_estimate !== null && incident.users_affected_estimate !== undefined
    ? `about ${incident.users_affected_estimate} customers` : `customers affected: ${incident.users_affected || 'unknown'}`;
  const mins = incident.minutes_since_start !== null && incident.minutes_since_start !== undefined
    ? `${incident.minutes_since_start} min` : 'an unknown time';
  if (tone === 'urgent') return `URGENT - ${what} Ongoing for ${mins}, ${users}. Please take ownership now and reply here.`;
  if (tone === 'firm') return `Please look at this now: ${what} Started ${mins} ago, ${users}. Reply here when you have picked it up.`;
  return `FYI - new report: ${what} First reported ${mins} ago, ${users} so far. Could you take a look?`;
}

// ---------------------------------------------------------------- main
function validate(pack, incident, sheetRows) {
  const rows = cleanRows(sheetRows);
  const checks = [];
  const d = (pack && pack.decision) || null;
  const incidentText = `${incident.error_summary || ''} ${incident.specific_error || ''}`;

  if (!rows.length) {
    return {
      ok: false,
      severity: incident.severity_hint,
      urgency: incident.urgency,
      error: 'The Team Directory sheet could not be read (no rows). Contact your support lead directly.',
      checks: [{ name: 'Team Directory', status: 'fail', detail: 'sheet returned no usable rows' }],
      redaction_note: incident.redaction_note,
    };
  }

  // 1) Which team? (always resolved against the sheet)
  let source = 'ai_agent';
  let primaryRow = d ? findTeam(rows, d.primary_team) : null;
  if (primaryRow) {
    checks.push({ name: 'Team exists in Team Directory', status: 'pass', detail: primaryRow.team });
  } else {
    const fallback = ruleBasedRoute(rows, incidentText);
    primaryRow = fallback.row;
    source = 'rule_based_fallback';
    const reason = !d
      ? (pack && pack.agent_error ? `AI agent failed (${pack.agent_error})` : 'AI agent answer could not be read')
      : `agent named "${d.primary_team}", which is not in the Team Directory`;
    checks.push({ name: 'Team exists in Team Directory', status: 'adjusted',
      detail: `${reason} - matched symptoms against the sheet instead: ${primaryRow.team}` });
  }

  // Contacts: ALWAYS from the sheet row; compare with what the agent wrote.
  if (d && source === 'ai_agent') {
    const contactOk = !d.on_call_contact || norm(d.on_call_contact) === norm(primaryRow.on_call_contact);
    const channelOk = !d.escalation_channel || norm(d.escalation_channel) === norm(primaryRow.escalation_channel);
    checks.push(contactOk && channelOk
      ? { name: 'Contact details match the sheet', status: 'pass', detail: `${primaryRow.on_call_contact}, ${primaryRow.escalation_channel}` }
      : { name: 'Contact details match the sheet', status: 'adjusted',
        detail: `agent wrote "${d.on_call_contact} / ${d.escalation_channel}" - replaced with the sheet values` });
  }
  if (pack && pack.directory_lookups !== null && pack.directory_lookups !== undefined && source === 'ai_agent') {
    checks.push(pack.directory_lookups > 0
      ? { name: 'Agent looked up the Team Directory tool', status: 'pass', detail: `${pack.directory_lookups} lookup(s)` }
      : { name: 'Agent looked up the Team Directory tool', status: 'warn', detail: 'agent answered without calling the tool - contacts were taken from the sheet anyway' });
  }

  let secondaryRow = null;
  let secondaryReason = '';
  if (d && d.secondary_team) {
    secondaryRow = findTeam(rows, d.secondary_team);
    if (secondaryRow && secondaryRow.team === primaryRow.team) secondaryRow = null;
    if (!secondaryRow) {
      checks.push({ name: 'Additional team exists', status: 'adjusted', detail: `"${d.secondary_team}" is not a separate team in the sheet - dropped` });
    } else {
      secondaryReason = d.secondary_team_reason;
    }
  }

  // 2) Severity: never lower than the rule-based hint.
  const agentSeverity = d && d.severity ? d.severity : '';
  let severity = incident.severity_hint;
  if (agentSeverity && LEVEL_RANK[agentSeverity] > LEVEL_RANK[severity]) {
    severity = agentSeverity;
    checks.push({ name: 'Severity', status: 'pass', detail: `agent raised it from ${incident.severity_hint} to ${agentSeverity}` });
  } else if (agentSeverity && LEVEL_RANK[agentSeverity] < LEVEL_RANK[severity]) {
    checks.push({ name: 'Severity', status: 'adjusted', detail: `agent said ${agentSeverity}; kept the rule-based ${severity} (never under-react)` });
  } else {
    checks.push({ name: 'Severity', status: 'pass', detail: severity });
  }

  // 3) First action must fit the severity.
  let firstAction = d && d.first_action ? d.first_action : '';
  const fit = actionFits(severity, firstAction);
  if (firstAction && fit.ok) {
    checks.push({ name: 'First action fits severity', status: 'pass', detail: `${severity.toUpperCase()}: OK` });
  } else {
    const original = firstAction;
    firstAction = safeFirstAction(severity, primaryRow);
    checks.push({ name: 'First action fits severity', status: 'adjusted',
      detail: original ? `${fit.why}. Original: "${original}"` : 'no first action from the agent - used the standard one' });
  }

  // 4) Tone must fit the urgency.
  const toneExpected = expectedTone(incident.urgency, severity);
  let message = d && d.message_to_team ? d.message_to_team : '';
  const toneCheck = toneFits(toneExpected, d ? d.tone : '', message);
  if (toneCheck.ok) {
    checks.push({ name: 'Tone fits urgency', status: 'pass', detail: `${incident.urgency} -> ${toneExpected}` });
  } else {
    message = templateMessage(toneExpected, incident);
    checks.push({ name: 'Tone fits urgency', status: 'adjusted', detail: `${toneCheck.why} - message rewritten in a ${toneExpected} tone` });
  }

  const customerReply = d && d.customer_reply ? d.customer_reply
    : 'Thanks for telling us. Our team is aware of the problem and is working on it - we will update you as soon as it is fixed.';

  return {
    ok: true,
    source,
    severity,
    severity_reasons: incident.severity_reasons || [],
    urgency: incident.urgency,
    minutes_since_start: incident.minutes_since_start,
    users_affected: incident.users_affected,
    users_affected_estimate: incident.users_affected_estimate,
    primary: primaryRow,
    secondary: secondaryRow,
    secondary_reason: secondaryReason,
    first_action: firstAction,
    next_steps: d ? d.next_steps : [],
    message_to_team: message,
    tone: toneExpected,
    customer_reply: customerReply,
    why: d && source === 'ai_agent' ? (d.why || d.matched_symptom) : 'Matched the reported symptoms against the Team Directory (AI answer unavailable).',
    confidence: d && source === 'ai_agent' ? (d.confidence || 'medium') : 'low',
    checks,
    redaction_note: incident.redaction_note,
  };
}

// ---- n8n entry point (skipped when this file is loaded by the unit tests) ----
if (typeof $input !== 'undefined') {
  const sheetRows = $input.all().map((item) => item.json);
  const pack = $('Parse Agent Decision').first().json;
  const incident = $('Enrich Context').first().json;
  return [{ json: validate(pack, incident, sheetRows) }];
}
if (typeof module !== 'undefined' && module.exports) {
  module.exports = { validate, actionLevel, actionFits, expectedTone, toneFits, ruleBasedRoute, findTeam, cleanRows };
}
