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
echo "Deploying AgentCore Studio to account ${ACCOUNT} in ${REGION}"
echo "Budget guardrail: monthly cost alarm at \$20 to stay inside Free Tier credits."

python3 - <<PY
import json, pathlib
path = pathlib.Path("agentcore/aws-targets.json")
data = json.loads(path.read_text())
data[0]["account"] = "${ACCOUNT}"
data[0]["region"] = "${REGION}"
path.write_text(json.dumps(data, indent=2) + "\n")
PY

if command -v agentcore >/dev/null 2>&1; then
  agentcore deploy --target default
else
  echo "Install the CLI with: npm install -g @aws/agentcore"
  echo "Then re-run this script, or continue with CDK only."
fi

cd infra/cdk
npm install
npx cdk bootstrap "aws://${ACCOUNT}/${REGION}"
npx cdk deploy --require-approval never
echo "Deploy complete. Tear down with: cd infra/cdk && npx cdk destroy"
