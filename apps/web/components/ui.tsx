export function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-xl border border-line bg-ink px-4 py-3">
      <div className="text-[11px] uppercase tracking-[0.16em] text-mist">{label}</div>
      <div className="mt-1 text-base font-medium">{value}</div>
    </div>
  );
}

export function StatusBadge({ value }: { value: string }) {
  const tone =
    value === "completed" || value === "ALLOW" || value === "PASS" || value === "approved"
      ? "border-accent/40 bg-accent/10 text-accent"
      : value === "pending_approval" || value === "REQUIRE_APPROVAL"
        ? "border-warn/40 bg-warn/10 text-warn"
        : value === "denied" || value === "DENY" || value === "rejected" || value === "FAIL"
          ? "border-danger/40 bg-danger/10 text-danger"
          : "border-line bg-ink text-mist";
  return (
    <span className={`inline-flex rounded-full border px-2.5 py-1 text-xs font-medium ${tone}`}>
      {value}
    </span>
  );
}
