"use client";

import { Button } from "@/components/ui/button";
import { type CSSProperties, useState } from "react";
import type { CitedLog } from "@/lib/api";
import { preciseClock } from "@/lib/format";
import { failed, hops } from "@/lib/incident";

/** One request across services, as a waterfall: when each service worked on it, and where it failed. */
export function RequestFlow({ requests, source }: { requests: CitedLog[]; source?: string }) {
  const [selected, setSelected] = useState(0);
  const { log: cited, request } = requests[Math.min(selected, requests.length - 1)];
  const { hops: path, total } = hops(request);
  const place = (from: number, to: number) =>
    ({
      "--from": `${(from / total) * 100}%`,
      "--width": `${Math.max(((to - from) / total) * 100, 0.6)}%`,
    }) as CSSProperties;

  return (
    <section className="flow">
      <h2>How one failing request travelled</h2>
      {requests.length > 1 && (
        <div className="measures" role="group" aria-label="Which request">
          {requests.map(({ log }, index) => (
            <Button
              key={log.id}
              type="button"
              size="sm"
              variant={index === selected ? "default" : "outline"}
              aria-pressed={index === selected}
              onClick={() => setSelected(index)}
            >
              Request at {preciseClock(log.timestamp)}.{log.timestamp.match(/\.(\d{3})/)?.[1] ?? "000"}
            </Button>
          ))}
        </div>
      )}
      <ol className="waterfall">
        {path.map((hop) => (
          <li
            key={hop.id}
            data-failed={failed(hop) || undefined}
            data-source={hop.service === source || undefined}
          >
            <strong>{hop.service}</strong>
            <div className="track">
              <span className="bar" style={place(hop.begin, hop.end)}>
                <span>{Math.round(hop.end - hop.begin)} ms</span>
              </span>
            </div>
            {(failed(hop) || hop.id === cited.id) && (
              <p className="said">{hop.id === cited.id ? <mark>{hop.message}</mark> : hop.message}</p>
            )}
          </li>
        ))}
      </ol>
      <p className="aside scale">
        <span>0 ms</span>
        <span>{Math.round(total)} ms</span>
      </p>
      <p className="aside">
        Each bar is the time a service spent on this request. A bar that sits inside another was
        most likely called by that service. Red bars ended in an error.
      </p>
    </section>
  );
}
