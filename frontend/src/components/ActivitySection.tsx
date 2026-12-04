import { useCallback, useEffect, useState } from "react";
import { Activity, ExternalLink, RefreshCw } from "lucide-react";
import { fetchDemoActivity } from "../api/gateway";
import type { DemoActivityResponse } from "../types/demo";

interface ActivitySectionProps {
  counters: {
    allowed: number;
    fake_id: number;
    rate_limited: number;
    unavailable: number;
  };
}

export function ActivitySection({ counters }: ActivitySectionProps) {
  const [dbActivity, setDbActivity] = useState<DemoActivityResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const loadDbActivity = useCallback(async () => {
    setLoading(true);
    try {
      const data = await fetchDemoActivity(10);
      setDbActivity(data);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not fetch database activity.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadDbActivity();
  }, [loadDbActivity]);

  const totalSession =
    counters.allowed + counters.fake_id + counters.rate_limited + counters.unavailable;

  return (
    <section
      id="activity"
      className="rounded-2xl border border-slate-800 bg-slate-900/60 p-6 space-y-5"
    >
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <span className="text-xs font-semibold uppercase tracking-wider text-cyan-400">
            Section 6 · Activity &amp; Observability
          </span>
          <h2 className="mt-1 text-xl font-bold text-white">
            Real Counters, Database Audit Log &amp; Grafana Dashboard
          </h2>
          <p className="mt-1 text-sm text-slate-400">
            Every request creates a permanent database record and feeds live Prometheus metrics
            visualized in Grafana.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={() => void loadDbActivity()}
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs font-medium text-slate-200 hover:bg-slate-800 disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            <span>Refresh DB Logs</span>
          </button>

          <a
            href="http://127.0.0.1:3000"
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1.5 rounded-lg bg-amber-500/20 border border-amber-500/40 px-3.5 py-2 text-xs font-semibold text-amber-200 hover:bg-amber-500/30"
          >
            <Activity className="h-3.5 w-3.5" />
            <span>Open Grafana (127.0.0.1:3000)</span>
            <ExternalLink className="h-3 w-3" />
          </a>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-4 space-y-2 lg:col-span-4">
          <div className="text-xs font-semibold uppercase tracking-wider text-slate-400">
            Database Totals (Persisted)
          </div>
          {error ? (
            <p className="text-xs text-rose-300">{error}</p>
          ) : dbActivity ? (
            <div className="grid grid-cols-2 gap-2.5 pt-1">
              <div className="rounded-lg bg-slate-900 p-2.5">
                <div className="text-[11px] text-slate-400">Total Logged</div>
                <div className="text-lg font-bold text-white">
                  {dbActivity.summary.total_requests}
                </div>
              </div>
              <div className="rounded-lg bg-slate-900 p-2.5">
                <div className="text-[11px] text-slate-400">Error Count</div>
                <div className="text-lg font-bold text-rose-300">
                  {dbActivity.summary.error_requests}
                </div>
              </div>
              <div className="rounded-lg bg-slate-900 p-2.5">
                <div className="text-[11px] text-slate-400">Avg Latency</div>
                <div className="text-lg font-bold text-cyan-300">
                  {Math.round(dbActivity.summary.avg_latency_ms)} ms
                </div>
              </div>
              <div className="rounded-lg bg-slate-900 p-2.5">
                <div className="text-[11px] text-slate-400">This Tab Total</div>
                <div className="text-lg font-bold text-emerald-300">{totalSession}</div>
              </div>
            </div>
          ) : (
            <p className="text-xs text-slate-500">Loading database totals...</p>
          )}
          <p className="pt-1 text-[11px] text-slate-500">
            Grafana local default login: <code>admin</code> / <code>admin</code> · Prometheus:{" "}
            <a
              href="http://127.0.0.1:9090"
              target="_blank"
              rel="noreferrer"
              className="underline hover:text-slate-300"
            >
              127.0.0.1:9090
            </a>
          </p>
        </div>

        <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-4 lg:col-span-8">
          <div className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-400">
            Latest Persisted Audit Records (PostgreSQL)
          </div>
          {!dbActivity || dbActivity.recent.length === 0 ? (
            <p className="text-xs text-slate-500">
              No persisted requests yet. Send requests in the Live Playground and click Refresh DB
              Logs.
            </p>
          ) : (
            <div className="max-h-48 overflow-y-auto pr-1">
              <table className="w-full text-left text-xs">
                <thead className="text-[11px] text-slate-500 border-b border-slate-800">
                  <tr>
                    <th className="py-1.5 pr-2">Path</th>
                    <th className="py-1.5 pr-2">Status</th>
                    <th className="py-1.5 pr-2">Server</th>
                    <th className="py-1.5 pr-2">Speed</th>
                    <th className="py-1.5">Limit</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60 text-slate-300">
                  {dbActivity.recent.map((row) => (
                    <tr key={row.id}>
                      <td className="py-1.5 pr-2 font-mono text-[11px]">{row.path}</td>
                      <td className="py-1.5 pr-2">HTTP {row.status_code}</td>
                      <td className="py-1.5 pr-2 text-cyan-300">
                        {row.upstream_service ?? "gateway"}
                      </td>
                      <td className="py-1.5 pr-2">{Math.round(row.latency_ms)}ms</td>
                      <td className="py-1.5 text-slate-400">
                        {row.rate_limit_decision ?? "-"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
