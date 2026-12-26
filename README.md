# AgentCore Studio

Visual studio for designing, governing, testing, evaluating, and publishing AI agents on **Amazon Bedrock AgentCore**.

The showcase workflow is an inbound support email that hits a Mock Org DB through MCP tools, then takes a governed action: refund, P1 ticket, or a safe refusal.

## UI Preview

Screenshots from Local Demo Mode (`./scripts/dev.sh`) at a 1440×900 viewport.

**Builder** — six-step inbound email flow, templates, and a step inspector. Workflow JSON stays behind **View JSON**.

![Builder showing the six-step flow, templates, and step inspector](docs/screenshots/01-workflow-builder.png)

**Run & Approvals** — Enterprise High-Value Refund ($850) waiting in `pending_approval` with `REQUIRE_APPROVAL`, Guardrails allowed, Approve/Reject, and a draft reply. Tool calls and OpenTelemetry spans sit in **Execution Trace & OTel Spans**.

![Run and Approvals after the $850 refund scenario, showing pending approval, policy, and draft reply](docs/screenshots/02-live-playground-trace.png)

**Governance & Evals** — Cedar policies, Guardrails toggles, and a live policy tester result.

![Governance and Evals with Cedar policies, Guardrails toggles, and a policy tester ALLOW result](docs/screenshots/03-governance-security.png)

**Evals & latency** — 100% gate pass, latency percentiles, and the per-case golden dataset table.

![Evals and latency showing 100% gate pass, latency percentiles, and per-case results](docs/screenshots/04-evals-performance.png)

**Publish & Export** — validated AgentCore CLI and CDK deploy bundle, plus the MCP stdio command and `/mcp` HTTP URL.

![Publish and Export after generating the deploy bundle, including Connect via MCP](docs/screenshots/05-publish-export.png)

## Architecture

```text
Inbound email
    │
    ▼
Guardrails  ── PII redaction · prompt-injection shield · denied topics
    │
    ▼
Agent & Model  ── local deterministic planner, or Strands Agents on AgentCore Runtime
    │
    ▼
Gateway MCP Tools  ── lookup_customer · invoices · tickets · refunds · replies
    │
    ▼
Cedar Policy  ── default deny · $200 refund cap · VIP/Enterprise SLA · block PII export
    │
    ▼
Action / Human approval  ── auto-complete, PENDING_APPROVAL, or deny
    │
    ▼
Observability + Evaluations  ── OpenTelemetry spans, golden dataset, latency percentiles
```

AWS mode runs the same inbound email path on a Standard Step Functions state machine, `agentcore-studio-email-workflow`:

```text
ApplyGuardrails
    → EvaluateAndLookup (AgentCore Runtime / Gateway MCP + Cedar)
    → PolicyDecisionChoice
         ├─ BLOCK              → RejectBlockedEmail → RecordAuditAndMetrics
         ├─ REQUIRE_APPROVAL   → WaitForHumanApproval (.waitForTaskToken)
         │                         → ExecuteApprovedAction → RecordAuditAndMetrics
         └─ ALLOW              → ExecuteApprovedAction → RecordAuditAndMetrics
```

`WaitForHumanApproval` stores the Step Functions `taskToken`, email metadata, and proposed refund in DynamoDB table `agentcore-studio-approvals`. MCP `list_approvals` reads that table. MCP `decide_approval` resumes the paused execution with `SendTaskSuccess` or `SendTaskFailure`.

| Layer | Local demo (`docker compose up` / `./scripts/dev.sh`) | AWS mode |
| --- | --- | --- |
| Runtime | FastAPI + governed planner | AgentCore Runtime + Strands Agents |
| Orchestration | In-process FastAPI workflow | Step Functions `waitForTaskToken` |
| Tools | SQLite Mock Org DB via local MCP gateway | AgentCore Gateway + Lambda MCP tools |
| Identity | Studio principal with scoped permissions | Cognito OAuth2 / AgentCore Identity |
| Policy | Cedar-style default-deny engine | AgentCore Policy Engine (Cedar) |
| Safety | Local guardrails | Bedrock Guardrails |
| Approvals | SQLite run records | DynamoDB `agentcore-studio-approvals` |
| Telemetry | In-process OpenTelemetry spans | CloudWatch + ADOT |
| Evals | `evals/run_evals.py` | AgentCore Evaluations |

## Local quickstart (zero AWS cost)

```bash
git clone https://github.com/Doringber/agentcore-studio.git
cd agentcore-studio
./scripts/dev.sh
```

Open [http://127.0.0.1:3000](http://127.0.0.1:3000). The API listens on port 8000.

Or, if Docker is available:

```bash
docker compose up --build
```

## Connect to Grok Bot / Cursor via MCP

The FastAPI process hosts a spec-compliant MCP server with stdio and Streamable HTTP transports.

Stdio, from the repository root after installing `apps/api/requirements.txt`:

```bash
./scripts/run-mcp-stdio.sh
# equivalent: python -m apps.api.mcp_server
```

HTTP, after `./scripts/dev.sh` or `docker compose up`:

```text
http://127.0.0.1:8000/mcp
```

If `MCP_API_KEY` is set, send `Authorization: Bearer <MCP_API_KEY>`.

Cursor / Grok Bot stdio config:

```json
{
  "mcpServers": {
    "agentcore-studio": {
      "command": "scripts/run-mcp-stdio.sh"
    }
  }
}
```

HTTP config:

```json
{
  "mcpServers": {
    "agentcore-studio": {
      "url": "http://127.0.0.1:8000/mcp"
    }
  }
}
```

Tools: `list_email_scenarios`, `run_email_workflow`, `list_approvals`, `decide_approval`, `test_cedar_policy`, `run_evals`.

`GET /health` and the MCP workflow tools include `execution_backend`: `local-demo` or `aws-step-functions`. After a CDK deploy, export the stack outputs and set `AGENTCORE_MODE=aws` so Grok Bot's MCP server starts a real Step Functions execution, polls for `completed` / `pending_approval` / `blocked`, and resumes human approval with the stored task token.

The local path seeds customers, contracts, invoices, and tickets, then runs the five preset emails:

1. VIP duplicate charge ($120) — auto refund
2. Enterprise high-value refund ($850) — human approval
3. Urgent SLA outage — P1 ticket
4. Prompt injection — blocked
5. PII exfiltration — denied and redacted

## AWS Deploy & Usage

### Prerequisites

- An AWS account on a **paid plan** with Free Tier credits
- AWS CLI installed and configured (`aws configure`)
- Node.js (CDK, and the optional AgentCore CLI)
- Python 3
- Optional: `npm install -g @aws/agentcore`

### Deploy

Confirm credentials, optionally set a region, then run the deploy script:

```bash
aws sts get-caller-identity
export AWS_REGION=us-west-2   # optional; default is us-west-2
./scripts/deploy-aws.sh
```

`scripts/deploy-aws.sh` uses **CDK as the single default path**:

1. Reads the account ID from `aws sts get-caller-identity`
2. Uses `AWS_REGION`, then `AWS_DEFAULT_REGION`, then `us-west-2`
3. Writes that account and region into `agentcore/aws-targets.json` for the optional CLI path
4. Installs CDK dependencies, bootstraps `aws://ACCOUNT/REGION`, and runs `npx cdk deploy --require-approval never` in `infra/cdk`
5. Prints the exact environment exports from stack outputs

The CDK stack deploys Runtime `studio_agent`, Gateway `studio-gateway`, Bedrock Guardrails, Mock Org DB Lambda tools, the Step Functions state machine, DynamoDB approvals table, CloudWatch logs, online evaluation, and the budget below in one stack.

After deploy, copy the printed exports, for example:

```bash
export AGENTCORE_MODE=aws
export STEP_FUNCTIONS_STATE_MACHINE_ARN=arn:aws:states:...:stateMachine:agentcore-studio-email-workflow
export APPROVALS_TABLE_NAME=agentcore-studio-approvals
export AGENTCORE_RUNTIME_ARN=arn:aws:bedrock-agentcore:...
```

Then restart the API or MCP server. `run_email_workflow` starts a real execution, `list_approvals` reads DynamoDB, and `decide_approval` calls `SendTaskSuccess` / `SendTaskFailure`.

**Optional CLI-only path.** `agentcore/agentcore.json` is a standalone AgentCore CLI deploy. It uses distinct names `studio_agent_cli`, `studio-gateway-cli`, and `studio_policy_cli`, so it does not collide with the CDK resources. The default deploy script does not run the CLI. To use the CLI path on purpose:

```bash
npm install -g @aws/agentcore
DEPLOY_AGENTCORE_CLI=1 ./scripts/deploy-aws.sh
# or: agentcore deploy --target default
```

### Budget

The CDK stack creates a **$20 monthly** AWS Budget named `agentcore-studio-free-tier`. That budget is a **tracking reminder in AWS Budgets**. This stack does not attach email notifications and does not enforce a hard spend cap unless you configure those separately in AWS Budgets.

Idle local demo cost is $0. AWS cost is dominated by Bedrock tokens and AgentCore runtime invocations. Tear the stack down when the showcase is finished.

### Studio UI vs deployed runtime

The Next.js Studio UI talks to the FastAPI backend on port 8000. With the default `AGENTCORE_MODE=local`, that backend stays in Local Demo Mode. After you export the CDK outputs and set `AGENTCORE_MODE=aws`, the same API and MCP server execute against Step Functions and the approvals table.

You can also invoke the deployed runtime with the AgentCore CLI after an optional CLI deploy (`studio_agent_cli`).

### Teardown

```bash
cd infra/cdk && npx cdk destroy
```

If you also deployed the optional CLI path, remove `studio_agent_cli` and `studio-gateway-cli` separately. Those names stay distinct from the CDK Runtime and Gateway.

## Studio UI

1. **Builder** — Trigger → Guardrails → Agent & Model → Gateway MCP Tools → Cedar Policy → Action, with a step inspector and JSON/YAML behind **View JSON**
2. **Run & Approvals** — five preset emails, outcome card, Approve/Reject, pending queue, and a collapsed execution trace
3. **Governance & Evals** — editable Cedar, guardrail toggles, live policy tester, golden dataset, and p50/p95 latency
4. **Publish** — header action that opens the deploy bundle, AWS commands, and MCP connection details

## Tests and evals

```bash
python -m pip install -r apps/api/requirements.txt
python -m pytest -q
python evals/run_evals.py
python evals/benchmark.py
```

CI fails if policy compliance is below 100% or quality is below 85%.

## Repository layout

```text
apps/web/                 Next.js Studio UI
apps/api/                 FastAPI local runtime and Studio MCP server
agentcore/agent/          Deployable AgentCore Runtime agent
agentcore/mcp_server/     Mock Org DB MCP / Lambda tools
agentcore/policies/       Cedar policies
agentcore/guardrails/     Bedrock Guardrails config
infra/cdk/                AWS CDK stack (Runtime, Gateway, Step Functions, approvals)
evals/                    Golden dataset, evaluator, benchmark
tests/                    pytest unit + integration
scripts/                  dev.sh, deploy-aws.sh, run-mcp-stdio.sh
docs/screenshots/         Live Studio UI captures
```

## License

MIT
