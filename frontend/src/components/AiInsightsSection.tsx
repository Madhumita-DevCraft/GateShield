import { useCallback, useEffect, useState } from "react";
import { BrainCircuit, RefreshCw, ShieldAlert, Sparkles } from "lucide-react";
import { detectAiAnomalies, fetchAiOverview, trainAiModel } from "../api/gateway";
import type { AiOverviewResponse } from "../types/demo";

export function AiInsightsSection() {
  const [overview, setOverview] = useState<AiOverviewResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [showTech, setShowTech] = useState(false);
  const [feedback, setFeedback] = useState<{
    kind: "info" | "error";
    text: string;
  } | null>(null);

  const loadOverview = useCallback(async () => {
    try {
      const data = await fetchAiOverview();
      setOverview(data);
    } catch (err) {
      setFeedback({
        kind: "error",
        text: err instanceof Error ? err.message : "Could not load AI overview.",
      });
    }
  }, []);

  useEffect(() => {
    void loadOverview();
  }, [loadOverview]);

  const handleTrain = async () => {
    setBusy(true);
    try {
      const res = await trainAiModel();
      await loadOverview();
      setFeedback({
        kind: "info",
        text: `Trained Isolation Forest on ${res.sample_count ?? 0} real traffic windows.`,
      });
    } catch (err) {
      setFeedback({
        kind: "error",
        text:
          err instanceof Error
            ? err.message
            : "Not enough traffic data yet to train the model.",
      });
    } finally {
      setBusy(false);
    }
  };

  const handleDetect = async () => {
    setBusy(true);
    try {
      const res = await detectAiAnomalies();
      await loadOverview();
      setFeedback({
        kind: "info",
        text: `Evaluated ${res.windows_evaluated} real traffic windows: found ${res.anomalies_detected} unusual windows and drafted ${res.recommendations_created} pending recommendations.`,
      });
    } catch (err) {
      setFeedback({
        kind: "error",
        text:
          err instanceof Error
            ? err.message
            : "Could not run detection yet (train the model first).",
      });
    } finally {
      setBusy(false);
    }
  };

  return (
    <section
      id="ai-insights"
      className="rounded-2xl border border-slate-800 bg-slate-900/60 p-6 space-y-5"
    >
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <span className="text-xs font-semibold uppercase tracking-wider text-cyan-400">
              Section 7 · AI Insights
            </span>
            <span className="rounded-full border border-amber-500/40 bg-amber-500/10 px-2.5 py-0.5 text-[11px] font-medium text-amber-300">
              Experimental
            </span>
          </div>
          <h2 className="mt-1 text-xl font-bold text-white">
            Traffic Pattern Watcher &amp; Human-Approved Advice
          </h2>
          <p className="mt-1 text-sm text-slate-400">
            An optional assistant that spots unusual bursts in recent traffic and drafts advice. A
            human must still review and approve any rule change outside this demo.
          </p>
        </div>

        <button
          onClick={() => setShowTech((v) => !v)}
          className="text-xs text-slate-400 underline hover:text-slate-200"
        >
          {showTech ? "Hide technical details" : "Technical details"}
        </button>
      </div>

      {/* Plain-language concepts */}
      <div className="grid grid-cols-1 gap-3 md:grid-cols-4">
        {[
          {
            title: "1. Feature Windows",
            body: "Groups recent requests into short time buckets (request count, errors, and speed).",
          },
          {
            title: "2. Isolation Forest",
            body: "Compares each bucket against past buckets to flag ones that look very different.",
          },
          {
            title: "3. Anomalies",
            body: "Highlights unusual spikes with plain reasons. No AI accuracy guarantee is claimed.",
          },
          {
            title: "4. Human Approval",
            body: "Drafts suggested speed limits as pending only. This demo has no button that alters live limits.",
          },
        ].map((card) => (
          <div
            key={card.title}
            className="rounded-xl border border-slate-800 bg-slate-950/70 p-3.5 space-y-1"
          >
            <div className="text-xs font-semibold text-cyan-300">{card.title}</div>
            <p className="text-xs leading-relaxed text-slate-300">{card.body}</p>
          </div>
        ))}
      </div>

      {/* Interactive Controls */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-800 bg-slate-950/60 p-4">
        <div className="flex flex-wrap items-center gap-2.5">
          <button
            disabled={busy}
            onClick={() => void handleTrain()}
            className="inline-flex items-center gap-2 rounded-lg border border-cyan-500/40 bg-cyan-500/15 px-4 py-2 text-xs font-semibold text-cyan-200 transition hover:bg-cyan-500/25 disabled:opacity-50"
          >
            <BrainCircuit className="h-4 w-4" />
            <span>Train Model (Demo)</span>
          </button>

          <button
            disabled={busy}
            onClick={() => void handleDetect()}
            className="inline-flex items-center gap-2 rounded-lg border border-indigo-500/40 bg-indigo-500/15 px-4 py-2 text-xs font-semibold text-indigo-200 transition hover:bg-indigo-500/25 disabled:opacity-50"
          >
            <Sparkles className="h-4 w-4" />
            <span>Check for Anomalies</span>
          </button>

          <button
            disabled={busy}
            onClick={() => void loadOverview()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-slate-200 hover:bg-slate-800 disabled:opacity-50"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            <span>Refresh</span>
          </button>
        </div>

        <div className="flex items-center gap-2 text-xs">
          <span className="text-slate-400">Model State:</span>
          <span
            className={`rounded-full border px-2.5 py-0.5 font-medium ${
              overview?.is_trained
                ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-300"
                : "border-slate-700 bg-slate-900 text-slate-300"
            }`}
          >
            {overview === null
              ? "Loading..."
              : !overview.enabled
                ? "Disabled"
                : overview.is_trained
                  ? "Trained"
                  : "Not trained yet"}
          </span>
        </div>
      </div>

      {feedback && (
        <div
          className={`rounded-xl border p-3.5 text-xs ${
            feedback.kind === "error"
              ? "border-amber-500/40 bg-amber-500/10 text-amber-200"
              : "border-emerald-500/40 bg-emerald-500/10 text-emerald-200"
          }`}
        >
          <strong>What happened:</strong> {feedback.text}
        </div>
      )}

      {/* Real Results */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-4 space-y-2.5">
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-400">
            <ShieldAlert className="h-3.5 w-3.5 text-amber-300" />
            <span>Detected Anomalies (Real Results)</span>
          </div>
          {!overview || overview.anomalies.length === 0 ? (
            <p className="text-xs text-slate-500">
              No anomalies recorded yet. If you have not sent enough varied requests in the Live
              Playground, send some traffic, train the model, and check again.
            </p>
          ) : (
            <ul className="max-h-48 space-y-2 overflow-y-auto pr-1 text-xs">
              {overview.anomalies.map((item) => (
                <li
                  key={item.id}
                  className="rounded-lg border border-slate-800 bg-slate-900/70 p-2.5 space-y-1"
                >
                  <div className="flex items-center justify-between text-slate-200">
                    <span className="font-medium">
                      {item.request_count} requests · {Math.round(item.error_rate * 100)}% errors
                    </span>
                    <span className="font-mono text-[11px] text-amber-300">
                      score {item.anomaly_score.toFixed(3)}
                    </span>
                  </div>
                  {item.reasons.length > 0 && (
                    <div className="text-[11px] text-slate-400">{item.reasons.join(" · ")}</div>
                  )}
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-4 space-y-2.5">
          <div className="text-xs font-semibold uppercase tracking-wider text-slate-400">
            Pending Recommendations (Read-Only · Human Approval Required)
          </div>
          {!overview || overview.pending_recommendations.length === 0 ? (
            <p className="text-xs text-slate-500">
              No pending recommendations yet. Recommendations appear only when unusual traffic
              windows are detected.
            </p>
          ) : (
            <ul className="max-h-48 space-y-2 overflow-y-auto pr-1 text-xs">
              {overview.pending_recommendations.map((rec) => (
                <li
                  key={rec.id}
                  className="rounded-lg border border-slate-800 bg-slate-900/70 p-2.5 space-y-1"
                >
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-cyan-300">
                      Suggest {rec.current_max_requests} → {rec.recommended_max_requests} req /{" "}
                      {rec.window_seconds}s
                    </span>
                    <span className="rounded-full border border-amber-500/40 bg-amber-500/10 px-2 py-0.5 text-[10px] text-amber-300">
                      {rec.status}
                    </span>
                  </div>
                  <p className="text-[11px] text-slate-300">{rec.rationale}</p>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>

      {showTech && (
        <div className="rounded-lg bg-slate-950 p-3 font-mono text-xs text-slate-400">
          POST /demo/ai/train (limited to 3/min) and POST /demo/ai/detect (limited to 6/min) are
          mounted only when DEMO_MODE=true. Training uses a pure-NumPy Isolation Forest on aggregated
          time-window features from request_audit_logs; recommendations are saved as pending and
          never auto-applied.
        </div>
      )}
    </section>
  );
}
