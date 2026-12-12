"use client";

import Link from "next/link";
import { Fragment, useMemo, useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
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
        <div className="grid gap-1">
          <Label htmlFor="log-level">Level</Label>
          <NativeSelect
            id="log-level"
            value={level}
            onChange={(e) => setLevel(e.target.value as LevelFilter)}
          >
            {Object.entries(LEVELS).map(([key, text]) => (
              <NativeSelectOption key={key} value={key}>
                {text}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        </div>
        <div className="grid gap-1">
          <Label htmlFor="log-service">Service</Label>
          <NativeSelect id="log-service" value={service} onChange={(e) => setService(e.target.value)}>
            <NativeSelectOption value="">All services</NativeSelectOption>
            {services.map((name) => (
              <NativeSelectOption key={name}>{name}</NativeSelectOption>
            ))}
          </NativeSelect>
        </div>
        <div className="grow grid gap-1">
          <Label htmlFor="log-search">Message contains</Label>
          <Input
            id="log-search"
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="e.g. timeout"
          />
        </div>
        <span className="aside" aria-live="polite">
          {shown.length} of the latest {recent.length} lines
        </span>
      </div>

      <Table className="logs">
        <TableHeader>
          <TableRow>
            <TableHead scope="col">Time (UTC)</TableHead>
            <TableHead scope="col">Level</TableHead>
            <TableHead scope="col">Service</TableHead>
            <TableHead scope="col">Message</TableHead>
            <TableHead scope="col">
              <span className="visually-hidden">Actions</span>
            </TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {shown.map((log) => {
            const incident = incidentOf(log);
            const expanded = open === log.id;
            return (
              <Fragment key={log.id}>
                <TableRow data-level={levelOf(log)}>
                  <TableCell className="font-mono text-xs">{stamp(log.timestamp)}</TableCell>
                  <TableCell>
                    <Badge
                      variant="outline"
                      data-level={levelOf(log)}
                      className="min-w-20 justify-center bg-[color-mix(in_srgb,var(--level)_30%,var(--card))] font-mono text-xs"
                    >
                      {log.level}
                    </Badge>
                  </TableCell>
                  <TableCell>{log.service}</TableCell>
                  <TableCell className="message max-w-[36rem] font-mono text-xs">
                    <button
                      type="button"
                      className="block max-w-full cursor-pointer truncate text-left hover:underline aria-expanded:whitespace-normal"
                      aria-expanded={expanded}
                      onClick={() => setOpen(expanded ? null : log.id)}
                    >
                      {log.message}
                    </button>
                  </TableCell>
                  <TableCell className="row-actions">
                    <div className="flex justify-end gap-2">
                      <Button size="xs" variant="outline" onClick={() => setService(log.service)}>
                        Only {log.service}
                      </Button>
                      {incident && (
                        <Link href={`/incidents/${incident.id}`} className={buttonVariants({ size: "xs" })}>
                          Open incident
                        </Link>
                      )}
                    </div>
                  </TableCell>
                </TableRow>
                {expanded && (
                  <TableRow className="details">
                    <TableCell colSpan={5} className="whitespace-normal">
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
                    </TableCell>
                  </TableRow>
                )}
              </Fragment>
            );
          })}
        </TableBody>
      </Table>
      {shown.length === 0 && (
        <p className="empty-row">No lines match these filters. Clear one to see more.</p>
      )}
    </>
  );
}
