// =====================================================================
// n8n Code node: "Parse Agent Decision"
// Mode: Run Once for All Items
//
// The AI Agent is asked to answer with one JSON object. Models sometimes wrap
// it in ```json fences or add a sentence around it, and the agent node can
// fail (bad credentials, rate limit). This node turns whatever came back into
// a predictable object, so the next steps never crash.
// It also records whether the agent really called the Team Directory tool
// (from the agent's intermediate steps).
// =====================================================================

const SEVERITIES = ['low', 'medium', 'high'];
const TONES = ['calm', 'firm', 'urgent'];

function extractJsonObject(text) {
  if (text && typeof text === 'object') return text;
  const raw = String(text || '').trim();
  if (!raw) return null;
  const fenced = raw.match(/```(?:json)?\s*([\s\S]*?)```/i);
  const candidates = [fenced ? fenced[1] : null, raw];
  const first = raw.indexOf('{');
  const last = raw.lastIndexOf('}');
  if (first !== -1 && last > first) candidates.push(raw.slice(first, last + 1));
  for (const candidate of candidates) {
    if (!candidate) continue;
    try {
      const parsed = JSON.parse(candidate.trim());
      if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) return parsed;
    } catch (e) { /* try the next candidate */ }
  }
  return null;
}

function cleanString(value, max = 600) {
  if (value === null || value === undefined) return '';
  const s = String(value).replace(/\s+/g, ' ').trim();
  return s.length > max ? `${s.slice(0, max - 3)}...` : s;
}

function countDirectoryLookups(steps) {
  if (!Array.isArray(steps)) return null;          // option not enabled -> unknown
  return steps.filter((step) => {
    const tool = String((step && step.action && (step.action.tool || step.action.name)) || '').toLowerCase();
    return tool.includes('team') || tool.includes('directory') || tool.includes('sheet');
  }).length;
}

function parseDecision(agentItem) {
  const item = agentItem || {};
  const agentError = item.error ? cleanString(item.error.message || item.error, 300) : '';
  const parsed = agentError ? null : extractJsonObject(item.output !== undefined ? item.output : item.text);

  const base = {
    parse_ok: Boolean(parsed),
    agent_error: agentError,
    raw_agent_output: cleanString(item.output !== undefined ? item.output : '', 1500),
    directory_lookups: countDirectoryLookups(item.intermediateSteps),
  };
  if (!parsed) return { ...base, decision: null };

  const severity = String(parsed.severity || '').toLowerCase();
  const tone = String(parsed.tone || '').toLowerCase();
  const nextSteps = Array.isArray(parsed.next_steps) ? parsed.next_steps.map((s) => cleanString(s, 200)).filter(Boolean).slice(0, 3) : [];
  const secondary = cleanString(parsed.secondary_team);

  return {
    ...base,
    decision: {
      primary_team: cleanString(parsed.primary_team, 120),
      secondary_team: secondary && !/^(none|null|n\/a|no)$/i.test(secondary) ? secondary : '',
      secondary_team_reason: cleanString(parsed.secondary_team_reason, 300),
      on_call_contact: cleanString(parsed.on_call_contact, 120),
      escalation_channel: cleanString(parsed.escalation_channel, 120),
      severity: SEVERITIES.includes(severity) ? severity : '',
      first_action: cleanString(parsed.first_action, 400),
      next_steps: nextSteps,
      tone: TONES.includes(tone) ? tone : '',
      message_to_team: cleanString(parsed.message_to_team, 700),
      customer_reply: cleanString(parsed.customer_reply, 500),
      why: cleanString(parsed.why, 400),
      matched_symptom: cleanString(parsed.matched_symptom, 300),
      confidence: cleanString(parsed.confidence, 20).toLowerCase(),
    },
  };
}

// ---- n8n entry point (skipped when this file is loaded by the unit tests) ----
if (typeof $input !== 'undefined') {
  return $input.all().map((item) => ({ json: parseDecision(item.json) }));
}
if (typeof module !== 'undefined' && module.exports) {
  module.exports = { parseDecision, extractJsonObject, countDirectoryLookups };
}
