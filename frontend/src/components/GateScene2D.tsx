import { Server, Shield, User } from "lucide-react";
import type { CircuitBreakerStatus, OutcomeKind, UpstreamStatus } from "../types/demo";

interface Props {
  circuitBreaker: CircuitBreakerStatus | null;
  upstreams: UpstreamStatus[];
  lastOutcome: OutcomeKind | null;
  lastServer: string | null;
}

const OUTCOME_BADGE: Record<OutcomeKind, { label: string; cls: string }> = {
  allowed: {
    label: "Allowed",
    cls: "border-emerald-500/40 bg-emerald-500/15 text-emerald-300",
  },
  fake_id: {
    label: "Fake ID blocked",
    cls: "border-rose-500/40 bg-rose-500/15 text-rose-300",
  },
  rate_limited: {
    label: "Too many requests",
    cls: "border-amber-500/40 bg-amber-500/15 text-amber-300",
  },
  unavailable: {
    label: "Server unavailable",
    cls: "border-slate-500/40 bg-slate-500/15 text-slate-300",
  },
};

export function GateScene2D({ circuitBreaker, upstreams, lastOutcome, lastServer }: Props) {
  const cbState = circuitBreaker?.state ?? "CLOSED";
  const shieldColor =
    cbState === "OPEN"
      ? "border-rose-500/70 bg-rose-500/10 text-rose-300 shadow-rose-500/20"
      : cbState === "HALF_OPEN"
      ? "border-amber-500/70 bg-amber-500/10 text-amber-300 shadow-amber-500/20"
      : "border-cyan-400/70 bg-cyan-500/10 text-cyan-300 shadow-cyan-500/20";

  const s1Healthy = upstreams[0]?.healthy ?? true;
  const s2Healthy = upstreams[1]?.healthy ?? true;

  return (
    <div className="relative rounded-2xl border border-slate-800 bg-slate-950/80 p-6 shadow-xl">
      <div className="mb-4 flex items-center justify-between text-xs text-slate-400">
        <span>2D Architecture View (Real Backend State)</span>
        {lastOutcome && (
          <span className={`rounded-full border px-2.5 py-0.5 font-medium ${OUTCOME_BADGE[lastOutcome].cls}`}>
            Last: {OUTCOME_BADGE[lastOutcome].label}
          </span>
        )}
      </div>

      <div className="grid grid-cols-1 items-center gap-6 py-6 md:grid-cols-3">
        {/* Visitor */}
        <div className="flex flex-col items-center gap-2">
          <div className="flex h-20 w-20 items-center justify-center rounded-2xl border border-indigo-500/40 bg-indigo-500/10 text-indigo-300">
            <User className="h-9 w-9" />
          </div>
          <span className="text-sm font-semibold text-slate-100">Visitor</span>
          <span className="text-xs text-slate-400">Carries ID card (API key)</span>
        </div>

        {/* Shield */}
        <div className="flex flex-col items-center gap-2">
          <div
            className={`flex h-24 w-24 flex-col items-center justify-center rounded-2xl border-2 shadow-lg transition-colors ${shieldColor}`}
          >
            <Shield className="h-10 w-10" />
            <span className="mt-1 text-[11px] font-bold tracking-wider">{cbState}</span>
          </div>
          <span className="text-sm font-semibold text-slate-100">GateShield</span>
          <span className="text-xs text-slate-400">Checks ID, speed &amp; safety</span>
        </div>

        {/* Servers */}
        <div className="flex flex-col gap-3">
          {[
            { name: "Server 1", id: "mock-upstream-1", healthy: s1Healthy },
            { name: "Server 2", id: "mock-upstream-2", healthy: s2Healthy },
          ].map((srv) => {
            const isLast = lastServer === srv.id;
            return (
              <div
                key={srv.id}
                className={`flex items-center justify-between rounded-xl border px-4 py-3 transition ${
                  srv.healthy
                    ? isLast
                      ? "border-emerald-400 bg-emerald-500/15 text-emerald-200"
                      : "border-emerald-500/30 bg-emerald-500/5 text-slate-200"
                    : "border-rose-500/50 bg-rose-500/10 text-rose-300"
                }`}
              >
                <div className="flex items-center gap-3">
                  <Server className="h-5 w-5" />
                  <div>
                    <div className="text-sm font-semibold">{srv.name}</div>
                    <div className="text-[11px] text-slate-400">{srv.id}</div>
                  </div>
                </div>
                <span
                  className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${
                    srv.healthy
                      ? "bg-emerald-500/20 text-emerald-300"
                      : "bg-rose-500/20 text-rose-300"
                  }`}
                >
                  {srv.healthy ? "Healthy" : "Down"}
                </span>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
