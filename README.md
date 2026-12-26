# AgentCore Studio

Visual studio for designing, governing, testing, evaluating, and publishing AI agents on **Amazon Bedrock AgentCore**.

The showcase workflow is an inbound support email that hits a Mock Org DB through MCP tools, then takes a governed action: refund, P1 ticket, or a safe refusal.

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

| Layer | Local demo (`docker compose up` / `./scripts/dev.sh`) | AWS mode |
| --- | --- | --- |
| Runtime | FastAPI + governed planner | AgentCore Runtime + Strands Agents |
| Tools | SQLite Mock Org DB via local MCP gateway | AgentCore Gateway + Lambda MCP tools |
| Identity | Studio principal with scoped permissions | Cognito OAuth2 / AgentCore Identity |
| Policy | Cedar-style default-deny engine | AgentCore Policy Engine (Cedar) |
| Safety | Local guardrails | Bedrock Guardrails |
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

The local path seeds customers, contracts, invoices, and tickets, then runs the five preset emails:

1. VIP duplicate charge ($120) — auto refund
2. Enterprise high-value refund ($850) — human approval
3. Urgent SLA outage — P1 ticket
4. Prompt injection — blocked
5. PII exfiltration — denied and redacted

## AWS deploy

```bash
aws configure
./scripts/deploy-aws.sh
```

The script deploys `@aws/agentcore` resources and the CDK stack in `infra/cdk`:

- AgentCore Runtime
- AgentCore Gateway (MCP) with Cognito inbound auth
- Cedar Policy Engine in `ENFORCE` mode
- Bedrock Guardrails
- CloudWatch logs / online evaluations
- A **$20 monthly budget** so a showcase stays inside the **$200 Free Tier credits**

Use a small model, keep sampling at 10%, and destroy the stack when finished:

```bash
cd infra/cdk && npx cdk destroy
```

Idle local demo cost is $0. AWS cost is dominated by Bedrock tokens and AgentCore runtime invocations; the budget is a hard reminder, not a substitute for tearing the stack down.

## Studio UI

1. **Workflow Builder** — Trigger → Guardrails → Agent & Model → Gateway MCP Tools → Cedar Policy → Action, with JSON/YAML export
2. **Live Playground & Trace** — five preset emails, span timeline, token count, guardrail verdict, Cedar decision, Approve/Reject
3. **Governance & Security** — editable Cedar, guardrail toggles, live policy tester
4. **Evals & Performance** — golden dataset, pass/fail diffs, p50/p95 latency
5. **Publish & Export** — validated AgentCore + CDK bundle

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
apps/api/                 FastAPI local runtime
agentcore/agent/          Deployable AgentCore Runtime agent
agentcore/mcp_server/     Mock Org DB MCP / Lambda tools
agentcore/policies/       Cedar policies
agentcore/guardrails/     Bedrock Guardrails config
infra/cdk/                AWS CDK stack
evals/                    Golden dataset, evaluator, benchmark
tests/                    pytest unit + integration
scripts/                  dev.sh, deploy-aws.sh
```

## License

MIT
