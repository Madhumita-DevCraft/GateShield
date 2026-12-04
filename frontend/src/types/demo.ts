export interface UpstreamStatus {
  url: string;
  healthy: boolean;
  consecutive_failures: number;
  consecutive_successes: number;
}

export interface CircuitBreakerStatus {
  enabled: boolean;
  state: "CLOSED" | "OPEN" | "HALF_OPEN" | "DISABLED";
  failure_count?: number;
  failure_threshold?: number;
  recovery_timeout_seconds?: number;
}

export interface DemoStatus {
  gateway_status: string;
  redis: string;
  database: string;
  circuit_breaker: CircuitBreakerStatus;
  upstreams: UpstreamStatus[];
  rate_limit: {
    enabled: boolean;
    default_max_requests: number;
    window_seconds: number;
  };
}

export interface DemoSession {
  client_id: string;
  name: string;
  key_prefix: string;
  api_key: string;
}

export type OutcomeKind = "allowed" | "fake_id" | "rate_limited" | "unavailable";

export interface ProxyCallResult {
  statusCode: number;
  outcome: OutcomeKind;
  upstreamInstance: string | null;
  requestId: string | null;
  latencyMs: number;
  message: string;
}

export interface TimelineEntry {
  id: string;
  timestamp: string;
  label: string;
  outcome: OutcomeKind;
  statusCode: number;
  server: string | null;
  latencyMs: number;
  detail: string;
}

export interface Explanation {
  title: string;
  whatIDid: string;
  whatHappened: string;
  whyItMatters: string;
  technicalDetails?: string;
}

export interface DemoActivityRow {
  id: number;
  request_id: string;
  method: string;
  path: string;
  upstream_service: string | null;
  status_code: number;
  latency_ms: number;
  rate_limit_decision: string | null;
  circuit_breaker_state: string | null;
  created_at: string;
}

export interface DemoActivityResponse {
  summary: {
    total_requests: number;
    error_requests: number;
    avg_latency_ms: number;
    max_latency_ms?: number;
    status_breakdown?: Record<string, number>;
  };
  recent: DemoActivityRow[];
}

export interface AiAnomalyItem {
  id: number;
  window_start: string;
  client_id: string | null;
  anomaly_score: number;
  request_count: number;
  error_rate: number;
  reasons: string[];
}

export interface AiRecommendationItem {
  id: number;
  client_id: string | null;
  route_pattern: string | null;
  current_max_requests: number;
  recommended_max_requests: number;
  window_seconds: number;
  rationale: string;
  status: string;
}

export interface AiOverviewResponse {
  enabled: boolean;
  is_trained: boolean;
  anomalies: AiAnomalyItem[];
  pending_recommendations: AiRecommendationItem[];
}

export interface AiTrainResult {
  sample_count?: number;
  contamination?: number;
  model_path?: string;
}

export interface AiDetectResult {
  windows_evaluated: number;
  anomalies_detected: number;
  recommendations_created: number;
}
