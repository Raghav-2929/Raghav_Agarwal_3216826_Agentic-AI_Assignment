# NAGP Agentic-AI Assignment: Band 2–3.1

**Raghav Agarwal · 3216826**

**GitHub repository:** https://github.com/Raghav-2929/Raghav_Agarwal_3216826_Agentic-AI_Assignment

| Task | Folder | What it is |
|---|---|---|
| **Task 1: Hostel Concierge Agent** (single agent) | [`Task1_Hostel_Concierge_Agent/`](Task1_Hostel_Concierge_Agent/README.md) | Python agent with its own tool-calling loop. Two tools served by an **MCP server**, **human approval enforced in code**, a **step limit**, **short-term memory**, and the extra-credit **agent context** (guest id + room from the app, which the model can't override) |
| **Task 2: Smart Incident Response Agent** (n8n) | [`Task2_Incident_Response_n8n/`](Task2_Incident_Response_n8n/README.md) | n8n workflow: Manual Trigger → redaction guardrail → context enrichment → **AI Agent + Google Sheets Team Directory tool** → validation → plain-language summary for the front desk |

## Deliverables checklist

### Task 1
| Deliverable | Where |
|---|---|
| Working code + README | `Task1_Hostel_Concierge_Agent/` ([README](Task1_Hostel_Concierge_Agent/README.md)) |
| Mock data file | `Task1_Hostel_Concierge_Agent/data/bookings.json` (6 guests; one checked out, one not yet arrived) |
| Output for the reference prompts R1–R4 | `Task1_Hostel_Concierge_Agent/outputs/reference_runs/<provider>/REFERENCE_PROMPTS_REPORT.md` + one trace per scenario |
| Short design note | [`Task1_Hostel_Concierge_Agent/DESIGN_NOTE.md`](Task1_Hostel_Concierge_Agent/DESIGN_NOTE.md) |
| Demo video (2–3 min: R1, R2 with approval, step limit) | [Watch the Task 1 demo video](https://nagarro-my.sharepoint.com/:v:/p/raghav_agarwal/IQC915q97l4sTbOV5x4gYVraAcwkAz1zrPfTsg0YYs9Hj2Y?e=mP89wW&nav=eyJyZWZlcnJhbEluZm8iOnsicmVmZXJyYWxBcHAiOiJTdHJlYW1XZWJBcHAiLCJyZWZlcnJhbFZpZXciOiJTaGFyZURpYWxvZy1MaW5rIiwicmVmZXJyYWxBcHBQbGF0Zm9ybSI6IldlYiIsInJlZmVycmFsTW9kZSI6InZpZXcifX0%3D) (Nagarro sign-in required). Video file: `videos/Raghav_Agarwal_3216826_Task1_Hostel_Agent_Demo.mp4` in the submission zip |
| Extra credit (agent context + blocked R3) | `hostel_agent/context.py` + the `get_my_booking` access check. Shown in R3 and in scenario `06_identity_override_attempt` |

### Task 2
| Deliverable | Where |
|---|---|
| JSON export of the workflow | [`Task2_Incident_Response_n8n/workflow/ShopNow_Smart_Incident_Response_Agent.json`](Task2_Incident_Response_n8n/workflow/ShopNow_Smart_Incident_Response_Agent.json) (Azure OpenAI chat model), plus an identical `..._OpenAI.json` variant for plain OpenAI keys |
| Team Directory sheet data | `Task2_Incident_Response_n8n/google-sheet/Team_Directory.csv` |
| Short demo video | [Watch the Task 2 demo video](https://nagarro-my.sharepoint.com/:v:/p/raghav_agarwal/IQA85jTKUeEVTJjztI1gYPpRAfJ9_J0gSD8Ox3dFB-ErZe0?nav=eyJyZWZlcnJhbEluZm8iOnsicmVmZXJyYWxBcHAiOiJTdHJlYW1XZWJBcHAiLCJyZWZlcnJhbFZpZXciOiJTaGFyZURpYWxvZy1MaW5rIiwicmVmZXJyYWxBcHBQbGF0Zm9ybSI6IldlYiIsInJlZmVycmFsTW9kZSI6InZpZXcifX0%3D&e=aG2z0n) (Nagarro sign-in required). Video file: `videos/Raghav_Agarwal_3216826_Task2_n8n_Incident_Agent_Demo.mp4` in the submission zip |

## Quality evidence
- **Task 1:** reference prompts run with a **real LLM (Azure OpenAI `gpt-5.1`): 12/12 automatic checks pass**
  (R1–R4, memory, reject, ask-when-unclear, refusals, not-found, identity override, step limit). See
  `Task1_Hostel_Concierge_Agent/outputs/reference_runs/azure/`. Plus **43 automated tests** (`python -m pytest`)
  against the real MCP server.
- **Task 2:** the deliverable workflow was **imported and executed in a real n8n 2.49.5** with the real AI Agent node
  and Azure OpenAI `gpt-5.1`. Six incidents were routed to the right team, every run called the Team Directory tool,
  all validation checks passed, and pasted secrets never reached the agent
  (`Task2_Incident_Response_n8n/verification/LIVE_N8N_RUN_RESULTS.md`). There are also **19 unit tests** for every
  Code node (`node --test tests/`) and 9 ready-to-paste test incidents (`tests/test_scenarios.md`).
