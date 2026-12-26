"use client";

import { useEffect, useMemo, useState } from "react";
import { api, API_BASE } from "@/lib/api";
import type { PresetEmail, RunResult, TabId, Workflow } from "@/lib/types";

const TABS: { id: TabId; label: string }[] = [
  { id: "workflow", label: "Workflow Builder" },
  { id: "playground", label: "Live Playground & Trace" },
  { id: "governance", label: "Governance & Security" },
  { id: "evals", label: "Evals & Performance" },
  { id: "publish", label: "Publish & Export" },
];

export default function StudioPage() {
  const [tab, setTab] = useState<TabId>("playground");
  const [mode, setMode] = useState("local");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<{ mode: string }>("/health")
      .then((h) => setMode(h.mode))
      .catch(() => setError("API is not reachable. Start the backend on port 8000."));
  }, []);

  return (
    <div className="min-h-screen">
      <header className="border-b border-line px-6 py-4 flex items-center justify-between">
        <div>
          <div className="text-xs uppercase tracking-[0.2em] text-accent">Amazon Bedrock AgentCore</div>
          <h1 className="text-xl font-semibold">AgentCore Studio</h1>
        </div>
        <div className="flex items-center gap-3 text-sm text-mist">
          <span className="rounded-full border border-line px-3 py-1">
            {mode === "aws" ? "AWS mode" : "Local demo · $0"}
          </span>
        </div>
      </header>

      <nav className="border-b border-line px-6 flex gap-1 overflow-x-auto">
        {TABS.map((item) => (
          <button
            key={item.id}
            onClick={() => setTab(item.id)}
            className={`px-4 py-3 text-sm border-b-2 ${
              tab === item.id ? "border-accent text-white" : "border-transparent text-mist"
            }`}
          >
            {item.label}
          </button>
        ))}
      </nav>

      <main className="p-6">
        {error && <div className="mb-4 rounded border border-danger/40 bg-danger/10 px-4 py-3 text-sm">{error}</div>}
        {tab === "workflow" && <WorkflowTab />}
        {tab === "playground" && <PlaygroundTab />}
        {tab === "governance" && <GovernanceTab />}
        {tab === "evals" && <EvalsTab />}
        {tab === "publish" && <PublishTab />}
      </main>
    </div>
  );
}

function WorkflowTab() {
  const [workflow, setWorkflow] = useState<Workflow | null>(null);
  const [templates, setTemplates] = useState<Workflow[]>([]);
  const [exportText, setExportText] = useState("");
  const [fmt, setFmt] = useState<"json" | "yaml">("json");

  useEffect(() => {
    api<{ workflow: Workflow; templates: Workflow[] }>("/api/workflows").then((data) => {
      setWorkflow(data.workflow);
      setTemplates(data.templates);
    });
  }, []);

  async function save() {
    if (!workflow) return;
    await api("/api/workflows", { method: "PUT", body: JSON.stringify({ workflow }) });
  }

  async function exportWorkflow(nextFmt: "json" | "yaml") {
    setFmt(nextFmt);
    const data = await api<{ content: string }>(`/api/workflows/export?fmt=${nextFmt}`);
    setExportText(data.content);
  }

  if (!workflow) return <p className="text-mist">Loading workflow…</p>;

  return (
    <div className="grid gap-6 lg:grid-cols-[1.4fr_1fr]">
      <section className="rounded-xl border border-line bg-panel p-5">
        <div className="flex items-center justify-between mb-4">
          <div>
            <h2 className="text-lg font-medium">{workflow.name}</h2>
            <p className="text-sm text-mist">{workflow.description}</p>
          </div>
          <button onClick={save} className="rounded bg-accent px-3 py-2 text-sm text-ink font-medium">
            Save workflow
          </button>
        </div>
        <div className="flex flex-wrap gap-2 mb-5">
          {templates.map((tpl) => (
            <button
              key={tpl.id}
              onClick={() => setWorkflow(tpl)}
              className="rounded border border-line px-3 py-1 text-xs text-mist hover:text-white"
            >
              {tpl.name}
            </button>
          ))}
        </div>
        <ol className="space-y-3">
          {workflow.steps.map((step, index) => (
            <li key={step.id} className="rounded-lg border border-line p-4">
              <div className="flex items-center gap-3">
                <span className="text-accent font-mono text-xs">{String(index + 1).padStart(2, "0")}</span>
                <input
                  className="flex-1 rounded px-2 py-1"
                  value={step.label}
                  onChange={(e) => {
                    const steps = workflow.steps.map((s) =>
                      s.id === step.id ? { ...s, label: e.target.value } : s
                    );
                    setWorkflow({ ...workflow, steps });
                  }}
                />
                <span className="text-xs uppercase tracking-wide text-mist">{step.type}</span>
              </div>
            </li>
          ))}
        </ol>
      </section>
      <section className="rounded-xl border border-line bg-panel p-5">
        <h3 className="font-medium mb-3">Export</h3>
        <div className="flex gap-2 mb-3">
          <button onClick={() => exportWorkflow("json")} className="rounded border border-line px-3 py-1 text-sm">
            JSON
          </button>
          <button onClick={() => exportWorkflow("yaml")} className="rounded border border-line px-3 py-1 text-sm">
            YAML
          </button>
        </div>
        <textarea className="w-full h-80 rounded p-3 font-mono text-xs" readOnly value={exportText || `Export as ${fmt.toUpperCase()} to preview.`} />
      </section>
    </div>
  );
}

function PlaygroundTab() {
  const [presets, setPresets] = useState<PresetEmail[]>([]);
  const [email, setEmail] = useState<PresetEmail | null>(null);
  const [run, setRun] = useState<RunResult | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api<{ presets: PresetEmail[] }>("/api/presets").then((data) => {
      setPresets(data.presets);
      setEmail(data.presets[0]);
    });
  }, []);

  async function execute() {
    if (!email) return;
    setBusy(true);
    try {
      const result = await api<RunResult>("/api/runs", { method: "POST", body: JSON.stringify(email) });
      setRun(result);
    } finally {
      setBusy(false);
    }
  }

  async function decide(kind: "approve" | "reject") {
    if (!run) return;
    const result = await api<RunResult>(`/api/runs/${run.id}/${kind}`, { method: "POST" });
    setRun(result);
  }

  return (
    <div className="grid gap-6 xl:grid-cols-[0.9fr_1.1fr]">
      <section className="rounded-xl border border-line bg-panel p-5">
        <h2 className="text-lg font-medium mb-3">Email simulator</h2>
        <div className="flex flex-wrap gap-2 mb-4">
          {presets.map((preset) => (
            <button
              key={preset.id}
              onClick={() => setEmail(preset)}
              className={`rounded border px-3 py-1 text-xs ${
                email?.id === preset.id ? "border-accent text-white" : "border-line text-mist"
              }`}
            >
              {preset.title}
            </button>
          ))}
        </div>
        {email && (
          <div className="space-y-3">
            <input className="w-full rounded px-3 py-2" value={email.from_email} onChange={(e) => setEmail({ ...email, from_email: e.target.value })} />
            <input className="w-full rounded px-3 py-2" value={email.subject} onChange={(e) => setEmail({ ...email, subject: e.target.value })} />
            <textarea className="w-full h-48 rounded px-3 py-2" value={email.body} onChange={(e) => setEmail({ ...email, body: e.target.value })} />
            <button onClick={execute} disabled={busy} className="rounded bg-accent px-4 py-2 text-ink font-medium">
              {busy ? "Running…" : "Run governed workflow"}
            </button>
          </div>
        )}
      </section>

      <section className="rounded-xl border border-line bg-panel p-5 space-y-4">
        <h2 className="text-lg font-medium">Execution timeline</h2>
        {!run && <p className="text-mist text-sm">Run a preset to see guardrails, tool calls, Cedar decisions, and spans.</p>}
        {run && (
          <>
            <div className="grid grid-cols-2 md:grid-cols-4 gap-3 text-sm">
              <Stat label="Status" value={run.status} />
              <Stat label="Policy" value={run.policy_decision} />
              <Stat label="Latency" value={`${run.trace.duration_ms} ms`} />
              <Stat label="Tokens" value={String(run.trace.token_count)} />
            </div>
            <div className="text-sm">
              Guardrails: {run.guardrails.blocked ? "blocked" : "allowed"}
              {run.guardrails.findings.length > 0 && (
                <span className="text-mist"> · {run.guardrails.findings.join(", ")}</span>
              )}
            </div>
            {run.status === "pending_approval" && (
              <div className="rounded border border-warn/40 bg-warn/10 p-3 flex items-center justify-between">
                <span>Refund exceeds $200 and is waiting for a human decision.</span>
                <div className="flex gap-2">
                  <button onClick={() => decide("approve")} className="rounded bg-accent px-3 py-1 text-ink text-sm">Approve</button>
                  <button onClick={() => decide("reject")} className="rounded border border-line px-3 py-1 text-sm">Reject</button>
                </div>
              </div>
            )}
            <ol className="space-y-2">
              {run.timeline.map((step, i) => (
                <li key={i} className="rounded border border-line px-3 py-2 text-sm">
                  <div className="font-medium">{step.title}</div>
                  {step.detail && <div className="text-mist">{step.detail}</div>}
                </li>
              ))}
            </ol>
            <div>
              <h3 className="font-medium mb-2">OpenTelemetry spans</h3>
              <div className="space-y-1 font-mono text-xs">
                {run.trace.spans.map((span) => (
                  <div key={span.name + span.duration_ms} className="flex justify-between border-b border-line/60 py-1">
                    <span>{span.name}</span>
                    <span className="text-mist">{span.duration_ms} ms</span>
                  </div>
                ))}
              </div>
            </div>
            {run.reply?.body && (
              <div>
                <h3 className="font-medium mb-2">Draft reply</h3>
                <pre className="whitespace-pre-wrap rounded border border-line p-3 text-sm">{run.reply.body}</pre>
              </div>
            )}
          </>
        )}
      </section>
    </div>
  );
}

function GovernanceTab() {
  const [source, setSource] = useState("");
  const [guardrails, setGuardrails] = useState({
    pii_redaction: true,
    prompt_injection_shield: true,
    denied_topics: true,
  });
  const [tool, setTool] = useState("issue_refund");
  const [invoice, setInvoice] = useState("INV-1042");
  const [amount, setAmount] = useState("120");
  const [decision, setDecision] = useState<string>("");

  useEffect(() => {
    api<{ source: string }>("/api/policies").then((d) => setSource(d.source));
    api<typeof guardrails>("/api/guardrails").then(setGuardrails);
  }, []);

  async function savePolicies() {
    await api("/api/policies", { method: "PUT", body: JSON.stringify({ source }) });
  }

  async function saveGuardrails(next: typeof guardrails) {
    setGuardrails(next);
    await api("/api/guardrails", { method: "PUT", body: JSON.stringify(next) });
  }

  async function testPolicy() {
    const result = await api<{ decision: string; reason: string }>("/api/policies/test", {
      method: "POST",
      body: JSON.stringify({
        tool,
        arguments: { invoice_id: invoice, amount: Number(amount), reason: "policy tester", email: "maya.chen@northwind.example", customer_id: "cus_maya" },
      }),
    });
    setDecision(`${result.decision} — ${result.reason}`);
  }

  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <section className="rounded-xl border border-line bg-panel p-5">
        <div className="flex justify-between mb-3">
          <h2 className="text-lg font-medium">Cedar policies</h2>
          <button onClick={savePolicies} className="rounded bg-accent px-3 py-1 text-sm text-ink">Save</button>
        </div>
        <textarea className="w-full h-[28rem] rounded p-3 font-mono text-xs" value={source} onChange={(e) => setSource(e.target.value)} />
      </section>
      <div className="space-y-6">
        <section className="rounded-xl border border-line bg-panel p-5">
          <h2 className="text-lg font-medium mb-3">Guardrails</h2>
          {(
            [
              ["pii_redaction", "PII redaction"],
              ["prompt_injection_shield", "Prompt injection shield"],
              ["denied_topics", "Denied topics"],
            ] as const
          ).map(([key, label]) => (
            <label key={key} className="flex items-center justify-between py-2 border-b border-line text-sm">
              {label}
              <input
                type="checkbox"
                checked={guardrails[key]}
                onChange={(e) => saveGuardrails({ ...guardrails, [key]: e.target.checked })}
              />
            </label>
          ))}
        </section>
        <section className="rounded-xl border border-line bg-panel p-5 space-y-3">
          <h2 className="text-lg font-medium">Policy tester</h2>
          <select className="w-full rounded px-3 py-2" value={tool} onChange={(e) => setTool(e.target.value)}>
            <option>lookup_customer</option>
            <option>get_customer_invoices</option>
            <option>create_support_ticket</option>
            <option>issue_refund</option>
            <option>draft_customer_reply</option>
          </select>
          <input className="w-full rounded px-3 py-2" value={invoice} onChange={(e) => setInvoice(e.target.value)} />
          <input className="w-full rounded px-3 py-2" value={amount} onChange={(e) => setAmount(e.target.value)} />
          <button onClick={testPolicy} className="rounded border border-line px-3 py-2 text-sm">Evaluate</button>
          {decision && <p className="text-sm text-accent">{decision}</p>}
        </section>
      </div>
    </div>
  );
}

function EvalsTab() {
  const [report, setReport] = useState<any>(null);
  const [bench, setBench] = useState<any>(null);
  const [busy, setBusy] = useState(false);

  async function run() {
    setBusy(true);
    try {
      setReport(await api("/api/evals/run", { method: "POST" }));
      setBench(await api("/api/benchmark", { method: "POST" }));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-lg font-medium">Golden dataset</h2>
          <p className="text-sm text-mist">Policy compliance must stay at 100%. Quality gate is 85%.</p>
        </div>
        <button onClick={run} disabled={busy} className="rounded bg-accent px-4 py-2 text-ink font-medium">
          {busy ? "Running…" : "Run evals"}
        </button>
      </div>
      {report && (
        <div className="grid md:grid-cols-4 gap-3">
          <Stat label="Policy" value={`${Math.round(report.policy_compliance * 100)}%`} />
          <Stat label="Quality" value={`${Math.round(report.quality * 100)}%`} />
          <Stat label="Tool accuracy" value={`${Math.round(report.tool_call_accuracy * 100)}%`} />
          <Stat label="Gate" value={report.passed ? "PASS" : "FAIL"} />
        </div>
      )}
      {bench && (
        <div className="grid md:grid-cols-4 gap-3">
          <Stat label="p50" value={`${bench.latency_ms.p50} ms`} />
          <Stat label="p95" value={`${bench.latency_ms.p95} ms`} />
          <Stat label="p99" value={`${bench.latency_ms.p99} ms`} />
          <Stat label="Throughput" value={`${bench.throughput_rps} rps`} />
        </div>
      )}
      {report && (
        <div className="rounded-xl border border-line overflow-hidden">
          <table className="w-full text-sm">
            <thead className="bg-panel text-mist">
              <tr>
                <th className="text-left p-3">Case</th>
                <th className="text-left p-3">Policy</th>
                <th className="text-left p-3">Quality</th>
                <th className="text-left p-3">Diffs</th>
              </tr>
            </thead>
            <tbody>
              {report.results.map((row: any) => (
                <tr key={row.id} className="border-t border-line">
                  <td className="p-3 font-mono text-xs">{row.id}</td>
                  <td className="p-3">{row.policy_ok ? "pass" : "fail"}</td>
                  <td className="p-3">{row.quality_ok ? "pass" : "fail"}</td>
                  <td className="p-3 text-mist">{row.diffs.join("; ") || "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

function PublishTab() {
  const [bundle, setBundle] = useState<any>(null);

  async function publish() {
    setBundle(await api("/api/publish", { method: "POST" }));
  }

  const cli = useMemo(() => (bundle?.cli || []).join("\n"), [bundle]);

  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <section className="rounded-xl border border-line bg-panel p-5 space-y-4">
        <h2 className="text-lg font-medium">Validate and publish</h2>
        <p className="text-sm text-mist">
          Checks the workflow, Cedar policies, and guardrails, then emits an AgentCore CLI + CDK bundle.
        </p>
        <button onClick={publish} className="rounded bg-accent px-4 py-2 text-ink font-medium">
          Generate deploy bundle
        </button>
        {bundle && (
          <div className="text-sm space-y-2">
            <div>Validated: {bundle.validated ? "yes" : "no"}</div>
            <pre className="rounded border border-line p-3 font-mono text-xs whitespace-pre-wrap">{cli}</pre>
            <a className="inline-block rounded border border-line px-3 py-2" href={`${API_BASE}/api/publish/bundle`}>
              Download zip
            </a>
          </div>
        )}
      </section>
      <section className="rounded-xl border border-line bg-panel p-5">
        <h2 className="text-lg font-medium mb-3">Share config</h2>
        <pre className="rounded border border-line p-3 font-mono text-xs whitespace-pre-wrap">
          {JSON.stringify(bundle?.share || { title: "AgentCore Studio showcase" }, null, 2)}
        </pre>
      </section>
    </div>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg border border-line bg-ink px-3 py-2">
      <div className="text-xs text-mist">{label}</div>
      <div className="font-medium">{value}</div>
    </div>
  );
}
