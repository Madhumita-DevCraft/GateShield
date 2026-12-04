import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  AlertTriangle,
  Check,
  Copy,
  KeyRound,
  Palette,
  RotateCcw,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Terminal,
  Zap,
} from "lucide-react";
import {
  ensureDemoSession,
  fetchDemoStatus,
  sendGatewayRequest,
} from "./api/gateway";
import { GateScene3D, type SceneParticle } from "./components/GateScene3D";
import { JourneySection } from "./components/JourneySection";
import { WelcomeSection } from "./components/WelcomeSection";
import { ServersSection } from "./components/ServersSection";
import { IdCardsSection } from "./components/IdCardsSection";
import { ActivitySection } from "./components/ActivitySection";
import { AiInsightsSection } from "./components/AiInsightsSection";
import { GateShieldLogo } from "./components/GateShieldLogo";
import { GuidedTour } from "./components/GuidedTour";
import {
  THEME_OPTIONS,
  ThemeBackground,
  type ThemeId,
} from "./components/ThemeBackground";
import { UnderTheHoodSection } from "./components/UnderTheHoodSection";
import type {
  DemoSession,
  DemoStatus,
  Explanation,
  OutcomeKind,
  TimelineEntry,
} from "./types/demo";

const INITIAL_EXPLANATION: Explanation = {
  title: "Ready to test GateShield",
  whatIDid: "Connected to the live GateShield API Gateway.",
  whatHappened: "Issued one ID card (API key) for this browser tab.",
  whyItMatters:
    "Every real request below goes through authentication, rate limiting, load balancing, and circuit breaking.",
};

export default function App() {
  const [status, setStatus] = useState<DemoStatus | null>(null);
  const [session, setSession] = useState<DemoSession | null>(null);
  const [backendError, setBackendError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [countdown, setCountdown] = useState<number>(0);
  const [showTech, setShowTech] = useState(false);
  const [force2D, setForce2D] = useState(false);
  const [tourOpen, setTourOpen] = useState(false);
  const [theme, setTheme] = useState<ThemeId>(() => {
    try {
      const saved = localStorage.getItem("gateshield_theme");
      return THEME_OPTIONS.some((t) => t.id === saved) ? (saved as ThemeId) : "brand";
    } catch {
      return "brand";
    }
  });
  const [bgMotion, setBgMotion] = useState<boolean>(() => {
    if (typeof window !== "undefined" && window.matchMedia) {
      return !window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    }
    return true;
  });
  const [copiedCmd, setCopiedCmd] = useState<string | null>(null);
  const [particles, setParticles] = useState<SceneParticle[]>([]);

  const [counters, setCounters] = useState({
    allowed: 0,
    fake_id: 0,
    rate_limited: 0,
    unavailable: 0,
  });
  const [lastOutcome, setLastOutcome] = useState<OutcomeKind | null>(null);
  const [lastServer, setLastServer] = useState<string | null>(null);
  const [explanation, setExplanation] = useState<Explanation>(INITIAL_EXPLANATION);
  const [timeline, setTimeline] = useState<TimelineEntry[]>([]);

  const refreshStatus = useCallback(async () => {
    try {
      const s = await fetchDemoStatus();
      setStatus(s);
      setBackendError(null);
    } catch (err) {
      setBackendError(err instanceof Error ? err.message : "Backend is unreachable.");
    }
  }, []);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const [s, sess] = await Promise.all([fetchDemoStatus(), ensureDemoSession(false)]);
        if (!active) return;
        setStatus(s);
        setSession(sess);
        setBackendError(null);
      } catch (err) {
        if (!active) return;
        setBackendError(err instanceof Error ? err.message : "Backend is unreachable.");
      }
    })();
    const id = window.setInterval(refreshStatus, 3000);
    return () => {
      active = false;
      window.clearInterval(id);
    };
  }, [refreshStatus]);

  useEffect(() => {
    if (countdown <= 0) return;
    const t = window.setTimeout(() => setCountdown((c) => Math.max(0, c - 1)), 1000);
    return () => window.clearTimeout(t);
  }, [countdown]);

  const spawnParticle = (outcome: OutcomeKind, server: string | null) => {
    const targetServer =
      server === "mock-upstream-1" || server === "mock-upstream-2" ? server : null;
    setParticles((prev) => [
      ...prev.slice(-23),
      {
        id: `${Date.now()}-${Math.random()}`,
        outcome,
        targetServer,
        createdAt: Date.now(),
      },
    ]);
  };

  const recordOutcome = (
    outcome: OutcomeKind,
    statusCode: number,
    server: string | null,
    latencyMs: number,
    label: string,
    detail: string
  ) => {
    spawnParticle(outcome, server);
    setCounters((prev) => ({ ...prev, [outcome]: prev[outcome] + 1 }));
    setLastOutcome(outcome);
    if (server) setLastServer(server);
    setTimeline((prev) => [
      {
        id: `${Date.now()}-${Math.random()}`,
        timestamp: new Date().toLocaleTimeString(),
        label,
        outcome,
        statusCode,
        server,
        latencyMs,
        detail,
      },
      ...prev.slice(0, 29),
    ]);
  };

  const getValidSession = async (): Promise<DemoSession> => {
    const current = session ?? (await ensureDemoSession(false));
    setSession(current);
    return current;
  };

  const handleGenuineRequest = async () => {
    setBusy(true);
    try {
      let current = await getValidSession();
      let res = await sendGatewayRequest("/proxy/echo", current.api_key);
      if (res.statusCode === 401) {
        current = await ensureDemoSession(true);
        setSession(current);
        res = await sendGatewayRequest("/proxy/echo", current.api_key);
      }
      recordOutcome(
        res.outcome,
        res.statusCode,
        res.upstreamInstance,
        res.latencyMs,
        res.outcome === "allowed" ? "Allowed" : res.outcome === "rate_limited" ? "Too many requests" : "Blocked / Unavailable",
        res.message || `Status ${res.statusCode}`
      );
      setExplanation({
        title: res.outcome === "allowed" ? "Genuine request allowed" : "Request stopped by shield",
        whatIDid: "Sent 1 request carrying this tab's ID card (API key).",
        whatHappened:
          res.outcome === "allowed"
            ? `GateShield verified the ID card and sent it to ${res.upstreamInstance ?? "a healthy server"} in ${res.latencyMs} ms.`
            : res.outcome === "rate_limited"
            ? "GateShield stopped the request because this ID card hit the too-many-requests limit."
            : `The shield blocked or could not reach the server (${res.message}).`,
        whyItMatters:
          "Only visitors with a valid ID card reach your backend servers, and traffic is shared across healthy servers.",
        technicalDetails: `HTTP ${res.statusCode} | X-Request-ID: ${res.requestId ?? "n/a"} | Upstream: ${res.upstreamInstance ?? "none"}`,
      });
      await refreshStatus();
    } catch (err) {
      setBackendError(err instanceof Error ? err.message : "Request failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleFakeId = async () => {
    setBusy(true);
    try {
      const res = await sendGatewayRequest("/proxy/echo", "gs_live_fake_invalid_card");
      recordOutcome(
        res.outcome,
        res.statusCode,
        null,
        res.latencyMs,
        "Fake ID blocked",
        "Rejected at the shield before reaching any server"
      );
      setExplanation({
        title: "Fake ID card stopped at the door",
        whatIDid: "Tried to enter using a made-up ID card (API key).",
        whatHappened:
          "GateShield checked the hashed key list in PostgreSQL, saw it did not match, and blocked it immediately.",
        whyItMatters:
          "Backend servers never waste time or expose data to unverified callers.",
        technicalDetails: `HTTP ${res.statusCode} | X-Request-ID: ${res.requestId ?? "n/a"}`,
      });
    } catch (err) {
      setBackendError(err instanceof Error ? err.message : "Request failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleBurst100 = async () => {
    setBusy(true);
    try {
      const current = await getValidSession();
      let allowedCount = 0;
      let limitedCount = 0;
      let otherCount = 0;

      for (let batch = 0; batch < 10; batch++) {
        const results = await Promise.all(
          Array.from({ length: 10 }, () => sendGatewayRequest("/proxy/echo", current.api_key))
        );
        for (const r of results) {
          if (r.outcome === "allowed") allowedCount++;
          else if (r.outcome === "rate_limited") limitedCount++;
          else otherCount++;
          setCounters((prev) => ({ ...prev, [r.outcome]: prev[r.outcome] + 1 }));
          if (r.upstreamInstance) setLastServer(r.upstreamInstance);
          setLastOutcome(r.outcome);
          if (batch % 3 === 0) spawnParticle(r.outcome, r.upstreamInstance);
        }
      }
      setTimeline((prev) => [
        {
          id: `${Date.now()}-burst`,
          timestamp: new Date().toLocaleTimeString(),
          label: `100-request burst (${allowedCount} allowed, ${limitedCount} too many requests)`,
          outcome: limitedCount > 0 ? "rate_limited" : "allowed",
          statusCode: limitedCount > 0 ? 429 : 200,
          server: null,
          latencyMs: 0,
          detail: `Allowed: ${allowedCount}, Too many requests: ${limitedCount}, Other: ${otherCount}`,
        },
        ...prev.slice(0, 29),
      ]);
      setExplanation({
        title: "Speed limit protected the servers",
        whatIDid: "Sent 100 rapid requests using the same ID card (API key).",
        whatHappened: `GateShield allowed ${allowedCount} request(s) and stopped ${limitedCount} for sending too many requests.`,
        whyItMatters:
          "One noisy visitor cannot overwhelm your servers for everyone else.",
        technicalDetails: `Sliding-window Redis Lua limiter: ${allowedCount} x 200 OK, ${limitedCount} x 429 Too Many Requests`,
      });
      await refreshStatus();
    } catch (err) {
      setBackendError(err instanceof Error ? err.message : "Burst failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleTriggerErrors = async () => {
    setBusy(true);
    try {
      const current = await getValidSession();
      const threshold = status?.circuit_breaker.failure_threshold ?? 5;
      const recoverySec = Math.round(status?.circuit_breaker.recovery_timeout_seconds ?? 30);

      for (let i = 0; i < threshold; i++) {
        const res = await sendGatewayRequest("/proxy/status/503", current.api_key);
        recordOutcome(
          res.outcome,
          res.statusCode,
          res.upstreamInstance,
          res.latencyMs,
          "Server error",
          res.message || "Upstream returned 503"
        );
      }
      setCountdown(recoverySec);
      await refreshStatus();
      setExplanation({
        title: "Safety switch (circuit breaker) opened",
        whatIDid: `Sent ${threshold} requests to an endpoint that simulates a failing server.`,
        whatHappened: `After ${threshold} errors in a row, the shield opened its safety switch. Wait ${recoverySec}s, then send a genuine request to watch it recover.`,
        whyItMatters:
          "Stops sending traffic to a struggling backend so it has breathing room to recover.",
        technicalDetails: `5 x HTTP 503 -> CircuitState=OPEN, recovery_timeout=${recoverySec}s`,
      });
    } catch (err) {
      setBackendError(err instanceof Error ? err.message : "Error simulation failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleTestAlternating = async () => {
    setBusy(true);
    try {
      const current = await getValidSession();
      const serversSeen: string[] = [];
      for (let i = 0; i < 4; i++) {
        const res = await sendGatewayRequest("/proxy/echo", current.api_key);
        const srv = res.upstreamInstance ?? "gateway";
        serversSeen.push(srv);
        recordOutcome(
          res.outcome,
          res.statusCode,
          res.upstreamInstance,
          res.latencyMs,
          res.outcome === "allowed" ? "Alternating check" : "Blocked",
          res.message
        );
      }
      await refreshStatus();
      setExplanation({
        title: "Alternating traffic between servers",
        whatIDid: "Sent 4 genuine requests one after another.",
        whatHappened: `Responses came from: ${serversSeen.join(" -> ")}.`,
        whyItMatters:
          "Sharing work evenly keeps neither server overloaded and makes failover seamless.",
        technicalDetails: "RoundRobinLoadBalancer across healthy upstreams",
      });
    } catch (err) {
      setBackendError(err instanceof Error ? err.message : "Request failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleResetView = () => {
    setCounters({ allowed: 0, fake_id: 0, rate_limited: 0, unavailable: 0 });
    setTimeline([]);
    setParticles([]);
    setLastOutcome(null);
    setLastServer(null);
    setExplanation(INITIAL_EXPLANATION);
  };

  const copyCommand = async (cmd: string) => {
    try {
      await navigator.clipboard.writeText(cmd);
      setCopiedCmd(cmd);
      window.setTimeout(() => setCopiedCmd(null), 1500);
    } catch {
      // ignore clipboard errors
    }
  };

  return (
    <div data-theme={theme} className="relative min-h-screen text-slate-100 transition-colors duration-300">
      <ThemeBackground animate={bgMotion} />
      {/* Top Bar */}
      <header className="border-b border-slate-800/80 bg-slate-950/80 backdrop-blur">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 px-6 py-4">
          <div className="flex items-center gap-3">
            <GateShieldLogo size={42} />
            <div>
              <h1 className="text-lg font-bold tracking-tight">GateShield Live Demo</h1>
              <p className="text-xs text-slate-400">
                Protect · Control · Scale — Interactive 3D Walkthrough
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-3 text-xs">
            <span
              className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 font-medium ${
                status?.gateway_status === "ready" && !backendError
                  ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-300"
                  : "border-rose-500/40 bg-rose-500/10 text-rose-300"
              }`}
            >
              <span className="h-2 w-2 rounded-full bg-current" />
              {backendError ? "Backend Unreachable" : `Gateway ${status?.gateway_status ?? "..."}`}
            </span>

            {status && (
              <span className="rounded-full border border-slate-700 bg-slate-900 px-3 py-1 text-slate-300">
                Shield: <strong>{status.circuit_breaker.state}</strong>
              </span>
            )}

            {session && (
              <span className="inline-flex items-center gap-1.5 rounded-full border border-indigo-500/30 bg-indigo-500/10 px-3 py-1 text-indigo-200">
                <KeyRound className="h-3.5 w-3.5" />
                ID Card: {session.key_prefix}...
              </span>
            )}

            <button
              onClick={() => setForce2D((v) => !v)}
              className="rounded-full border border-slate-700 bg-slate-900 px-3 py-1 text-slate-200 hover:bg-slate-800"
            >
              View: {force2D ? "2D" : "3D"}
            </button>

            <label className="inline-flex items-center gap-1.5 rounded-full border border-slate-700 bg-slate-900 px-2.5 py-1 text-slate-200">
              <Palette className="h-3.5 w-3.5 text-cyan-400" />
              <select
                aria-label="Theme Palette"
                value={theme}
                onChange={(e) => {
                  const next = e.target.value as ThemeId;
                  setTheme(next);
                  try {
                    localStorage.setItem("gateshield_theme", next);
                  } catch {
                    // ignore storage errors
                  }
                }}
                className="bg-transparent text-xs font-medium focus:outline-none cursor-pointer"
              >
                {THEME_OPTIONS.map((opt) => (
                  <option key={opt.id} value={opt.id} className="bg-slate-950 text-slate-100">
                    {opt.label}
                  </option>
                ))}
              </select>
            </label>

            <button
              onClick={() => setBgMotion((v) => !v)}
              title="Toggle subtle animated background"
              className="inline-flex items-center gap-1 rounded-full border border-slate-700 bg-slate-900 px-3 py-1 text-slate-200 hover:bg-slate-800"
            >
              <Sparkles className="h-3.5 w-3.5 text-cyan-400" />
              <span>BG: {bgMotion ? "Animated" : "Static"}</span>
            </button>

            <button
              onClick={() => setTourOpen(true)}
              className="rounded-full bg-cyan-500 px-3.5 py-1 font-semibold text-slate-950 hover:bg-cyan-400"
            >
              Guided Tour
            </button>
          </div>
        </div>
        <nav className="border-t border-slate-800/60 bg-slate-950/60">
          <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-2 px-6 py-2 text-xs text-slate-300">
            {[
              { href: "#welcome", label: "1. Welcome" },
              { href: "#journey", label: "2. Journey" },
              { href: "#playground", label: "3. Live Playground" },
              { href: "#servers", label: "4. Servers" },
              { href: "#id-cards", label: "5. ID Cards" },
              { href: "#activity", label: "6. Activity" },
              { href: "#ai-insights", label: "7. AI Insights" },
              { href: "#under-the-hood", label: "8. Under the Hood" },
            ].map((nav) => (
              <a
                key={nav.href}
                href={nav.href}
                className="rounded-lg px-2.5 py-1 transition hover:bg-slate-800 hover:text-cyan-300"
              >
                {nav.label}
              </a>
            ))}
          </div>
        </nav>
      </header>

      <main className="mx-auto max-w-7xl space-y-6 px-6 py-6">
        {backendError && (
          <div className="flex items-start gap-3 rounded-xl border border-rose-500/40 bg-rose-500/10 p-4 text-sm text-rose-200">
            <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-rose-400" />
            <div>
              <p className="font-semibold">Cannot reach GateShield demo endpoints</p>
              <p className="mt-1 text-xs text-rose-200/80">{backendError}</p>
            </div>
          </div>
        )}

        {/* Section 1: Welcome */}
        <WelcomeSection
          onTryLive={() =>
            document.getElementById("playground")?.scrollIntoView({ behavior: "smooth" })
          }
        />

        {/* Section 2: Animated Journey of a Request */}
        <div id="journey">
          <JourneySection />
        </div>

        {/* Section 3: Live Playground */}
        <div id="playground" className="grid grid-cols-1 gap-6 lg:grid-cols-12">
          {/* Left: 3D/2D Scene + Counters */}
          <div className="space-y-4 lg:col-span-7">
            <GateScene3D
              circuitBreaker={status?.circuit_breaker ?? null}
              upstreams={status?.upstreams ?? []}
              particles={particles}
              lastOutcome={lastOutcome}
              lastServer={lastServer}
              force2D={force2D}
            />

            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/10 p-4">
                <div className="text-xs text-emerald-300">Allowed</div>
                <div className="mt-1 text-2xl font-bold text-white">{counters.allowed}</div>
              </div>
              <div className="rounded-xl border border-rose-500/30 bg-rose-500/10 p-4">
                <div className="text-xs text-rose-300">Fake ID Blocked</div>
                <div className="mt-1 text-2xl font-bold text-white">{counters.fake_id}</div>
              </div>
              <div className="rounded-xl border border-amber-500/30 bg-amber-500/10 p-4">
                <div className="text-xs text-amber-300">Too Many Requests</div>
                <div className="mt-1 text-2xl font-bold text-white">{counters.rate_limited}</div>
              </div>
              <div className="rounded-xl border border-slate-700 bg-slate-900/80 p-4">
                <div className="text-xs text-slate-400">Server Unavailable</div>
                <div className="mt-1 text-2xl font-bold text-white">{counters.unavailable}</div>
              </div>
            </div>
          </div>

          {/* Right: Controls + Plain Language Explanation */}
          <div className="space-y-4 lg:col-span-5">
            <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5 space-y-3">
              <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-400">
                Try GateShield Live
              </h2>

              <button
                disabled={busy}
                onClick={handleGenuineRequest}
                className="flex w-full items-center justify-between rounded-xl bg-emerald-600 px-4 py-3 text-left font-semibold text-white transition hover:bg-emerald-500 disabled:opacity-50"
              >
                <span>1. Send a genuine request</span>
                <ShieldCheck className="h-5 w-5" />
              </button>

              <button
                disabled={busy}
                onClick={handleFakeId}
                className="flex w-full items-center justify-between rounded-xl bg-rose-600 px-4 py-3 text-left font-semibold text-white transition hover:bg-rose-500 disabled:opacity-50"
              >
                <span>2. Try a fake ID</span>
                <ShieldAlert className="h-5 w-5" />
              </button>

              <button
                disabled={busy}
                onClick={handleBurst100}
                className="flex w-full items-center justify-between rounded-xl bg-amber-600 px-4 py-3 text-left font-semibold text-white transition hover:bg-amber-500 disabled:opacity-50"
              >
                <span>3. Send 100 requests quickly</span>
                <Zap className="h-5 w-5" />
              </button>

              <button
                disabled={busy}
                onClick={handleTriggerErrors}
                className="flex w-full items-center justify-between rounded-xl border border-slate-700 bg-slate-800 px-4 py-3 text-left font-semibold text-slate-100 transition hover:bg-slate-700 disabled:opacity-50"
              >
                <span>
                  4. Make the server return errors
                  {countdown > 0 ? ` (${countdown}s recovery)` : ""}
                </span>
                <Activity className="h-5 w-5 text-amber-400" />
              </button>

              <button
                disabled={busy}
                onClick={handleResetView}
                className="flex w-full items-center justify-center gap-2 rounded-xl border border-slate-800 bg-slate-950 px-4 py-2.5 text-sm font-medium text-slate-300 transition hover:bg-slate-900"
              >
                <RotateCcw className="h-4 w-4" />
                5. Reset view (keeps backend data)
              </button>
            </div>

            {/* Plain-Language Story Card */}
            <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5 space-y-2.5">
              <div className="flex items-center justify-between">
                <h3 className="font-semibold text-cyan-300">{explanation.title}</h3>
                {explanation.technicalDetails && (
                  <button
                    onClick={() => setShowTech((v) => !v)}
                    className="text-xs text-slate-400 underline hover:text-slate-200"
                  >
                    {showTech ? "Hide technical details" : "Technical details"}
                  </button>
                )}
              </div>
              <p className="text-sm text-slate-300">
                <strong className="text-slate-100">What I did:</strong> {explanation.whatIDid}
              </p>
              <p className="text-sm text-slate-300">
                <strong className="text-slate-100">What happened:</strong> {explanation.whatHappened}
              </p>
              <p className="text-sm text-slate-300">
                <strong className="text-slate-100">Why it matters:</strong> {explanation.whyItMatters}
              </p>
              {showTech && explanation.technicalDetails && (
                <p className="rounded-lg bg-slate-950 p-2.5 font-mono text-xs text-slate-400">
                  {explanation.technicalDetails}
                </p>
              )}
            </div>
          </div>
        </div>

        {/* Bottom Row: Activity Timeline + PowerShell Server Commands */}
        {/* Section 1: Welcome */}
        <WelcomeSection
          onTryLive={() =>
            document.getElementById("playground")?.scrollIntoView({ behavior: "smooth" })
          }
        />

        {/* Section 2: Animated Journey of a Request */}
        <div id="journey">
          <JourneySection />
        </div>

        {/* Section 3: Live Playground */}
        <div id="playground" className="grid grid-cols-1 gap-6 lg:grid-cols-12">
          <div className="rounded-2xl border border-slate-800 bg-slate-900/60 p-5 lg:col-span-7">
            <h2 className="mb-3 text-sm font-semibold uppercase tracking-wider text-slate-400">
              Activity Timeline (Real Responses)
            </h2>
            {timeline.length === 0 ? (
              <p className="text-sm text-slate-500">
                Click any button above to see live gateway decisions here.
              </p>
            ) : (
              <ul className="max-h-56 space-y-2 overflow-y-auto pr-1 text-sm">
                {timeline.map((item) => (
                  <li
                    key={item.id}
                    className="flex items-center justify-between rounded-lg border border-slate-800/80 bg-slate-950/70 px-3 py-2"
                  >
                    <div>
                      <span className="mr-2 text-xs text-slate-500">{item.timestamp}</span>
                      <span className="font-medium text-slate-200">{item.label}</span>
                      {item.server && (
                        <span className="ml-2 text-xs text-cyan-300">({item.server})</span>
                      )}
                    </div>
                    <span className="text-xs text-slate-500">
                      {item.latencyMs > 0 ? `${item.latencyMs}ms · ` : ""}HTTP {item.statusCode}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <div className="rounded-2xl border border-slate-800 bg-slate-900/60 p-5 space-y-3 lg:col-span-5">
            <div className="flex items-center gap-2 text-sm font-semibold uppercase tracking-wider text-slate-400">
              <Terminal className="h-4 w-4" />
              <span>Stop or Start a Server (PowerShell)</span>
            </div>
            <p className="text-xs text-slate-400">
              For safety, this web app does not control Docker. Run these commands in PowerShell to
              watch failover:
            </p>
            {[
              { label: "Stop Server 2", cmd: "docker compose stop mock-upstream-2" },
              { label: "Start Server 2", cmd: "docker compose start mock-upstream-2" },
            ].map((item) => (
              <div
                key={item.cmd}
                className="flex items-center justify-between rounded-lg border border-slate-800 bg-slate-950 px-3 py-2"
              >
                <div>
                  <div className="text-[11px] text-slate-400">{item.label}</div>
                  <code className="text-xs text-cyan-300">{item.cmd}</code>
                </div>
                <button
                  onClick={() => copyCommand(item.cmd)}
                  className="inline-flex items-center gap-1 rounded-md border border-slate-700 px-2.5 py-1 text-xs text-slate-300 hover:bg-slate-800"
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

        {/* Section 4: Servers & Failover */}
        <ServersSection
          status={status}
          busy={busy}
          onTestAlternating={handleTestAlternating}
          onCopyCommand={(cmd) => void copyCommand(cmd)}
          copiedCmd={copiedCmd}
        />

        {/* Section 5: ID Cards (API Keys) */}
        <IdCardsSection
          session={session}
          onCopyCommand={(cmd) => void copyCommand(cmd)}
          copiedCmd={copiedCmd}
        />

        {/* Section 6: Activity & Grafana */}
        <ActivitySection counters={counters} />

        {/* Section 7: AI Insights (Experimental) */}
        <AiInsightsSection />

        {/* Section 8: Under the Hood */}
        <UnderTheHoodSection />
      </main>

      <GuidedTour open={tourOpen} onClose={() => setTourOpen(false)} />
    </div>
  );
}
