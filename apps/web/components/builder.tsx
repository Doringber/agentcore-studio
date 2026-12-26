"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { Workflow, WorkflowStep } from "@/lib/types";

const STEP_COPY: Record<string, string> = {
  trigger: "Accept the inbound support email and start the governed run.",
  guardrails: "Redact PII, block prompt injection, and refuse denied topics.",
  agent: "Classify intent and plan MCP tool calls with the governed planner.",
  gateway: "Invoke Mock Org DB tools through the local MCP gateway.",
  policy: "Evaluate Cedar policies with default deny and the $200 refund cap.",
  action: "Complete the action, deny it, or route high-value refunds to a human.",
};

export function BuilderView() {
  const [workflow, setWorkflow] = useState<Workflow | null>(null);
  const [templates, setTemplates] = useState<Workflow[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [jsonOpen, setJsonOpen] = useState(false);
  const [exportText, setExportText] = useState("");
  const [fmt, setFmt] = useState<"json" | "yaml">("json");
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    api<{ workflow: Workflow; templates: Workflow[] }>("/api/workflows").then((data) => {
      setWorkflow(data.workflow);
      setTemplates(data.templates);
      setSelectedId(data.workflow.steps[0]?.id ?? null);
    });
  }, []);

  async function save() {
    if (!workflow) return;
    await api("/api/workflows", { method: "PUT", body: JSON.stringify({ workflow }) });
    setSaved(true);
    window.setTimeout(() => setSaved(false), 1600);
  }

  async function exportWorkflow(nextFmt: "json" | "yaml") {
    setFmt(nextFmt);
    const data = await api<{ content: string }>(`/api/workflows/export?fmt=${nextFmt}`);
    setExportText(data.content);
    setJsonOpen(true);
  }

  if (!workflow) return <p className="text-mist">Loading workflow…</p>;

  const selected = workflow.steps.find((step) => step.id === selectedId) ?? workflow.steps[0];

  function updateStep(next: WorkflowStep) {
    if (!workflow) return;
    setWorkflow({
      ...workflow,
      steps: workflow.steps.map((step) => (step.id === next.id ? next : step)),
    });
  }

  return (
    <div className="relative">
      <div className="mb-8 flex flex-wrap items-start justify-between gap-4">
        <div className="max-w-2xl">
          <h2 className="text-2xl font-semibold tracking-tight">{workflow.name}</h2>
          <p className="mt-2 text-sm leading-6 text-mist">{workflow.description}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            onClick={() => exportWorkflow("json")}
            className="rounded-lg border border-line px-3 py-2 text-sm text-mist hover:text-white"
          >
            View JSON
          </button>
          <button onClick={save} className="rounded-lg bg-accent px-4 py-2 text-sm font-medium text-ink">
            {saved ? "Saved" : "Save workflow"}
          </button>
        </div>
      </div>

      <div className="mb-8 flex flex-wrap gap-2">
        {templates.map((tpl) => (
          <button
            key={tpl.id}
            onClick={() => {
              setWorkflow(tpl);
              setSelectedId(tpl.steps[0]?.id ?? null);
            }}
            className={`rounded-full border px-3 py-1.5 text-xs ${
              workflow.id === tpl.id ? "border-accent text-white" : "border-line text-mist hover:text-white"
            }`}
          >
            {tpl.name}
          </button>
        ))}
      </div>

      <div className="grid gap-8 xl:grid-cols-[minmax(0,1.2fr)_360px]">
        <section className="rounded-2xl border border-line bg-panel px-6 py-6">
          <div className="mb-5 text-xs uppercase tracking-[0.18em] text-mist">Six-step governed flow</div>
          <ol className="space-y-0">
            {workflow.steps.map((step, index) => {
              const active = selected?.id === step.id;
              return (
                <li key={step.id} className="relative pl-10">
                  {index < workflow.steps.length - 1 && (
                    <span className="absolute left-[15px] top-10 h-[calc(100%-12px)] w-px bg-line" />
                  )}
                  <button
                    onClick={() => setSelectedId(step.id)}
                    className={`mb-3 flex w-full items-start gap-4 rounded-2xl border px-4 py-3 text-left transition ${
                      active ? "border-accent bg-accent/5" : "border-line hover:border-mist/40"
                    }`}
                  >
                    <span className="absolute left-0 top-4 flex h-8 w-8 items-center justify-center rounded-full border border-line bg-ink font-mono text-xs text-accent">
                      {String(index + 1).padStart(2, "0")}
                    </span>
                    <span className="flex-1">
                      <span className="block text-base font-medium">{step.label}</span>
                      <span className="mt-1 block text-sm text-mist">{STEP_COPY[step.type] || step.type}</span>
                    </span>
                    <span className="text-[11px] uppercase tracking-wide text-mist">{step.type}</span>
                  </button>
                </li>
              );
            })}
          </ol>
        </section>

        <aside className="rounded-2xl border border-line bg-panel p-6">
          <div className="text-xs uppercase tracking-[0.18em] text-mist">Step inspector</div>
          {selected && (
            <div className="mt-4 space-y-5">
              <div>
                <div className="text-lg font-medium">{selected.label}</div>
                <p className="mt-2 text-sm leading-6 text-mist">{STEP_COPY[selected.type]}</p>
              </div>
              <label className="block text-sm">
                <span className="mb-2 block text-mist">Label</span>
                <input
                  className="w-full rounded-lg px-3 py-2"
                  value={selected.label}
                  onChange={(e) => updateStep({ ...selected, label: e.target.value })}
                />
              </label>
              <div>
                <div className="mb-2 text-sm text-mist">Type</div>
                <div className="rounded-lg border border-line px-3 py-2 text-sm uppercase tracking-wide">
                  {selected.type}
                </div>
              </div>
              <div>
                <div className="mb-2 text-sm text-mist">Config</div>
                <pre className="studio-scroll max-h-72 overflow-auto rounded-lg border border-line bg-ink p-3 font-mono text-xs leading-5">
                  {JSON.stringify(selected.config, null, 2)}
                </pre>
              </div>
            </div>
          )}
        </aside>
      </div>

      {jsonOpen && (
        <div className="fixed inset-0 z-40 flex justify-end bg-black/50">
          <button className="flex-1" aria-label="Close JSON drawer" onClick={() => setJsonOpen(false)} />
          <aside className="flex h-full w-full max-w-xl flex-col border-l border-line bg-panel p-6">
            <div className="mb-4 flex items-center justify-between">
              <div>
                <div className="text-lg font-medium">Workflow export</div>
                <p className="text-sm text-mist">JSON and YAML stay available without crowding the canvas.</p>
              </div>
              <button onClick={() => setJsonOpen(false)} className="rounded-lg border border-line px-3 py-1.5 text-sm">
                Close
              </button>
            </div>
            <div className="mb-3 flex gap-2">
              <button
                onClick={() => exportWorkflow("json")}
                className={`rounded-lg border px-3 py-1.5 text-sm ${fmt === "json" ? "border-accent text-white" : "border-line text-mist"}`}
              >
                JSON
              </button>
              <button
                onClick={() => exportWorkflow("yaml")}
                className={`rounded-lg border px-3 py-1.5 text-sm ${fmt === "yaml" ? "border-accent text-white" : "border-line text-mist"}`}
              >
                YAML
              </button>
            </div>
            <textarea
              className="studio-scroll min-h-0 flex-1 rounded-xl p-4 font-mono text-xs leading-5"
              readOnly
              value={exportText || `Export as ${fmt.toUpperCase()} to preview.`}
            />
          </aside>
        </div>
      )}
    </div>
  );
}
