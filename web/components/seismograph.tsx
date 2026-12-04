"use client";

import { type KeyboardEvent, type PointerEvent, useState } from "react";
import type { Reading, Signals } from "@/lib/api";
import { clock, preciseClock } from "@/lib/format";

const MEASURES = {
  errors: { label: "Errors", value: (r: Reading) => r.errors, unit: "" },
  latency: { label: "Response time", value: (r: Reading) => r.p95_latency_ms ?? 0, unit: " ms" },
  volume: { label: "Log lines", value: (r: Reading) => r.count, unit: "" },
};

export type Measure = keyof typeof MEASURES;

type Props = {
  signals: Signals;
  services: string[];
  source?: string;
  startedAt: string;
  initialMeasure: Measure;
};

const HALF = 50;

/** One pen stroke per moment, as tall as the reading. */
function trace(values: number[], peak: number) {
  return values
    .map((value, i) => {
      const reach = (value / peak) * (HALF - 3);
      return value > 0 ? `M${i + 0.5} ${HALF - reach}V${HALF + reach}` : "";
    })
    .join("");
}

function minuteMarks(start: number, end: number) {
  const minutes = [1, 2, 5, 10, 30, 60, 180].find((m) => (end - start) / (m * 60_000) <= 8) ?? 720;
  const step = minutes * 60_000;
  const marks = [];
  for (let at = Math.ceil(start / step) * step; at < end; at += step) marks.push(at);
  // Leave out a label that would run off the right edge.
  if ((end - marks[marks.length - 1]) / (end - start) < 0.05) marks.pop();
  return marks;
}

export function Seismograph({ signals, services, source, startedAt, initialMeasure }: Props) {
  const [measure, setMeasure] = useState(initialMeasure);
  const [pointed, setPointed] = useState<number | null>(null);

  const { value, unit } = MEASURES[measure];
  const step = signals.bucket_seconds * 1000;
  const start = Date.parse(signals.start);
  const moments = signals.services[services[0]]?.length ?? 0;
  if (moments === 0) return null;

  const end = start + moments * step;
  const across = (at: number) => `${((at - start) / (end - start)) * 100}%`;
  const read = (service: string, i: number) =>
    `${Math.round(value(signals.services[service][i])).toLocaleString("en-GB")}${unit}`;
  const peak = Math.max(1, ...services.flatMap((s) => signals.services[s].map(value)));
  const at = pointed === null ? null : Math.min(pointed, moments - 1);

  function follow(event: PointerEvent<HTMLDivElement>) {
    const box = event.currentTarget.getBoundingClientRect();
    const i = Math.floor(((event.clientX - box.left) / box.width) * moments);
    setPointed(Math.max(0, Math.min(moments - 1, i)));
  }

  function stepWithKeys(event: KeyboardEvent) {
    const move = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (event.key === "Escape") setPointed(null);
    if (!move) return;
    event.preventDefault();
    const onset = Math.floor((Date.parse(startedAt) - start) / step);
    setPointed(Math.max(0, Math.min(moments - 1, at === null ? onset : at + move)));
  }

  return (
    <section className="recording" aria-label="Recording of the affected services">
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

      <div
        className="paper"
        tabIndex={0}
        role="group"
        aria-label={`${MEASURES[measure].label} over time. Use the arrow keys to read values.`}
        onPointerMove={follow}
        onPointerDown={follow}
        onPointerLeave={() => setPointed(null)}
        onBlur={() => setPointed(null)}
        onKeyDown={stepWithKeys}
      >
        {minuteMarks(start, end).map((mark) => (
          <span key={mark} className="minute" style={{ left: across(mark) }}>
            {clock(mark)}
          </span>
        ))}
        <span className="onset" style={{ left: across(Date.parse(startedAt)) }}>
          <span>First anomaly</span>
        </span>

        {services.map((service) => (
          <div key={service} className="station" data-source={service === source || undefined}>
            <strong>{service}</strong>
            <svg
              viewBox={`0 0 ${moments} ${HALF * 2}`}
              preserveAspectRatio="none"
              aria-hidden="true"
            >
              <path className="rest" d={`M0 ${HALF}H${moments}`} />
              <path d={trace(signals.services[service].map(value), peak)} />
            </svg>
          </div>
        ))}

        {at !== null && (
          <>
            <span className="crosshair" style={{ left: `${((at + 0.5) / moments) * 100}%` }} />
            <output
              className="reading"
              style={{ left: `${((at + 0.5) / moments) * 100}%` }}
              data-flip={at > moments / 2 || undefined}
            >
              {preciseClock(start + at * step)}
              {services.map((service) => (
                <span key={service} data-source={service === source || undefined}>
                  <b>{read(service, at)}</b> {service}
                </span>
              ))}
            </output>
          </>
        )}
      </div>

      <details>
        <summary>Show these values as a table</summary>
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
                    <td key={service}>{read(service, i)}</td>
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
