"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { PresetEmail, RunResult } from "@/lib/types";
import { Stat, StatusBadge } from "@/components/ui";

export function RunApprovalsView() {
  const [presets, setPresets] = useState<PresetEmail[]>([]);
  const [email, setEmail] = useState<PresetEmail | null>(null);
  const [run, setRun] = useState<RunResult | null>(null);
  const [queue, setQueue] = useState<RunResult[]>([]);
  const [busy, setBusy] = useState(false);
  const [traceOpen, setTraceOpen] = useState(false);

  async function refreshQueue() {
    const data = await api<{ runs: RunResult[] }>("/api/runs");
    setQueue(data.runs.filter((item) => item.status === "pending_approval"));
  }

  useEffect(() => {
    api<{ presets: PresetEmail[] }>("/api/presets").then((data) => {
      setPresets(data.presets);
      setEmail(data.presets[0]);
    });
    refreshQueue().catch(() => undefined);
  }, []);

  async function execute() {
    if (!email) return;
    setBusy(true);
    try {
      const result = await api<RunResult>("/api/runs", { method: "POST", body: JSON.stringify(email) });
      setRun(result);
      setTraceOpen(false);
      await refreshQueue();
    } finally {
      setBusy(false);
    }
  }

  async function decide(kind: "approve" | "reject", runId?: string) {
    const id = runId || run?.id;
    if (!id) return;
    const result = await api<RunResult>(`/api/runs/${id}/${kind}`, { method: "POST" });
    setRun(result);
    await refreshQueue();
  }

  return (
    <div className="space-y-6">
      <section className="rounded-2xl border border-line bg-panel p-5">
        <div className="mb-5 flex flex-wrap items-end justify-between gap-4">
          <div>
            <h2 className="text-2xl font-semibold tracking-tight">Run a governed email</h2>
            <p className="mt-2 text-sm text-mist">Pick a scenario, edit the message if needed, then run the workflow.</p>
          </div>
          <button
            onClick={execute}
            disabled={busy || !email}
            className="rounded-lg bg-accent px-4 py-2 text-sm font-medium text-ink"
          >
            {busy ? "Running…" : "Run workflow"}
          </button>
        </div>
        <div className="mb-5 flex flex-wrap gap-2">
          {presets.map((preset) => (
            <button
              key={preset.id}
              onClick={() => setEmail(preset)}
              className={`rounded-full border px-3 py-1.5 text-xs ${
                email?.id === preset.id ? "border-accent text-white" : "border-line text-mist hover:text-white"
              }`}
            >
              {preset.title}
            </button>
          ))}
        </div>
        {email && (
          <div className="grid gap-3 md:grid-cols-2">
            <input
              className="rounded-lg px-3 py-2"
              value={email.from_email}
              onChange={(e) => setEmail({ ...email, from_email: e.target.value })}
            />
            <input
              className="rounded-lg px-3 py-2"
              value={email.subject}
              onChange={(e) => setEmail({ ...email, subject: e.target.value })}
            />
            <textarea
              className="min-h-24 rounded-lg px-3 py-2 md:col-span-2"
              value={email.body}
              onChange={(e) => setEmail({ ...email, body: e.target.value })}
            />
          </div>
        )}
      </section>

      <section className="rounded-2xl border border-line bg-panel p-5">
        <div className="mb-4 flex items-center justify-between gap-3">
          <h2 className="text-lg font-medium">Outcome</h2>
          {run && <StatusBadge value={run.status} />}
        </div>
        {!run && <p className="text-sm text-mist">Run a scenario to see the policy decision, guardrails, and draft reply.</p>}
        {run && (
          <div className="space-y-5">
            <div className="grid gap-3 md:grid-cols-4">
              <Stat label="Status" value={run.status} />
              <Stat label="Cedar policy" value={run.policy_decision} />
              <Stat label="Guardrails" value={run.guardrails.blocked ? "blocked" : "allowed"} />
              <Stat label="Latency" value={`${run.trace.duration_ms} ms`} />
            </div>
            {run.guardrails.findings.length > 0 && (
              <p className="text-sm text-mist">Findings: {run.guardrails.findings.join(", ")}</p>
            )}
            {run.status === "pending_approval" && (
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-warn/40 bg-warn/10 p-4">
                <span>Refund exceeds $200 and is waiting for a human decision.</span>
                <div className="flex gap-2">
                  <button onClick={() => decide("approve")} className="rounded-lg bg-accent px-3 py-1.5 text-sm text-ink">
                    Approve
                  </button>
                  <button onClick={() => decide("reject")} className="rounded-lg border border-line px-3 py-1.5 text-sm">
                    Reject
                  </button>
                </div>
              </div>
            )}
            {run.reply?.body && (
              <div>
                <h3 className="mb-2 font-medium">Draft reply</h3>
                <pre className="whitespace-pre-wrap rounded-xl border border-line bg-ink p-4 text-sm leading-6">
                  {run.reply.body}
                </pre>
              </div>
            )}
            <details
              className="rounded-xl border border-line bg-ink"
              open={traceOpen}
              onToggle={(event) => setTraceOpen((event.target as HTMLDetailsElement).open)}
            >
              <summary className="cursor-pointer px-4 py-3 text-sm font-medium">Execution Trace & OTel Spans</summary>
              <div className="space-y-5 border-t border-line px-4 py-4">
                <div>
                  <h3 className="mb-2 text-sm font-medium">Tool Call Timeline</h3>
                  <ol className="space-y-2">
                    {run.timeline.map((step, i) => (
                      <li key={i} className="rounded-lg border border-line px-3 py-2 text-sm">
                        <div className="font-medium">{step.title}</div>
                        {step.detail && <div className="text-mist">{step.detail}</div>}
                      </li>
                    ))}
                  </ol>
                </div>
                <div>
                  <h3 className="mb-2 text-sm font-medium">OpenTelemetry spans</h3>
                  <div className="space-y-1 font-mono text-xs">
                    {run.trace.spans.map((span) => (
                      <div key={span.name + span.duration_ms} className="flex justify-between border-b border-line/60 py-1">
                        <span>{span.name}</span>
                        <span className="text-mist">{span.duration_ms} ms</span>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            </details>
          </div>
        )}
      </section>

      <section className="rounded-2xl border border-line bg-panel p-6">
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-lg font-medium">Pending approvals</h2>
          <span className="text-sm text-mist">{queue.length} waiting</span>
        </div>
        {queue.length === 0 && <p className="text-sm text-mist">No refunds are waiting for a human decision.</p>}
        <div className="space-y-3">
          {queue.map((item) => (
            <div key={item.id} className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-line px-4 py-3">
              <div>
                <div className="font-medium">{item.id}</div>
                <div className="text-sm text-mist">
                  {item.policy_decision}
                  {item.refund?.amount != null ? ` · $${item.refund.amount}` : ""}
                </div>
              </div>
              <div className="flex gap-2">
                <button onClick={() => decide("approve", item.id)} className="rounded-lg bg-accent px-3 py-1.5 text-sm text-ink">
                  Approve
                </button>
                <button onClick={() => decide("reject", item.id)} className="rounded-lg border border-line px-3 py-1.5 text-sm">
                  Reject
                </button>
              </div>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
