import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const ROOT_DIR = path.resolve(__dirname, '..');

export const WORKFLOW_SPECS = [
  {
    filename: '___Supervisor_Agent.json',
    role: 'Supervisor Agent',
    category: 'Orchestration',
    requiresApprovalGate: true,
    requiresToolWorkflowInputs: true,
    requiresTriggerInputs: false,
    description: 'Orchestrates deal evaluation, sub-agent delegation, Node.js JSON formatting, error handling, and human-approved Email/Telegram dispatch.'
  },
  {
    filename: '___Email_Agent.json',
    role: 'Email Agent',
    category: 'Communications',
    requiresApprovalGate: true,
    requiresToolWorkflowInputs: false,
    requiresTriggerInputs: true,
    description: 'Reads deal threads and sends/replies to counterparties behind a human approval gate.'
  },
  {
    filename: '___Contact_Agent.json',
    role: 'Contact Agent',
    category: 'CRM & Outreach',
    requiresApprovalGate: false,
    requiresToolWorkflowInputs: false,
    requiresTriggerInputs: true,
    description: 'Looks up, creates, and updates counterparty stakeholders with structured inputs.'
  },
  {
    filename: '___Calendar_Agent.json',
    role: 'Calendar Agent',
    category: 'Scheduling',
    requiresApprovalGate: true,
    requiresToolWorkflowInputs: false,
    requiresTriggerInputs: true,
    description: 'Checks availability and schedules external negotiation calls behind a human approval gate.'
  },
  {
    filename: '___Content_Creator.json',
    role: 'Content Creator',
    category: 'Proposals',
    requiresApprovalGate: false,
    requiresToolWorkflowInputs: false,
    requiresTriggerInputs: true,
    description: 'Drafts counter-offers, executive briefs, and term sheets with OpenAI/Gemini support.'
  },
  {
    filename: '____Update_KB.json',
    role: 'Update KB',
    category: 'Knowledge Base',
    requiresApprovalGate: false,
    requiresToolWorkflowInputs: false,
    requiresTriggerInputs: false,
    description: 'Ingests pricing playbooks and BATNA guidelines into the Pinecone vector store.'
  }
];

const FORBIDDEN_HARDCODED = ['leonvanzyldev@gmail.com', 'talking to leon', 'n8n-tutorial', 'africa/johannesburg'];

export function validateWorkflow(filename) {
  const spec = WORKFLOW_SPECS.find((w) => w.filename === filename);
  if (!spec) {
    return { filename, valid: false, checks: [{ name: 'known_workflow', passed: false, detail: 'Unknown workflow filename' }] };
  }

  const fullPath = path.join(ROOT_DIR, spec.filename);
  const checks = [];

  if (!fs.existsSync(fullPath)) {
    return { filename, valid: false, checks: [{ name: 'file_exists', passed: false, detail: 'File not found' }] };
  }

  const raw = fs.readFileSync(fullPath, 'utf8');
  let parsed = null;
  try {
    parsed = JSON.parse(raw);
    checks.push({ name: 'valid_json', passed: true, detail: 'Valid n8n JSON structure' });
  } catch (err) {
    return { filename, valid: false, checks: [{ name: 'valid_json', passed: false, detail: err.message }] };
  }

  const lower = raw.toLowerCase();
  const leaked = FORBIDDEN_HARDCODED.filter((token) => lower.includes(token));
  checks.push({
    name: 'no_hardcoded_personal_data',
    passed: leaked.length === 0,
    detail: leaked.length === 0 ? 'Zero personal/tutorial hardcoding' : `Found forbidden strings: ${leaked.join(', ')}`
  });

  const nodes = Array.isArray(parsed.nodes) ? parsed.nodes : [];
  const connections = parsed.connections && typeof parsed.connections === 'object' ? parsed.connections : {};
  const nodeNames = new Set(nodes.map((n) => n.name));

  // Verify every connection references existing nodes
  let brokenEdges = 0;
  for (const [src, edgeGroups] of Object.entries(connections)) {
    if (!nodeNames.has(src)) brokenEdges++;
    for (const lists of Object.values(edgeGroups || {})) {
      for (const branch of lists || []) {
        for (const target of branch || []) {
          if (target?.node && !nodeNames.has(target.node)) brokenEdges++;
        }
      }
    }
  }
  checks.push({
    name: 'valid_node_connections',
    passed: nodes.length >= 3 && brokenEdges === 0,
    detail: `${nodes.length} nodes, ${brokenEdges} broken edges`
  });

  // Error handling check
  const hasErrorNode = nodes.some((n) => /error/i.test(n.name || '')) && nodes.some((n) => n.onError === 'continueErrorOutput');
  checks.push({
    name: 'error_handling',
    passed: hasErrorNode,
    detail: hasErrorNode ? 'Dedicated error branch & Handle Agent Error node present' : 'Missing onError handler'
  });

  // Data passing check
  if (spec.requiresToolWorkflowInputs) {
    const toolNodes = nodes.filter((n) => n.type === '@n8n/n8n-nodes-langchain.toolWorkflow');
    const allMapped =
      toolNodes.length >= 4 &&
      toolNodes.every(
        (n) =>
          n.parameters?.workflowInputs?.value &&
          Object.keys(n.parameters.workflowInputs.value).includes('query') &&
          Array.isArray(n.parameters?.workflowInputs?.schema) &&
          n.parameters.workflowInputs.schema.length > 0
      );
    checks.push({
      name: 'inter_agent_data_passing',
      passed: allMapped,
      detail: allMapped
        ? `All ${toolNodes.length} sub-agent toolWorkflow nodes map structured inputs`
        : 'One or more toolWorkflow nodes are missing explicit workflowInputs schema/mapping'
    });
  }

  if (spec.requiresTriggerInputs) {
    const trigger = nodes.find((n) => n.type === 'n8n-nodes-base.executeWorkflowTrigger');
    const hasSchema = Array.isArray(trigger?.parameters?.workflowInputs?.values) && trigger.parameters.workflowInputs.values.length > 0;
    checks.push({
      name: 'subworkflow_input_schema',
      passed: hasSchema,
      detail: hasSchema ? 'ExecuteWorkflowTrigger defines explicit typed inputs' : 'Missing typed trigger inputs'
    });
  }

  // Approval gate check for external side effects
  if (spec.requiresApprovalGate) {
    const hasGate = nodes.some((n) => n.type === 'n8n-nodes-base.if' && /approval/i.test(n.name || ''));
    checks.push({
      name: 'external_approval_gate',
      passed: hasGate,
      detail: hasGate ? 'Human approval IF gate protects external side effects' : 'Missing external approval gate'
    });
  }

  const supportsOpenAI = nodes.some((n) => String(n.type || '').toLowerCase().includes('openai'));
  const supportsGemini = nodes.some((n) => String(n.type || '').toLowerCase().includes('gemini'));

  return {
    ...spec,
    workflowName: parsed.name || spec.role,
    workflowId: parsed.id || null,
    nodeCount: nodes.length,
    nodeNames: nodes.map((n) => n.name),
    supportsOpenAI,
    supportsGemini,
    downloadUrl: `/api/workflows/${encodeURIComponent(spec.filename)}/download`,
    valid: checks.every((c) => c.passed),
    checks
  };
}

export function validateAllWorkflows() {
  return WORKFLOW_SPECS.map((spec) => validateWorkflow(spec.filename));
}
