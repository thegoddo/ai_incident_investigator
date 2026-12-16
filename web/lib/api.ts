import { notFound } from "next/navigation";
import { cache } from "react";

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
  /** "clear" is an uploaded file in which nothing looked wrong. */
  status: "investigating" | "investigated" | "clear";
  report: Report | null;
};

export type Metric = "log_count" | "error_rate" | "p95_latency_ms";

export type Deviation = {
  metric: Metric;
  value: number;
  baseline: number;
  z_score: number;
};

export type Anomaly = {
  service: string;
  window_start: string;
  window_end: string;
  score: number;
  deviations: Deviation[];
};

export type IncidentDetail = Incident & { anomalies: Anomaly[] };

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

// The sidebar and the page both need the incident: cache() asks the API once per render.
const path = (id: string, rest = "") => `/v1/incidents/${encodeURIComponent(id)}${rest}`;
export const getIncidents = cache(() => get<Incident[]>("/v1/incidents"));
export const getIncident = cache((id: string) => get<IncidentDetail>(path(id)));
export const getSignals = cache((id: string) => get<Signals>(path(id, "/signals")));
export const getEvidence = cache((id: string) => get<CitedLog[]>(path(id, "/evidence")));
export const getMentions = cache((id: string) =>
  get<{ count: number; logs: LogLine[] }>(path(id, "/mentions")),
);

export const RANGES = ["1h", "6h", "24h", "7d"] as const;
export type Range = (typeof RANGES)[number];

export type Totals = { logs: number; errors: number; warnings: number };

export type Overview = {
  source: "live" | "upload";
  upload_name: string | null;
  start: string;
  end: string;
  bucket_seconds: number;
  totals: Totals;
  previous: Totals | null;
  last_log_at: string | null;
  services_reporting: number;
  open_incidents: number;
  volume: { at: string; count: number; errors: number; warnings: number }[];
  levels: Record<string, number>;
  services: { service: string; count: number; errors: number; p95_latency_ms: number | null }[];
  patterns: { template: string; service: string; count: number; last_seen: string; example: string }[];
  recent: LogLine[];
  incidents: {
    id: string;
    started_at: string;
    last_seen_at: string;
    service: string;
    services: string[];
    status: "investigating" | "investigated";
  }[];
};

export const getOverview = (range: Range, upload?: string) =>
  get<Overview>(
    upload ? `/v1/overview?upload=${encodeURIComponent(upload)}` : `/v1/overview?range=${range}`,
  );

export type ModelChoice = {
  provider: "anthropic" | "gemini" | null;
  model: string | null;
  /** "app" when the key was added in this web app, "env" when it comes from .env. */
  source: "app" | "env" | null;
  key_ends: string | null;
  /** False in a public demo, where visitors may not touch the owner's key. */
  can_change: boolean;
  /** True in that demo: visitors use a key of their own, kept in their browser. */
  own_key: boolean;
};

export const getModel = cache(() => get<ModelChoice>("/v1/model"));

/** Live is false in a demo that only takes uploaded files. */
export const getMode = cache(() => get<{ live: boolean }>("/v1/mode"));
