// Unit tests for the n8n Code-node logic.  Run:  node --test tests/
// The same files are embedded into the workflow JSON by build_workflow.js,
// so what is tested here is exactly what runs inside n8n.

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const { redactText, redactIncident, looksLikeToken } = require('../code-nodes/01_redact_sensitive_text.js');
const { enrich, estimateUsers, parseMinutes, urgencyFor } = require('../code-nodes/02_enrich_context.js');
const { parseDecision, extractJsonObject } = require('../code-nodes/03_parse_agent_decision.js');
const { validate, actionLevel, actionFits, expectedTone, ruleBasedRoute } = require('../code-nodes/04_validate_decision.js');
const { formatSummary } = require('../code-nodes/05_format_front_desk_summary.js');

// ---- Team Directory rows straight from the CSV that goes into Google Sheets
function loadDirectory() {
  const text = fs.readFileSync(path.join(__dirname, '..', 'google-sheet', 'Team_Directory.csv'), 'utf8').trim();
  const [header, ...lines] = text.split(/\r?\n/);
  const cols = header.split(',');
  return lines.map((line) => {
    const cells = line.match(/("([^"]|"")*"|[^,]*)(,|$)/g).map((c) => c.replace(/,$/, '').replace(/^"|"$/g, '').replace(/""/g, '"'));
    return Object.fromEntries(cols.map((c, i) => [c, cells[i]]));
  });
}
const ROWS = loadDirectory();

// =================================================================== redaction
test('emails, phones, card numbers and tokens are masked', () => {
  const input = 'Customer jane.doe@gmail.com (call +91 98765 43210 or (555) 123-4567) paid with 4111 1111 1111 1111 '
    + 'and pasted key sk-live-9fA8b7C6d5E4f3G2h1J0kLmN and token eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U';
  const { text, counts } = redactText(input);
  assert.ok(!text.includes('jane.doe'));
  assert.ok(!text.includes('98765'));
  assert.ok(!text.includes('4111'));
  assert.ok(!text.includes('sk-live'));
  assert.ok(!text.includes('eyJhbGci'));
  assert.equal(counts.emails, 1);
  assert.equal(counts.phones, 2);
  assert.equal(counts.card_numbers, 1);
  assert.ok(counts.tokens >= 2);
});

test('spelled-out emails, AWS keys, passwords and long numbers are masked', () => {
  const { text, counts } = redactText('mail john [at] example [dot] com, key AKIAIOSFODNN7EXAMPLE, password: Hunter2!, aadhaar 1234 5678 9012');
  assert.ok(!/john|AKIA|Hunter2|5678/.test(text), text);
  assert.equal(counts.emails, 1);
  assert.equal(counts.long_numbers, 1);
});

test('useful routing details survive redaction', () => {
  const input = 'Error ERR_PAYMENT_GATEWAY_TIMEOUT_504 at checkout since 2026-11-25 10:30, about 200 users, HTTP 503, order 45821';
  const { text, counts } = redactText(input);
  assert.equal(text, input);
  assert.equal(Object.values(counts).reduce((a, b) => a + b, 0), 0);
});

test('token heuristic: random keys yes, error codes and words no', () => {
  assert.equal(looksLikeToken('a8F3kQ9zL2mX7vB1nC4dR6tY'), true);
  assert.equal(looksLikeToken('5f2b8c9d0e1a3b4c5d6e7f8a9b0c1d2e'), true);
  assert.equal(looksLikeToken('ERR_PAYMENT_GATEWAY_TIMEOUT_504'), false);
  assert.equal(looksLikeToken('payment-gateway-timeout-error'), false);
});

test('redactIncident keeps only masked fields and a count-only report', () => {
  const out = redactIncident({ error_summary: 'Email me at a@b.co', specific_error: '', users_affected: 'about 20', minutes_since_start: 12 });
  assert.equal(out.error_summary, 'Email me at [EMAIL]');
  assert.deepEqual(Object.keys(out).sort(), ['error_summary', 'minutes_since_start', 'redaction_note', 'redaction_report', 'specific_error', 'users_affected'].sort());
  assert.equal(out.redaction_report.total, 1);
  assert.ok(!JSON.stringify(out.redaction_report).includes('a@b.co'));
});

// =================================================================== enrichment
test('user estimates from numbers and words', () => {
  assert.equal(estimateUsers('about 200').estimate, 200);
  assert.equal(estimateUsers('1.5k customers').estimate, 1500);
  assert.equal(estimateUsers('2-3 people').estimate, 3);
  assert.equal(estimateUsers('hundreds').estimate, 200);
  assert.equal(estimateUsers('everyone, the whole site').estimate, 10000);
  assert.equal(estimateUsers('just one customer').estimate, 1);
  assert.equal(estimateUsers('').estimate, null);
});

test('minutes parsing and urgency thresholds', () => {
  assert.equal(parseMinutes(45), 45);
  assert.equal(parseMinutes('2 hours'), 120);
  assert.equal(parseMinutes('1h 30m'), 90);
  assert.equal(urgencyFor(5), 'new');
  assert.equal(urgencyFor(14), 'new');
  assert.equal(urgencyFor(15), 'ongoing');
  assert.equal(urgencyFor(59), 'ongoing');
  assert.equal(urgencyFor(60), 'prolonged');
});

test('severity: impact bands, money-critical and security rules', () => {
  const base = { specific_error: '', minutes_since_start: 20 };
  assert.equal(enrich({ ...base, error_summary: 'Search shows wrong results', users_affected: '5' }).severity_hint, 'low');
  assert.equal(enrich({ ...base, error_summary: 'Search shows wrong results', users_affected: '40' }).severity_hint, 'medium');
  assert.equal(enrich({ ...base, error_summary: 'Search shows wrong results', users_affected: '300' }).severity_hint, 'high');
  assert.equal(enrich({ ...base, error_summary: 'Card payments fail at checkout', users_affected: '25' }).severity_hint, 'high');
  assert.equal(enrich({ ...base, error_summary: 'Customer sees someone else\'s address in her account', users_affected: 'one customer' }).severity_hint, 'high');
  const longLow = enrich({ ...base, error_summary: 'Promo code not working', users_affected: '3', minutes_since_start: 90 });
  assert.equal(longLow.severity_hint, 'medium');
  assert.equal(longLow.urgency, 'prolonged');
});

// =================================================================== parsing
test('agent output is parsed from plain JSON, fenced JSON or JSON inside prose', () => {
  assert.equal(extractJsonObject('{"primary_team":"Payments backend"}').primary_team, 'Payments backend');
  assert.equal(extractJsonObject('```json\n{"primary_team":"Mobile app"}\n```').primary_team, 'Mobile app');
  assert.equal(extractJsonObject('Here you go: {"primary_team":"Notifications"} hope it helps').primary_team, 'Notifications');
  assert.equal(extractJsonObject('no json here'), null);
});

test('agent failures become a predictable object, not a crash', () => {
  const failed = parseDecision({ error: { message: 'Invalid API key' } });
  assert.equal(failed.parse_ok, false);
  assert.equal(failed.decision, null);
  assert.match(failed.agent_error, /Invalid API key/);
  const steps = parseDecision({ output: '{"primary_team":"x","secondary_team":"none"}', intermediateSteps: [{ action: { tool: 'team_directory' } }] });
  assert.equal(steps.directory_lookups, 1);
  assert.equal(steps.decision.secondary_team, '');
});

// =================================================================== validation
test('action levels and fit with severity', () => {
  assert.equal(actionLevel('Page the on-call engineer now'), 3);
  assert.equal(actionLevel('Post in #payments-oncall'), 2);
  assert.equal(actionLevel('Raise a ticket and monitor'), 1);
  assert.equal(actionLevel('Email the team. No need to page anyone.'), 2);
  assert.equal(actionFits('high', 'Raise a ticket and monitor').ok, false);
  assert.equal(actionFits('high', 'Escalate immediately in #payments-oncall').ok, true);
  assert.equal(actionFits('low', 'Page the on-call engineer right now').ok, false);
  assert.equal(actionFits('medium', 'Post in #catalog-search now').ok, true);
});

test('tone expectations follow urgency (high is never calm)', () => {
  assert.equal(expectedTone('new', 'low'), 'calm');
  assert.equal(expectedTone('new', 'high'), 'firm');
  assert.equal(expectedTone('ongoing', 'medium'), 'firm');
  assert.equal(expectedTone('prolonged', 'low'), 'urgent');
});

test('fallback router matches symptoms to the right team', () => {
  assert.equal(ruleBasedRoute(ROWS, 'Customers say the OTP code for login never arrives').row.team, 'Identity and accounts');
  assert.equal(ruleBasedRoute(ROWS, 'App crashes when opened after the update').row.team, 'Mobile app');
  assert.equal(ruleBasedRoute(ROWS, 'Coupon code not working at checkout').row.team, 'Promotions and pricing');
});

function incidentFor(summary, users, minutes, specific = '') {
  return enrich(redactIncident({ error_summary: summary, specific_error: specific, users_affected: users, minutes_since_start: minutes }));
}

test('good agent answer passes every check and keeps sheet contacts', () => {
  const incident = incidentFor('Card payments failing at checkout', 'about 200', 25, 'Payment failed. Please try again.');
  const pack = parseDecision({
    output: JSON.stringify({
      primary_team: 'Payments backend', on_call_contact: 'payments-oncall@shopnow.example', escalation_channel: '#payments-oncall',
      severity: 'high', first_action: 'Page the Payments backend on-call now and post in #payments-oncall.',
      tone: 'firm', message_to_team: 'Please look at this now: card payments are failing at checkout for about 200 customers since 25 minutes ago.',
      customer_reply: 'We know about the payment problem and are fixing it.', why: 'Matches "checkout fails at the payment step".', confidence: 'high',
    }),
    intermediateSteps: [{ action: { tool: 'team_directory' } }],
  });
  const v = validate(pack, incident, ROWS);
  assert.equal(v.source, 'ai_agent');
  assert.equal(v.primary.team, 'Payments backend');
  assert.ok(v.checks.every((c) => c.status === 'pass'), JSON.stringify(v.checks));
});

test('invented contact details are replaced by the sheet values', () => {
  const incident = incidentFor('Search returns nothing', '40', 20);
  const pack = parseDecision({ output: JSON.stringify({
    primary_team: 'catalog and search', on_call_contact: 'bob@gmail.com', escalation_channel: '#search-help',
    severity: 'medium', first_action: 'Post in the channel now', tone: 'firm', message_to_team: 'Please look at this now: search is empty.',
  }) });
  const v = validate(pack, incident, ROWS);
  assert.equal(v.primary.on_call_contact, 'catalog-oncall@shopnow.example');
  assert.equal(v.primary.escalation_channel, '#catalog-search');
  assert.ok(v.checks.some((c) => c.name === 'Contact details match the sheet' && c.status === 'adjusted'));
});

test('passive action for a HIGH incident and calm tone for a prolonged one are corrected', () => {
  const incident = incidentFor('Whole website down, 503 for everyone', 'everyone', 75, '503 Service Unavailable');
  const pack = parseDecision({ output: JSON.stringify({
    primary_team: 'Web platform and SRE', severity: 'high', first_action: 'Raise a ticket and monitor the situation.',
    tone: 'calm', message_to_team: 'FYI the site seems slow.',
  }) });
  const v = validate(pack, incident, ROWS);
  assert.match(v.first_action, /page the Web platform and SRE on-call/i);
  assert.match(v.message_to_team, /^URGENT/);
  assert.equal(v.tone, 'urgent');
});

test('agent may raise severity but never lower it; unknown team falls back to the sheet', () => {
  const incident = incidentFor('Card payments failing at checkout', '300', 10);
  const lowered = validate(parseDecision({ output: '{"primary_team":"Payments backend","severity":"low"}' }), incident, ROWS);
  assert.equal(lowered.severity, 'high');
  const invented = validate(parseDecision({ output: '{"primary_team":"Checkout Ninjas"}' }), incident, ROWS);
  assert.equal(invented.source, 'rule_based_fallback');
  assert.equal(invented.primary.team, 'Payments backend');
});

test('empty directory gives a clear message instead of crashing', () => {
  const v = validate(parseDecision({ output: '{}' }), incidentFor('x', '1', 1), []);
  assert.equal(v.ok, false);
  assert.match(formatSummary(v).summary, /support lead/);
});

// =================================================================== summary
test('front-desk summary is short, plain text and contains the essentials', () => {
  const incident = incidentFor('Customers charged twice and no order confirmation', 'about 60', 35);
  const pack = parseDecision({ output: JSON.stringify({
    primary_team: 'Payments backend', secondary_team: 'Orders and fulfilment', secondary_team_reason: 'Orders were not created after payment.',
    severity: 'high', first_action: 'Page the Payments backend on-call now and post in #payments-oncall.', tone: 'firm',
    message_to_team: 'Please look at this now: customers are charged twice and get no order confirmation.',
    customer_reply: 'We are looking into the duplicate charges and will refund any extra payment.', why: 'Duplicate charges match Payments backend.',
  }) });
  const out = formatSummary(validate(pack, incident, ROWS));
  assert.match(out.summary, /HIGH SEVERITY/);
  assert.match(out.summary, /CONTACT: Payments backend/);
  assert.match(out.summary, /payments-oncall@shopnow\.example/);
  assert.match(out.summary, /ALSO LOOP IN: Orders and fulfilment/);
  assert.ok(!out.summary.trim().startsWith('{'), 'summary must not be raw JSON');
  assert.ok(out.summary.split(/\s+/).length < 220, 'should be readable in about 30 seconds');
});
