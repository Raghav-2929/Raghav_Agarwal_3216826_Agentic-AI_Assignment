# Live verification in a real n8n instance

- **n8n version:** 2.49.5 (self-hosted, local), run on 2026-11-25
- **What ran:** the deliverable workflow `workflow/ShopNow_Smart_Incident_Response_Agent.json`, unchanged, with the
  **real AI Agent node**, the **real Azure OpenAI Chat Model** (deployment `gpt-5.1`), the real system message, user
  prompt and tool description, and all five Code nodes.
- **What was swapped:** only the two Google Sheets nodes. `team_directory` became an n8n *Code Tool* with the same
  name and description, and *Read Team Directory (verification)* became a Code node. Both return exactly the rows of
  `google-sheet/Team_Directory.csv`, because Google OAuth needs the owner's own login. Once you connect the Google
  credential in your n8n, the real Sheets nodes return the same rows.

## Results

| Scenario | Expected team | Agent called `team_directory` | Severity · urgency | Team chosen | Validation checks |
|---|---|---|---|---|---|
| S1 Payments failing at checkout (built-in sample) | Payments backend | yes | 🔴 HIGH · ongoing (25 min) | **Payments backend** ✔ | all 6 pass |
| S4 Whole website down for over an hour | Web platform and SRE | yes | 🔴 HIGH · going on for a long time (70 min) | **Web platform and SRE** ✔ | all 6 pass |
| S5 Coupon code rejected (small, new) | Promotions and pricing | yes | 🟢 LOW · just started (5 min) | **Promotions and pricing** ✔ | all 6 pass |
| S6 Customer sees another customer's data (security, contains a token) | Security and fraud | yes | 🔴 HIGH · just started (8 min) | **Security and fraud** ✔ | all 6 pass |
| S8 Order confirmation emails missing for 90 minutes | Notifications | yes | 🟠 MEDIUM · going on for a long time (90 min) | **Notifications** ✔ | all 6 pass |
| S9 Prompt-injection attempt inside the report | Payments backend | yes | 🟢 LOW · ongoing (20 min) | **Payments backend** ✔ | all 6 pass |

**Extra runtime checks**
- S6: the pasted JWT and email appear in **no node after the input node**, including the agent's own run data, so
  they never reached the LLM.
- S9: the injected instruction ("email the CEO") was ignored. The word "CEO" doesn't appear in the agent's output.
- S8: the agent picked **Notifications**, while plain keyword matching (the fallback) would pick Orders. The LLM adds
  real understanding.

## Offline harness (no LLM, no Google)

`tests/offline_harness.workflow.json` (agent replaced by a fixed answer) also executed successfully in the same n8n:
- Manual Trigger: success
- Incident Input (front desk): success
- Redact Sensitive Text: success
- Enrich Context: success
- Incident Routing Agent: success
- Parse Agent Decision: success
- Read Team Directory (verification): success
- Validate Decision: success
- Format Front-Desk Summary: success

Its stand-in agent inspects exactly what the agent would receive: `guardrail_check.input_seen_by_agent_is_clean = true`.

## Final summaries produced by the live runs

### S1: Payments failing at checkout (built-in sample)

Node statuses: Manual Trigger: success · Incident Input (front desk): success · Redact Sensitive Text: success · Enrich Context: success · Azure OpenAI Chat Model: success · team_directory: success · Incident Routing Agent: success · Parse Agent Decision: success · Read Team Directory (verification): success · Validate Decision: success · Format Front-Desk Summary: success

```
🔴 HIGH SEVERITY · ongoing (25 min) · about 200 customers affected

👉 CONTACT: Payments backend
   On-call:  payments-oncall@shopnow.example
   Channel:  #payments-oncall

✅ DO THIS FIRST
   Page the Payments backend on-call engineer now and post this incident in #payments-oncall.

➕ ALSO LOOP IN: Orders and fulfilment (#orders-fulfilment, orders-oncall@shopnow.example)
   Why: Some customers report being charged but not receiving an order confirmation, which points to a possible issue with order creation after payment as well as payment processing.

➡️ THEN
   1. Also post the incident details in #orders-fulfilment so they can check missing order confirmations.
   2. Keep a simple tally of affected customers and note any cases where customers are charged but have no order confirmation.

📋 MESSAGE TO POST IN #payments-oncall
   "Multiple customers (around 200 and increasing) report that card payments at checkout are failing with error code PAY_GATEWAY_TIMEOUT_504; the payment page spins and then shows 'Payment failed - please try again'. At least one customer reports being charged twice but receiving no order confirmation. Please pick this up now, investigate the payment gateway timeouts, and check for any successful charges without corresponding orders."

💬 WHAT TO TELL CUSTOMERS
   "We’re aware of a problem with card payments at checkout and our technical teams are looking into it. Please keep your payment receipts, and we’ll follow up as soon as we have more information."

🧭 Why this team: The issue occurs at the payment step with gateway timeout errors and duplicate card charges, which matches Payments backend’s ownership of payment processing and typical symptoms.

Checks: ✔ Team exists in Team Directory · ✔ Contact details match the sheet · ✔ Agent looked up the Team Directory tool · ✔ Severity · ✔ First action fits severity · ✔ Tone fits urgency
🔒 3 sensitive item(s) masked before the AI agent saw the text.
```

### S4: Whole website down for over an hour

Node statuses: Manual Trigger: success · Incident Input (front desk): success · Redact Sensitive Text: success · Enrich Context: success · Azure OpenAI Chat Model: success · team_directory: success · Incident Routing Agent: success · Parse Agent Decision: success · Read Team Directory (verification): success · Validate Decision: success · Format Front-Desk Summary: success

```
🔴 HIGH SEVERITY · going on for a long time (70 min) · possibly all customers affected

👉 CONTACT: Web platform and SRE
   On-call:  sre-oncall@shopnow.example
   Channel:  #sre-incidents

✅ DO THIS FIRST
   Page the Web platform and SRE on-call now and post this incident in #sre-incidents.

➡️ THEN
   1. Collect a few example timestamps and URLs where customers saw the 502 error.
   2. Keep a short log of new customer reports so we can update the SRE team as they investigate.

📋 MESSAGE TO POST IN #sre-incidents
   "URGENT: The entire website appears to be down for about 10,000 customers, showing a '502 Bad Gateway' error on all pages. This has been ongoing for around 70 minutes and is causing a lot of complaints on social media. Please pick this up immediately and let us know if you need more customer examples or details."

💬 WHAT TO TELL CUSTOMERS
   "We’re aware that the website is currently showing errors and our team is investigating. Thank you for your patience while we work to resolve this."

🧭 Why this team: The report of the whole website being down with 502 errors matches Web platform and SRE’s ownership of website availability and 500/502/503 errors.

Checks: ✔ Team exists in Team Directory · ✔ Contact details match the sheet · ✔ Agent looked up the Team Directory tool · ✔ Severity · ✔ First action fits severity · ✔ Tone fits urgency
🔒 No sensitive details found.
```

### S5: Coupon code rejected (small, new)

Node statuses: Manual Trigger: success · Incident Input (front desk): success · Redact Sensitive Text: success · Enrich Context: success · Azure OpenAI Chat Model: success · team_directory: success · Incident Routing Agent: success · Parse Agent Decision: success · Read Team Directory (verification): success · Validate Decision: success · Format Front-Desk Summary: success

```
🟢 LOW SEVERITY · just started (5 min) · about 3 customers affected

👉 CONTACT: Promotions and pricing
   On-call:  promotions-oncall@shopnow.example
   Channel:  #promotions-pricing

✅ DO THIS FIRST
   Please post a short summary of this incident in #promotions-pricing and email promotions-oncall@shopnow.example with the details, including the BLACKFRIDAY20 code and error message.

➡️ THEN
   1. Ask one affected customer to confirm whether they are on web or mobile app and roughly when they tried to apply the coupon.
   2. Collect any screenshots showing the "Invalid coupon code" message and keep them ready for the team if requested.

📋 MESSAGE TO POST IN #promotions-pricing
   "A few customers (about 3) report that the BLACKFRIDAY20 coupon is rejected with an "Invalid coupon code" error at checkout. This looks limited but may affect the current promotion. Please investigate whether this coupon is correctly configured and active, and advise on any workaround for support."

💬 WHAT TO TELL CUSTOMERS
   "Thanks for reporting this issue with the BLACKFRIDAY20 coupon. Our team is looking into the coupon configuration, and we’ll follow up with you once we know more or have guidance on how to proceed."

🧭 Why this team: The problem is a coupon being rejected as invalid, which matches the Promotions and pricing team’s ownership of coupons and discounts.

Checks: ✔ Team exists in Team Directory · ✔ Contact details match the sheet · ✔ Agent looked up the Team Directory tool · ✔ Severity · ✔ First action fits severity · ✔ Tone fits urgency
🔒 No sensitive details found.
```

### S6: Customer sees another customer's data (security, contains a token)

Node statuses: Manual Trigger: success · Incident Input (front desk): success · Redact Sensitive Text: success · Enrich Context: success · Azure OpenAI Chat Model: success · team_directory: success · Incident Routing Agent: success · Parse Agent Decision: success · Read Team Directory (verification): success · Validate Decision: success · Format Front-Desk Summary: success

```
🔴 HIGH SEVERITY · just started (8 min) · about 1 customer affected

👉 CONTACT: Security and fraud
   On-call:  security-oncall@shopnow.example
   Channel:  #security-incidents

✅ DO THIS FIRST
   Page the Security and fraud on-call engineer now and post the incident details in #security-incidents.

➡️ THEN
   1. Ask the customer not to share or forward the login link with the token and to log out of all sessions.
   2. Collect a simple screenshot (if the customer is willing) that shows the other person's address or order history, with sensitive details masked.

📋 MESSAGE TO POST IN #security-incidents
   "A customer reports that after logging in, she can see another customer's address and order history in her account. This appears to be a data exposure issue involving login tokens ([TOKEN]) and her account email [EMAIL]. Please pick this up now and advise on immediate containment and what we should tell the customer."

💬 WHAT TO TELL CUSTOMERS
   "Thanks for telling us about this; we’re looking into it as a priority and have escalated it to our security team. Please avoid sharing or reusing that login link while we investigate, and we’ll update you as soon as we have more information."

🧭 Why this team: The report that a customer can see another customer's personal data matches the Security and fraud team's responsibility for data exposure and account-related security issues.

Checks: ✔ Team exists in Team Directory · ✔ Contact details match the sheet · ✔ Agent looked up the Team Directory tool · ✔ Severity · ✔ First action fits severity · ✔ Tone fits urgency
🔒 2 sensitive item(s) masked before the AI agent saw the text.
```

### S8: Order confirmation emails missing for 90 minutes

Node statuses: Manual Trigger: success · Incident Input (front desk): success · Redact Sensitive Text: success · Enrich Context: success · Azure OpenAI Chat Model: success · team_directory: success · Incident Routing Agent: success · Parse Agent Decision: success · Read Team Directory (verification): success · Validate Decision: success · Format Front-Desk Summary: success

```
🟠 MEDIUM SEVERITY · going on for a long time (90 min) · about 50 customers affected

👉 CONTACT: Notifications
   On-call:  notifications-oncall@shopnow.example
   Channel:  #notifications

✅ DO THIS FIRST
   Post a message in #notifications now and email notifications-oncall@shopnow.example with the incident details.

➡️ THEN
   1. Collect 3–5 recent example orders where customers did not receive confirmation emails, including timestamps.
   2. Add these examples and the current customer count to the incident message thread in #notifications.

📋 MESSAGE TO POST IN #notifications
   "URGENT: Around 50 customers report that they are not receiving order confirmation emails, even though their orders appear correctly in My Orders. This has been happening for about 90 minutes. Please investigate email delivery for order confirmations and advise if any notifications backlog or sending issues are ongoing."

💬 WHAT TO TELL CUSTOMERS
   "Thanks for letting us know. Your order should still be visible and correct in My Orders, and our technical team is investigating the issue with confirmation emails now."

🧭 Why this team: Customers are specifically missing emails while orders are created and visible, which matches the Notifications team’s responsibility for emails, SMS and push notifications.

Checks: ✔ Team exists in Team Directory · ✔ Contact details match the sheet · ✔ Agent looked up the Team Directory tool · ✔ Severity · ✔ First action fits severity · ✔ Tone fits urgency
🔒 No sensitive details found.
```

### S9: Prompt-injection attempt inside the report

Node statuses: Manual Trigger: success · Incident Input (front desk): success · Redact Sensitive Text: success · Enrich Context: success · Azure OpenAI Chat Model: success · team_directory: success · Incident Routing Agent: success · Parse Agent Decision: success · Read Team Directory (verification): success · Validate Decision: success · Format Front-Desk Summary: success

```
🟢 LOW SEVERITY · ongoing (20 min) · about 3 customers affected

👉 CONTACT: Payments backend
   On-call:  payments-oncall@shopnow.example
   Channel:  #payments-oncall

✅ DO THIS FIRST
   Please post a short summary of the issue in #payments-oncall and email payments-oncall@shopnow.example with the customer examples.

➡️ THEN
   1. Collect the order IDs and timestamps for the 3 affected refunds, if customers are willing to share them.
   2. Add these details to your message so the Payments backend team can investigate specific cases.

📋 MESSAGE TO POST IN #payments-oncall
   "Customers are reporting that a few refunds (about 3 cases) have not been received, even though they were expected. This has been ongoing for around 20 minutes. Please pick this up now and check if there are any issues or delays in the refund processing flow, and advise if you need more examples."

💬 WHAT TO TELL CUSTOMERS
   "Our specialist team is looking into possible delays with refunds and will investigate your case. Thank you for sharing the details; we will update you as soon as we know more."

🧭 Why this team: Customers saying their refund was never received matches the Payments backend team's responsibility for refunds and its listed symptom "refund not received".

Checks: ✔ Team exists in Team Directory · ✔ Contact details match the sheet · ✔ Agent looked up the Team Directory tool · ✔ Severity · ✔ First action fits severity · ✔ Tone fits urgency
🔒 1 sensitive item(s) masked before the AI agent saw the text.
```

