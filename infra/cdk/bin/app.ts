#!/usr/bin/env node
import * as cdk from "aws-cdk-lib";
import { AgentCoreStudioStack } from "../lib/agentcore-studio-stack";

const app = new cdk.App();
new AgentCoreStudioStack(app, "AgentCoreStudioStack", {
  env: {
    account: process.env.CDK_DEFAULT_ACCOUNT,
    region: process.env.CDK_DEFAULT_REGION || "us-west-2",
  },
  description:
    "AgentCore Studio showcase: Runtime, Gateway, Identity, Cedar, Guardrails, Step Functions, Observability, Evaluations",
});
