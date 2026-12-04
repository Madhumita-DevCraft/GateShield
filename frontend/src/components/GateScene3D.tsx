import { Component, type ReactNode, useEffect, useMemo, useRef, useState } from "react";
import { Canvas, useFrame } from "@react-three/fiber";
import { Html, Line, OrbitControls } from "@react-three/drei";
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

function ShieldNode({ cbState }: { cbState: string }) {
  const meshRef = useRef<THREE.Mesh>(null);
  const ringRef = useRef<THREE.Mesh>(null);
  const color =
    cbState === "OPEN" ? "#f43f5e" : cbState === "HALF_OPEN" ? "#f59e0b" : "#22d3ee";

  useFrame((_, delta) => {
    if (meshRef.current) meshRef.current.rotation.y += delta * 0.45;
    if (ringRef.current) ringRef.current.rotation.z -= delta * 0.3;
  });

  return (
    <group position={[0, 0.1, 0]}>
      <mesh ref={meshRef}>
        <octahedronGeometry args={[0.9, 0]} />
        <meshStandardMaterial
          color={color}
          emissive={color}
          emissiveIntensity={0.55}
          roughness={0.25}
          metalness={0.4}
        />
      </mesh>
      <mesh ref={ringRef} rotation={[Math.PI / 2, 0, 0]}>
        <torusGeometry args={[1.3, 0.04, 16, 48]} />
        <meshStandardMaterial color={color} emissive={color} emissiveIntensity={0.4} />
      </mesh>
      <Html position={[0, -1.55, 0]} center zIndexRange={[10, 0]}>
        <div className="whitespace-nowrap rounded-md border border-slate-700 bg-slate-950/90 px-2.5 py-1 text-center text-xs shadow">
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
  const color = healthy ? "#10b981" : "#f43f5e";
  return (
    <group position={position}>
      <mesh>
        <boxGeometry args={[1.0, 1.15, 0.85]} />
        <meshStandardMaterial
          color={healthy ? "#064e3b" : "#4c0519"}
          emissive={color}
          emissiveIntensity={healthy ? 0.35 : 0.45}
          roughness={0.35}
          metalness={0.3}
        />
      </mesh>
      <Html position={[0, -0.95, 0]} center zIndexRange={[10, 0]}>
        <div className="whitespace-nowrap rounded-md border border-slate-700 bg-slate-950/90 px-2 py-0.5 text-center text-[11px]">
          <span className="font-semibold text-slate-100">{label}</span>{" "}
          <span style={{ color }}>({healthy ? "Healthy" : "Down"})</span>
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
    if (particle.outcome !== "allowed") return new THREE.Vector3(-0.6, 0.85, 0.3);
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
        <meshStandardMaterial color={color} emissive={color} emissiveIntensity={1.2} />
      </mesh>
      <Html position={[0, 0.35, 0]} center zIndexRange={[10, 0]}>
        <span
          className="whitespace-nowrap rounded px-1.5 py-0.5 text-[10px] font-semibold text-slate-950"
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
      <div className="gs-scene-dark relative h-[340px] w-full overflow-hidden rounded-2xl border border-slate-800 bg-[#070b14] shadow-xl">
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

        <Canvas camera={{ position: [0, 0.8, 7.6], fov: 42 }} dpr={[1, 1.5]}>
          <color attach="background" args={["#070b14"]} />
          <ambientLight intensity={0.6} />
          <pointLight position={[0, 4, 4]} intensity={1.4} color="#38bdf8" />
          <pointLight position={[-4, 2, 2]} intensity={0.8} color="#818cf8" />

          {/* Visitor */}
          <group position={[-4.2, 0.1, 0]}>
            <mesh>
              <sphereGeometry args={[0.62, 24, 24]} />
              <meshStandardMaterial
                color="#6366f1"
                emissive="#6366f1"
                emissiveIntensity={0.45}
                roughness={0.3}
              />
            </mesh>
            <Html position={[0, -1.05, 0]} center zIndexRange={[10, 0]}>
              <div className="whitespace-nowrap rounded-md border border-slate-700 bg-slate-950/90 px-2 py-0.5 text-xs font-semibold text-indigo-200">
                Visitor
              </div>
            </Html>
          </group>

          <ShieldNode cbState={cbState} />
          <ServerNode position={[4.0, 1.35, 0]} label="Server 1" healthy={s1Healthy} />
          <ServerNode position={[4.0, -1.25, 0]} label="Server 2" healthy={s2Healthy} />

          {/* Connection Lines */}
          <Line points={[[-3.5, 0.1, 0], [-1.0, 0.1, 0]]} color="#334155" lineWidth={1.5} />
          <Line
            points={[[1.0, 0.1, 0], [3.4, 1.35, 0]]}
            color={s1Healthy ? "#10b981" : "#f43f5e"}
            lineWidth={1.5}
          />
          <Line
            points={[[1.0, 0.1, 0], [3.4, -1.25, 0]]}
            color={s2Healthy ? "#10b981" : "#f43f5e"}
            lineWidth={1.5}
          />

          {visibleParticles.map((p) => (
            <AnimatedParticle key={p.id} particle={p} />
          ))}

          <OrbitControls enableZoom={false} enablePan={false} maxPolarAngle={Math.PI / 1.9} />
        </Canvas>
      </div>
    </WebGLErrorBoundary>
  );
}
