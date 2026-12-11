// =====================================================================
// n8n Code node: "Redact Sensitive Text (Guardrail)"
// Mode: Run Once for All Items
//
// Masks personal / secret details BEFORE anything reaches the AI agent:
//   - email addresses            -> [EMAIL]
//   - API keys, tokens, secrets  -> [TOKEN]
//   - card numbers (Luhn-valid)  -> [CARD_NUMBER]
//   - other long numbers (12+)   -> [LONG_NUMBER]
//   - phone numbers (8-15 digits)-> [PHONE]
// Only the masked text is passed on - the original values are dropped here,
// and the agent's prompt reads only from this node's output.
// The report keeps COUNTS only, never the masked values.
// =====================================================================

const TEXT_FIELDS = ['error_summary', 'specific_error', 'users_affected'];

const EMAIL = /[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/g;
// "john dot smith at gmail dot com" / "john [at] gmail [dot] com"
const SPELLED_EMAIL = /\b[A-Za-z0-9._%+-]+\s*(?:\[at\]|\(at\)|\sat\s)\s*[A-Za-z0-9-]+\s*(?:\[dot\]|\(dot\)|\sdot\s)\s*[A-Za-z]{2,}\b/gi;

// Well-known secret formats
const KNOWN_TOKENS = [
  /\b(?:sk|pk|rk)[-_](?:live|test)?[-_]?[A-Za-z0-9]{16,}\b/g,      // Stripe / OpenAI style keys
  /\bAKIA[0-9A-Z]{16}\b/g,                                          // AWS access key id
  /\bgh[pousr]_[A-Za-z0-9]{30,}\b/g,                                // GitHub tokens
  /\bxox[abpr]-[A-Za-z0-9-]{10,}\b/g,                               // Slack tokens
  /\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b/g, // JWT
  /\b(?:Bearer|Basic)\s+[A-Za-z0-9._~+\/=-]{16,}/g,                 // Authorization headers
  /\b(?:password|passwd|pwd|secret|api[_-]?key|token)\s*[:=]\s*\S+/gi, // "password: hunter2"
];
// Generic candidate: a long run of key-ish characters
const TOKEN_CANDIDATE = /[A-Za-z0-9_\-+\/=]{20,}/g;
// Digit runs with optional separators, optional leading +
const NUMBER_CANDIDATE = /\+?\(?\d[\d\s().\-]{6,}\d/g;
const ISO_DATE_START = /^\d{4}-\d{1,2}-\d{1,2}/;

function luhnValid(digits) {
  let sum = 0;
  let double = false;
  for (let i = digits.length - 1; i >= 0; i -= 1) {
    let d = Number(digits[i]);
    if (double) {
      d *= 2;
      if (d > 9) d -= 9;
    }
    sum += d;
    double = !double;
  }
  return sum % 10 === 0;
}

// Error codes like ERR_PAYMENT_GATEWAY_TIMEOUT_504 must survive - they help routing.
function looksLikeToken(s) {
  if (s.length < 20) return false;
  if (/^[A-Z0-9]+(?:_[A-Z0-9]+)+$/.test(s)) return false;            // UPPER_SNAKE error code
  if (/^[a-z]+(?:[-_][a-z]+)+$/i.test(s)) return false;              // plain-words-with-dashes
  if (/^[0-9a-f]{32,}$/i.test(s)) return true;                       // hex hash / session id
  const digits = (s.match(/\d/g) || []).length;
  const lower = /[a-z]/.test(s);
  const upper = /[A-Z]/.test(s);
  const classes = [lower, upper, digits > 0].filter(Boolean).length;
  return classes >= 2 && digits >= 4;
}

function redactText(input) {
  const counts = { emails: 0, tokens: 0, card_numbers: 0, long_numbers: 0, phones: 0 };
  if (input === null || input === undefined) return { text: '', counts };
  let text = String(input);

  text = text.replace(EMAIL, () => { counts.emails += 1; return '[EMAIL]'; });
  text = text.replace(SPELLED_EMAIL, () => { counts.emails += 1; return '[EMAIL]'; });

  for (const pattern of KNOWN_TOKENS) {
    text = text.replace(pattern, () => { counts.tokens += 1; return '[TOKEN]'; });
  }
  text = text.replace(TOKEN_CANDIDATE, (match) => {
    if (!looksLikeToken(match)) return match;
    counts.tokens += 1;
    return '[TOKEN]';
  });

  text = text.replace(NUMBER_CANDIDATE, (match) => {
    const trimmed = match.trim();
    if (ISO_DATE_START.test(trimmed)) return match;                  // dates are not personal data
    const digits = trimmed.replace(/\D/g, '');
    if (trimmed.startsWith('+') && digits.length >= 8 && digits.length <= 15) {
      counts.phones += 1; return '[PHONE]';
    }
    if (digits.length >= 13 && digits.length <= 19 && luhnValid(digits)) {
      counts.card_numbers += 1; return '[CARD_NUMBER]';
    }
    if (digits.length >= 12) { counts.long_numbers += 1; return '[LONG_NUMBER]'; }
    if (digits.length >= 8) { counts.phones += 1; return '[PHONE]'; }
    return match;
  });

  return { text, counts };
}

function redactIncident(raw) {
  const out = {};
  const total = { emails: 0, tokens: 0, card_numbers: 0, long_numbers: 0, phones: 0 };
  for (const field of TEXT_FIELDS) {
    const { text, counts } = redactText(raw[field]);
    out[field] = text.trim();
    for (const key of Object.keys(total)) total[key] += counts[key];
  }
  const minutes = Number(raw.minutes_since_start);
  out.minutes_since_start = Number.isFinite(minutes) ? minutes : raw.minutes_since_start;
  const totalCount = Object.values(total).reduce((a, b) => a + b, 0);
  out.redaction_report = { ...total, total: totalCount };
  out.redaction_note = totalCount === 0
    ? 'No sensitive details found.'
    : `${totalCount} sensitive item(s) masked before the AI agent saw the text.`;
  return out;
}

// ---- n8n entry point (skipped when this file is loaded by the unit tests) ----
if (typeof $input !== 'undefined') {
  return $input.all().map((item) => ({ json: redactIncident(item.json) }));
}
if (typeof module !== 'undefined' && module.exports) {
  module.exports = { redactText, redactIncident, looksLikeToken, luhnValid };
}
