"use client";

import { useState } from "react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ReferenceArea,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { Reading, Signals } from "@/lib/api";
import { clock, preciseClock, shortDate } from "@/lib/format";

const MEASURES = {
  errors: { label: "Errors", value: (r: Reading) => r.errors, unit: "" },
  latency: { label: "Response time", value: (r: Reading) => r.p95_latency_ms, unit: " ms" },
  volume: { label: "Log lines", value: (r: Reading) => r.count, unit: "" },
};

export type Measure = keyof typeof MEASURES;

const MOST_CHARTS = 8;
const MINUTE = 60_000;
const DAY = 1440 * MINUTE;

type Props = {
  signals: Signals;
  services: string[];
  source?: string;
  startedAt: string;
  endedAt: string;
  initialMeasure: Measure;
};

function timeTicks(start: number, end: number) {
  const steps = [0.25, 0.5, 1, 2, 5, 10, 30, 60, 180, 360, 720, 1440, 2880, 10080];
  const step = (steps.find((m) => (end - start) / (m * MINUTE) <= 7) ?? 43200) * MINUTE;
  const ticks = [];
  for (let at = Math.ceil(start / step) * step; at <= end; at += step) ticks.push(at);
  return ticks;
}

/** A round number at or above the peak, so the axis has readable labels. */
function roundUp(peak: number) {
  const size = 10 ** Math.floor(Math.log10(peak));
  return ([1, 1.2, 1.6, 2, 3, 4, 6, 8, 10].find((n) => n * size >= peak) ?? 10) * size;
}

function duration(seconds: number) {
  if (seconds < 60) return `${seconds} seconds`;
  return `${Math.round(seconds / 60).toLocaleString("en-GB")} min`;
}

export function ServiceCharts(props: Props) {
  const { signals, services, source, startedAt, endedAt, initialMeasure } = props;
  const [measure, setMeasure] = useState(initialMeasure);

  const { label, value, unit } = MEASURES[measure];
  const step = signals.bucket_seconds * 1000;
  const start = Date.parse(signals.start);
  const moments = signals.services[services[0]]?.length ?? 0;
  if (moments < 2) return null;

  const last = start + (moments - 1) * step;
  const show = (n: number | null) =>
    n === null ? "–" : `${Math.round(n).toLocaleString("en-GB")}${unit}`;
  const shown = services.slice(0, MOST_CHARTS);
  const peak = Math.max(2, ...shown.flatMap((s) => signals.services[s].map((r) => value(r) ?? 0)));
  const top = roundUp(peak);
  const ticks = timeTicks(start, last);
  const tickLabel = last - start > 2 * DAY ? shortDate : last - start < 2 * MINUTE ? preciseClock : clock;
  // The shaded period covers at least one step, so that a single moment stays visible.
  const from = Math.min(Math.max(start, Date.parse(startedAt)), last - step);
  const to = Math.min(last, Math.max(from + step, Date.parse(endedAt)));

  return (
    <section className="charts" aria-label="What each service was doing">
      <div className="measures" role="group" aria-label="What to show">
        {(Object.keys(MEASURES) as Measure[]).map((key) => (
          <button
            key={key}
            type="button"
            aria-pressed={key === measure}
            onClick={() => setMeasure(key)}
          >
            {MEASURES[key].label}
          </button>
        ))}
      </div>

      <div className="panel">
        <p className="aside legend">
          <span>
            {measure === "latency"
              ? "Slowest 5% of requests take at least this long"
              : `${label} every ${duration(signals.bucket_seconds)}`}
          </span>
          <span className="during">Incident</span>
        </p>
        {shown.map((service, index) => {
          const data = signals.services[service].map((r, i) => ({
            at: start + i * step,
            value: value(r),
          }));
          const lowest = index === shown.length - 1;
          const colour = service === source ? "var(--red)" : "var(--blue)";
          return (
            <div key={service} className="service">
              <h3>
                {service}
                {service === source && <small>Likely source</small>}
              </h3>
              <ResponsiveContainer width="100%" height={lowest ? 138 : 118}>
                <AreaChart data={data} syncId="services"
                  syncMethod="value" margin={{ top: 8, right: 8, bottom: lowest ? 0 : 8, left: 0 }}>
                  <CartesianGrid vertical={false} stroke="var(--rule)" />
                  <ReferenceArea x1={from} x2={to} fill="var(--red)" fillOpacity={0.08} />
                  <XAxis
                    dataKey="at"
                    type="number"
                    domain={[start, last]}
                    ticks={ticks}
                    tickFormatter={tickLabel}
                    hide={!lowest}
                    height={28}
                    tickLine={false}
                    axisLine={false}
                    tick={{ fill: "var(--faded)", fontSize: 14 }}
                  />
                  <YAxis
                    domain={[0, top]}
                    ticks={[0, top / 2, top]}
                    tickFormatter={show}
                    interval={0}
                    width={68}
                    tickLine={false}
                    axisLine={false}
                    tick={{ fill: "var(--faded)", fontSize: 14 }}
                  />
                  <Tooltip
                    isAnimationActive={false}
                    cursor={{ stroke: "var(--faded)" }}
                    content={({ active, payload }) =>
                      active && payload?.length ? (
                        <div className="reading">
                          <b>{show(payload[0].payload.value)}</b> {preciseClock(payload[0].payload.at)}
                        </div>
                      ) : null
                    }
                  />
                  <Area
                    dataKey="value"
                    type="monotone"
                    connectNulls
                    stroke={colour}
                    strokeWidth={2}
                    fill={colour}
                    fillOpacity={0.18}
                    activeDot={{ r: 4, stroke: "var(--paper)", strokeWidth: 2 }}
                    isAnimationActive={false}
                  />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          );
        })}
      </div>

      <details>
        <summary>
          Show these values as a table
          {services.length > shown.length && `, with ${services.length - shown.length} more services`}
        </summary>
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th scope="col">Time (UTC)</th>
                {services.map((service) => (
                  <th key={service} scope="col">
                    {service}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {Array.from({ length: moments }, (_, i) => (
                <tr key={start + i * step}>
                  <th scope="row">{preciseClock(start + i * step)}</th>
                  {services.map((service) => (
                    <td key={service}>{show(value(signals.services[service][i]))}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </section>
  );
}
