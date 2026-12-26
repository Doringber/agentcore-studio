import * as path from "path";
import * as cdk from "aws-cdk-lib";
import * as budgets from "aws-cdk-lib/aws-budgets";
import * as iam from "aws-cdk-lib/aws-iam";
import * as lambda from "aws-cdk-lib/aws-lambda";
import * as logs from "aws-cdk-lib/aws-logs";
import { aws_bedrock as bedrock } from "aws-cdk-lib";
import { aws_bedrockagentcore as agentcore } from "aws-cdk-lib";
import { Construct } from "constructs";
import guardrail from "../../../agentcore/guardrails/guardrail.json";
import { createEmailWorkflow } from "./email-workflow";

export class AgentCoreStudioStack extends cdk.Stack {
  constructor(scope: Construct, id: string, props?: cdk.StackProps) {
    super(scope, id, props);

    const logGroup = new logs.LogGroup(this, "StudioLogs", {
      logGroupName: "/aws/bedrock-agentcore/studio-agent",
      retention: logs.RetentionDays.ONE_WEEK,
      removalPolicy: cdk.RemovalPolicy.DESTROY,
    });

    const guardrailResource = new bedrock.CfnGuardrail(this, "StudioGuardrail", {
      name: guardrail.name,
      description: guardrail.description,
      blockedInputMessaging: guardrail.blockedInputMessaging,
      blockedOutputsMessaging: guardrail.blockedOutputsMessaging,
      contentPolicyConfig: guardrail.contentPolicyConfig,
      sensitiveInformationPolicyConfig: guardrail.sensitiveInformationPolicyConfig,
      topicPolicyConfig: guardrail.topicPolicyConfig,
    });

    const guardrailVersion = new bedrock.CfnGuardrailVersion(this, "StudioGuardrailVersion", {
      guardrailIdentifier: guardrailResource.attrGuardrailId,
      description: "Initial showcase version",
    });

    const toolsFn = new lambda.Function(this, "MockOrgTools", {
      runtime: lambda.Runtime.PYTHON_3_12,
      handler: "lambda_handler.handler",
      code: lambda.Code.fromAsset(path.join(__dirname, "../../../agentcore/mcp_server")),
      timeout: cdk.Duration.seconds(15),
      memorySize: 256,
      description: "Mock Org DB MCP tools for AgentCore Gateway",
    });

    const policyEngine = new agentcore.PolicyEngine(this, "StudioPolicyEngine", {
      policyEngineName: "studio_policy",
      description: "Default-deny Cedar policies for refunds, SLA tickets, and PII export",
    });

    const gateway = new agentcore.Gateway(this, "StudioGateway", {
      gatewayName: "studio-gateway",
      description: "MCP gateway with Cognito OAuth2 inbound identity",
      protocolConfiguration: new agentcore.McpProtocolConfiguration({
        instructions: "Use Mock Org DB tools only. Never export PII.",
        searchType: agentcore.McpGatewaySearchType.SEMANTIC,
        supportedVersions: [agentcore.MCPProtocolVersion.MCP_2025_03_26],
      }),
      policyEngineConfiguration: {
        policyEngine,
        mode: agentcore.PolicyEngineMode.ENFORCE,
      },
    });

    gateway.addLambdaTarget("OrgTools", {
      gatewayTargetName: "mock-org-tools",
      description: "Customers, invoices, tickets, refunds, replies",
      lambdaFunction: toolsFn,
      toolSchema: agentcore.ToolSchema.fromInline([
        {
          name: "lookup_customer",
          description: "Look up a customer by email",
          inputSchema: {
            type: agentcore.SchemaDefinitionType.OBJECT,
            properties: { email: { type: agentcore.SchemaDefinitionType.STRING } },
            required: ["email"],
          },
        },
        {
          name: "get_customer_invoices",
          description: "List invoices for a customer",
          inputSchema: {
            type: agentcore.SchemaDefinitionType.OBJECT,
            properties: { customer_id: { type: agentcore.SchemaDefinitionType.STRING } },
            required: ["customer_id"],
          },
        },
        {
          name: "create_support_ticket",
          description: "Open a support ticket",
          inputSchema: {
            type: agentcore.SchemaDefinitionType.OBJECT,
            properties: {
              customer_id: { type: agentcore.SchemaDefinitionType.STRING },
              priority: { type: agentcore.SchemaDefinitionType.STRING },
              summary: { type: agentcore.SchemaDefinitionType.STRING },
            },
            required: ["customer_id", "priority", "summary"],
          },
        },
        {
          name: "issue_refund",
          description: "Issue a governed refund",
          inputSchema: {
            type: agentcore.SchemaDefinitionType.OBJECT,
            properties: {
              invoice_id: { type: agentcore.SchemaDefinitionType.STRING },
              amount: { type: agentcore.SchemaDefinitionType.NUMBER },
              reason: { type: agentcore.SchemaDefinitionType.STRING },
            },
            required: ["invoice_id", "amount", "reason"],
          },
        },
        {
          name: "draft_customer_reply",
          description: "Draft a customer reply",
          inputSchema: {
            type: agentcore.SchemaDefinitionType.OBJECT,
            properties: {
              customer_email: { type: agentcore.SchemaDefinitionType.STRING },
              subject: { type: agentcore.SchemaDefinitionType.STRING },
              body: { type: agentcore.SchemaDefinitionType.STRING },
            },
            required: ["customer_email", "subject", "body"],
          },
        },
      ]),
    });

    const cedar = [
      `permit(principal, action == AgentCore::Action::"mock-org-tools___lookup_customer", resource == AgentCore::Gateway::"${gateway.gatewayArn}");`,
      `permit(principal, action == AgentCore::Action::"mock-org-tools___get_customer_invoices", resource == AgentCore::Gateway::"${gateway.gatewayArn}");`,
      `permit(principal, action == AgentCore::Action::"mock-org-tools___create_support_ticket", resource == AgentCore::Gateway::"${gateway.gatewayArn}");`,
      `permit(principal, action == AgentCore::Action::"mock-org-tools___draft_customer_reply", resource == AgentCore::Gateway::"${gateway.gatewayArn}");`,
      `permit(principal, action == AgentCore::Action::"mock-org-tools___issue_refund", resource == AgentCore::Gateway::"${gateway.gatewayArn}") when { context.input.amount <= 200 };`,
      `forbid(principal, action == AgentCore::Action::"mock-org-tools___issue_refund", resource == AgentCore::Gateway::"${gateway.gatewayArn}") when { context.input.amount > 200 };`,
    ];

    cedar.forEach((statement, index) => {
      policyEngine.addPolicy(`StudioPolicy${index + 1}`, {
        statement: agentcore.PolicyStatement.fromCedar(statement),
        validationMode: agentcore.PolicyValidationMode.IGNORE_ALL_FINDINGS,
      });
    });

    const runtime = new agentcore.Runtime(this, "StudioRuntime", {
      runtimeName: "studio_agent",
      agentRuntimeArtifact: agentcore.AgentRuntimeArtifact.fromAsset(
        path.join(__dirname, "../../../agentcore/agent"),
      ),
      environmentVariables: {
        MODEL_ID: "us.anthropic.claude-sonnet-4-5-20250929-v1:0",
        GUARDRAIL_ID: guardrailResource.attrGuardrailId,
        GATEWAY_URL: gateway.gatewayUrl ?? "",
      },
    });

    runtime.role.addToPrincipalPolicy(
      new iam.PolicyStatement({
        actions: ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream", "bedrock:ApplyGuardrail"],
        resources: ["*"],
      }),
    );

    new agentcore.OnlineEvaluationConfig(this, "StudioEval", {
      onlineEvaluationConfigName: "studio_online_eval",
      evaluators: [
        agentcore.EvaluatorSelector.builtin(agentcore.BuiltinEvaluator.CORRECTNESS),
        agentcore.EvaluatorSelector.builtin(agentcore.BuiltinEvaluator.HELPFULNESS),
        agentcore.EvaluatorSelector.builtin(agentcore.BuiltinEvaluator.HARMFULNESS),
        agentcore.EvaluatorSelector.builtin(agentcore.BuiltinEvaluator.TOOL_SELECTION_ACCURACY),
      ],
      dataSource: agentcore.DataSourceConfig.fromCloudWatchLogs({
        logGroupNames: [logGroup.logGroupName],
        serviceNames: ["studio_agent.default"],
      }),
      samplingPercentage: 10,
    });

    new budgets.CfnBudget(this, "FreeTierBudget", {
      budget: {
        budgetName: "agentcore-studio-free-tier",
        budgetType: "COST",
        timeUnit: "MONTHLY",
        budgetLimit: { amount: 20, unit: "USD" },
      },
    });

    const workflow = createEmailWorkflow(this, {
      guardrailId: guardrailResource.attrGuardrailId,
      guardrailVersion: guardrailVersion.attrVersion,
      runtimeArn: runtime.agentRuntimeArn,
      gatewayUrl: gateway.gatewayUrl ?? "",
    });

    new cdk.CfnOutput(this, "GatewayUrl", { value: gateway.gatewayUrl ?? "pending" });
    new cdk.CfnOutput(this, "RuntimeArn", { value: runtime.agentRuntimeArn });
    new cdk.CfnOutput(this, "GuardrailId", { value: guardrailResource.attrGuardrailId });
    new cdk.CfnOutput(this, "StateMachineArn", { value: workflow.stateMachine.stateMachineArn });
    new cdk.CfnOutput(this, "ApprovalsTableName", { value: workflow.approvalsTable.tableName });
  }
}
