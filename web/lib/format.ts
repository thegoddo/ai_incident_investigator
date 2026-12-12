// Everything is shown in UTC, so people in different places talk about the same minute.
const format = (options: Intl.DateTimeFormatOptions) =>
  new Intl.DateTimeFormat("en-GB", { timeZone: "UTC", ...options });

const minute = format({ hour: "2-digit", minute: "2-digit" });
const second = format({ hour: "2-digit", minute: "2-digit", second: "2-digit" });
const day = format({ day: "numeric", month: "long" });
const short = format({ day: "numeric", month: "short" });

type Time = string | number | Date;
export const clock = (at: Time) => minute.format(new Date(at));
export const preciseClock = (at: Time) => second.format(new Date(at));
export const shortDate = (at: Time) => short.format(new Date(at));
export const date = (at: Time) => day.format(new Date(at));

export const list = (items: string[]) =>
  new Intl.ListFormat("en-GB", { type: "conjunction" }).format(items);

/** Variable parts of a log message are stored as <*>. */
export const readable = (text: string) => text.replaceAll("<*>", "…");

const MINUTE = 60_000;

/** Round times for an axis between start and end, about seven of them. */
export function timeTicks(start: number, end: number) {
  const steps = [0.25, 0.5, 1, 2, 5, 10, 30, 60, 180, 360, 720, 1440, 2880, 10080];
  const step = (steps.find((m) => (end - start) / (m * MINUTE) <= 7) ?? 43200) * MINUTE;
  const ticks = [];
  for (let at = Math.ceil(start / step) * step; at <= end; at += step) ticks.push(at);
  return ticks;
}

/** How to label ticks: dates when they are days apart, seconds when under a minute apart. */
export function tickLabel(ticks: number[]) {
  const step = ticks.length > 1 ? ticks[1] - ticks[0] : MINUTE;
  return step >= 1440 * MINUTE ? shortDate : step < MINUTE ? preciseClock : clock;
}

/** What to call an investigation in a list: where it started, or that nothing was wrong. */
export function incidentName(incident: {
  services: string[];
  report: { root_cause_service: string } | null;
}) {
  if (incident.report) return incident.report.root_cause_service;
  return incident.services.length > 0 ? list(incident.services) : "No problems found";
}

/** What people call each model provider. */
export const PROVIDER_NAME = { anthropic: "Claude", gemini: "Gemini" } as const;
