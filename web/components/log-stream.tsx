"use client";

import Link from "next/link";
import { Fragment, useMemo, useState } from "react";
import type { LogLine, Overview } from "@/lib/api";

const LEVELS = { all: "All levels", errors: "Errors", warnings: "Warnings" } as const;
type LevelFilter = keyof typeof LEVELS;

const ERRORS = new Set(["ERROR", "CRITICAL"]);
const levelOf = (log: LogLine) =>
  ERRORS.has(log.level) ? "error" : log.level === "WARNING" ? "warning" : "info";

/** HH:MM:SS.mmm in UTC, which lines up with every other time on the page. */
const stamp = (at: string) => {
  const date = new Date(at);
  const pad = (n: number, width = 2) => String(n).padStart(width, "0");
  return `${pad(date.getUTCHours())}:${pad(date.getUTCMinutes())}:${pad(date.getUTCSeconds())}.${pad(date.getUTCMilliseconds(), 3)}`;
};

/** The latest log lines, filterable, each linked to the incident it falls in. */
export function LogStream({ overview }: { overview: Overview }) {
  const { recent, incidents } = overview;
  const [level, setLevel] = useState<LevelFilter>("all");
  const [service, setService] = useState("");
  const [search, setSearch] = useState("");
  const [open, setOpen] = useState<string | null>(null);

  const services = useMemo(() => [...new Set(recent.map((log) => log.service))].sort(), [recent]);
  const shown = recent.filter(
    (log) =>
      (level === "all" ||
        (level === "errors" ? ERRORS.has(log.level) : log.level === "WARNING")) &&
      (!service || log.service === service) &&
      (!search || log.message.toLowerCase().includes(search.toLowerCase())),
  );
  const incidentOf = (log: LogLine) =>
    incidents.find(
      (incident) =>
        incident.services.includes(log.service) &&
        Date.parse(log.timestamp) >= Date.parse(incident.started_at) &&
        Date.parse(log.timestamp) <= Date.parse(incident.last_seen_at),
    );

  return (
    <>
      <div className="filters" role="group" aria-label="Filter log lines">
        <label>
          Level
          <select value={level} onChange={(e) => setLevel(e.target.value as LevelFilter)}>
            {Object.entries(LEVELS).map(([key, text]) => (
              <option key={key} value={key}>
                {text}
              </option>
            ))}
          </select>
        </label>
        <label>
          Service
          <select value={service} onChange={(e) => setService(e.target.value)}>
            <option value="">All services</option>
            {services.map((name) => (
              <option key={name}>{name}</option>
            ))}
          </select>
        </label>
        <label className="grow">
          Message contains
          <input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="e.g. timeout"
          />
        </label>
        <span className="aside" aria-live="polite">
          {shown.length} of the latest {recent.length} lines
        </span>
      </div>

      <div className="table-scroll">
        <table className="grid-table logs">
          <thead>
            <tr>
              <th scope="col">Time (UTC)</th>
              <th scope="col">Level</th>
              <th scope="col">Service</th>
              <th scope="col">Message</th>
              <th scope="col">
                <span className="visually-hidden">Actions</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {shown.map((log) => {
              const incident = incidentOf(log);
              const expanded = open === log.id;
              return (
                <Fragment key={log.id}>
                  <tr data-level={levelOf(log)}>
                    <td className="mono">{stamp(log.timestamp)}</td>
                    <td>
                      <span className="badge" data-level={levelOf(log)}>
                        {log.level}
                      </span>
                    </td>
                    <td>{log.service}</td>
                    <td className="mono message">
                      <button
                        type="button"
                        aria-expanded={expanded}
                        onClick={() => setOpen(expanded ? null : log.id)}
                      >
                        {log.message}
                      </button>
                    </td>
                    <td className="row-actions">
                      <button type="button" onClick={() => setService(log.service)}>
                        Only {log.service}
                      </button>
                      {incident && <Link href={`/incidents/${incident.id}`}>Open incident</Link>}
                    </td>
                  </tr>
                  {expanded && (
                    <tr className="details">
                      <td colSpan={5}>
                        <dl>
                          <div>
                            <dt>Message</dt>
                            <dd className="mono">{log.message}</dd>
                          </div>
                          <div>
                            <dt>Trace</dt>
                            <dd className="mono">{log.trace_id ?? "None"}</dd>
                          </div>
                          <div>
                            <dt>Took</dt>
                            <dd>{log.latency_ms === null ? "Not logged" : `${log.latency_ms} ms`}</dd>
                          </div>
                          <div>
                            <dt>Logged at</dt>
                            <dd className="mono">{log.timestamp}</dd>
                          </div>
                        </dl>
                      </td>
                    </tr>
                  )}
                </Fragment>
              );
            })}
          </tbody>
        </table>
        {shown.length === 0 && (
          <p className="empty-row">No lines match these filters. Clear one to see more.</p>
        )}
      </div>
    </>
  );
}
