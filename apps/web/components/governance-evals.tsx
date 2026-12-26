"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Stat, StatusBadge } from "@/components/ui";

type Guardrails = {
  pii_redaction: boolean;
  prompt_injection_shield: boolean;
  denied_topics: boolean;
};

type EvalReport = {
  policy_compliance: number;
  quality: number;
  tool_call_accuracy: number;
  passed: boolean;
  results: { id: string; policy_ok: boolean; quality_ok: boolean; diffs: string[] }[];
};

type BenchReport = {
  latency_ms: { p50: number; p95: number; p99: number };
  throughput_rps: number;
};

export function GovernanceEvalsView() {
  const [source, setSource] = useState("");
  const [guardrails, setGuardrails] = useState<Guardrails>({
    pii_redaction: true,
    prompt_injection_shield: true,
    denied_topics: true,
  });
  const [tool, setTool] = useState("issue_refund");
  const [invoice, setInvoice] = useState("INV-1042");
  const [amount, setAmount] = useState("120");
  const [decision, setDecision] = useState<string>("");
  const [report, setReport] = useState<EvalReport | null>(null);
  const [bench, setBench] = useState<BenchReport | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api<{ source: string }>("/api/policies").then((d) => setSource(d.source));
    api<Guardrails>("/api/guardrails").then(setGuardrails);
  }, []);

  async function savePolicies() {
    await api("/api/policies", { method: "PUT", body: JSON.stringify({ source }) });
  }

  async function saveGuardrails(next: Guardrails) {
    setGuardrails(next);
    await api("/api/guardrails", { method: "PUT", body: JSON.stringify(next) });
  }

  async function testPolicy() {
    const result = await api<{ decision: string; reason: string }>("/api/policies/test", {
      method: "POST",
      body: JSON.stringify({
        tool,
        arguments: {
          invoice_id: invoice,
          amount: Number(amount),
          reason: "policy tester",
          email: "maya.chen@northwind.example",
          customer_id: "cus_maya",
        },
      }),
    });
    setDecision(`${result.decision} — ${result.reason}`);
  }

  async function runEvals() {
    setBusy(true);
    try {
      setReport(await api("/api/evals/run", { method: "POST" }));
      setBench(await api("/api/benchmark", { method: "POST" }));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-10">
      <div className="grid gap-6 xl:grid-cols-[1.2fr_0.8fr]">
        <section className="rounded-2xl border border-line bg-panel p-6">
          <div className="mb-4 flex items-center justify-between">
            <div>
              <h2 className="text-lg font-medium">Cedar policies</h2>
              <p className="text-sm text-mist">Default deny, $200 refund cap, and PII export blocks.</p>
            </div>
            <button onClick={savePolicies} className="rounded-lg bg-accent px-3 py-1.5 text-sm text-ink">
              Save
            </button>
          </div>
          <textarea
            className="studio-scroll h-[28rem] w-full rounded-xl p-4 font-mono text-xs leading-5"
            value={source}
            onChange={(e) => setSource(e.target.value)}
          />
        </section>
        <div className="space-y-6">
          <section className="rounded-2xl border border-line bg-panel p-6">
            <h2 className="mb-4 text-lg font-medium">Guardrails</h2>
            {(
              [
                ["pii_redaction", "PII redaction"],
                ["prompt_injection_shield", "Prompt injection shield"],
                ["denied_topics", "Denied topics"],
              ] as const
            ).map(([key, label]) => (
              <label key={key} className="flex items-center justify-between border-b border-line py-3 text-sm">
                {label}
                <input
                  type="checkbox"
                  checked={guardrails[key]}
                  onChange={(e) => saveGuardrails({ ...guardrails, [key]: e.target.checked })}
                />
              </label>
            ))}
          </section>
          <section className="rounded-2xl border border-line bg-panel p-6 space-y-3">
            <h2 className="text-lg font-medium">Live policy tester</h2>
            <select className="w-full rounded-lg px-3 py-2" value={tool} onChange={(e) => setTool(e.target.value)}>
              <option>lookup_customer</option>
              <option>get_customer_invoices</option>
              <option>create_support_ticket</option>
              <option>issue_refund</option>
              <option>draft_customer_reply</option>
            </select>
            <input className="w-full rounded-lg px-3 py-2" value={invoice} onChange={(e) => setInvoice(e.target.value)} />
            <input className="w-full rounded-lg px-3 py-2" value={amount} onChange={(e) => setAmount(e.target.value)} />
            <button onClick={testPolicy} className="rounded-lg border border-line px-3 py-2 text-sm">
              Evaluate
            </button>
            {decision && <p className="text-sm text-accent">{decision}</p>}
          </section>
        </div>
      </div>

      <section id="evals" className="space-y-6">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <h2 className="text-2xl font-semibold tracking-tight">Evals & latency</h2>
            <p className="mt-2 text-sm text-mist">Policy compliance must stay at 100%. Quality gate is 85%.</p>
          </div>
          <button onClick={runEvals} disabled={busy} className="rounded-lg bg-accent px-4 py-2 text-sm font-medium text-ink">
            {busy ? "Running…" : "Run evals"}
          </button>
        </div>
        {report && (
          <div className="grid gap-3 md:grid-cols-4">
            <Stat label="Policy" value={`${Math.round(report.policy_compliance * 100)}%`} />
            <Stat label="Quality" value={`${Math.round(report.quality * 100)}%`} />
            <Stat label="Tool accuracy" value={`${Math.round(report.tool_call_accuracy * 100)}%`} />
            <div className="rounded-xl border border-line bg-ink px-4 py-3">
              <div className="text-[11px] uppercase tracking-[0.16em] text-mist">Gate</div>
              <div className="mt-2">
                <StatusBadge value={report.passed ? "PASS" : "FAIL"} />
              </div>
            </div>
          </div>
        )}
        {bench && (
          <div className="grid gap-3 md:grid-cols-4">
            <Stat label="p50" value={`${bench.latency_ms.p50} ms`} />
            <Stat label="p95" value={`${bench.latency_ms.p95} ms`} />
            <Stat label="p99" value={`${bench.latency_ms.p99} ms`} />
            <Stat label="Throughput" value={`${bench.throughput_rps} rps`} />
          </div>
        )}
        {report && (
          <div className="overflow-hidden rounded-2xl border border-line">
            <table className="w-full text-sm">
              <thead className="bg-panel text-mist">
                <tr>
                  <th className="p-3 text-left">Case</th>
                  <th className="p-3 text-left">Policy</th>
                  <th className="p-3 text-left">Quality</th>
                  <th className="p-3 text-left">Diffs</th>
                </tr>
              </thead>
              <tbody>
                {report.results.map((row) => (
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
      </section>
    </div>
  );
}
