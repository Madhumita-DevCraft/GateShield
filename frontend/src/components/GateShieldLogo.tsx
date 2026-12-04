interface GateShieldLogoProps {
  size?: number;
}

export function GateShieldLogo({ size = 40 }: GateShieldLogoProps) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 64 64"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      aria-label="GateShield Logo"
      className="shrink-0 drop-shadow-[0_0_12px_rgba(0,200,255,0.4)]"
    >
      <defs>
        <linearGradient id="gs-shield-grad" x1="8" y1="6" x2="56" y2="58" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#38bdf8" />
          <stop offset="50%" stopColor="#2563eb" />
          <stop offset="100%" stopColor="#7c3aed" />
        </linearGradient>
        <linearGradient id="gs-orbit-grad" x1="6" y1="40" x2="58" y2="20" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#22d3ee" />
          <stop offset="100%" stopColor="#38bdf8" />
        </linearGradient>
      </defs>

      {/* Outer shield */}
      <path
        d="M32 5L54 13.5V30.5C54 44.2 44.6 54.6 32 59C19.4 54.6 10 44.2 10 30.5V13.5L32 5Z"
        fill="#0b132b"
        stroke="url(#gs-shield-grad)"
        strokeWidth="2.6"
      />

      {/* Inner G monogram */}
      <path
        d="M41.5 24.5C39.2 21.8 35.8 20.3 32 20.3C25.3 20.3 20 25.5 20 32C20 38.5 25.3 43.7 32 43.7C38.1 43.7 42.9 39.5 43.5 33.6H32.5V29.6H47.6V32C47.6 41.2 40.8 48 32 48C23.1 48 16 40.9 16 32C16 23.1 23.1 16 32 16C37.2 16 41.9 18.4 44.9 22.1L41.5 24.5Z"
        fill="#e2e8f0"
      />

      {/* Orbital swoosh */}
      <path
        d="M7 39C12 43.5 24 41.5 36.5 35C48.5 28.8 56.5 21 55.5 16.5"
        stroke="url(#gs-orbit-grad)"
        strokeWidth="2.8"
        strokeLinecap="round"
      />
      <circle cx="52" cy="14" r="2.1" fill="#e0f2fe" />
    </svg>
  );
}
