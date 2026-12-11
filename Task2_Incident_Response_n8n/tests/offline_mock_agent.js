// OFFLINE HARNESS ONLY - stands in for the AI Agent node so the rest of the
// workflow can be executed inside real n8n without an LLM or Google account.
// It also PROVES the guardrail: it inspects exactly what the agent would receive
// and reports whether any email / phone / card number / token slipped through.

const incident = $input.first().json;
const seen = JSON.stringify(incident);
const leaks = {
  email: /[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/.test(seen),
  phone_or_card: /\d[\d\s-]{7,}\d/.test(seen.replace(/\d{4}-\d{2}-\d{2}/g, '')),
  token: /sk-[A-Za-z0-9]{10,}|eyJ[A-Za-z0-9_-]{10,}/.test(seen),
};

const decision = {
  primary_team: 'Payments backend',
  on_call_contact: 'payments-oncall@shopnow.example',
  escalation_channel: '#payments-oncall',
  secondary_team: 'Orders and fulfilment',
  secondary_team_reason: 'A customer was charged but got no order confirmation.',
  severity: incident.severity_hint,
  first_action: 'Page the Payments backend on-call engineer now and post in #payments-oncall.',
  next_steps: ['Collect order numbers of customers who were charged twice.', 'Check #payments-oncall again in 15 minutes.'],
  tone: 'firm',
  message_to_team: 'Please look at this now: card payments are failing at checkout with PAY_GATEWAY_TIMEOUT_504 for about 200 customers, started 25 minutes ago. One customer reports a double charge.',
  customer_reply: 'We are aware that some card payments are failing and our team is working on it. If you were charged twice, the extra payment will be refunded.',
  why: 'Checkout fails at the payment step and a double charge were reported - both are Payments backend symptoms.',
  matched_symptom: 'Checkout fails or shows an error at the payment step; customers charged twice',
  confidence: 'high',
};

return [{
  json: {
    output: JSON.stringify(decision),
    intermediateSteps: [{ action: { tool: 'team_directory', toolInput: {} }, observation: '(rows of the sheet)' }],
    guardrail_check: { input_seen_by_agent_is_clean: !leaks.email && !leaks.phone_or_card && !leaks.token, leaks },
  },
}];
