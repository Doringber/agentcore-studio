"use client";

import { useEffect, useMemo, useState } from "react";
import { api, API_BASE } from "@/lib/api";
import type { McpInfo } from "@/lib/types";

type Bundle = {
  validated?: boolean;
  cli?: string[];
  share?: Record<string, unknown>;
};

export function PublishModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [bundle, setBundle] = useState<Bundle | null>(null);
  const [mcp, setMcp] = useState<McpInfo | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!open) return;
    api<McpInfo>("/api/mcp/info").then(setMcp).catch(() => undefined);
  }, [open]);

  async function publish() {
    setBusy(true);
    try {
      setBundle(await api("/api/publish", { method: "POST" }));
    } finally {
      setBusy(false);
    }
  }

  const cli = useMemo(() => (bundle?.cli || []).join("\n"), [bundle]);

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-black/60 p-6">
      <div className="w-full max-w-3xl rounded-2xl border border-line bg-panel p-6 shadow-2xl">
        <div className="mb-6 flex items-start justify-between gap-4">
          <div>
            <h2 className="text-2xl font-semibold tracking-tight">Publish & Export</h2>
            <p className="mt-2 text-sm text-mist">
              Validate the workflow, generate the AgentCore + CDK bundle, and connect Grok Bot or Cursor over MCP.
            </p>
          </div>
          <button onClick={onClose} className="rounded-lg border border-line px-3 py-1.5 text-sm">
            Close
          </button>
        </div>

        <div className="space-y-6">
          <section className="rounded-xl border border-line p-5">
            <h3 className="font-medium">Deploy bundle</h3>
            <p className="mt-2 text-sm text-mist">
              Checks the workflow, Cedar policies, and guardrails, then emits AgentCore CLI and CDK commands.
            </p>
            <button
              onClick={publish}
              disabled={busy}
              className="mt-4 rounded-lg bg-accent px-4 py-2 text-sm font-medium text-ink"
            >
              {busy ? "Generating…" : "Generate deploy bundle"}
            </button>
            {bundle && (
              <div className="mt-4 space-y-3 text-sm">
                <div>Validated: {bundle.validated ? "yes" : "no"}</div>
                <pre className="rounded-lg border border-line bg-ink p-3 font-mono text-xs whitespace-pre-wrap">{cli}</pre>
                <a className="inline-block rounded-lg border border-line px-3 py-2" href={`${API_BASE}/api/publish/bundle`}>
                  Download zip
                </a>
                <pre className="rounded-lg border border-line bg-ink p-3 font-mono text-xs whitespace-pre-wrap">
                  {JSON.stringify(bundle.share || { title: "AgentCore Studio showcase" }, null, 2)}
                </pre>
              </div>
            )}
          </section>

          <section className="rounded-xl border border-line p-5">
            <h3 className="font-medium">Connect via MCP</h3>
            <p className="mt-2 text-sm text-mist">
              Point Grok Bot or Cursor at the stdio helper or the Streamable HTTP endpoint.
            </p>
            <div className="mt-4 space-y-3 text-sm">
              <div>
                <div className="mb-1 text-mist">Stdio command</div>
                <pre className="rounded-lg border border-line bg-ink p-3 font-mono text-xs">
                  {mcp?.stdio_command || "scripts/run-mcp-stdio.sh"}
                </pre>
              </div>
              <div>
                <div className="mb-1 text-mist">HTTP URL</div>
                <pre className="rounded-lg border border-line bg-ink p-3 font-mono text-xs">
                  {mcp?.http_url || "http://127.0.0.1:8000/mcp"}
                </pre>
              </div>
              <p className="text-mist">
                Optional protection: set <span className="font-mono text-white">MCP_API_KEY</span> and send{" "}
                <span className="font-mono text-white">Authorization: Bearer …</span>.
              </p>
            </div>
          </section>
        </div>
      </div>
    </div>
  );
}
