export type ThemeId = "brand" | "obsidian" | "frost" | "sentinel";

export const THEME_OPTIONS: { id: ThemeId; label: string; swatch: string }[] = [
  { id: "brand", label: "GateShield Brand", swatch: "#00c8ff" },
  { id: "obsidian", label: "Obsidian & Gold", swatch: "#eab308" },
  { id: "frost", label: "Nordic Frost (Light)", swatch: "#1d4ed8" },
  { id: "sentinel", label: "Emerald Sentinel", swatch: "#10b981" },
];

interface ThemeBackgroundProps {
  animate: boolean;
}

export function ThemeBackground({ animate }: ThemeBackgroundProps) {
  return (
    <div
      aria-hidden="true"
      className="pointer-events-none fixed inset-0 -z-10 overflow-hidden"
      style={{ backgroundColor: "var(--gs-bg)" }}
    >
      {/* Subtle architectural grid */}
      <div
        className="absolute inset-0"
        style={{
          backgroundImage:
            "linear-gradient(to right, var(--gs-grid) 1px, transparent 1px), linear-gradient(to bottom, var(--gs-grid) 1px, transparent 1px)",
          backgroundSize: "48px 48px",
        }}
      />

      {/* Soft drifting aurora glows */}
      <div
        className={`absolute -left-24 -top-24 h-[460px] w-[460px] rounded-full blur-[110px] ${
          animate ? "gs-aurora-1" : ""
        }`}
        style={{ background: "var(--gs-glow-1)" }}
      />
      <div
        className={`absolute -bottom-32 -right-24 h-[520px] w-[520px] rounded-full blur-[120px] ${
          animate ? "gs-aurora-2" : ""
        }`}
        style={{ background: "var(--gs-glow-2)" }}
      />
    </div>
  );
}
