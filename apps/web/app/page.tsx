"use client";

import { useEffect, useState } from "react";
import { BuilderView } from "@/components/builder";
import { GovernanceEvalsView } from "@/components/governance-evals";
import { PublishModal } from "@/components/publish-modal";
import { RunApprovalsView } from "@/components/run-approvals";
import { api } from "@/lib/api";
import type { SectionId } from "@/lib/types";

const SECTIONS: { id: SectionId; label: string; hint: string }[] = [
  { id: "builder", label: "Builder", hint: "Workflow canvas and step inspector" },
  { id: "run", label: "Run & Approvals", hint: "Email playground and human queue" },
  { id: "governance", label: "Governance & Evals", hint: "Cedar, guardrails, evals, latency" },
];

const TITLES: Record<SectionId, { title: string; subtitle: string }> = {
  builder: {
    title: "Builder",
    subtitle: "Inspect the six-step governed email flow without the JSON wall.",
  },
  run: {
    title: "Run & Approvals",
    subtitle: "Execute a scenario, review the outcome, and clear the approval queue.",
  },
  governance: {
    title: "Governance & Evals",
    subtitle: "Edit Cedar policy, toggle guardrails, test decisions, and run the golden dataset.",
  },
};

export default function StudioPage() {
  const [section, setSection] = useState<SectionId>("builder");
  const [mode, setMode] = useState("local");
  const [error, setError] = useState<string | null>(null);
  const [publishOpen, setPublishOpen] = useState(false);

  useEffect(() => {
    api<{ mode: string }>("/health")
      .then((h) => setMode(h.mode))
      .catch(() => setError("API is not reachable. Start the backend on port 8000."));
  }, []);

  return (
    <div className="flex h-screen overflow-hidden">
      <aside className="flex w-60 shrink-0 flex-col border-r border-line bg-panel px-4 py-5">
        <div className="px-2">
          <div className="text-[11px] uppercase tracking-[0.16em] text-accent">AgentCore</div>
          <h1 className="mt-1 text-lg font-semibold">Studio</h1>
        </div>
        <nav className="mt-8 flex flex-1 flex-col gap-1">
          {SECTIONS.map((item) => (
            <button
              key={item.id}
              onClick={() => setSection(item.id)}
              className={`rounded-xl px-3 py-3 text-left ${
                section === item.id ? "bg-accent/10 text-white" : "text-mist hover:bg-ink hover:text-white"
              }`}
            >
              <div className="text-sm font-medium">{item.label}</div>
              <div className="mt-1 text-xs leading-5 text-mist">{item.hint}</div>
            </button>
          ))}
        </nav>
        <div className="rounded-xl border border-line px-3 py-2 text-xs text-mist">
          {mode === "aws" ? "AWS mode" : "Local demo · $0"}
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex items-center justify-between gap-4 border-b border-line px-8 py-5">
          <div>
            <h2 className="text-xl font-semibold">{TITLES[section].title}</h2>
            <p className="mt-1 text-sm text-mist">{TITLES[section].subtitle}</p>
          </div>
          <button
            onClick={() => setPublishOpen(true)}
            className="rounded-lg bg-accent px-4 py-2 text-sm font-medium text-ink"
          >
            Publish
          </button>
        </header>

        <main className="studio-scroll flex-1 overflow-auto px-8 py-8">
          {error && <div className="mb-6 rounded-xl border border-danger/40 bg-danger/10 px-4 py-3 text-sm">{error}</div>}
          {section === "builder" && <BuilderView />}
          {section === "run" && <RunApprovalsView />}
          {section === "governance" && <GovernanceEvalsView />}
        </main>
      </div>

      <PublishModal open={publishOpen} onClose={() => setPublishOpen(false)} />
    </div>
  );
}
