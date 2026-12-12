"use client";

import {
  Bar,
  BarChart,
  CartesianGrid,
  ReferenceArea,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Sized } from "@/components/sized";
import type { Overview } from "@/lib/api";
import { clock, preciseClock, shortDate } from "@/lib/format";

// One time label per ~110 px, so labels never overlap on a phone.
const labelsFor = (width: number) => Math.max(2, Math.min(8, Math.floor(width / 110)));
const compact = new Intl.NumberFormat("en-GB", { notation: "compact", maximumFractionDigits: 1 });
const whole = (n: number) => n.toLocaleString("en-GB");

/** Log lines per slice of time, split by level, with the incidents in the range shaded. */
export function VolumeChart({ overview }: { overview: Overview }) {
  const { volume, bucket_seconds: seconds, incidents } = overview;
  const step = seconds * 1000;
  const data = volume.map((bar) => ({
    at: Date.parse(bar.at),
    info: bar.count - bar.errors - bar.warnings,
    warnings: bar.warnings,
    errors: bar.errors,
    total: bar.count,
  }));
  const first = data[0]?.at ?? 0;
  const last = data[data.length - 1]?.at ?? 0;
  const days = last - first > 86_400_000;
  const label = (at: number) =>
    days ? `${shortDate(at)} ${clock(at)}` : seconds < 60 ? preciseClock(at) : clock(at);
  // An incident is shaded across the slices it touched, snapped to their edges.
  const snap = (time: string) =>
    Math.min(last, Math.max(first, first + Math.floor((Date.parse(time) - first) / step) * step));
  const hasWarnings = data.some((d) => d.warnings > 0);

  return (
    <figure className="strip">
      <Sized height={260}>
        {(width) => (
        <BarChart width={width} height={260} data={data} barCategoryGap={1} margin={{ top: 22, right: 4, bottom: 0, left: 0 }}>
          <CartesianGrid stroke="var(--grid)" vertical horizontal />
          {incidents.map((incident) => (
            <ReferenceArea
              key={incident.id}
              x1={snap(incident.started_at)}
              x2={snap(incident.last_seen_at)}
              fill="var(--lamp)"
              fillOpacity={0.14}
              stroke="var(--lamp)"
              strokeDasharray="3 3"
              label={{
                value: `Incident: ${incident.service}`,
                // Near the right edge the flag reads leftwards, so it stays inside the chart.
                position:
                  snap(incident.started_at) > first + (last - first) * 0.7 ? "insideTopRight" : "insideTopLeft",
                fill: "var(--lamp)",
                fontSize: 13,
                dy: -18,
              }}
            />
          ))}
          <XAxis
            dataKey="at"
            tickFormatter={label}
            interval={Math.max(0, Math.ceil(data.length / labelsFor(width)) - 1)}
            tickLine={false}
            axisLine={{ stroke: "var(--rule)" }}
            tick={{ fill: "var(--faded)", fontSize: 12 }}
            minTickGap={12}
          />
          <YAxis
            tickFormatter={(n: number) => compact.format(n)}
            width={44}
            tickLine={false}
            axisLine={false}
            tick={{ fill: "var(--faded)", fontSize: 12 }}
            allowDecimals={false}
          />
          <Tooltip
            isAnimationActive={false}
            cursor={{ fill: "var(--ink)", fillOpacity: 0.08 }}
            content={({ active, payload }) => {
              const bar = active ? payload?.[0]?.payload : undefined;
              if (!bar) return null;
              return (
                <div className="reading">
                  <b>
                    {label(bar.at)} to {label(bar.at + step)}
                  </b>
                  <span>{whole(bar.total)} log lines</span>
                  <span>
                    <i data-level="error" /> {whole(bar.errors)} errors
                  </span>
                  {hasWarnings && (
                    <span>
                      <i data-level="warning" /> {whole(bar.warnings)} warnings
                    </span>
                  )}
                </div>
              );
            }}
          />
          <Bar dataKey="info" stackId="level" fill="var(--blue)" stroke="var(--paper)" strokeWidth={0.5} isAnimationActive={false} />
          <Bar dataKey="warnings" stackId="level" fill="var(--amber)" stroke="var(--paper)" strokeWidth={0.5} isAnimationActive={false} />
          <Bar dataKey="errors" stackId="level" fill="var(--red)" stroke="var(--paper)" strokeWidth={0.5} isAnimationActive={false} />
        </BarChart>
        )}
      </Sized>
      <figcaption className="key">
        <span>
          <i data-level="info" /> Other lines
        </span>
        {hasWarnings && (
          <span>
            <i data-level="warning" /> Warnings
          </span>
        )}
        <span>
          <i data-level="error" /> Errors
        </span>
        <span>
          <i data-level="incident" /> Incident
        </span>
        <span className="aside">Each bar is {seconds >= 3600 ? `${seconds / 3600} h` : seconds >= 60 ? `${seconds / 60} min` : `${seconds} s`}</span>
      </figcaption>
      <table className="visually-hidden">
        <caption>Log lines per slice of time</caption>
        <thead>
          <tr>
            <th scope="col">From (UTC)</th>
            <th scope="col">Log lines</th>
            <th scope="col">Warnings</th>
            <th scope="col">Errors</th>
          </tr>
        </thead>
        <tbody>
          {data.map((bar) => (
            <tr key={bar.at}>
              <th scope="row">{label(bar.at)}</th>
              <td>{bar.total}</td>
              <td>{bar.warnings}</td>
              <td>{bar.errors}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </figure>
  );
}
