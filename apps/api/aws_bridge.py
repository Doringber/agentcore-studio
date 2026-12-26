"""AWS Step Functions execution adapter for AGENTCORE_MODE=aws."""

from __future__ import annotations

import json
import os
import time
import uuid
from decimal import Decimal
from typing import Any

LOCAL_BACKEND = "local-demo"
AWS_BACKEND = "aws-step-functions"


def current_mode() -> str:
    return (os.environ.get("AGENTCORE_MODE") or "local").strip().lower() or "local"


def execution_backend() -> str:
    return AWS_BACKEND if should_use_aws_workflow() else LOCAL_BACKEND


def state_machine_arn() -> str:
    return os.environ.get("STEP_FUNCTIONS_STATE_MACHINE_ARN", "").strip()


def approvals_table_name() -> str:
    return os.environ.get("APPROVALS_TABLE_NAME", "").strip()


def runtime_arn() -> str:
    return os.environ.get("AGENTCORE_RUNTIME_ARN", "").strip()


def poll_timeout_seconds() -> float:
    raw = os.environ.get("STEP_FUNCTIONS_POLL_TIMEOUT_SECONDS", "20").strip()
    try:
        return max(0.1, float(raw))
    except ValueError:
        return 20.0


def should_use_aws_workflow() -> bool:
    return current_mode() == "aws" and bool(state_machine_arn())


def should_use_aws_approvals() -> bool:
    return current_mode() == "aws" and bool(approvals_table_name())


def _client(service: str):
    import boto3

    region = os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION") or "us-west-2"
    return boto3.client(service, region_name=region)


def _table():
    import boto3

    region = os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION") or "us-west-2"
    return boto3.resource("dynamodb", region_name=region).Table(approvals_table_name())


def _native(value: Any) -> Any:
    if isinstance(value, Decimal):
        if value % 1 == 0:
            return int(value)
        return float(value)
    if isinstance(value, dict):
        return {k: _native(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_native(v) for v in value]
    return value


def _parse_output(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return {"raw": raw}
    return parsed if isinstance(parsed, dict) else {"value": parsed}


def _status_from_output(output: dict[str, Any], execution_status: str) -> str:
    status = str(output.get("status") or "").lower()
    decision = str(output.get("policyDecision") or output.get("policy_decision") or "")
    if status in {"blocked", "denied"} or decision == "BLOCK":
        return "blocked"
    if status == "pending_approval" or decision == "REQUIRE_APPROVAL":
        return "pending_approval"
    if status == "rejected":
        return "rejected"
    if execution_status == "SUCCEEDED":
        return status or "completed"
    if execution_status in {"FAILED", "TIMED_OUT", "ABORTED"}:
        return "blocked" if decision == "BLOCK" else "failed"
    return status or "running"


def _approval_for_execution(execution_arn: str) -> dict[str, Any] | None:
    if not approvals_table_name() or not execution_arn:
        return None
    table = _table()
    try:
        response = table.query(
            IndexName="executionArn-index",
            KeyConditionExpression="execution_arn = :arn",
            ExpressionAttributeValues={":arn": execution_arn},
            Limit=1,
        )
        items = response.get("Items") or []
        if items:
            return _native(items[0])
    except Exception:
        pass
    scan = table.scan(
        FilterExpression="execution_arn = :arn",
        ExpressionAttributeValues={":arn": execution_arn},
    )
    items = scan.get("Items") or []
    return _native(items[0]) if items else None


def _public_approval(item: dict[str, Any]) -> dict[str, Any]:
    email = item.get("email") or {}
    refund = item.get("proposed_refund") or {}
    status = item.get("status") or "pending"
    mapped = {
        "pending": "pending_approval",
        "approved": "approved",
        "rejected": "rejected",
    }.get(status, status)
    return {
        "approval_id": item.get("approval_id"),
        "status": mapped if status == "pending" else status,
        "policy_decision": item.get("policy_decision") or "REQUIRE_APPROVAL",
        "subject": item.get("subject") or email.get("subject"),
        "from_email": item.get("from_email") or email.get("from_email"),
        "amount": item.get("amount") if item.get("amount") is not None else refund.get("amount"),
        "created_at": item.get("created_at"),
        "execution_arn": item.get("execution_arn"),
        "execution_backend": AWS_BACKEND,
    }


def run_email_workflow(email: dict[str, Any]) -> dict[str, Any]:
    sfn = _client("stepfunctions")
    name = f"studio-{uuid.uuid4().hex[:20]}"
    started = sfn.start_execution(
        stateMachineArn=state_machine_arn(),
        name=name,
        input=json.dumps({"email": email, "source": "agentcore-studio"}),
    )
    execution_arn = started["executionArn"]
    deadline = time.time() + poll_timeout_seconds()
    last_desc: dict[str, Any] = {}
    approval: dict[str, Any] | None = None

    while time.time() <= deadline:
        last_desc = sfn.describe_execution(executionArn=execution_arn)
        execution_status = last_desc.get("status") or "RUNNING"
        approval = _approval_for_execution(execution_arn)
        if approval and approval.get("status") == "pending":
            output = _parse_output(last_desc.get("output"))
            return _workflow_result(
                email=email,
                execution_arn=execution_arn,
                status="pending_approval",
                output=output,
                approval=approval,
                execution_status=execution_status,
            )
        if execution_status != "RUNNING":
            output = _parse_output(last_desc.get("output") or last_desc.get("cause"))
            return _workflow_result(
                email=email,
                execution_arn=execution_arn,
                status=_status_from_output(output, execution_status),
                output=output,
                approval=approval,
                execution_status=execution_status,
            )
        time.sleep(0.4)

    output = _parse_output(last_desc.get("output"))
    approval = approval or _approval_for_execution(execution_arn)
    status = "pending_approval" if approval and approval.get("status") == "pending" else "running"
    return _workflow_result(
        email=email,
        execution_arn=execution_arn,
        status=status,
        output=output,
        approval=approval,
        execution_status=last_desc.get("status") or "RUNNING",
    )


def _workflow_result(
    *,
    email: dict[str, Any],
    execution_arn: str,
    status: str,
    output: dict[str, Any],
    approval: dict[str, Any] | None,
    execution_status: str,
) -> dict[str, Any]:
    reply = output.get("reply") or {}
    pending = status == "pending_approval"
    approval_id = (approval or {}).get("approval_id") or output.get("approval_id")
    policy = (
        output.get("policyDecision")
        or output.get("policy_decision")
        or ("REQUIRE_APPROVAL" if pending else "ALLOW")
    )
    if status == "blocked":
        policy = "BLOCK"
    return {
        "run_id": approval_id or execution_arn,
        "status": status,
        "intent": output.get("intent"),
        "policy_decision": policy,
        "guardrails": output.get("guardrails"),
        "tool_calls": output.get("tool_calls") or [],
        "approval_id": approval_id if pending else None,
        "draft_reply": reply.get("body") if isinstance(reply, dict) else reply,
        "reply_subject": reply.get("subject") if isinstance(reply, dict) else None,
        "refund": output.get("refund") or (approval or {}).get("proposed_refund"),
        "ticket": output.get("ticket"),
        "email": email,
        "executionArn": execution_arn,
        "execution_arn": execution_arn,
        "execution_status": execution_status,
        "execution_backend": AWS_BACKEND,
        "output": output,
    }


def list_approvals(status: str = "pending") -> list[dict[str, Any]]:
    table = _table()
    wanted = (status or "pending").lower()
    items: list[dict[str, Any]] = []
    if wanted == "pending":
        try:
            response = table.query(
                IndexName="status-index",
                KeyConditionExpression="#s = :s",
                ExpressionAttributeNames={"#s": "status"},
                ExpressionAttributeValues={":s": "pending"},
            )
            items = [_native(item) for item in response.get("Items") or []]
        except Exception:
            scan = table.scan(
                FilterExpression="#s = :s",
                ExpressionAttributeNames={"#s": "status"},
                ExpressionAttributeValues={":s": "pending"},
            )
            items = [_native(item) for item in scan.get("Items") or []]
    else:
        scan = table.scan()
        items = [_native(item) for item in scan.get("Items") or []]
        if wanted not in {"all", ""}:
            mapped = "pending" if wanted in {"pending", "pending_approval"} else wanted
            items = [item for item in items if item.get("status") == mapped]
    return [_public_approval(item) for item in items]


def decide_approval(approval_id: str, decision: str, note: str | None = None) -> dict[str, Any]:
    choice = (decision or "").strip().lower()
    if choice not in {"approve", "reject"}:
        raise ValueError("decision must be 'approve' or 'reject'")
    table = _table()
    response = table.get_item(Key={"approval_id": approval_id})
    item = _native(response.get("Item") or {})
    if not item:
        raise ValueError(f"Unknown approval_id: {approval_id}")
    if item.get("status") != "pending":
        raise ValueError(f"Approval {approval_id} is not pending")
    token = item.get("task_token")
    if not token:
        raise ValueError(f"Approval {approval_id} is missing a task token")

    sfn = _client("stepfunctions")
    workflow_state = dict(item.get("workflow_state") or {})
    workflow_state.update(
        {
            "approval_id": approval_id,
            "email": item.get("email") or workflow_state.get("email"),
            "proposed_refund": item.get("proposed_refund") or workflow_state.get("proposed_refund"),
            "intent": item.get("intent") or workflow_state.get("intent"),
            "guardrails": item.get("guardrails") or workflow_state.get("guardrails"),
            "evaluation": item.get("evaluation") or workflow_state.get("evaluation"),
            "executionArn": item.get("execution_arn"),
        }
    )

    if choice == "approve":
        output = {
            **workflow_state,
            "approvalGranted": True,
            "policyDecision": "ALLOW",
            "approval": {
                "decision": "approve",
                "note": note,
                "approval_id": approval_id,
            },
        }
        sfn.send_task_success(taskToken=token, output=json.dumps(output, default=str))
        new_status = "approved"
    else:
        sfn.send_task_failure(
            taskToken=token,
            error="HumanRejected",
            cause=(note or "Rejected by reviewer")[:256],
        )
        new_status = "rejected"

    table.update_item(
        Key={"approval_id": approval_id},
        UpdateExpression="SET #s = :s, decision_note = :n, decided_at = :d",
        ExpressionAttributeNames={"#s": "status"},
        ExpressionAttributeValues={
            ":s": new_status,
            ":n": note or "",
            ":d": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        },
    )

    result = {
        "approval_id": approval_id,
        "decision": choice,
        "note": note,
        "status": "completed" if choice == "approve" else "rejected",
        "policy_decision": "ALLOW" if choice == "approve" else "DENY",
        "execution_arn": item.get("execution_arn"),
        "executionArn": item.get("execution_arn"),
        "execution_backend": AWS_BACKEND,
        "refund": item.get("proposed_refund"),
    }

    execution_arn = item.get("execution_arn")
    if choice == "approve" and execution_arn:
        deadline = time.time() + min(poll_timeout_seconds(), 8)
        while time.time() <= deadline:
            desc = sfn.describe_execution(executionArn=execution_arn)
            if desc.get("status") != "RUNNING":
                output = _parse_output(desc.get("output"))
                result["status"] = _status_from_output(output, desc.get("status") or "")
                result["output"] = output
                result["refund"] = output.get("refund") or result.get("refund")
                result["draft_reply"] = (output.get("reply") or {}).get("body")
                result["policy_decision"] = output.get("policyDecision") or result["policy_decision"]
                break
            time.sleep(0.4)
    return result


def to_studio_run(result: dict[str, Any], email: dict[str, Any]) -> dict[str, Any]:
    """Map an AWS workflow result onto the Studio REST run shape."""
    status = result.get("status")
    reply_body = result.get("draft_reply")
    return {
        "id": result.get("approval_id") or result.get("run_id") or result.get("execution_arn"),
        "status": "denied" if status == "blocked" else status,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "email": email,
        "intent": result.get("intent"),
        "guardrails": result.get("guardrails") or {},
        "policy_decision": result.get("policy_decision"),
        "timeline": [],
        "tool_calls": result.get("tool_calls") or [],
        "customer": None,
        "invoices": None,
        "ticket": result.get("ticket"),
        "refund": result.get("refund"),
        "reply": {
            "body": reply_body,
            "subject": result.get("reply_subject"),
        },
        "trace": {"trace_id": result.get("execution_arn"), "spans": [], "duration_ms": 0},
        "approval": {
            "required": status == "pending_approval",
            "granted": False,
        },
        "executionArn": result.get("execution_arn"),
        "execution_backend": AWS_BACKEND,
        "output": result.get("output"),
    }
