import type { Anomaly, CitedLog, Deviation, IncidentDetail, LogLine, Signals } from "@/lib/api";

const FAILED = new Set(["ERROR", "CRITICAL"]);

export const failed = (log: LogLine) => FAILED.has(log.level);

const strongest = (deviations: Deviation[]) =>
  deviations.toSorted((a, b) => Math.abs(b.z_score) - Math.abs(a.z_score))[0];

/** The source first, then the others in the order the failing request reached them. */
export function inOrderReached(services: string[], source: string | undefined, evidence: CitedLog[]) {
  const reached = evidence[0]?.request.map((log) => log.service) ?? [];
  const rank = (service: string) => {
    if (service === source) return -1;
    const position = reached.indexOf(service);
    return position === -1 ? reached.length : position;
  };
  return services.toSorted((a, b) => rank(a) - rank(b));
}

export type Onset = { service: string; first: Anomaly; worst: Anomaly; last: Anomaly };

/** When each service first went wrong, earliest first; ties keep the order reached. */
export function onsets(incident: IncidentDetail, evidence: CitedLog[]): Onset[] {
  const source = incident.report?.root_cause_service;
  const order = inOrderReached(incident.services, source, evidence);
  return order
    .map((service) => {
      const own = incident.anomalies
        .filter((anomaly) => anomaly.service === service)
        .toSorted((a, b) => Date.parse(a.window_start) - Date.parse(b.window_start));
      if (own.length === 0) return null;
      const worst = own.reduce((a, b) => (b.score > a.score ? b : a));
      return { service, first: own[0], worst, last: own[own.length - 1] };
    })
    .filter((onset) => onset !== null)
    .toSorted((a, b) => Date.parse(a.first.window_start) - Date.parse(b.first.window_start));
}

const ms = (n: number) => `${Math.round(n).toLocaleString("en-GB")} ms`;
const lines = (n: number) => Math.round(n).toLocaleString("en-GB");

/**
 * What was unusual about one stretch of time, in plain words. An error rate is compared with
 * the normal level shown on the charts, when it is known.
 */
export function describe(anomaly: Anomaly, normalRate?: number | null) {
  const top = strongest(anomaly.deviations);
  if (!top) return "its logs looked unusual";
  const { value, baseline } = top;
  const seconds = (Date.parse(anomaly.window_end) - Date.parse(anomaly.window_start)) / 1000;
  switch (top.metric) {
    case "error_rate": {
      const normal = normalRate ?? baseline;
      return `${percent(value)} of its log lines were errors, normally ${normal > 0 ? percent(normal) : "none"}`;
    }
    case "p95_latency_ms":
      return `its slowest requests took ${ms(value)}, normally ${ms(baseline)}`;
    case "log_count":
      return value < baseline
        ? `it went quiet: ${lines(value)} log lines in ${seconds} s, normally about ${lines(baseline)}`
        : `it logged ${lines(value)} lines in ${seconds} s, normally about ${lines(baseline)}`;
  }
}

/** A traced request, with when each service started and stopped working on it. */
export type Hop = LogLine & { begin: number; end: number };

export function hops(request: LogLine[]): { hops: Hop[]; total: number } {
  // Services log when they finish, so a service began its part latency_ms before its log line.
  const timed = request.map((log) => {
    const end = Date.parse(log.timestamp);
    return { ...log, begin: end - (log.latency_ms ?? 0), end };
  });
  const zero = Math.min(...timed.map((hop) => hop.begin));
  const shifted = timed
    .map((hop) => ({ ...hop, begin: hop.begin - zero, end: hop.end - zero }))
    .toSorted((a, b) => a.begin - b.begin || b.end - a.end);
  return { hops: shifted, total: Math.max(1, ...shifted.map((hop) => hop.end)) };
}

export const traced = (evidence: CitedLog[]) => evidence.filter(({ log }) => log.trace_id);

export function duration(from: string, to: string) {
  const seconds = Math.max(0, Math.round((Date.parse(to) - Date.parse(from)) / 1000));
  if (seconds < 60) return `${seconds} s`;
  const minutes = Math.floor(seconds / 60);
  const rest = seconds % 60;
  if (minutes < 60) return rest ? `${minutes} min ${rest} s` : `${minutes} min`;
  return `${Math.floor(minutes / 60)} h ${minutes % 60} min`;
}

/** Slices of normal time needed before the incident to call an average "normal". */
const ENOUGH_HISTORY = 3;

/**
 * Each service's normal error rate: the share of its log lines that were errors before the
 * incident began. Null when there is too little history before it to say.
 */
export function normalErrorRates(signals: Signals, startedAt: string) {
  const step = signals.bucket_seconds * 1000;
  const start = Date.parse(signals.start);
  const incident = Date.parse(startedAt);
  return Object.fromEntries(
    Object.entries(signals.services).map(([service, readings]) => {
      const before = readings.filter((r, i) => start + (i + 1) * step <= incident && r.count > 0);
      const lines = before.reduce((sum, r) => sum + r.count, 0);
      const errors = before.reduce((sum, r) => sum + r.errors, 0);
      return [service, before.length >= ENOUGH_HISTORY ? errors / lines : null];
    }),
  ) as Record<string, number | null>;
}

/** An error rate in words: small rates are rounded to one decimal so they do not read as 0%. */
export function percent(n: number) {
  const p = n * 100;
  return `${p > 0 && p < 1 ? p.toFixed(1) : Math.round(p)}%`;
}
