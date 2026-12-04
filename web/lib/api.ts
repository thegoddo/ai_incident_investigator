import { notFound } from "next/navigation";

export const API_URL = process.env.API_URL ?? "http://127.0.0.1:8000";

export type Report = {
  method: "agent" | "statistical";
  summary: string;
  root_cause_service: string;
  root_cause: string;
  confidence: "low" | "medium" | "high";
  next_steps: string[];
};

export type Incident = {
  id: string;
  started_at: string;
  last_seen_at: string;
  services: string[];
  upload_name: string | null;
  status: "investigating" | "investigated";
  report: Report | null;
};

export type Deviation = {
  metric: "log_count" | "error_rate" | "p95_latency_ms";
  z_score: number;
};

export type IncidentDetail = Incident & {
  anomalies: { service: string; deviations: Deviation[] }[];
};

export type Reading = { count: number; errors: number; p95_latency_ms: number | null };

export type Signals = {
  start: string;
  bucket_seconds: number;
  services: Record<string, Reading[]>;
};

export type LogLine = {
  id: string;
  timestamp: string;
  service: string;
  level: string;
  message: string;
  latency_ms: number | null;
  trace_id: string | null;
};

export type CitedLog = { shows: string; log: LogLine; request: LogLine[] };

async function get<T>(path: string): Promise<T> {
  const response = await fetch(API_URL + path, { cache: "no-store" });
  if (response.status === 404 || response.status === 422) notFound();
  if (!response.ok) throw new Error(`${path} answered with HTTP ${response.status}`);
  return response.json();
}

export const getIncidents = () => get<Incident[]>("/v1/incidents");
export const getIncident = (id: string) =>
  get<IncidentDetail>(`/v1/incidents/${encodeURIComponent(id)}`);
export const getSignals = (id: string) =>
  get<Signals>(`/v1/incidents/${encodeURIComponent(id)}/signals`);
export const getEvidence = (id: string) =>
  get<CitedLog[]>(`/v1/incidents/${encodeURIComponent(id)}/evidence`);
