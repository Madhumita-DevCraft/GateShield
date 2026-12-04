import { useEffect, useState } from "react";
import { motion } from "framer-motion";
import { ChevronLeft, ChevronRight, Pause, Play } from "lucide-react";

interface JourneyStep {
  number: number;
  title: string;
  whatItIs: string;
  whyItMatters: string;
  tech: string;
}

const STEPS: JourneyStep[] = [
  {
    number: 1,
    title: "Request ID Stamp",
    whatItIs: "Every incoming request gets a unique tracking number at the door.",
    whyItMatters: "If anything goes wrong, support can trace that exact visit from start to finish.",
    tech: "RequestIDMiddleware reads or generates X-Request-ID and attaches it to logs and responses.",
  },
  {
    number: 2,
    title: "Security Headers",
    whatItIs: "GateShield attaches browser-protection rules to every reply.",
    whyItMatters: "Helps protect browsers against clickjacking and unsafe content guessing.",
    tech: "SecurityHeadersMiddleware sets X-Content-Type-Options, X-Frame-Options, Referrer-Policy, Cache-Control.",
  },
  {
    number: 3,
    title: "ID Card Check (API Key)",
    whatItIs: "The guard checks the visitor's ID card against stored hashes in PostgreSQL.",
    whyItMatters: "Fake or revoked ID cards are stopped before reaching your servers.",
    tech: "HMAC-SHA256(API_KEY_HASH_SECRET, raw_key) compared in constant time via hmac.compare_digest.",
  },
  {
    number: 4,
    title: "Speed Limit (Rate Limiter)",
    whatItIs: "Counts how many requests this ID card made in the last 60 seconds.",
    whyItMatters: "Prevents one noisy visitor from flooding the system for everyone else.",
    tech: "Atomic Redis Lua ZSET sliding window (ZREMRANGEBYSCORE -> ZCARD -> ZADD -> PEXPIRE).",
  },
  {
    number: 5,
    title: "Safety Switch (Circuit Breaker)",
    whatItIs: "Checks if backend servers have been failing repeatedly.",
    whyItMatters: "Fails fast instead of piling timeouts onto an already struggling server.",
    tech: "3-state breaker (CLOSED -> OPEN -> HALF_OPEN) with single-probe recovery protection.",
  },
  {
    number: 6,
    title: "Traffic Splitter (Load Balancer)",
    whatItIs: "Picks the next healthy backend server in turn (Server 1, then Server 2).",
    whyItMatters: "Spreads work evenly and skips any server that stopped responding.",
    tech: "RoundRobinLoadBalancer with passive failure marking and periodic active /health probes.",
  },
  {
    number: 7,
    title: "Badge Stripping (Header Filtering)",
    whatItIs: "Removes sensitive gateway ID cards before forwarding the request.",
    whyItMatters: "Backend servers never accidentally log or leak the visitor's secret API key.",
    tech: "filter_request_headers strips hop-by-hop headers plus X-API-Key, Authorization, and Cookie.",
  },
  {
    number: 8,
    title: "Backend Server Replies",
    whatItIs: "The chosen healthy server processes the request and sends back the answer.",
    whyItMatters: "The visitor gets their data while the server tags which instance answered.",
    tech: "Pooled httpx.AsyncClient forwards over persistent connections; mock_upstream adds X-Upstream-Instance.",
  },
  {
    number: 9,
    title: "Permanent Visit Log (Audit Log)",
    whatItIs: "Writes who visited, which server answered, and how long it took to PostgreSQL.",
    whyItMatters: "Creates a searchable history for debugging and anomaly checks without slowing the reply.",
    tech: "AuditService.record_request() runs in a finally block and logs DB failures without crashing traffic.",
  },
  {
    number: 10,
    title: "Live Counters (Prometheus Metrics)",
    whatItIs: "Updates live speed, error, and server-health counters for Grafana charts.",
    whyItMatters: "Operators can spot traffic spikes or server trouble on a dashboard in seconds.",
    tech: "GatewayMetrics exposes /metrics scraped every 5s by Prometheus and visualized in Grafana.",
  },
];

export function JourneySection() {
  const [activeIndex, setActiveIndex] = useState(0);
  const [playing, setPlaying] = useState(true);
  const [showTech, setShowTech] = useState(false);

  useEffect(() => {
    if (!playing) return;
    const id = window.setInterval(() => {
      setActiveIndex((i) => (i + 1) % STEPS.length);
    }, 3200);
    return () => window.clearInterval(id);
  }, [playing]);

  const step = STEPS[activeIndex];

  return (
    <section
      id="journey"
      className="rounded-2xl border border-slate-800 bg-slate-900/60 p-6 shadow-xl"
    >
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <h2 className="text-xl font-bold text-white">Journey of a Request</h2>
            <span className="rounded-full border border-indigo-500/40 bg-indigo-500/15 px-2.5 py-0.5 text-[11px] font-medium text-indigo-200">
              Illustration
            </span>
          </div>
          <p className="text-sm text-slate-400">
            Step-by-step walk through what GateShield does on every single API call.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <button
            onClick={() => setPlaying((p) => !p)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-700"
          >
            {playing ? <Pause className="h-3.5 w-3.5" /> : <Play className="h-3.5 w-3.5" />}
            {playing ? "Pause" : "Auto-play"}
          </button>
          <button
            onClick={() => setActiveIndex((i) => (i - 1 + STEPS.length) % STEPS.length)}
            className="rounded-lg border border-slate-700 bg-slate-800 p-1.5 text-slate-200 hover:bg-slate-700"
            aria-label="Previous step"
          >
            <ChevronLeft className="h-4 w-4" />
          </button>
          <button
            onClick={() => setActiveIndex((i) => (i + 1) % STEPS.length)}
            className="rounded-lg border border-slate-700 bg-slate-800 p-1.5 text-slate-200 hover:bg-slate-700"
            aria-label="Next step"
          >
            <ChevronRight className="h-4 w-4" />
          </button>
        </div>
      </div>

      {/* Step Pills */}
      <div className="mb-5 grid grid-cols-2 gap-2 sm:grid-cols-5 lg:grid-cols-10">
        {STEPS.map((s, idx) => (
          <button
            key={s.number}
            onClick={() => {
              setPlaying(false);
              setActiveIndex(idx);
            }}
            className={`rounded-xl border px-2.5 py-2 text-left text-xs transition ${
              idx === activeIndex
                ? "border-cyan-400 bg-cyan-500/15 text-cyan-200"
                : "border-slate-800 bg-slate-950/60 text-slate-400 hover:border-slate-700 hover:text-slate-200"
            }`}
          >
            <div className="text-[10px] font-bold text-slate-500">STEP {s.number}</div>
            <div className="truncate font-semibold">{s.title}</div>
          </button>
        ))}
      </div>

      {/* Active Step Card */}
      <motion.div
        key={step.number}
        initial={{ opacity: 0.5, y: 6 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.2 }}
        className="rounded-xl border border-slate-800 bg-slate-950/80 p-5"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-lg font-bold text-cyan-300">
            {step.number}. {step.title}
          </h3>
          <button
            onClick={() => setShowTech((v) => !v)}
            className="text-xs text-slate-400 underline hover:text-slate-200"
          >
            {showTech ? "Hide technical details" : "Technical details"}
          </button>
        </div>
        <div className="mt-3 grid gap-3 md:grid-cols-2">
          <p className="text-sm text-slate-300">
            <strong className="text-white">What it is:</strong> {step.whatItIs}
          </p>
          <p className="text-sm text-slate-300">
            <strong className="text-white">Why it matters:</strong> {step.whyItMatters}
          </p>
        </div>
        {showTech && (
          <p className="mt-3 rounded-lg border border-slate-800 bg-slate-900 px-3 py-2 font-mono text-xs text-slate-300">
            {step.tech}
          </p>
        )}
      </motion.div>
    </section>
  );
}
