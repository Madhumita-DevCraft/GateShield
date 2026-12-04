import { useState } from "react";
import { Check, Copy, RefreshCw, Server, Terminal } from "lucide-react";
import type { DemoStatus } from "../types/demo";

interface ServersSectionProps {
  status: DemoStatus | null;
  busy: boolean;
  onTestAlternating: () => Promise<void>;
  onCopyCommand: (cmd: string) => void;
  copiedCmd: string | null;
}

export function ServersSection({
  status,
  busy,
  onTestAlternating,
  onCopyCommand,
  copiedCmd,
}: ServersSectionProps) {
  const [showTech, setShowTech] = useState(false);

  const upstreams = status?.upstreams ?? [];
  const cbState = status?.circuit_breaker?.state ?? "CLOSED";

  const commands = [
    { label: "Stop Server 2 (watch traffic move to Server 1)", cmd: "docker compose stop mock-upstream-2" },
    { label: "Start Server 2 again (watch automatic recovery)", cmd: "docker compose start mock-upstream-2" },
  ];

  return (
    <section
      id="servers"
      className="rounded-2xl border border-slate-800 bg-slate-900/60 p-6 space-y-5"
    >
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <span className="text-xs font-semibold uppercase tracking-wider text-cyan-400">
            Section 4 · Servers &amp; Failover
          </span>
          <h2 className="mt-1 text-xl font-bold text-white">
            Alternating Traffic, Failover &amp; Automatic Recovery
          </h2>
          <p className="mt-1 text-sm text-slate-400">
            GateShield spreads work evenly between two backend servers and stops sending traffic to a
            server if it stops responding.
          </p>
        </div>
        <button
          onClick={() => setShowTech((v) => !v)}
          className="text-xs text-slate-400 underline hover:text-slate-200"
        >
          {showTech ? "Hide technical details" : "Technical details"}
        </button>
      </div>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-4 space-y-2">
          <div className="text-sm font-semibold text-slate-100">What it is &amp; Why it matters</div>
          <p className="text-xs leading-relaxed text-slate-300">
            <strong>What it is:</strong> A round-robin traffic splitter paired with background health
            checks every few seconds.
          </p>
          <p className="text-xs leading-relaxed text-slate-300">
            <strong>Why it matters:</strong> If one server crashes or is taken offline for updates,
            visitors automatically go to the healthy server instead of seeing broken pages.
          </p>
          <button
            disabled={busy}
            onClick={onTestAlternating}
            className="mt-2 inline-flex items-center gap-2 rounded-lg border border-cyan-500/40 bg-cyan-500/15 px-3.5 py-2 text-xs font-semibold text-cyan-200 transition hover:bg-cyan-500/25 disabled:opacity-50"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            <span>Try it: Send 4 alternating requests</span>
          </button>
        </div>

        <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-4 space-y-3">
          <div className="flex items-center justify-between">
            <span className="text-sm font-semibold text-slate-100">Live Server Status</span>
            <span className="rounded-full border border-slate-700 bg-slate-900 px-2.5 py-0.5 text-[11px] text-slate-300">
              Safety Switch: {cbState}
            </span>
          </div>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            {upstreams.length === 0 ? (
              <div className="col-span-2 text-xs text-slate-500">Waiting for gateway status...</div>
            ) : (
              upstreams.map((u, idx) => (
                <div
                  key={u.url}
                  className={`rounded-lg border p-3 ${
                    u.healthy
                      ? "border-emerald-500/30 bg-emerald-500/10"
                      : "border-rose-500/30 bg-rose-500/10"
                  }`}
                >
                  <div className="flex items-center gap-2 text-xs font-semibold text-white">
                    <Server className="h-3.5 w-3.5" />
                    <span>Server {idx + 1}</span>
                  </div>
                  <div className="mt-1 text-xs font-medium text-slate-200">
                    {u.healthy ? "Healthy (accepting traffic)" : "Down (skipped by gateway)"}
                  </div>
                  <div className="mt-0.5 font-mono text-[10px] text-slate-400">{u.url}</div>
                </div>
              ))
            )}
          </div>
        </div>
      </div>

      <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-4 space-y-2.5">
        <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-400">
          <Terminal className="h-3.5 w-3.5" />
          <span>Try Failover Safely in PowerShell (App Never Controls Docker)</span>
        </div>
        <div className="grid grid-cols-1 gap-2.5 md:grid-cols-2">
          {commands.map((item) => (
            <div
              key={item.cmd}
              className="flex items-center justify-between gap-2 rounded-lg border border-slate-800 bg-slate-950 px-3 py-2"
            >
              <div className="min-w-0">
                <div className="text-[11px] text-slate-400">{item.label}</div>
                <code className="block truncate text-xs text-cyan-300">{item.cmd}</code>
              </div>
              <button
                onClick={() => onCopyCommand(item.cmd)}
                className="inline-flex shrink-0 items-center gap-1 rounded-md border border-slate-700 px-2.5 py-1 text-xs text-slate-300 hover:bg-slate-800"
              >
                {copiedCmd === item.cmd ? (
                  <>
                    <Check className="h-3.5 w-3.5 text-emerald-400" /> Copied
                  </>
                ) : (
                  <>
                    <Copy className="h-3.5 w-3.5" /> Copy
                  </>
                )}
              </button>
            </div>
          ))}
        </div>
      </div>

      {showTech && (
        <div className="rounded-lg bg-slate-950 p-3 font-mono text-xs text-slate-400">
          RoundRobinLoadBalancer cycles through UPSTREAM_URLS ([mock-upstream:8001,
          mock-upstream-2:8001]). A background probe checks /health every
          HEALTH_CHECK_INTERVAL_SECONDS (default 3.0s) and marks an upstream unhealthy after
          consecutive failures, then restores it automatically once healthy probes succeed.
        </div>
      )}
    </section>
  );
}
