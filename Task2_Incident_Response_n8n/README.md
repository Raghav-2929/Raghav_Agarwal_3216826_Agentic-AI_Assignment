# Task 2: Smart Incident Response Agent (n8n)

An n8n workflow that answers the front desk's question:

> **"Which team should handle this incident, and what should the front desk do first?"**

A front-desk agent (not an engineer) types what customers report. The workflow masks personal and secret
details, derives severity and urgency, lets an **AI Agent** look up the **Team Directory** (Google Sheets tool)
and decide, **validates** that decision, and returns a short plain-language summary the front desk can act on in
under 30 seconds.

**Demo video:** [Watch the Task 2 demo](https://nagarro-my.sharepoint.com/:v:/p/raghav_agarwal/IQA85jTKUeEVTJjztI1gYPpRAfJ9_J0gSD8Ox3dFB-ErZe0?nav=eyJyZWZlcnJhbEluZm8iOnsicmVmZXJyYWxBcHAiOiJTdHJlYW1XZWJBcHAiLCJyZWZlcnJhbFZpZXciOiJTaGFyZURpYWxvZy1MaW5rIiwicmVmZXJyYWxBcHBQbGF0Zm9ybSI6IldlYiIsInJlZmVycmFsTW9kZSI6InZpZXcifX0%3D&e=aG2z0n) (Nagarro sign-in required). The video file is also in the submission zip: `Raghav_Agarwal_3216826_Task2_n8n_Incident_Agent_Demo.mp4` in the `videos` folder.

**Deliverable to import:** [`workflow/ShopNow_Smart_Incident_Response_Agent.json`](workflow/ShopNow_Smart_Incident_Response_Agent.json) (Azure OpenAI chat model). For a plain OpenAI key use [`workflow/ShopNow_Smart_Incident_Response_Agent_OpenAI.json`](workflow/ShopNow_Smart_Incident_Response_Agent_OpenAI.json).

**Tested live:** imported and run in n8n 2.49.5 with the real agent and `gpt-5.1`. 6/6 incidents were routed correctly, with all checks passing: [verification/LIVE_N8N_RUN_RESULTS.md](verification/LIVE_N8N_RUN_RESULTS.md).

---

## The workflow

```
Manual Trigger
   → Incident Input (front desk)        1. Input collection (Set node: 4 fields)
   → Redact Sensitive Text              2. Guardrail (Code): emails, phones, card numbers, long numbers, tokens masked
   → Enrich Context                     3. Context enrichment (Code): severity_hint + urgency
   → Incident Routing Agent             4. AI Agent (tools agent)
        ├─ Azure OpenAI Chat Model         (language model sub-node: gpt-5.1 deployment)
        └─ team_directory                  (Google Sheets TOOL → tab "Team Directory")
   → Parse Agent Decision                  turns the agent's JSON reply into a safe object (never crashes)
   → Read Team Directory (verification)    reads the sheet directly: source of truth for contacts
   → Validate Decision                  5. Decision validation (Code): team real? action fits severity? tone fits urgency?
   → Format Front-Desk Summary          6. Final output: plain text, not JSON
```

| Assignment step | Node | What it does |
|---|---|---|
| 1. Input collection | **Manual Trigger** → **Incident Input (front desk)** | `error_summary`, `specific_error`, `users_affected`, `minutes_since_start`, written the way a front-desk agent would |
| 2. Redact (guardrail) | **Redact Sensitive Text** (Code) | Masks emails (also "john [at] gmail [dot] com"), phone numbers, Luhn-valid card numbers, other 12+ digit numbers, API keys/JWTs/passwords/long tokens. Keeps error codes like `PAY_GATEWAY_TIMEOUT_504`, dates and small numbers. Passes on **only** masked text plus a count-only report |
| 3. Enrichment | **Enrich Context** (Code) | `severity_hint` (low/medium/high) and `urgency` (new/ongoing/prolonged) with human-readable reasons. Thresholds below |
| 4. Agent + tool | **Incident Routing Agent** + **Azure OpenAI Chat Model** + **team_directory** (Google Sheets tool) | The system message is the agent's job description. The tool description tells the agent when and why to call the tool. The incident details and derived values are passed in the prompt |
| 5. Validation | **Read Team Directory (verification)** → **Validate Decision** (Code) | Simple logic, no second LLM: (a) the team must exist in the sheet, and contact + channel are always taken from the sheet; (b) the first action must fit the severity; (c) the tone must fit the urgency. Failing items are replaced with safe templates and flagged |
| 6. Final output | **Format Front-Desk Summary** (Code) | Severity, team to contact (+ additional team), on-call contact, escalation channel, first action, message to post, what to tell customers, why, and which checks passed |

### Thresholds (decided by me, explained)

| Derived value | Rule | Why |
|---|---|---|
| **urgency = new** | under 15 min since first report | Still being confirmed. Typical on-call acknowledgement target is 15 min |
| **urgency = ongoing** | 15–59 min | Confirmed and still happening, so it needs an owner now |
| **urgency = prolonged** | 60 min or more | A long outage: customer and revenue damage grows every minute |
| **impact high / medium / low** | 100+ / 10–99 / under 10 customers | Simple bands a front desk can estimate. Words are mapped too ("hundreds" ≈ 200, "everyone" ≈ 10,000, "a few" ≈ 3, "some" ≈ 10) |
| impact unknown | treated as **medium** | Don't under-react when we can't tell |
| **severity_hint** | starts at the impact level, then: **security/data exposure → always high**; **money-critical flow** (checkout, payment, site down, 5xx) with 10+ customers → **high**; prolonged + low → **medium** | Trust/legal risk and lost revenue matter more than raw headcount. A long-running issue deserves attention even if small |
| expected **first action** | high: page on-call **and** post now · medium: post in channel now + email on-call · low: email/post, **no paging** | Proportionate response, with no 3 a.m. pages for a broken coupon |
| expected **tone** | new → calm · ongoing → firm · prolonged → urgent (a **high** incident is never calm) | The tone of the message should match how long people have been waiting |
| final severity | the higher of the rule-based hint and the agent's severity | The agent may raise it with a reason, but can never lower it |

---

## Setup (about 15 minutes)

### 1. n8n
Use **n8n Cloud** (free trial at n8n.io) or self-host:

```powershell
npx n8n            # needs Node.js 24+; opens on http://localhost:5678
```

### 2. Google Sheet
1. Create a Google Sheet called **ShopNow Support Data**.
2. Rename the first tab to exactly **Team Directory**.
3. *File → Import → Upload* [`google-sheet/Team_Directory.csv`](google-sheet/Team_Directory.csv) → *Replace current sheet*
   (or paste it). Row 1 must be the headers `team, owns, typical_symptoms_reported, on_call_contact, escalation_channel`.
4. Copy the sheet URL.

### 3. Credentials in n8n
- **Google Sheets OAuth2**: on n8n Cloud, click *Sign in with Google*. Self-hosted needs a Google Cloud OAuth
  client (redirect URL shown in the credential dialog).
- **Azure OpenAI** (used by the main workflow): *Add credential → Azure OpenAI* (shown as *Microsoft Foundry /
  Azure OpenAI* in n8n 2.x) → Endpoint type *Classic* → **API key**, **Resource name** (the part before
  `.openai.azure.com` in your endpoint) and **API version** (e.g. `2025-04-01-preview`).
- **OpenAI** (only if you use the `_OpenAI.json` variant): *Add credential → OpenAI API* → paste the key.

### 4. Import and connect
1. n8n → *Workflows → Import from File* → `workflow/ShopNow_Smart_Incident_Response_Agent.json`
   (or `ShopNow_Smart_Incident_Response_Agent_OpenAI.json` if you have an OpenAI key instead of Azure).
2. Open **team_directory** (the Google Sheets tool under the agent) and **Read Team Directory (verification)**:
   select the Google credential, paste your sheet URL in *Document*, and keep *Sheet* = `Team Directory` (By Name).
3. Open **Azure OpenAI Chat Model**: select the Azure credential and type your **deployment name** (preset to
   `gpt-5.1`, the deployment used for testing). In the OpenAI variant, pick a model instead (default `gpt-4.1-mini`).
4. Click **Execute workflow**. Open **Format Front-Desk Summary** → read the `summary` field.

### 5. Try other incidents
Edit the 4 fields in **Incident Input (front desk)**. Ready-made cases with the expected result are in
[`tests/test_scenarios.md`](tests/test_scenarios.md).

---

## Example output (sample incident built into the workflow)

```
🔴 HIGH SEVERITY · ongoing (25 min) · about 200 customers affected

👉 CONTACT: Payments backend
   On-call:  payments-oncall@shopnow.example
   Channel:  #payments-oncall

✅ DO THIS FIRST
   Page the Payments backend on-call engineer now and post in #payments-oncall.

➕ ALSO LOOP IN: Orders and fulfilment (#orders-fulfilment, orders-oncall@shopnow.example)
   Why: A customer was charged but got no order confirmation.
...
Checks: ✔ Team exists in Team Directory · ✔ Contact details match the sheet · ✔ Agent looked up the Team Directory tool · ✔ Severity · ✔ First action fits severity · ✔ Tone fits urgency
🔒 3 sensitive item(s) masked before the AI agent saw the text.
```

(The exact wording of the action and messages comes from the model, so it changes slightly per run. The team,
contacts and checks are deterministic.)

---

## How the success criteria are met

| Criterion | How |
|---|---|
| Runs end-to-end without errors | **Verified in a real n8n 2.49.5 with the real AI Agent + Azure OpenAI `gpt-5.1`** across 6 incidents ([verification/LIVE_N8N_RUN_RESULTS.md](verification/LIVE_N8N_RUN_RESULTS.md)). For robustness: the agent node has *On Error → Continue*, **Parse Agent Decision** never throws, **Validate Decision** falls back to symptom matching against the sheet if the agent fails, and an empty sheet gives a clear "contact your lead" message |
| Clear recommendation, not a list | Prompt: "Be decisive… one recommendation". Output has ONE team, at most one extra team, and ONE first action |
| Team and contacts come from the sheet | The agent must use the Team Directory tool, **and** Validate Decision re-reads the sheet and always takes contact + channel from the matching row. Invented teams or contacts are replaced and flagged |
| No emails / phones / tokens reach the agent | Redaction runs **before** the agent, and the agent prompt reads only redacted fields. Proven by unit tests, by the offline harness's `guardrail_check`, and in the live run (S6: the pasted JWT and email appear in no node after the input node) |
| Readable in under 30 seconds | Plain text with fixed sections (severity → who → what first), about 150 words |

---

## Files

```
Task2_Incident_Response_n8n/
├─ workflow/ShopNow_Smart_Incident_Response_Agent.json   ← DELIVERABLE: import into n8n (Azure OpenAI chat model)
├─ workflow/ShopNow_Smart_Incident_Response_Agent_OpenAI.json ← same workflow with the OpenAI chat model
├─ verification/LIVE_N8N_RUN_RESULTS.md                  ← evidence: real n8n + real agent, 6 incidents
├─ google-sheet/Team_Directory.csv                       ← paste into the "Team Directory" tab (9 teams)
├─ code-nodes/                                           ← the JavaScript of each Code node (readable + tested)
│   01_redact_sensitive_text.js  02_enrich_context.js  03_parse_agent_decision.js
│   04_validate_decision.js      05_format_front_desk_summary.js
├─ prompts/                                              ← agent system message, user prompt, tool description
├─ build_workflow.js                                     ← rebuilds the workflow JSON from code-nodes/ + prompts/
└─ tests/
    code-nodes.test.js            ← 19 unit tests (node --test tests/)
    test_scenarios.md             ← incidents to try in n8n, with expected results
    offline_harness.workflow.json ← same workflow, LLM + Sheets replaced by fixed data (for local verification)
    offline_mock_agent.js
```

## Verify locally

```powershell
node --test tests/          # 19 unit tests for the Code-node logic
node build_workflow.js      # regenerate the workflow JSON after editing code-nodes/ or prompts/
```

**Offline harness in real n8n** (no LLM or Google needed): it runs every Code node inside n8n's own runtime with
the agent and sheet replaced by fixed data:

```powershell
npx n8n import:workflow --input=tests/offline_harness.workflow.json
npx n8n list:workflow                      # copy the id of "OFFLINE TEST HARNESS"
npx n8n execute --id=<that id>             # prints "Execution was successful" + every node's output
```

> On Node 26 without Visual Studio, `npm install n8n` fails while compiling the optional Kafka driver. Install
> with `npm install n8n --ignore-scripts`, then `npm rebuild sqlite3`.
