import { ArrowDown, Building2, ShieldCheck, Users } from "lucide-react";

interface WelcomeSectionProps {
  onTryLive: () => void;
}

export function WelcomeSection({ onTryLive }: WelcomeSectionProps) {
  return (
    <section
      id="welcome"
      className="rounded-2xl border border-slate-800 bg-gradient-to-br from-slate-900/90 via-slate-900/70 to-cyan-950/30 p-6 shadow-lg"
    >
      <div className="flex flex-wrap items-center justify-between gap-6">
        <div className="flex flex-1 flex-wrap items-center gap-5 min-w-[260px]">
          <img
            src="/gateshield-logo.jpg"
            alt="GateShield — Protect, Control, Scale"
            className="h-28 w-28 shrink-0 rounded-2xl border border-cyan-500/30 object-cover shadow-lg shadow-cyan-500/15"
          />
          <div className="max-w-2xl space-y-2">
            <div className="inline-flex items-center gap-2 rounded-full border border-cyan-500/30 bg-cyan-500/10 px-3 py-1 text-xs font-medium text-cyan-300">
              <ShieldCheck className="h-3.5 w-3.5" />
              <span>Section 1 · Welcome · Protect · Control · Scale</span>
            </div>
            <h2 className="text-2xl font-bold tracking-tight text-white">
              Think of GateShield as a Security Guard at the Front Door of Your Servers
            </h2>
            <p className="text-sm leading-relaxed text-slate-300">
              Modern apps rely on backend servers to answer requests. Without a front door guard,
              anyone can flood a server, guess passwords, or overwhelm a crashed service with even
              more traffic. GateShield sits in front of your backend servers to check every visitor
              first.
            </p>
          </div>
        </div>

        <button
          onClick={onTryLive}
          className="inline-flex items-center gap-2 rounded-xl bg-cyan-500 px-4 py-2.5 text-sm font-semibold text-slate-950 shadow-sm transition hover:bg-cyan-400"
        >
          <span>Try Live Playground</span>
          <ArrowDown className="h-4 w-4" />
        </button>
      </div>

      <div className="mt-5 grid grid-cols-1 gap-4 md:grid-cols-3">
        <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-4">
          <div className="mb-1.5 flex items-center gap-2 text-sm font-semibold text-cyan-300">
            <ShieldCheck className="h-4 w-4" />
            <span>The Security Guard Analogy</span>
          </div>
          <p className="text-xs leading-relaxed text-slate-300">
            Every visitor shows an <strong>ID card (API key)</strong>. The guard checks if it is
            real, makes sure nobody pushes through the door too fast (<strong>too many requests</strong>),
            and sends visitors alternately to open desks (<strong>Server 1</strong> and{" "}
            <strong>Server 2</strong>).
          </p>
        </div>

        <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-4">
          <div className="mb-1.5 flex items-center gap-2 text-sm font-semibold text-emerald-300">
            <Building2 className="h-4 w-4" />
            <span>The Problem It Solves</span>
          </div>
          <p className="text-xs leading-relaxed text-slate-300">
            Instead of repeating login checks, speed limits, and crash protection inside every
            backend service, one gateway handles them consistently and records every visit in a
            permanent log.
          </p>
        </div>

        <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-4">
          <div className="mb-1.5 flex items-center gap-2 text-sm font-semibold text-amber-300">
            <Users className="h-4 w-4" />
            <span>Who Would Use It</span>
          </div>
          <p className="text-xs leading-relaxed text-slate-300">
            Engineering teams running internal or public APIs who want one central checkpoint for
            access keys, traffic fairness, automatic failover, and live Grafana monitoring.
          </p>
        </div>
      </div>
    </section>
  );
}
