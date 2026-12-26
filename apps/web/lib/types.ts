export type SectionId = "builder" | "run" | "governance";

export type McpInfo = {
  name: string;
  stdio_command: string;
  stdio_module: string;
  http_url: string;
  auth: string;
  tools: string[];
};

export type ApprovalItem = {
  id: string;
  status: string;
  policy_decision: string;
  email?: { subject?: string; from_email?: string };
  refund?: { amount?: number };
  created_at?: string;
};

export type PresetEmail = {
  id: string;
  title: string;
  from_email: string;
  from_name: string;
  subject: string;
  body: string;
};

export type WorkflowStep = {
  id: string;
  type: string;
  label: string;
  config: Record<string, unknown>;
};

export type Workflow = {
  id: string;
  name: string;
  description: string;
  steps: WorkflowStep[];
};

export type RunResult = {
  id: string;
  status: string;
  intent: string;
  policy_decision: string;
  guardrails: {
    blocked: boolean;
    prompt_injection: boolean;
    pii_export: boolean;
    findings: string[];
    redacted_text: string;
  };
  timeline: { kind: string; title: string; detail?: string }[];
  tool_calls: {
    tool: string;
    decision: { decision: string; reason: string; policy_id?: string };
    output: unknown;
  }[];
  reply?: { subject?: string; body?: string };
  refund?: { ok?: boolean; status?: string; amount?: number; refund_id?: string };
  ticket?: { ticket_id?: string; priority?: string };
  trace: {
    trace_id: string;
    duration_ms: number;
    token_count: number;
    spans: {
      name: string;
      duration_ms: number;
      status: string;
      attributes: Record<string, unknown>;
    }[];
  };
  approval?: { required: boolean; granted: boolean };
};
