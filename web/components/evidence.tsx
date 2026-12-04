"use client";

import { useState } from "react";
import type { CitedLog } from "@/lib/api";
import { preciseClock } from "@/lib/format";

const FAILED = new Set(["ERROR", "CRITICAL"]);

export function Evidence({ evidence }: { evidence: CitedLog[] }) {
  const [selected, setSelected] = useState(0);
  const { request, log: cited } = evidence[Math.min(selected, evidence.length - 1)];
  // Services log when they finish, so the request began before its first log line.
  const begin = Math.min(...request.map((l) => Date.parse(l.timestamp) - (l.latency_ms ?? 0)));

  return (
    <section className="evidence">
      <div>
        <h2>Evidence</h2>
        <ul className="citations">
          {evidence.map(({ log, shows }, index) => (
            <li key={log.id}>
              <button
                type="button"
                aria-pressed={index === selected}
                onClick={() => setSelected(index)}
              >
                {log.message}
                {shows !== log.message && <small>{shows}</small>}
              </button>
            </li>
          ))}
        </ul>
      </div>
      <div>
        <h2>{cited.trace_id ? "How that request went" : "What led up to it"}</h2>
        <ol className="request">
          {request.map((log) => (
            <li key={log.id} data-failed={FAILED.has(log.level) || undefined}>
              <time dateTime={log.timestamp}>
                {cited.trace_id
                  ? `${Math.round(Date.parse(log.timestamp) - begin)} ms`
                  : preciseClock(log.timestamp)}
              </time>
              <div>
                <strong>{log.service}</strong>
                <span>{log.id === cited.id ? <mark>{log.message}</mark> : log.message}</span>
              </div>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}
