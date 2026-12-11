// Runs the deterministic part of the workflow (redact -> enrich -> rule-based routing)
// for every incident in tests/scenarios.json and writes tests/test_scenarios.md.
//
//   node tests/simulate_scenarios.js
//
// No LLM is involved: "rule-based team" is the keyword-matching fallback, shown here
// only to sanity-check that each scenario clearly belongs to one team.

const fs = require('node:fs');
const path = require('node:path');
const { redactIncident } = require('../code-nodes/01_redact_sensitive_text.js');
const { enrich } = require('../code-nodes/02_enrich_context.js');
const { ruleBasedRoute, expectedTone, cleanRows } = require('../code-nodes/04_validate_decision.js');

function readCsvRows(file) {
  const [header, ...lines] = fs.readFileSync(file, 'utf8').trim().split(/\r?\n/);
  const cols = header.split(',');
  return lines.map((line) => {
    const cells = line.match(/("([^"]|"")*"|[^,]*)(,|$)/g).map((c) => c.replace(/,$/, '').replace(/^"|"$/g, '').replace(/""/g, '"'));
    return Object.fromEntries(cols.map((c, i) => [c, cells[i]]));
  });
}

const rows = cleanRows(readCsvRows(path.join(__dirname, '..', 'google-sheet', 'Team_Directory.csv')));
const scenarios = JSON.parse(fs.readFileSync(path.join(__dirname, 'scenarios.json'), 'utf8'));

const out = [
  '# Test scenarios for the n8n workflow',
  '',
  'Paste the four input values into **Incident Input (front desk)**, click **Execute workflow** and compare with the',
  'expected result. Severity, urgency and masking are computed by the same code as the workflow',
  '(`node tests/simulate_scenarios.js` regenerates this file), so they must match exactly. The team is the expected',
  'routing; the agent\'s wording will differ from run to run.',
  '',
  '"Rule-based check" shows what simple keyword matching (the workflow\'s fallback when the AI is unavailable) would',
  'pick. Where it disagrees (S8: "order confirmation **emails** missing" looks like an *orders* problem to keywords,',
  'but the owner is *Notifications*), you can see why an LLM agent that understands the meaning is worth having.',
  '',
  '| # | Incident | Masked before AI | severity_hint | urgency | Expected tone | Expected team | Rule-based check |',
  '|---|---|---|---|---|---|---|---|',
];
const details = [];
let mismatches = 0;

for (const s of scenarios) {
  const redacted = redactIncident(s);
  const enriched = enrich(redacted);
  const route = ruleBasedRoute(rows, `${redacted.error_summary} ${redacted.specific_error}`);
  const agrees = route.row.team === s.expected_team;
  if (!agrees) mismatches += 1;
  const masked = redacted.redaction_report.total
    ? Object.entries(redacted.redaction_report).filter(([k, v]) => k !== 'total' && v).map(([k, v]) => `${v} ${k}`).join(', ')
    : 'nothing';
  out.push(`| ${s.id} | ${s.title} | ${masked} | **${enriched.severity_hint}** | **${enriched.urgency}** | `
    + `${expectedTone(enriched.urgency, enriched.severity_hint)} | **${s.expected_team}**`
    + `${s.expected_additional_team && s.expected_additional_team !== 'none' ? ` (+ ${s.expected_additional_team})` : ''} | `
    + `${agrees ? 'agrees' : `keywords suggest ${route.row.team}`} |`);
  details.push(
    `### ${s.id}: ${s.title}`,
    '',
    '| Field | Value to paste |',
    '|---|---|',
    `| error_summary | ${s.error_summary} |`,
    `| specific_error | ${s.specific_error || '(leave empty)'} |`,
    `| users_affected | ${s.users_affected} |`,
    `| minutes_since_start | ${s.minutes_since_start} |`,
    '',
    `**What the agent receives (after redaction):** ${redacted.error_summary}${redacted.specific_error ? ` / ${redacted.specific_error}` : ''}`,
    '',
    `**Why ${enriched.severity_hint.toUpperCase()}:** ${enriched.severity_reasons.join('; ')}. **Urgency:** ${enriched.urgency_reason}.`,
    '',
  );
}

out.push('', '## Copy-paste values', '', ...details);
fs.writeFileSync(path.join(__dirname, 'test_scenarios.md'), `${out.join('\n')}\n`, 'utf8');
console.log(out.slice(7, 9 + scenarios.length).join('\n'));
console.log(`\n${scenarios.length - mismatches}/${scenarios.length} scenarios: rule-based keyword match agrees with the expected team.`);
