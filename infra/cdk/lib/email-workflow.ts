import * as path from "path";
import * as cdk from "aws-cdk-lib";
import * as dynamodb from "aws-cdk-lib/aws-dynamodb";
import * as iam from "aws-cdk-lib/aws-iam";
import * as lambda from "aws-cdk-lib/aws-lambda";
import * as logs from "aws-cdk-lib/aws-logs";
import * as sfn from "aws-cdk-lib/aws-stepfunctions";
import * as tasks from "aws-cdk-lib/aws-stepfunctions-tasks";
import { Construct } from "constructs";

export interface EmailWorkflowProps {
  guardrailId: string;
  guardrailVersion: string;
  runtimeArn: string;
  gatewayUrl: string;
}

export interface EmailWorkflowResources {
  stateMachine: sfn.StateMachine;
  approvalsTable: dynamodb.Table;
}

export function createEmailWorkflow(
  scope: Construct,
  props: EmailWorkflowProps,
): EmailWorkflowResources {
  const approvalsTable = new dynamodb.Table(scope, "ApprovalsTable", {
    tableName: "agentcore-studio-approvals",
    partitionKey: { name: "approval_id", type: dynamodb.AttributeType.STRING },
    billingMode: dynamodb.BillingMode.PAY_PER_REQUEST,
    removalPolicy: cdk.RemovalPolicy.DESTROY,
    pointInTimeRecoverySpecification: { pointInTimeRecoveryEnabled: false },
  });
  approvalsTable.addGlobalSecondaryIndex({
    indexName: "status-index",
    partitionKey: { name: "status", type: dynamodb.AttributeType.STRING },
    sortKey: { name: "created_at", type: dynamodb.AttributeType.STRING },
  });
  approvalsTable.addGlobalSecondaryIndex({
    indexName: "executionArn-index",
    partitionKey: { name: "execution_arn", type: dynamodb.AttributeType.STRING },
  });

  const workflowLogs = new logs.LogGroup(scope, "EmailWorkflowLogs", {
    logGroupName: "/aws/vendedlogs/states/agentcore-studio-email-workflow",
    retention: logs.RetentionDays.ONE_WEEK,
    removalPolicy: cdk.RemovalPolicy.DESTROY,
  });

  const code = lambda.Code.fromAsset(path.join(__dirname, "../lambda/email_workflow"));
  const commonEnv = {
    GUARDRAIL_ID: props.guardrailId,
    GUARDRAIL_VERSION: props.guardrailVersion,
    AGENTCORE_RUNTIME_ARN: props.runtimeArn,
    GATEWAY_URL: props.gatewayUrl,
    APPROVALS_TABLE_NAME: approvalsTable.tableName,
  };

  const makeFn = (id: string, handler: string, description: string) =>
    new lambda.Function(scope, id, {
      runtime: lambda.Runtime.PYTHON_3_12,
      handler,
      code,
      timeout: cdk.Duration.seconds(30),
      memorySize: 256,
      description,
      environment: commonEnv,
    });

  const applyGuardrailsFn = makeFn(
    "ApplyGuardrailsFn",
    "apply_guardrails.handler",
    "Apply Bedrock Guardrails and local input safety checks",
  );
  const evaluateFn = makeFn(
    "EvaluateAndLookupFn",
    "evaluate_and_lookup.handler",
    "Invoke AgentCore Runtime / Gateway tools and Cedar policy",
  );
  const waitFn = makeFn(
    "WaitForHumanApprovalFn",
    "wait_for_approval.handler",
    "Persist waitForTaskToken callback data to DynamoDB",
  );
  const executeFn = makeFn(
    "ExecuteApprovedActionFn",
    "execute_action.handler",
    "Execute the governed action and draft the customer reply",
  );
  const rejectFn = makeFn(
    "RejectBlockedEmailFn",
    "reject_blocked.handler",
    "Record a blocked inbound email",
  );
  const humanRejectFn = makeFn(
    "RejectedByHumanFn",
    "rejected_by_human.handler",
    "Record a human rejection after SendTaskFailure",
  );
  const auditFn = makeFn(
    "RecordAuditAndMetricsFn",
    "record_audit.handler",
    "Emit structured CloudWatch audit metrics",
  );

  applyGuardrailsFn.addToRolePolicy(
    new iam.PolicyStatement({
      actions: ["bedrock:ApplyGuardrail"],
      resources: ["*"],
    }),
  );
  evaluateFn.addToRolePolicy(
    new iam.PolicyStatement({
      actions: [
        "bedrock-agentcore:InvokeAgentRuntime",
        "bedrock:InvokeModel",
        "bedrock:ApplyGuardrail",
      ],
      resources: ["*"],
    }),
  );
  approvalsTable.grantReadWriteData(waitFn);
  approvalsTable.grantReadWriteData(executeFn);
  approvalsTable.grantReadWriteData(humanRejectFn);

  const lambdaStep = (id: string, fn: lambda.Function) =>
    new tasks.LambdaInvoke(scope, id, {
      lambdaFunction: fn,
      payloadResponseOnly: true,
      resultPath: "$",
    });

  const stampExecution = new sfn.Pass(scope, "StampExecution", {
    parameters: {
      "email.$": "$.email",
      "executionArn.$": "$$.Execution.Id",
      "startedAt.$": "$$.Execution.StartTime",
    },
  });

  const applyGuardrails = lambdaStep("ApplyGuardrails", applyGuardrailsFn);
  const evaluateAndLookup = lambdaStep("EvaluateAndLookup", evaluateFn);
  const executeApproved = lambdaStep("ExecuteApprovedAction", executeFn);
  const rejectBlocked = lambdaStep("RejectBlockedEmail", rejectFn);
  const rejectedByHuman = lambdaStep("RejectedByHuman", humanRejectFn);
  const recordAudit = lambdaStep("RecordAuditAndMetrics", auditFn);

  const waitForApproval = new tasks.LambdaInvoke(scope, "WaitForHumanApproval", {
    lambdaFunction: waitFn,
    integrationPattern: sfn.IntegrationPattern.WAIT_FOR_TASK_TOKEN,
    payload: sfn.TaskInput.fromObject({
      taskToken: sfn.JsonPath.taskToken,
      "executionArn.$": "$.executionArn",
      "state.$": "$",
    }),
    resultPath: "$",
    taskTimeout: sfn.Timeout.duration(cdk.Duration.days(7)),
  });
  waitForApproval.addCatch(rejectedByHuman, {
    errors: ["States.ALL"],
    resultPath: "$.error",
  });

  const choice = new sfn.Choice(scope, "PolicyDecisionChoice")
    .when(sfn.Condition.stringEquals("$.policyDecision", "BLOCK"), rejectBlocked)
    .when(sfn.Condition.stringEquals("$.policyDecision", "REQUIRE_APPROVAL"), waitForApproval)
    .otherwise(executeApproved);

  rejectBlocked.next(recordAudit);
  executeApproved.next(recordAudit);
  rejectedByHuman.next(recordAudit);
  waitForApproval.next(executeApproved);

  const definition = stampExecution
    .next(applyGuardrails)
    .next(evaluateAndLookup)
    .next(choice);

  const stateMachine = new sfn.StateMachine(scope, "EmailWorkflow", {
    stateMachineName: "agentcore-studio-email-workflow",
    stateMachineType: sfn.StateMachineType.STANDARD,
    definitionBody: sfn.DefinitionBody.fromChainable(definition),
    timeout: cdk.Duration.days(7),
    tracingEnabled: true,
    logs: {
      destination: workflowLogs,
      level: sfn.LogLevel.ALL,
      includeExecutionData: true,
    },
  });

  return { stateMachine, approvalsTable };
}
