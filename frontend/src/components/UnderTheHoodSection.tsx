import { AlertTriangle, Boxes, CheckCircle2, Gauge, Layers } from "lucide-react";

const STACK_ITEMS = [
  {
    name: "FastAPI + Uvicorn",
    role: "The Gateway Engine",
    why: "Async Python framework that handles incoming requests, validates headers, and proxies traffic quickly.",
  },
  {
    name: "PostgreSQL",
    role: "Permanent Memory",
    why: "Stores hashed ID cards (API keys), rate-limit policies, audit logs, and AI anomaly records across restarts.",
  },
  {
    name: "Redis",
    role: "High-Speed Counter",
    why: "Tracks sliding-window request counts in milliseconds so abusive traffic is blocked immediately.",
  },
  {
    name: "Prometheus + Grafana",
    role: "Live Dashboards",
    why: "Collects request rates, error counts, p95 latency, and circuit-breaker state for visual monitoring.",
  },
  {
    name: "NumPy + Joblib (Isolation Forest)",
    role: "Experimental AI Layer",
    why: "Looks for unusual traffic bursts in aggregated time windows and drafts advisory recommendations.",
  },
  {
    name: "React + Three.js + Docker Compose",
    role: "Interactive Demo & Packaging",
    why: "Runs the 7-container core stack plus this 8th demo frontend container locally on 127.0.0.1.",
  },
];

export function UnderTheHoodSection() {
  return (
    <section
      id="under-the-hood"
      className="rounded-2xl border border-slate-800 bg-slate-900/60 p-6 space-y-5"
    >
      <div>
        <span className="text-xs font-semibold uppercase tracking-wider text-cyan-400">
          Section 8 · Under the Hood
        </span>
        <h2 className="mt-1 text-xl font-bold text-white">
          Architecture, Tech Stack, Verification &amp; Honest Limitations
        </h2>
        <p className="mt-1 text-sm text-slate-400">
          How the pieces fit together, what was actually measured, and what this project does not
          claim.
        </p>
      </div>

      <div className="grid grid-cols-1 gap-3 md:grid-cols-2 lg:grid-cols-3">
        {STACK_ITEMS.map((item) => (
          <div
            key={item.name}
            className="rounded-xl border border-slate-800 bg-slate-950/70 p-4 space-y-1"
          >
            <div className="flex items-center gap-2 text-xs font-semibold text-cyan-300">
              <Layers className="h-3.5 w-3.5" />
              <span>{item.role}</span>
            </div>
            <div className="text-sm font-bold text-white">{item.name}</div>
            <p className="text-xs leading-relaxed text-slate-300">{item.why}</p>
          </div>
        ))}
      </div>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
        <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-4 space-y-1.5">
          <div className="flex items-center gap-2 text-sm font-semibold text-emerald-300">
            <CheckCircle2 className="h-4 w-4" />
            <span>Automated Checks</span>
          </div>
          <p className="text-xs leading-relaxed text-slate-300">
            Verified with <strong>68 automated pytest tests</strong>, <strong>Ruff</strong> linting,
            and <strong>Bandit</strong> static security scanning (0 issues).
          </p>
        </div>

        <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-4 space-y-1.5">
          <div className="flex items-center gap-2 text-sm font-semibold text-cyan-300">
            <Gauge className="h-4 w-4" />
            <span>Locust Load Test (Measured)</span>
          </div>
          <p className="text-xs leading-relaxed text-slate-300">
            In a local Locust run of <strong>1,052 requests</strong>, <strong>683 were 429s</strong>{" "}
            (rate limited), <strong>300 were proxied</strong>, and{" "}
            <strong>69 were health checks</strong>. Latency figures mix all of these; no maximum
            throughput is claimed.
          </p>
        </div>

        <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-4 space-y-1.5">
          <div className="flex items-center gap-2 text-sm font-semibold text-amber-300">
            <AlertTriangle className="h-4 w-4" />
            <span>Known Limitations</span>
          </div>
          <ul className="list-disc space-y-1 pl-4 text-xs text-slate-300">
            <li>Single-host local Docker Compose demo (not claimed production-ready).</li>
            <li>Uses two mock upstream servers rather than real business microservices.</li>
            <li>Experimental AI layer has no accuracy guarantee and requires human approval.</li>
          </ul>
        </div>
      </div>

      <div className="flex items-center gap-2 rounded-xl border border-slate-800 bg-slate-950/50 px-4 py-3 text-xs text-slate-400">
        <Boxes className="h-4 w-4 shrink-0 text-cyan-400" />
        <span>
          Core stack: 7 containers (PostgreSQL, Redis, Mock Upstream 1, Mock Upstream 2, Gateway,
          Prometheus, Grafana) + this 8th Demo Frontend container bound to 127.0.0.1.
        </span>
      </div>
    </section>
  );
}
