import { useState } from "react";
import { Check, Copy, Database, KeyRound, Shield } from "lucide-react";
import type { DemoSession } from "../types/demo";

interface IdCardsSectionProps {
  session: DemoSession | null;
  onCopyCommand: (cmd: string) => void;
  copiedCmd: string | null;
}

export function IdCardsSection({ session, onCopyCommand, copiedCmd }: IdCardsSectionProps) {
  const [showTech, setShowTech] = useState(false);
  const restartCmd = "docker compose restart gateway";

  return (
    <section
      id="id-cards"
      className="rounded-2xl border border-slate-800 bg-slate-900/60 p-6 space-y-5"
    >
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <span className="text-xs font-semibold uppercase tracking-wider text-cyan-400">
            Section 5 · ID Cards (API Keys)
          </span>
          <h2 className="mt-1 text-xl font-bold text-white">
            Stored as a One-Way Fingerprint in PostgreSQL
          </h2>
          <p className="mt-1 text-sm text-slate-400">
            GateShield never stores your raw ID card in the database—only a scrambled hash—and it
            survives full gateway restarts.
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
        <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-4 space-y-2.5">
          <div className="flex items-center gap-2 text-sm font-semibold text-emerald-300">
            <Shield className="h-4 w-4" />
            <span>How Your ID Card Is Protected</span>
          </div>
          <p className="text-xs leading-relaxed text-slate-300">
            <strong>What it is:</strong> When this browser tab received its demo ID card, the
            gateway kept only a one-way cryptographic fingerprint (hash) in PostgreSQL.
          </p>
          <p className="text-xs leading-relaxed text-slate-300">
            <strong>Why it matters:</strong> Even if someone reads the database tables, they cannot
            recover the real secret key—just like checking a fingerprint without keeping a copy of
            the key itself.
          </p>
          <div className="rounded-lg border border-slate-800 bg-slate-900/80 p-3 text-xs">
            <div className="flex items-center gap-2 font-semibold text-slate-200">
              <KeyRound className="h-3.5 w-3.5 text-cyan-300" />
              <span>Current Browser Tab ID Card</span>
            </div>
            <div className="mt-1.5 space-y-1 font-mono text-[11px] text-slate-400">
              <div>
                Prefix:{" "}
                <span className="text-cyan-300">{session?.key_prefix ?? "Pending..."}</span>
              </div>
              <div>
                Client ID:{" "}
                <span className="text-slate-300">{session?.client_id ?? "Pending..."}</span>
              </div>
              <div className="text-[10px] text-slate-500">
                Raw secret is held only in this tab&apos;s sessionStorage and never displayed in full.
              </div>
            </div>
          </div>
        </div>

        <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-4 space-y-3">
          <div className="flex items-center gap-2 text-sm font-semibold text-cyan-300">
            <Database className="h-4 w-4" />
            <span>Verify Keys Survive a Gateway Restart</span>
          </div>
          <ol className="list-decimal space-y-1.5 pl-4 text-xs leading-relaxed text-slate-300">
            <li>Copy and run the PowerShell command below to restart the gateway container.</li>
            <li>Wait a few seconds for the status badge at the top to return to Gateway ready.</li>
            <li>
              Click <strong>1. Send a genuine request</strong> in the playground—your existing tab
              ID card still works because its hash is saved in PostgreSQL.
            </li>
          </ol>

          <div className="flex items-center justify-between gap-2 rounded-lg border border-slate-800 bg-slate-950 px-3 py-2">
            <code className="text-xs text-cyan-300">{restartCmd}</code>
            <button
              onClick={() => onCopyCommand(restartCmd)}
              className="inline-flex shrink-0 items-center gap-1 rounded-md border border-slate-700 px-2.5 py-1 text-xs text-slate-300 hover:bg-slate-800"
            >
              {copiedCmd === restartCmd ? (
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
        </div>
      </div>

      {showTech && (
        <div className="rounded-lg bg-slate-950 p-3 font-mono text-xs text-slate-400">
          ApiKeyService computes HMAC-SHA256(key, API_KEY_HASH_SECRET) and stores only key_prefix
          and key_hash in PostgreSQL (api_keys table). Verification uses constant-time comparison
          after hash lookup, and keys persist in the postgres_data Docker volume across restarts.
        </div>
      )}
    </section>
  );
}
