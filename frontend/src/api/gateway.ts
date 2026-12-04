import type {
  AiDetectResult,
  AiOverviewResponse,
  AiTrainResult,
  DemoActivityResponse,
  DemoSession,
  DemoStatus,
  OutcomeKind,
  ProxyCallResult,
} from "../types/demo";

const SESSION_KEY = "gateshield_demo_session";

export function getStoredSession(): DemoSession | null {
  try {
    const raw = sessionStorage.getItem(SESSION_KEY);
    return raw ? (JSON.parse(raw) as DemoSession) : null;
  } catch {
    return null;
  }
}

export function clearStoredSession(): void {
  try {
    sessionStorage.removeItem(SESSION_KEY);
  } catch {
    // ignore storage errors
  }
}

export async function ensureDemoSession(forceNew = false): Promise<DemoSession> {
  if (!forceNew) {
    const existing = getStoredSession();
    if (existing?.api_key) {
      return existing;
    }
  }
  const resp = await fetch("/api/demo/session", { method: "POST" });
  if (!resp.ok) {
    const text = await resp.text();
    throw new Error(
      resp.status === 404
        ? "Demo mode is disabled on the backend (DEMO_MODE=false)."
        : `Could not create demo ID card (${resp.status}): ${text}`
    );
  }
  const session = (await resp.json()) as DemoSession;
  try {
    sessionStorage.setItem(SESSION_KEY, JSON.stringify(session));
  } catch {
    // ignore storage errors
  }
  return session;
}

export async function fetchDemoStatus(): Promise<DemoStatus> {
  const resp = await fetch("/api/demo/status");
  if (!resp.ok) {
    throw new Error(
      resp.status === 404
        ? "Demo mode is off (DEMO_MODE=false). Start Docker with DEMO_MODE=true."
        : `Backend returned status ${resp.status}`
    );
  }
  return (await resp.json()) as DemoStatus;
}

export async function fetchDemoActivity(limit = 12): Promise<DemoActivityResponse> {
  const resp = await fetch(`/api/demo/activity?limit=${limit}`);
  if (!resp.ok) {
    throw new Error(`Could not load database activity (${resp.status}).`);
  }
  return (await resp.json()) as DemoActivityResponse;
}

async function readErrorDetail(resp: Response, fallback: string): Promise<string> {
  try {
    const body = (await resp.json()) as { detail?: string };
    if (body.detail) return body.detail;
  } catch {
    // ignore JSON parse errors
  }
  return `${fallback} (${resp.status})`;
}

export async function fetchAiOverview(): Promise<AiOverviewResponse> {
  const resp = await fetch("/api/demo/ai/overview");
  if (!resp.ok) {
    throw new Error(await readErrorDetail(resp, "Could not load AI overview"));
  }
  return (await resp.json()) as AiOverviewResponse;
}

export async function trainAiModel(): Promise<AiTrainResult> {
  const resp = await fetch("/api/demo/ai/train", { method: "POST" });
  if (!resp.ok) {
    throw new Error(await readErrorDetail(resp, "AI training failed"));
  }
  return (await resp.json()) as AiTrainResult;
}

export async function detectAiAnomalies(): Promise<AiDetectResult> {
  const resp = await fetch("/api/demo/ai/detect", { method: "POST" });
  if (!resp.ok) {
    throw new Error(await readErrorDetail(resp, "AI anomaly detection failed"));
  }
  return (await resp.json()) as AiDetectResult;
}

function classifyOutcome(statusCode: number): OutcomeKind {
  if (statusCode >= 200 && statusCode < 300) return "allowed";
  if (statusCode === 401 || statusCode === 403) return "fake_id";
  if (statusCode === 429) return "rate_limited";
  return "unavailable";
}

export async function sendGatewayRequest(
  path: string,
  apiKey: string
): Promise<ProxyCallResult> {
  const start = performance.now();
  const resp = await fetch(`/api${path}`, {
    method: "GET",
    headers: { "X-API-Key": apiKey },
  });
  const latencyMs = Math.round(performance.now() - start);
  const outcome = classifyOutcome(resp.status);
  const upstreamInstance = resp.headers.get("X-Upstream-Instance");
  const requestId = resp.headers.get("X-Request-ID");

  let message = "";
  try {
    const data = (await resp.json()) as Record<string, unknown>;
    if (data.instance && typeof data.instance === "string") {
      message = `Answered by ${data.instance}`;
    } else if (data.error && typeof data.error === "object") {
      message = String((data.error as Record<string, unknown>).message ?? "");
    }
  } catch {
    message = resp.statusText;
  }

  return {
    statusCode: resp.status,
    outcome,
    upstreamInstance,
    requestId,
    latencyMs,
    message,
  };
}
