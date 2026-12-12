"use client";

import { Sized } from "@/components/sized";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ReferenceArea,
  ReferenceLine,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { Reading, Signals } from "@/lib/api";
import { preciseClock, tickLabel, timeTicks } from "@/lib/format";
import { normalErrorRates, percent } from "@/lib/incident";

const MOST_CHARTS = 8;

type Props = {
  signals: Signals;
  services: string[];
  source?: string;
  startedAt: string;
  endedAt: string;
};

const rate = (r: Reading) => (r.count > 0 ? r.errors / r.count : null);

/** A top for the axis at or above the highest rate, with a round number halfway up. */
function scaleTop(peak: number) {
  return [0.1, 0.2, 0.4, 0.6, 0.8, 1].find((top) => top >= peak) ?? 1;
}

/** The share of a service's log lines that were errors, slice by slice, against its normal level. */
export function ErrorRateCharts({ signals, services, source, startedAt, endedAt }: Props) {
  const step = signals.bucket_seconds * 1000;
  const start = Date.parse(signals.start);
  const moments = signals.services[services[0]]?.length ?? 0;
  if (moments < 2) return null;

  const last = start + (moments - 1) * step;
  const incidentStart = Date.parse(startedAt);
  const normals = normalErrorRates(signals, startedAt);
  const shown = services.slice(0, MOST_CHARTS).map((service) => {
    const normal = normals[service] ?? null;
    const data = signals.services[service].map((r, i) => ({ at: start + i * step, rate: rate(r), ...r }));
    const peak = Math.max(0, ...data.map((d) => d.rate ?? 0));
    return { service, data, normal, peak };
  });
  const top = scaleTop(Math.max(...shown.map((s) => Math.max(s.peak, s.normal ?? 0))));
  const ticks = timeTicks(start, last);
  const tickFormat = tickLabel(ticks);
  // The shaded period covers at least one slice, so that a single moment stays visible.
  const from = Math.min(Math.max(start, incidentStart), last - step);
  const to = Math.min(last, Math.max(from + step, Date.parse(endedAt)));

  return (
    <section className="rates" aria-label="Error rate of each service against its normal level">
      <p className="aside legend">
        <span>
          Share of log lines that were errors, every {signals.bucket_seconds} seconds.{" "}
          <span className="normal">Normal level</span> is the average before the incident.
        </span>
        <span className="during">Incident</span>
      </p>
      {shown.map(({ service, data, normal, peak }, index) => {
        const lowest = index === shown.length - 1;
        const colour = service === source ? "var(--red)" : "var(--blue)";
        return (
          <div key={service} className="service">
            <h3>
              {service}
              <small data-source={service === source || undefined}>
                {service === source && "Likely source. "}
                Peak {percent(peak)}
                {normal === null ? ", normal level unknown" : `, normally ${percent(normal)}`}
              </small>
            </h3>
            <Sized height={lowest ? 138 : 110}>
              {(width) => (
              <AreaChart
                width={width}
                height={lowest ? 138 : 110}
                data={data}
                syncId="rates"
                syncMethod="value"
                margin={{ top: 8, right: 8, bottom: lowest ? 0 : 8, left: 0 }}
              >
                <CartesianGrid vertical={false} stroke="var(--rule)" />
                <ReferenceArea x1={from} x2={to} fill="var(--red)" fillOpacity={0.08} />
                <XAxis
                  dataKey="at"
                  type="number"
                  domain={[start, last]}
                  ticks={ticks}
                  tickFormatter={tickFormat}
                  hide={!lowest}
                  height={28}
                  tickLine={false}
                  axisLine={false}
                  tick={{ fill: "var(--faded)", fontSize: 14 }}
                />
                <YAxis
                  domain={[0, top]}
                  ticks={[0, top / 2, top]}
                  tickFormatter={percent}
                  interval={0}
                  width={52}
                  tickLine={false}
                  axisLine={false}
                  tick={{ fill: "var(--faded)", fontSize: 14 }}
                />
                <Tooltip
                  isAnimationActive={false}
                  cursor={{ stroke: "var(--faded)" }}
                  content={({ active, payload }) => {
                    const point = active ? payload?.[0]?.payload : undefined;
                    if (!point) return null;
                    return (
                      <div className="reading">
                        {point.rate === null ? (
                          "No log lines"
                        ) : (
                          <>
                            <b>{percent(point.rate)} errors</b> ({point.errors} of {point.count}{" "}
                            lines)
                          </>
                        )}{" "}
                        at {preciseClock(point.at)}
                      </div>
                    );
                  }}
                />
                {normal !== null && (
                  <ReferenceLine
                    y={normal}
                    stroke="var(--ink)"
                    strokeDasharray="5 4"
                    strokeWidth={1.5}
                    ifOverflow="extendDomain"
                  />
                )}
                <Area
                  dataKey="rate"
                  type="monotone"
                  stroke={colour}
                  strokeWidth={2}
                  fill={colour}
                  fillOpacity={0.18}
                  activeDot={{ r: 4, stroke: "var(--paper)", strokeWidth: 2 }}
                  isAnimationActive={false}
                />
              </AreaChart>
              )}
            </Sized>
          </div>
        );
      })}
      {services.length > shown.length && (
        <p className="aside">
          {services.length - shown.length} more affected services are not shown.
        </p>
      )}
    </section>
  );
}
