#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

if ! command -v aws >/dev/null 2>&1; then
  echo "AWS CLI is required for deploy."
  exit 1
fi

ACCOUNT="$(aws sts get-caller-identity --query Account --output text)"
REGION="${AWS_REGION:-${AWS_DEFAULT_REGION:-us-west-2}}"
STACK_NAME="${CDK_STACK_NAME:-AgentCoreStudioStack}"
echo "Deploying AgentCore Studio to account ${ACCOUNT} in ${REGION}"
echo "Default path: infra/cdk (Runtime, Gateway, Guardrail, Step Functions, DynamoDB approvals, logs, evals, budget)."
echo "Budget guardrail: monthly cost alarm at \$20 to stay inside Free Tier credits."
echo "Optional CLI-only path uses distinct names studio_agent_cli / studio-gateway-cli and is not run by this script."

python3 - <<PY
import json, pathlib
path = pathlib.Path("agentcore/aws-targets.json")
data = json.loads(path.read_text())
data[0]["account"] = "${ACCOUNT}"
data[0]["region"] = "${REGION}"
path.write_text(json.dumps(data, indent=2) + "\n")
PY

if [[ "${DEPLOY_AGENTCORE_CLI:-}" == "1" ]]; then
  if command -v agentcore >/dev/null 2>&1; then
    echo "DEPLOY_AGENTCORE_CLI=1 set; deploying optional CLI stack with studio_agent_cli / studio-gateway-cli."
    agentcore deploy --target default
  else
    echo "DEPLOY_AGENTCORE_CLI=1 requires the AgentCore CLI: npm install -g @aws/agentcore"
    exit 1
  fi
fi

cd infra/cdk
npm install
npx cdk bootstrap "aws://${ACCOUNT}/${REGION}"
OUTPUTS_FILE="${ROOT}/infra/cdk/cdk-outputs.json"
npx cdk deploy --require-approval never --outputs-file "$OUTPUTS_FILE"

python3 - <<PY
import json, pathlib
path = pathlib.Path("${OUTPUTS_FILE}")
data = json.loads(path.read_text())
outputs = data.get("${STACK_NAME}") or next(iter(data.values()), {})
state_machine = outputs.get("StateMachineArn", "")
approvals = outputs.get("ApprovalsTableName", "")
runtime = outputs.get("RuntimeArn", "")
gateway = outputs.get("GatewayUrl", "")
guardrail = outputs.get("GuardrailId", "")
print()
print("Deploy complete. Tear down with: cd infra/cdk && npx cdk destroy")
print("Point the Studio API / MCP server at the deployed stack:")
print()
print("export AGENTCORE_MODE=aws")
print(f"export STEP_FUNCTIONS_STATE_MACHINE_ARN={state_machine}")
print(f"export APPROVALS_TABLE_NAME={approvals}")
print(f"export AGENTCORE_RUNTIME_ARN={runtime}")
if gateway:
    print(f"export AGENTCORE_GATEWAY_URL={gateway}")
if guardrail:
    print(f"export AGENTCORE_GUARDRAIL_ID={guardrail}")
print()
print("Then restart the API or MCP server so run_email_workflow, list_approvals,")
print("and decide_approval execute against real AWS Step Functions.")
PY
