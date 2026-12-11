// Builds the n8n workflow JSON from the tested source files.
//
//   node build_workflow.js
//
// Output:
//   workflow/ShopNow_Smart_Incident_Response_Agent.json   <- import this into n8n (deliverable)
//   tests/offline_harness.workflow.json                   <- same workflow with the LLM + Google
//                                                            Sheets replaced by fixed data, used to
//                                                            prove the Code nodes run inside real n8n
//
// Why a builder? The JavaScript in each Code node and the agent's prompts live in
// normal files (code-nodes/, prompts/) where they are unit-tested and easy to read.
// This script embeds exactly those files, so the export never drifts from the tested code.

const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');

const ROOT = __dirname;
const read = (rel) => fs.readFileSync(path.join(ROOT, rel), 'utf8').replace(/\r\n/g, '\n');

function readCsvRows(rel) {
  const [header, ...lines] = read(rel).trim().split('\n');
  const cols = header.split(',');
  return lines.map((line, i) => {
    const cells = line.match(/("([^"]|"")*"|[^,]*)(,|$)/g)
      .map((c) => c.replace(/,$/, '').replace(/^"|"$/g, '').replace(/""/g, '"'));
    return { row_number: i + 2, ...Object.fromEntries(cols.map((c, j) => [c, cells[j]])) };
  });
}

// Stable ids so rebuilding gives the same file (clean diffs).
const id = (name) => {
  const h = crypto.createHash('sha1').update(name).digest('hex');
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-4${h.slice(13, 16)}-a${h.slice(17, 20)}-${h.slice(20, 32)}`;
};

// ---------------------------------------------------------------- versions
// Checked against n8n 2.49.5 (see README). Older n8n versions still import them.
const V = {
  manualTrigger: 1,
  set: 3.4,
  code: 2,
  agent: 3.1,
  lmChatOpenAi: 1.3,
  lmChatAzureOpenAi: 1.1,
  googleSheets: 4.7,
  googleSheetsTool: 4.7,
  stickyNote: 1,
};

const SHEET_URL = 'https://docs.google.com/spreadsheets/d/PASTE_YOUR_SHEET_ID_HERE/edit';
const SHEET_TAB = 'Team Directory';

// ---------------------------------------------------------------- sample incident
// Written the way a front-desk agent would type it - and it deliberately contains
// personal details so the redaction guardrail has something to do in the demo.
const SAMPLE_INCIDENT = {
  error_summary: 'Lots of customers are calling and posting on Twitter that they cannot pay at checkout. The card payment '
    + 'page spins and then shows an error. One lady, priya.sharma@gmail.com (+91 98765 43210), said she was charged '
    + 'twice on card 4111 1111 1111 1111 but got no order confirmation.',
  specific_error: 'Payment failed - please try again (code PAY_GATEWAY_TIMEOUT_504)',
  users_affected: 'about 200 so far, more every minute',
  minutes_since_start: 25,
};

const codeNode = (name, file, position, notes) => ({
  parameters: { mode: 'runOnceForAllItems', language: 'javaScript', jsCode: read(file) },
  id: id(name),
  name,
  type: 'n8n-nodes-base.code',
  typeVersion: V.code,
  position,
  notes,
  notesInFlow: true,
});

const sticky = (name, content, position, width, height, color) => ({
  parameters: { content, width, height, color },
  id: id(name),
  name,
  type: 'n8n-nodes-base.stickyNote',
  typeVersion: V.stickyNote,
  position,
});

const sheetLocator = () => ({
  documentId: { __rl: true, value: SHEET_URL, mode: 'url' },
  sheetName: { __rl: true, value: SHEET_TAB, mode: 'name' },
});

// The agent's "brain". Azure OpenAI is the main deliverable (that is what we run);
// the OpenAI variant is identical apart from this one sub-node.
const CHAT_MODEL = {
  azure: { name: 'Azure OpenAI Chat Model', deployment: 'gpt-5.1' },
  openai: { name: 'OpenAI Chat Model', model: 'gpt-4.1-mini' },
};

function chatModelNode(provider) {
  if (provider === 'azure') {
    return {
      parameters: {
        model: { __rl: true, mode: 'id', value: CHAT_MODEL.azure.deployment },
        options: {},
      },
      id: id(CHAT_MODEL.azure.name),
      name: CHAT_MODEL.azure.name,
      type: '@n8n/n8n-nodes-langchain.lmChatAzureOpenAi',
      typeVersion: V.lmChatAzureOpenAi,
      position: [820, 540],
      notes: 'Set the credential + your deployment name',
      notesInFlow: true,
    };
  }
  return {
    parameters: {
      model: { __rl: true, value: CHAT_MODEL.openai.model, mode: 'list', cachedResultName: CHAT_MODEL.openai.model },
      options: {},
    },
    id: id(CHAT_MODEL.openai.name),
    name: CHAT_MODEL.openai.name,
    type: '@n8n/n8n-nodes-langchain.lmChatOpenAi',
    typeVersion: V.lmChatOpenAi,
    position: [820, 540],
  };
}

function buildNodes({ offline, provider }) {
  const nodes = [];

  nodes.push({
    parameters: {},
    id: id('Manual Trigger'),
    name: 'Manual Trigger',
    type: 'n8n-nodes-base.manualTrigger',
    typeVersion: V.manualTrigger,
    position: [0, 300],
  });

  nodes.push({
    parameters: {
      assignments: {
        assignments: [
          { id: id('f1'), name: 'error_summary', value: SAMPLE_INCIDENT.error_summary, type: 'string' },
          { id: id('f2'), name: 'specific_error', value: SAMPLE_INCIDENT.specific_error, type: 'string' },
          { id: id('f3'), name: 'users_affected', value: SAMPLE_INCIDENT.users_affected, type: 'string' },
          { id: id('f4'), name: 'minutes_since_start', value: SAMPLE_INCIDENT.minutes_since_start, type: 'number' },
        ],
      },
      options: {},
    },
    id: id('Incident Input'),
    name: 'Incident Input (front desk)',
    type: 'n8n-nodes-base.set',
    typeVersion: V.set,
    position: [220, 300],
    notes: 'Edit these 4 fields for each incident',
    notesInFlow: true,
  });

  nodes.push(codeNode('Redact Sensitive Text', 'code-nodes/01_redact_sensitive_text.js', [440, 300],
    'Guardrail: masks emails, phones, card numbers, tokens'));
  nodes.push(codeNode('Enrich Context', 'code-nodes/02_enrich_context.js', [660, 300],
    'Derives severity_hint + urgency'));

  if (offline) {
    // Stand-in for the AI Agent: returns a fixed, valid answer + one fake tool step.
    nodes.push({
      parameters: {
        mode: 'runOnceForAllItems',
        language: 'javaScript',
        jsCode: read('tests/offline_mock_agent.js'),
      },
      id: id('Incident Routing Agent'),
      name: 'Incident Routing Agent',
      type: 'n8n-nodes-base.code',
      typeVersion: V.code,
      position: [900, 300],
    });
  } else {
    nodes.push({
      parameters: {
        promptType: 'define',
        text: `=${read('prompts/user_prompt.txt').trim()}`,
        options: {
          systemMessage: read('prompts/system_prompt.md').trim(),
          maxIterations: 6,
          returnIntermediateSteps: true,
        },
      },
      id: id('Incident Routing Agent'),
      name: 'Incident Routing Agent',
      type: '@n8n/n8n-nodes-langchain.agent',
      typeVersion: V.agent,
      position: [900, 300],
      onError: 'continueRegularOutput',
      notes: 'Tools agent - decides which team + first action',
      notesInFlow: true,
    });
    nodes.push(chatModelNode(provider));
    nodes.push({
      parameters: {
        descriptionType: 'manual',
        toolDescription: read('prompts/tool_description.txt').trim(),
        ...sheetLocator(),
        options: {},
      },
      id: id('team_directory'),
      name: 'team_directory',
      type: 'n8n-nodes-base.googleSheetsTool',
      typeVersion: V.googleSheetsTool,
      position: [1020, 540],
    });
  }

  nodes.push(codeNode('Parse Agent Decision', 'code-nodes/03_parse_agent_decision.js', [1140, 300],
    'Turns the agent reply into a predictable object'));

  if (offline) {
    const mockSheet = '// OFFLINE HARNESS ONLY - returns the rows of google-sheet/Team_Directory.csv,\n'
      + '// exactly like the Google Sheets "Get row(s)" node would.\n'
      + `return ${JSON.stringify(readCsvRows('google-sheet/Team_Directory.csv'), null, 2)}.map((row) => ({ json: row }));\n`;
    nodes.push({
      parameters: { mode: 'runOnceForAllItems', language: 'javaScript', jsCode: mockSheet },
      id: id('Read Team Directory (verification)'),
      name: 'Read Team Directory (verification)',
      type: 'n8n-nodes-base.code',
      typeVersion: V.code,
      position: [1360, 300],
    });
  } else {
    nodes.push({
      parameters: { ...sheetLocator(), options: {} },
      id: id('Read Team Directory (verification)'),
      name: 'Read Team Directory (verification)',
      type: 'n8n-nodes-base.googleSheets',
      typeVersion: V.googleSheets,
      position: [1360, 300],
      alwaysOutputData: true,
      notes: 'Reads the sheet directly - source of truth for contacts',
      notesInFlow: true,
    });
  }

  nodes.push(codeNode('Validate Decision', 'code-nodes/04_validate_decision.js', [1580, 300],
    'Checks: team in sheet, action vs severity, tone vs urgency'));
  nodes.push(codeNode('Format Front-Desk Summary', 'code-nodes/05_format_front_desk_summary.js', [1800, 300],
    'Plain-language answer for the front desk'));

  if (!offline) {
    nodes.push(sticky('Note 1',
      '## 1-3  Input, guardrail, enrichment\n**Incident Input**: edit the 4 fields, then click *Execute workflow*.\n\n'
      + '**Redact Sensitive Text**: emails, phone numbers, card numbers, long numbers and tokens are masked here, '
      + 'so they never reach the AI.\n\n**Enrich Context**: derives `severity_hint` (low/medium/high) and '
      + '`urgency` (new/ongoing/prolonged). Thresholds are documented at the top of the node.',
      [160, 0], 680, 260, 7));
    nodes.push(sticky('Note 2',
      '## 4  Agent reasoning with a tool\n**Incident Routing Agent**: an AI Agent (tools agent). The system message '
      + 'is its job description. It MUST look up the **team_directory** tool (Google Sheets, tab *Team Directory*) '
      + 'and answer with one JSON object.\n\nSet your Google Sheet URL in both Google Sheets nodes and pick your '
      + `${provider === 'azure' ? 'Azure OpenAI credential + deployment name' : 'OpenAI credential'} in the chat model.`,
      [800, 0], 420, 260, 4));
    nodes.push(sticky('Note 3',
      '## 5-6  Validation and output\n**Read Team Directory (verification)** reads the sheet directly, so contacts '
      + 'come from the sheet, never from the AI.\n\n**Validate Decision**: is the team real? Does the first action fit '
      + 'the severity? Does the tone fit the urgency? It fixes what fails.\n\n**Format Front-Desk Summary**: open its '
      + 'output and read the `summary` field.',
      [1260, 0], 660, 260, 6));
  }
  return nodes;
}

function buildConnections({ offline, provider }) {
  const main = (to) => ({ main: [[{ node: to, type: 'main', index: 0 }]] });
  const c = {
    'Manual Trigger': main('Incident Input (front desk)'),
    'Incident Input (front desk)': main('Redact Sensitive Text'),
    'Redact Sensitive Text': main('Enrich Context'),
    'Enrich Context': main('Incident Routing Agent'),
    'Incident Routing Agent': main('Parse Agent Decision'),
    'Parse Agent Decision': main('Read Team Directory (verification)'),
    'Read Team Directory (verification)': main('Validate Decision'),
    'Validate Decision': main('Format Front-Desk Summary'),
  };
  if (!offline) {
    c[CHAT_MODEL[provider].name] = { ai_languageModel: [[{ node: 'Incident Routing Agent', type: 'ai_languageModel', index: 0 }]] };
    c['team_directory'] = { ai_tool: [[{ node: 'Incident Routing Agent', type: 'ai_tool', index: 0 }]] };
  }
  return c;
}

function buildWorkflow({ offline, provider = 'azure' }) {
  let name = 'ShopNow - Smart Incident Response Agent';
  if (offline) name = 'ShopNow Incident Response - OFFLINE TEST HARNESS';
  else if (provider === 'openai') name += ' (OpenAI)';
  return {
    name,
    nodes: buildNodes({ offline, provider }),
    connections: buildConnections({ offline, provider }),
    pinData: {},
    settings: { executionOrder: 'v1' },
    tags: [],
    meta: { templateCredsSetupCompleted: false },
  };
}

function write(rel, data) {
  const file = path.join(ROOT, rel);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, `${JSON.stringify(data, null, 2)}\n`, 'utf8');
  console.log(`wrote ${rel} (${data.nodes.length} nodes)`);
}

module.exports = { buildWorkflow, readCsvRows };

if (require.main === module) {
  write('workflow/ShopNow_Smart_Incident_Response_Agent.json', buildWorkflow({ offline: false, provider: 'azure' }));
  write('workflow/ShopNow_Smart_Incident_Response_Agent_OpenAI.json', buildWorkflow({ offline: false, provider: 'openai' }));
  write('tests/offline_harness.workflow.json', buildWorkflow({ offline: true }));
}
