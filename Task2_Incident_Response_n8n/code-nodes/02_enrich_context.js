// =====================================================================
// n8n Code node: "Enrich Context (severity + urgency)"
// Mode: Run Once for All Items
//
// Derives context the agent should NOT have to guess:
//   urgency       new | ongoing | prolonged     (from minutes_since_start)
//   severity_hint low | medium  | high          (from impact + what is broken)
//
// THRESHOLDS (and why):
//   Urgency  - new       : under 15 min  (still being confirmed; first responders normally acknowledge within 15 min)
//            - ongoing   : 15 to 59 min  (confirmed and still happening - needs an owner now)
//            - prolonged : 60 min or more (a long outage - customers and revenue hurt more every minute)
//   Impact   - high      : 100+ customers, or words like "everyone", "all customers", "thousands"
//            - medium    : 10 to 99 customers, or "dozens", "many", "lots"
//            - low       : under 10 customers, or "one", "a few"
//            - unknown   : treated as medium (don't under-react when we can't tell)
//   Severity starts at the impact level, then:
//            + security / data exposure signs ............ always HIGH (trust and legal risk)
//            + money-critical flow (checkout, payment, site down) with 10+ customers -> HIGH
//            + prolonged (60+ min) and still LOW .............. raised to MEDIUM
// =====================================================================

const WORD_ESTIMATES = [
  [/\b(everyone|every customer|all (?:of )?(?:our )?(?:customers|users|shoppers)|whole site|nobody can|no one can|no-one can)\b/i, 10000],
  [/\bthousands\b/i, 2000],
  [/\bhundreds\b/i, 200],
  [/\b(most (?:customers|users))\b/i, 5000],
  [/\b(many|lots|a lot|loads|plenty)\b/i, 50],
  [/\bdozens?\b/i, 30],
  [/\b(several|multiple|some)\b/i, 10],   // vague -> lean to medium rather than under-react
  [/\b(a few|a couple|couple of|handful|few)\b/i, 3],
  [/\b(one|single|a customer|1 customer|one customer|just me)\b/i, 1],
];

const SECURITY_WORDS = /\b(hack(?:ed|er|ing)?|fraud(?:ulent)?|phishing|account takeover|taken over|data (?:leak|breach|exposure)|leaked|someone else'?s|another customer'?s|other customers'? (?:data|details|orders)|did not place|didn'?t place|unauthori[sz]ed)\b/i;
const MONEY_CRITICAL_WORDS = /\b(checkout|check-out|payment|pay|paying|card|charged|charge|refund|cannot place (?:an )?orders?|can'?t place (?:an )?orders?|site (?:is )?down|website (?:is )?down|app (?:is )?down|outage|5\d\d|503|502|500)\b/i;

function parseNumberWithSuffix(token) {
  const m = String(token).toLowerCase().replace(/,/g, '').match(/^(\d+(?:\.\d+)?)(k|m)?\+?$/);
  if (!m) return null;
  let value = Number(m[1]);
  if (m[2] === 'k') value *= 1000;
  if (m[2] === 'm') value *= 1000000;
  return value;
}

function estimateUsers(text) {
  const raw = String(text || '').trim();
  if (!raw) return { estimate: null, basis: 'not provided' };
  const numbers = (raw.match(/\d[\d,]*(?:\.\d+)?\s*[kKmM]?\+?/g) || [])
    .map((t) => parseNumberWithSuffix(t.replace(/\s+/g, '')))
    .filter((n) => n !== null);
  if (numbers.length) return { estimate: Math.max(...numbers), basis: `number given ("${raw}")` };
  for (const [pattern, estimate] of WORD_ESTIMATES) {
    if (pattern.test(raw)) return { estimate, basis: `estimated from the words "${raw}"` };
  }
  return { estimate: null, basis: `could not read a number from "${raw}"` };
}

function parseMinutes(value) {
  if (typeof value === 'number' && Number.isFinite(value)) return Math.max(0, value);
  const text = String(value || '').toLowerCase();
  const hours = text.match(/(\d+(?:\.\d+)?)\s*(?:h|hr|hrs|hour|hours)\b/);
  const mins = text.match(/(\d+(?:\.\d+)?)\s*(?:m|min|mins|minute|minutes)\b/);
  if (hours || mins) return Math.round((hours ? Number(hours[1]) * 60 : 0) + (mins ? Number(mins[1]) : 0));
  const plain = text.match(/\d+(?:\.\d+)?/);
  return plain ? Number(plain[0]) : null;
}

function urgencyFor(minutes) {
  if (minutes === null) return 'ongoing';           // unknown start: assume it is already happening
  if (minutes < 15) return 'new';
  if (minutes < 60) return 'ongoing';
  return 'prolonged';
}

const LEVELS = ['low', 'medium', 'high'];

function enrich(incident) {
  const text = `${incident.error_summary || ''} ${incident.specific_error || ''}`;
  const users = estimateUsers(incident.users_affected);
  const minutes = parseMinutes(incident.minutes_since_start);
  const urgency = urgencyFor(minutes);
  const reasons = [];

  let impact;
  if (users.estimate === null) {
    impact = 'medium';
    reasons.push('number of affected customers unknown - treated as medium impact');
  } else if (users.estimate >= 100) {
    impact = 'high';
    reasons.push(`about ${users.estimate} customers affected (100+ = high impact)`);
  } else if (users.estimate >= 10) {
    impact = 'medium';
    reasons.push(`about ${users.estimate} customers affected (10-99 = medium impact)`);
  } else {
    impact = 'low';
    reasons.push(`about ${users.estimate} customer(s) affected (under 10 = low impact)`);
  }

  let severity = impact;
  const securityRelated = SECURITY_WORDS.test(text);
  const moneyCritical = MONEY_CRITICAL_WORDS.test(text);

  if (securityRelated) {
    severity = 'high';
    reasons.push('possible security / data-exposure issue - always high');
  }
  if (moneyCritical && (users.estimate === null || users.estimate >= 10) && severity !== 'high') {
    severity = 'high';
    reasons.push('customers cannot pay or reach the site (money-critical flow) - raised to high');
  } else if (moneyCritical && severity !== 'high') {
    reasons.push('money-critical flow, but very few customers affected so far');
  }
  if (urgency === 'prolonged' && severity === 'low') {
    severity = 'medium';
    reasons.push('going on for 60+ minutes - raised from low to medium');
  }

  return {
    ...incident,
    users_affected_estimate: users.estimate,
    users_affected_basis: users.basis,
    minutes_since_start: minutes,
    urgency,
    urgency_reason: minutes === null
      ? 'start time unknown - assumed ongoing'
      : `${minutes} min since first report (new < 15, ongoing 15-59, prolonged 60+)`,
    severity_hint: severity,
    severity_reasons: reasons,
    impact_level: impact,
    security_related: securityRelated,
    money_critical_flow: moneyCritical,
  };
}

// ---- n8n entry point (skipped when this file is loaded by the unit tests) ----
if (typeof $input !== 'undefined') {
  return $input.all().map((item) => ({ json: enrich(item.json) }));
}
if (typeof module !== 'undefined' && module.exports) {
  module.exports = { enrich, estimateUsers, parseMinutes, urgencyFor, LEVELS };
}
