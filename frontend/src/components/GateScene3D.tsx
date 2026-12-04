import { Component, type ReactNode, useEffect, useMemo, useRef, useState } from "react";
import { Canvas, useFrame } from "@react-three/fiber";
import { Html, Line, OrbitControls, RoundedBox } from "@react-three/drei";
import * as THREE from "three";
import type { CircuitBreakerStatus, OutcomeKind, UpstreamStatus } from "../types/demo";
import { GateScene2D } from "./GateScene2D";

export interface SceneParticle {
  id: string;
  outcome: OutcomeKind;
  targetServer: "mock-upstream-1" | "mock-upstream-2" | null;
  createdAt: number;
}

interface Props {
  circuitBreaker: CircuitBreakerStatus | null;
  upstreams: UpstreamStatus[];
  particles: SceneParticle[];
  lastOutcome: OutcomeKind | null;
  lastServer: string | null;
  force2D: boolean;
}

const OUTCOME_COLORS: Record<OutcomeKind, string> = {
  allowed: "#10b981",
  fake_id: "#f43f5e",
  rate_limited: "#f59e0b",
  unavailable: "#94a3b8",
};

const OUTCOME_LABELS: Record<OutcomeKind, string> = {
  allowed: "Allowed",
  fake_id: "Fake ID",
  rate_limited: "Too many",
  unavailable: "Unavailable",
};

class WebGLErrorBoundary extends Component<
  { fallback: ReactNode; children: ReactNode },
  { hasError: boolean }
> {
  state = { hasError: false };
  static getDerivedStateFromError() {
    return { hasError: true };
  }
  render() {
    if (this.state.hasError) return this.props.fallback;
    return this.props.children;
  }
}

function VisitorNode() {
  const groupRef = useRef<THREE.Group>(null);
  useFrame(({ clock }) => {
    if (groupRef.current) {
      groupRef.current.position.y = 0.08 + Math.sin(clock.getElapsedTime() * 1.3) * 0.05;
    }
  });

  return (
    <group position={[-4.2, 0.08, 0]}>
      <group ref={groupRef} rotation={[0.1, 0.38, 0]}>
        {/* Laptop base */}
        <RoundedBox args={[1.25, 0.08, 0.85]} radius={0.03} position={[0, -0.35, 0.1]}>
          <meshStandardMaterial color="#1e293b" metalness={0.75} roughness={0.28} />
        </RoundedBox>
        {/* Keyboard glow strip */}
        <mesh position={[0, -0.3, 0.12]}>
          <boxGeometry args={[0.98, 0.02, 0.52]} />
          <meshStandardMaterial color="#0f172a" emissive="#38bdf8" emissiveIntensity={0.22} />
        </mesh>

        {/* Laptop screen lid */}
        <group position={[0, 0.08, -0.32]} rotation={[-0.22, 0, 0]}>
          <RoundedBox args={[1.25, 0.82, 0.06]} radius={0.03}>
            <meshStandardMaterial color="#0f172a" metalness={0.8} roughness={0.25} />
          </RoundedBox>
          {/* Glowing display */}
          <mesh position={[0, 0, 0.035]}>
            <planeGeometry args={[1.1, 0.68]} />
            <meshStandardMaterial
              color="#0c4a6e"
              emissive="#38bdf8"
              emissiveIntensity={0.45}
              roughness={0.2}
            />
          </mesh>
          {/* Stylized User Avatar Hologram */}
          <mesh position={[0, 0.1, 0.1]}>
            <sphereGeometry args={[0.13, 20, 20]} />
            <meshStandardMaterial color="#c7d2fe" emissive="#6366f1" emissiveIntensity={0.75} />
          </mesh>
          <mesh position={[0, -0.14, 0.1]}>
            <cylinderGeometry args={[0.16, 0.24, 0.22, 20]} />
            <meshStandardMaterial color="#818cf8" emissive="#6366f1" emissiveIntensity={0.6} />
          </mesh>
        </group>
      </group>

      {/* Pedestal glow ring */}
      <mesh position={[0, -0.58, 0]} rotation={[Math.PI / 2, 0, 0]}>
        <torusGeometry args={[0.72, 0.025, 12, 40]} />
        <meshStandardMaterial color="#6366f1" emissive="#6366f1" emissiveIntensity={0.6} />
      </mesh>

      <Html position={[0, -1.05, 0]} center zIndexRange={[10, 0]}>
        <div className="whitespace-nowrap rounded-md border border-indigo-500/40 bg-slate-950/90 px-2.5 py-0.5 text-xs font-semibold text-indigo-200 shadow">
          Visitor (Client)
        </div>
      </Html>
    </group>
  );
}

function ShieldNode({ cbState }: { cbState: string }) {
  const shieldGroupRef = useRef<THREE.Group>(null);
  const ringRef = useRef<THREE.Mesh>(null);
  const [logoTex, setLogoTex] = useState<THREE.Texture | null>(null);

  const color =
    cbState === "OPEN" ? "#f43f5e" : cbState === "HALF_OPEN" ? "#f59e0b" : "#00c8ff";

  useEffect(() => {
    const loader = new THREE.TextureLoader();
    let mounted = true;
    loader.load(
      "/gateshield-logo.jpg",
      (tex) => {
        if (!mounted) {
          tex.dispose();
          return;
        }
        tex.colorSpace = THREE.SRGBColorSpace;
        setLogoTex(tex);
      },
      undefined,
      () => {
        // Fallback silently to metallic shield if image fails
      }
    );
    return () => {
      mounted = false;
    };
  }, []);

  const shieldGeo = useMemo(() => {
    const shape = new THREE.Shape();
    shape.moveTo(0, 1.15);
    shape.lineTo(0.95, 0.75);
    shape.quadraticCurveTo(0.98, -0.35, 0, -1.15);
    shape.quadraticCurveTo(-0.98, -0.35, -0.95, 0.75);
    shape.closePath();

    const geo = new THREE.ExtrudeGeometry(shape, {
      depth: 0.22,
      bevelEnabled: true,
      bevelThickness: 0.06,
      bevelSize: 0.05,
      bevelSegments: 4,
    });
    geo.center();
    return geo;
  }, []);

  useFrame(({ clock }, delta) => {
    const t = clock.getElapsedTime();
    if (shieldGroupRef.current) {
      // Gentle showcase sway so GateShield logo remains readable
      shieldGroupRef.current.rotation.y = Math.sin(t * 0.8) * 0.2;
      shieldGroupRef.current.position.y = Math.sin(t * 1.1) * 0.04;
    }
    if (ringRef.current) {
      ringRef.current.rotation.z -= delta * 0.45;
    }
  });

  return (
    <group position={[0, 0.1, 0]}>
      <group ref={shieldGroupRef}>
        {/* Metallic beveled 3D shield body */}
        <mesh geometry={shieldGeo}>
          <meshStandardMaterial
            color="#0b132b"
            metalness={0.78}
            roughness={0.22}
            emissive={color}
            emissiveIntensity={0.2}
          />
        </mesh>

        {/* Glowing GateShield emblem disc on front */}
        <mesh position={[0, 0.06, 0.18]}>
          <circleGeometry args={[0.68, 36]} />
          <meshStandardMaterial
            map={logoTex ?? undefined}
            color={logoTex ? "#ffffff" : "#0ea5e9"}
            emissive={color}
            emissiveIntensity={logoTex ? 0.15 : 0.45}
            roughness={0.3}
          />
        </mesh>

        {/* Glowing rim ring around emblem */}
        <mesh position={[0, 0.06, 0.175]}>
          <ringGeometry args={[0.68, 0.74, 36]} />
          <meshStandardMaterial color={color} emissive={color} emissiveIntensity={1.1} />
        </mesh>

        {/* Tilted orbital ring matching the GateShield logo */}
        <mesh ref={ringRef} rotation={[1.15, 0.3, 0]}>
          <torusGeometry args={[1.38, 0.035, 16, 64]} />
          <meshStandardMaterial color={color} emissive={color} emissiveIntensity={0.9} />
        </mesh>
      </group>

      <Html position={[0, -1.62, 0]} center zIndexRange={[10, 0]}>
        <div className="whitespace-nowrap rounded-md border border-cyan-500/40 bg-slate-950/90 px-2.5 py-1 text-center text-xs shadow">
          <div className="font-semibold text-slate-100">GateShield</div>
          <div className="text-[10px] font-bold" style={{ color }}>
            Shield: {cbState}
          </div>
        </div>
      </Html>
    </group>
  );
}

function ServerNode({
  position,
  label,
  healthy,
}: {
  position: [number, number, number];
  label: string;
  healthy: boolean;
}) {
  const ledColor = healthy ? "#10b981" : "#f43f5e";
  const chassisColor = healthy ? "#0f172a" : "#2d0a16";

  return (
    <group position={position} rotation={[0.06, -0.32, 0]}>
      {/* Main brushed-metal server rack cabinet */}
      <RoundedBox args={[1.12, 1.32, 0.92]} radius={0.05}>
        <meshStandardMaterial
          color={chassisColor}
          metalness={0.78}
          roughness={0.28}
          emissive={ledColor}
          emissiveIntensity={0.08}
        />
      </RoundedBox>

      {/* 3 stacked server blade units with glowing LED bars */}
      {[-0.36, 0, 0.36].map((yOffset, idx) => (
        <group key={idx} position={[0, yOffset, 0.465]}>
          {/* Blade faceplate */}
          <mesh>
            <boxGeometry args={[0.94, 0.24, 0.03]} />
            <meshStandardMaterial color="#1e293b" metalness={0.6} roughness={0.4} />
          </mesh>
          {/* Status LED bar */}
          <mesh position={[-0.24, 0, 0.02]}>
            <boxGeometry args={[0.34, 0.045, 0.015]} />
            <meshStandardMaterial
              color={ledColor}
              emissive={ledColor}
              emissiveIntensity={healthy ? 1.4 : 0.9}
            />
          </mesh>
          {/* Drive activity dots */}
          <mesh position={[0.22, 0, 0.02]}>
            <sphereGeometry args={[0.028, 12, 12]} />
            <meshStandardMaterial
              color={healthy ? "#38bdf8" : "#f43f5e"}
              emissive={healthy ? "#38bdf8" : "#f43f5e"}
              emissiveIntensity={1.2}
            />
          </mesh>
          <mesh position={[0.34, 0, 0.02]}>
            <sphereGeometry args={[0.028, 12, 12]} />
            <meshStandardMaterial
              color={ledColor}
              emissive={ledColor}
              emissiveIntensity={1.1}
            />
          </mesh>
        </group>
      ))}

      {/* Pedestal glow ring */}
      <mesh position={[0, -0.72, 0]} rotation={[Math.PI / 2, 0, 0]}>
        <torusGeometry args={[0.68, 0.022, 12, 36]} />
        <meshStandardMaterial color={ledColor} emissive={ledColor} emissiveIntensity={0.55} />
      </mesh>

      <Html position={[0, -1.08, 0]} center zIndexRange={[10, 0]}>
        <div className="whitespace-nowrap rounded-md border border-slate-700 bg-slate-950/90 px-2.5 py-0.5 text-center text-[11px] shadow">
          <span className="font-semibold text-slate-100">{label}</span>{" "}
          <span style={{ color: ledColor }}>({healthy ? "Healthy" : "Down"})</span>
        </div>
      </Html>
    </group>
  );
}

function AnimatedParticle({ particle }: { particle: SceneParticle }) {
  const ref = useRef<THREE.Group>(null);
  const start = useMemo(() => new THREE.Vector3(-4.2, 0.1, 0), []);
  const shield = useMemo(() => new THREE.Vector3(-0.3, 0.1, 0), []);
  const end = useMemo(() => {
    if (particle.outcome !== "allowed") return new THREE.Vector3(-0.6, 0.95, 0.3);
    if (particle.targetServer === "mock-upstream-2") return new THREE.Vector3(4.0, -1.25, 0);
    return new THREE.Vector3(4.0, 1.35, 0);
  }, [particle.outcome, particle.targetServer]);

  useFrame(() => {
    if (!ref.current) return;
    const ageSec = (Date.now() - particle.createdAt) / 1000;
    const t = Math.min(1, ageSec / 1.4);
    if (t < 0.5) {
      ref.current.position.lerpVectors(start, shield, t * 2);
    } else {
      ref.current.position.lerpVectors(shield, end, (t - 0.5) * 2);
    }
  });

  const color = OUTCOME_COLORS[particle.outcome];
  return (
    <group ref={ref} position={[-4.2, 0.1, 0]}>
      <mesh>
        <sphereGeometry args={[0.16, 16, 16]} />
        <meshStandardMaterial color={color} emissive={color} emissiveIntensity={1.3} />
      </mesh>
      <Html position={[0, 0.35, 0]} center zIndexRange={[10, 0]}>
        <span
          className="whitespace-nowrap rounded px-1.5 py-0.5 text-[10px] font-semibold text-slate-950 shadow"
          style={{ backgroundColor: color }}
        >
          {OUTCOME_LABELS[particle.outcome]}
        </span>
      </Html>
    </group>
  );
}

export function GateScene3D({
  circuitBreaker,
  upstreams,
  particles,
  lastOutcome,
  lastServer,
  force2D,
}: Props) {
  const [reducedMotion, setReducedMotion] = useState(false);

  useEffect(() => {
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    setReducedMotion(mq.matches);
    const handler = (e: MediaQueryListEvent) => setReducedMotion(e.matches);
    mq.addEventListener("change", handler);
    return () => mq.removeEventListener("change", handler);
  }, []);

  const fallback = (
    <GateScene2D
      circuitBreaker={circuitBreaker}
      upstreams={upstreams}
      lastOutcome={lastOutcome}
      lastServer={lastServer}
    />
  );

  if (force2D || reducedMotion) {
    return fallback;
  }

  const cbState = circuitBreaker?.state ?? "CLOSED";
  const s1Healthy = upstreams[0]?.healthy ?? true;
  const s2Healthy = upstreams[1]?.healthy ?? true;
  const visibleParticles = particles.slice(-24);

  return (
    <WebGLErrorBoundary fallback={fallback}>
      <div className="gs-scene-dark relative h-[350px] w-full overflow-hidden rounded-2xl border border-slate-800 bg-[#040712] shadow-xl">
        <div className="pointer-events-none absolute left-4 top-3 z-10 flex flex-wrap gap-2 text-[11px]">
          <span className="rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-emerald-300">
            ● Allowed
          </span>
          <span className="rounded-full border border-rose-500/30 bg-rose-500/10 px-2 py-0.5 text-rose-300">
            ● Fake ID
          </span>
          <span className="rounded-full border border-amber-500/30 bg-amber-500/10 px-2 py-0.5 text-amber-300">
            ● Too Many Requests
          </span>
          <span className="rounded-full border border-slate-600 bg-slate-800/80 px-2 py-0.5 text-slate-300">
            ● Unavailable
          </span>
        </div>

        <Canvas camera={{ position: [0, 0.9, 7.8], fov: 42 }} dpr={[1, 1.5]}>
          <color attach="background" args={["#040712"]} />
          <ambientLight intensity={0.75} />
          <directionalLight position={[4, 6, 6]} intensity={1.4} color="#e2e8f0" />
          <pointLight position={[0, 4, 4]} intensity={1.8} color="#38bdf8" />
          <pointLight position={[-4.5, 2, 3]} intensity={1.1} color="#818cf8" />
          <pointLight position={[4.5, 0, 3]} intensity={1.0} color="#10b981" />

          {/* Subtle architectural floor grid */}
          <gridHelper args={[16, 16, "#1e293b", "#0f172a"]} position={[0, -2.1, 0]} />

          <VisitorNode />
          <ShieldNode cbState={cbState} />
          <ServerNode position={[4.0, 1.35, 0]} label="Server 1" healthy={s1Healthy} />
          <ServerNode position={[4.0, -1.25, 0]} label="Server 2" healthy={s2Healthy} />

          {/* Glowing Data Conduits */}
          <Line points={[[-3.3, 0.1, 0], [-1.15, 0.1, 0]]} color="#4f46e5" lineWidth={2} />
          <Line
            points={[[1.15, 0.1, 0], [3.35, 1.35, 0]]}
            color={s1Healthy ? "#10b981" : "#f43f5e"}
            lineWidth={2}
          />
          <Line
            points={[[1.15, 0.1, 0], [3.35, -1.25, 0]]}
            color={s2Healthy ? "#10b981" : "#f43f5e"}
            lineWidth={2}
          />

          {visibleParticles.map((p) => (
            <AnimatedParticle key={p.id} particle={p} />
          ))}

          <OrbitControls enableZoom={false} enablePan={false} maxPolarAngle={Math.PI / 1.85} />
        </Canvas>
      </div>
    </WebGLErrorBoundary>
  );
}
