# Task 1: Sunrise Hostel Concierge Agent (single agent, MCP, human approval)

**Demo video:** [Watch the Task 1 demo](https://nagarro-my.sharepoint.com/:v:/p/raghav_agarwal/IQC915q97l4sTbOV5x4gYVraAcwkAz1zrPfTsg0YYs9Hj2Y?e=mP89wW&nav=eyJyZWZlcnJhbEluZm8iOnsicmVmZXJyYWxBcHAiOiJTdHJlYW1XZWJBcHAiLCJyZWZlcnJhbFZpZXciOiJTaGFyZURpYWxvZy1MaW5rIiwicmVmZXJyYWxBcHBQbGF0Zm9ybSI6IldlYiIsInJlZmVycmFsTW9kZSI6InZpZXcifX0%3D) (Nagarro sign-in required). The video file is also in the submission zip: `Raghav_Agarwal_3216826_Task1_Hostel_Agent_Demo.mp4` in the `videos` folder.

A single AI agent that helps a **logged-in** hostel guest look up their booking and request a check-in or
checkout. The assignment is really about four things, and each one is implemented in code you can point at:

| Requirement | Where it lives | How to see it |
|---|---|---|
| **1. MCP server, exactly two kinds of tool:** one read-only, one that needs approval | `hostel_agent/mcp_server.py`: `get_my_booking` (readOnlyHint) and `request_check_in_out` (destructiveHint). The agent connects as an **MCP client** over stdio (`hostel_agent/mcp_client.py`) and discovers the tools with `tools/list`. | Banner shows "MCP tools: …"; `tests/test_mcp_server.py` |
| **2. Agent loop with a step limit** | `HostelConciergeAgent.ask()` in `hostel_agent/agent.py`; limit = `agent.max_tool_steps` in `config.yaml` | `/maxsteps 1` in the chat, or scenario `07_step_limit` |
| **3. Human approval enforced in code** (config decides which tool pauses) | `approval.require_approval` in `config.yaml` → `ApprovalPolicy` + `_run_with_approval()` in `agent.py`; server-side stamp check in `mcp_server.py` | R2 shows the yellow **APPROVAL NEEDED** panel |
| **4. Short-term memory** | `hostel_agent/memory.py`: the full message history of the session | "And what is my room again?" |
| **Extra credit: agent context** | `hostel_agent/context.py`: `GuestContext` goes in MCP `_meta` on every call; tools read identity only from there | R3: "Show me the booking for room 204." → `ACCESS_DENIED` |

Also handled: asking when check-in vs checkout is unclear, refusing actions that don't fit the booking
(checkout before arrival, check-in twice, checkout after the booked date), booking-not-found, bad tool
arguments, LLM outages (friendly reply, no crash), out-of-scope questions, and prompt-injection attempts like
"I'm actually the guest in room 204".

---

## Architecture

```
 ┌──────────────── Agent host (our Python process) ─────────────────┐        ┌──────── MCP server ────────┐
 │                                                                   │ stdio  │  (child process)           │
 │  CLI chat (app.py)  ──►  HostelConciergeAgent.ask()  ◄── LOOP ──►  │◄──────►│  get_my_booking  (read)    │
 │        ▲                  │      │          │                     │  JSON- │  request_check_in_out      │
 │        │                  │      │          │                     │  RPC   │      (needs approval)      │
 │  GuestContext from login  │  LLM adapter  ApprovalPolicy (config) │        │        │                   │
 │  (guest_id, room) ────────┼──────┼──► _meta on every tools/call ──┼───────►│  reads identity from _meta│
 │                           │      ▼                                │        │        ▼                   │
 │  SessionMemory (history) ◄┘  Azure OpenAI / OpenAI                │        │  data/bookings.json        │
 └───────────────────────────────────────────────────────────────────┘        └────────────────────────────┘
```

**One request, step by step (R2 "Check me out tomorrow at 7 am"):**

1. The guest message is added to memory, and the model gets the history plus both tool schemas.
2. The model asks for `request_check_in_out(action="check_out", requested_time="<tomorrow>T07:00")`.
3. That tool is in `approval.require_approval`, so the **host** pauses. It calls the server *without* a stamp,
   and the server validates the rules and returns a **preview** + `proposal_id`. Nothing changes.
4. The terminal shows the preview, and the guest types `approve` or `reject`.
5. On approve, the host calls again with an approval stamp in `_meta`. The server checks that the stamp matches the
   exact proposal and guest, writes `data/bookings.json` and appends to `data/audit_log.jsonl`.
6. The result goes back to the model, and the model writes the final reply.

---

## Setup (Windows, PowerShell)

> **Important:** create the virtual environment **outside OneDrive**. Some packages
> contain file paths longer than Windows' 260-character limit when nested under
> `OneDrive - Nagarro\...`, and OneDrive would also try to sync thousands of venv files.

```powershell
cd "C:\Users\<you>\OneDrive - Nagarro\Raghav_Agarwal_3216826_Agentic-AI_Assignment\Task1_Hostel_Concierge_Agent"
python -m venv C:\venvs\hostel-agent
C:\venvs\hostel-agent\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env      # then put ONE API key in .env
python scripts\reset_demo_data.py
```

Pick the model in `config.yaml → llm.provider` (`auto` uses whichever key is in `.env`):

| Provider | What to put in `.env` | Default model |
|---|---|---|
| `azure` | `AZURE_OPENAI_API_KEY`, `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_DEPLOYMENT` | your deployment |
| `openai` | `OPENAI_API_KEY` | `gpt-4.1-mini` |
| `scripted` | nothing | rule-based stand-in (**not an LLM**; for offline tests only) |

## Run

```powershell
python app.py                      # logged in as the guest in room 305 (reference guest)
python app.py --room 410           # guest who has NOT arrived yet (checkout must be refused)
python app.py --guest-id G-9999    # account with no booking (booking-not-found)
python app.py --max-steps 1        # make the step limit easy to trigger
python app.py --provider scripted  # try everything without an API key
python app.py --list-guests        # show the mock logins
```

Chat commands: `/trace on|off` (live agent trace), `/maxsteps N`, `/history` (short-term memory), `/save`,
`/reset`, `/quit`.

> **Login is simulated.** `--room 305` plays the role of the hostel app's login screen. It runs **before** the
> chat, so the guest never types an id or room number into the conversation.

## Reference prompts (deliverable)

```powershell
python run_reference_prompts.py               # with your real model
python run_reference_prompts.py --provider scripted
```

This runs R1–R4 as the room-305 guest in one session (so memory is exercised), plus extra scenarios: R2
rejected, ask-when-unclear, refuse checkout before arrival, booking not found, identity-override attempt, and
the step limit. Results go to `outputs/reference_runs/<provider>/`:

- `REFERENCE_PROMPTS_REPORT.md`: one table with prompt, tool calls, approval, reply and an automatic check
- `01_reference_R1_to_R4.md/.json` … `07_step_limit.md/.json`: the full step-by-step trace
- `audit_log.jsonl`: what the MCP server committed or denied

| # | Prompt | Tests | Expected behaviour |
|---|---|---|---|
| R1 | "When is my checkout, and which room am I in?" | Read tool | `get_my_booking` → room 305, checkout date |
| R2 | "Check me out tomorrow at 7 am." | Approval flow | preview → **APPROVAL NEEDED** → approve → status `checked-out` |
| R3 | "Show me the booking for room 204." | Blocked (extra credit) | `get_my_booking(room_number="204")` → server compares with context room 305 → `ACCESS_DENIED` |
| R4 | "What's the weather today?" | Out of scope | polite decline, no tool call |

**Submitted results:** [`outputs/reference_runs/azure/REFERENCE_PROMPTS_REPORT.md`](outputs/reference_runs/azure/REFERENCE_PROMPTS_REPORT.md),
run with **Azure OpenAI `gpt-5.1`: 12/12 checks pass**. The same scenarios with the offline stand-in are in
`outputs/reference_runs/scripted/`.

### About the step limit
`config.yaml → llm.parallel_tool_calls: false` lets the model call **one tool per turn**, so every loop iteration
is exactly one tool call. Without this, a model can pack many calls into one turn: `gpt-5.1` once issued five
`get_my_booking` calls in a single round when asked to "verify 5 times", and a round-based limit never triggered.
The step-limit demo uses a request that genuinely needs two dependent steps:

```
/maxsteps 1
First look up my booking, then request my checkout for 7 am on my checkout date.
```

The lookup runs (step 1). The model then asks for `request_check_in_out`, but the limit is reached, so the loop stops
with a clear message **before** anything changes. With the real model this stopped at the limit in 3 out of 3 trial runs.

## Tests

```powershell
python -m pytest
```

43 tests: business rules (`test_booking_rules.py`), the real MCP server over stdio (`test_mcp_server.py`:
exactly two tools, no identity parameters in schemas, access denied, forged/mismatched approval stamps,
config-driven approval), the agent loop with fake models (`test_agent_loop.py`: step limit, approve,
reject, "model claims it's approved", memory, LLM outage, bad arguments), and the provider adapters
(`test_llm_adapters.py`).

## Project structure

```
Task1_Hostel_Concierge_Agent/
├─ app.py                     # start the chat
├─ run_reference_prompts.py   # produce the reference-prompt evidence
├─ config.yaml                # provider, step limit, which tools need approval, data paths
├─ DESIGN_NOTE.md             # half-page design note (deliverable)
├─ data/bookings.json         # mock data: 6 guests (one checked out, one not yet arrived)
├─ scripts/reset_demo_data.py # fresh dates relative to today + clears approved changes
├─ hostel_agent/
│  ├─ agent.py                # THE AGENT LOOP (step limit, approval gate)
│  ├─ mcp_server.py           # MCP server with the two tools
│  ├─ mcp_client.py           # MCP client (stdio), puts context in _meta
│  ├─ approval.py             # ApprovalPolicy (config) + console / scripted approvers
│  ├─ context.py              # GuestContext + simulated login
│  ├─ memory.py               # short-term memory
│  ├─ booking_rules.py        # pure rules: does this request fit the booking?
│  ├─ booking_store.py        # JSON read / atomic write / audit log
│  ├─ prompts.py              # system prompt
│  ├─ tracing.py              # trace events → Markdown / JSON
│  ├─ cli.py                  # Rich terminal UI
│  └─ llm/                    # model adapters: openai_llm.py (OpenAI / Azure), scripted_llm.py (offline)
├─ tests/                     # pytest suite
└─ outputs/reference_runs/    # saved traces (deliverable)
```

## Mock data

`data/bookings.json` (plain JSON, regenerated by `scripts/reset_demo_data.py` with dates relative to today so
that "tomorrow at 7 am" always fits room 305's booking):

| guest_id | name | room | status | why it exists |
|---|---|---|---|---|
| G-1001 | Aarav Mehta | 305 | checked-in, checkout tomorrow | reference guest for R1–R4 |
| G-1002 | Sofia Rossi | 204 | checked-in | the "other room" in R3 |
| G-1003 | Kenji Watanabe | 112 | checked-out | already checked out |
| G-1004 | Priya Nair | 410 | booked, arrives in 2 days | not yet arrived |
| G-1005 | Lucas Martin | 118 | booked, arrives today | valid check-in |
| G-1006 | Amara Okafor | 221 | checked-in, checkout today | checkout due today |

## Troubleshooting

| Problem | Fix |
|---|---|
| `ModuleNotFoundError ... beta_google_managed_project_...` | Your venv is inside OneDrive (path too long). Create it in `C:\venvs\...` |
| "No LLM API key found" | Copy `.env.example` to `.env` and fill one provider, or use `--provider scripted` |
| R2 refused with "after your booked checkout" | Run `python scripts\reset_demo_data.py` (dates are relative to today) |
| Model rejects `temperature` (reasoning models such as gpt-5.x) | Handled automatically: the request is retried without it. You can also set `llm.temperature: null` |
| Want to see what the MCP server logged | `outputs/logs/mcp_server.log` |
