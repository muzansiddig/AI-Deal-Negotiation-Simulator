import test from 'node:test';
import assert from 'node:assert/strict';
import { WORKFLOW_SPECS, validateWorkflow } from '../src/workflow-validator.js';

for (const spec of WORKFLOW_SPECS) {
  test(`independent n8n workflow validation: ${spec.filename}`, () => {
    const report = validateWorkflow(spec.filename);
    assert.equal(
      report.valid,
      true,
      `${spec.filename} failed checks: ${JSON.stringify(report.checks.filter((c) => !c.passed))}`
    );
    assert.ok(report.nodeCount >= 3, `${spec.filename} should contain at least 3 nodes`);

    const noPersonal = report.checks.find((c) => c.name === 'no_hardcoded_personal_data');
    assert.equal(noPersonal?.passed, true);

    const errHandling = report.checks.find((c) => c.name === 'error_handling');
    assert.equal(errHandling?.passed, true);

    if (spec.requiresApprovalGate) {
      const gate = report.checks.find((c) => c.name === 'external_approval_gate');
      assert.equal(gate?.passed, true, `${spec.filename} must enforce external approval gate`);
    }
    if (spec.requiresToolWorkflowInputs) {
      const dataPassing = report.checks.find((c) => c.name === 'inter_agent_data_passing');
      assert.equal(dataPassing?.passed, true, `${spec.filename} must pass structured workflowInputs`);
    }
  });
}
