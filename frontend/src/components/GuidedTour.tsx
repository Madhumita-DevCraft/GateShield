import { useState } from "react";
import {
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Compass,
  X,
} from "lucide-react";

interface TourStep {
  id: string;
  sectionId: string;
  title: string;
  whatItIs: string;
  whyItMatters: string;
  tryHint: string;
}

const TOUR_STEPS: TourStep[] = [
  {
    id: "welcome",
    sectionId: "welcome",
    title: "1. Welcome: The Security Guard Analogy",
    whatItIs:
      "GateShield sits in front of backend servers like a security guard at a building entrance.",
    whyItMatters:
      "One central checkpoint protects every backend service without duplicating security code.",
    tryHint: "Review the 3 cards in Section 1, then click Next to walk through a request.",
  },
  {
    id: "journey",
    sectionId: "journey",
    title: "2. Journey of a Request (Illustration)",
    whatItIs:
      "A 10-step animated walkthrough showing every check GateShield runs on an API call.",
    whyItMatters:
      "Shows how ID cards, speed limits, safety switches, and audit logs work together in order.",
    tryHint: "Press Auto-play or click individual steps in Section 2.",
  },
  {
    id: "playground",
    sectionId: "playground",
    title: "3. Live 3D Playground",
    whatItIs:
      "Real HTTP requests sent from your browser to the live gateway, visualized as glowing particles.",
    whyItMatters:
      "Green = allowed, Red = fake ID blocked, Amber = too many requests, Grey = server unavailable.",
    tryHint: "Try sending a genuine request, a fake ID, or 100 quick requests in Section 3.",
  },
  {
    id: "servers",
    sectionId: "servers",
    title: "4. Servers, Failover & Recovery",
    whatItIs:
      "Traffic alternates between Server 1 and Server 2, automatically skipping a downed server.",
    whyItMatters:
      "Keeps your app online even if one backend server crashes or restarts.",
    tryHint: "Click 'Try it: Send 4 alternating requests' in Section 4 to watch Server 1 and 2 alternate.",
  },
  {
    id: "id-cards",
    sectionId: "id-cards",
    title: "5. ID Cards (Hashed API Keys)",
    whatItIs:
      "Only a one-way cryptographic fingerprint (HMAC-SHA256 hash) is saved in PostgreSQL.",
    whyItMatters:
      "Raw secret keys are never stored in the database, and valid keys survive gateway restarts.",
    tryHint: "Copy 'docker compose restart gateway' in Section 5 to test key persistence.",
  },
  {
    id: "activity",
    sectionId: "activity",
    title: "6. Activity & Grafana Dashboards",
    whatItIs:
      "Permanent PostgreSQL audit logs paired with live Prometheus metrics and Grafana charts.",
    whyItMatters:
      "Operators can trace every request and spot latency or error spikes in real time.",
    tryHint: "Click 'Refresh DB Logs' or open Grafana at 127.0.0.1:3000 in Section 6.",
  },
  {
    id: "ai-insights",
    sectionId: "ai-insights",
    title: "7. AI Insights (Experimental)",
    whatItIs:
      "An Isolation Forest model that inspects traffic time windows and drafts pending rate-limit advice.",
    whyItMatters:
      "Helps spot unusual spikes while keeping a human in charge—no automatic limit changes.",
    tryHint: "Click 'Train Model (Demo)' and 'Check for Anomalies' in Section 7.",
  },
  {
    id: "under-the-hood",
    sectionId: "under-the-hood",
    title: "8. Under the Hood & Honest Limits",
    whatItIs:
      "Architecture summary, 68 passing tests, Ruff/Bandit security checks, and measured Locust data.",
    whyItMatters:
      "States exact measured results (683 of 1,052 Locust requests were 429s) without exaggerated claims.",
    tryHint: "Scroll through Section 8, then click Summary for the final summary.",
  },
];

interface GuidedTourProps {
  open: boolean;
  onClose: () => void;
}

export function GuidedTour({ open, onClose }: GuidedTourProps) {
  const [stepIdx, setStepIdx] = useState(0);

  if (!open) return null;

  const isSummary = stepIdx >= TOUR_STEPS.length;
  const current = !isSummary ? TOUR_STEPS[stepIdx] : null;

  const goToStep = (nextIdx: number) => {
    const clamped = Math.max(0, Math.min(TOUR_STEPS.length, nextIdx));
    setStepIdx(clamped);
    if (clamped < TOUR_STEPS.length) {
      const target = document.getElementById(TOUR_STEPS[clamped].sectionId);
      target?.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  };

  return (
    <div
      role="dialog"
      aria-label="Guided Tour"
      className="fixed bottom-4 right-4 z-[9999] w-[min(92vw,420px)] rounded-2xl border border-cyan-500/40 bg-slate-950/95 p-5 shadow-2xl shadow-cyan-950/50 backdrop-blur"
    >
      <div className="flex items-center justify-between gap-2">
        <div className="inline-flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-cyan-300">
          <Compass className="h-4 w-4" />
          <span>
            Guided Tour ·{" "}
            {isSummary ? "Final Summary" : `Step ${stepIdx + 1} of ${TOUR_STEPS.length}`}
          </span>
        </div>
        <button
          onClick={onClose}
          aria-label="Close Guided Tour"
          className="rounded-lg p-1 text-slate-400 hover:bg-slate-800 hover:text-white"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      {current ? (
        <div className="mt-3 space-y-2">
          <h3 className="text-base font-bold text-white">{current.title}</h3>
          <p className="text-xs leading-relaxed text-slate-300">
            <strong className="text-slate-100">What it is:</strong> {current.whatItIs}
          </p>
          <p className="text-xs leading-relaxed text-slate-300">
            <strong className="text-slate-100">Why it matters:</strong> {current.whyItMatters}
          </p>
          <p className="rounded-lg border border-slate-800 bg-slate-900/70 px-3 py-2 text-[11px] text-cyan-200">
            <strong>Try it:</strong> {current.tryHint}
          </p>
        </div>
      ) : (
        <div className="mt-3 space-y-2.5">
          <div className="flex items-center gap-2 text-base font-bold text-emerald-300">
            <CheckCircle2 className="h-5 w-5" />
            <span>Tour Complete — Key Takeaways</span>
          </div>
          <ul className="list-disc space-y-1 pl-4 text-xs text-slate-300">
            <li>
              <strong>Security first:</strong> API keys are hashed in PostgreSQL; invalid keys and
              floods are stopped at the door.
            </li>
            <li>
              <strong>Resilient:</strong> Traffic alternates across healthy servers, and the safety
              switch protects struggling backends.
            </li>
            <li>
              <strong>Observable &amp; honest:</strong> Real PostgreSQL logs, Grafana metrics, 68
              passing tests, and human-reviewed experimental AI.
            </li>
          </ul>
        </div>
      )}

      <div className="mt-4 flex items-center justify-between border-t border-slate-800 pt-3">
        <button
          disabled={stepIdx === 0}
          onClick={() => goToStep(stepIdx - 1)}
          className="inline-flex items-center gap-1 rounded-lg border border-slate-700 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-800 disabled:opacity-40"
        >
          <ChevronLeft className="h-3.5 w-3.5" />
          <span>Back</span>
        </button>

        <div className="flex items-center gap-1">
          {TOUR_STEPS.map((s, idx) => (
            <button
              key={s.id}
              aria-label={`Jump to ${s.title}`}
              onClick={() => goToStep(idx)}
              className={`h-2 w-2 rounded-full transition ${
                idx === stepIdx ? "bg-cyan-400 w-4" : "bg-slate-700 hover:bg-slate-500"
              }`}
            />
          ))}
        </div>

        {isSummary ? (
          <button
            onClick={onClose}
            className="inline-flex items-center gap-1 rounded-lg bg-emerald-500 px-3.5 py-1.5 text-xs font-semibold text-slate-950 hover:bg-emerald-400"
          >
            <span>Finish</span>
          </button>
        ) : (
          <button
            onClick={() => goToStep(stepIdx + 1)}
            className="inline-flex items-center gap-1 rounded-lg bg-cyan-500 px-3.5 py-1.5 text-xs font-semibold text-slate-950 hover:bg-cyan-400"
          >
            <span>{stepIdx === TOUR_STEPS.length - 1 ? "Summary" : "Next"}</span>
            <ChevronRight className="h-3.5 w-3.5" />
          </button>
        )}
      </div>
    </div>
  );
}
