import { redirect } from "next/navigation";
import { ErrorRateCharts } from "@/components/error-rate-charts";
import { getEvidence, getIncident, getSignals } from "@/lib/api";
import { clock, preciseClock } from "@/lib/format";
import { describe, duration, inOrderReached, normalErrorRates, onsets } from "@/lib/incident";

type Moment = { at: string; service?: string; text: string; source?: boolean };

export default async function Timeline({ params }: PageProps<"/incidents/[id]/timeline">) {
  const { id } = await params;
  if ((await getIncident(id)).status === "clear") redirect(`/incidents/${id}`);
  const [incident, signals, evidence] = await Promise.all([
    getIncident(id),
    getSignals(id),
    getEvidence(id),
  ]);
  const source = incident.report?.root_cause_service;
  const started = onsets(incident, evidence);
  const normals = normalErrorRates(signals, incident.started_at);

  const story: Moment[] = started.map(({ service, first }, index) => ({
    at: first.window_start,
    service,
    source: service === source,
    text:
      index === 0 || first.window_start !== started[0].first.window_start
        ? `Went wrong: ${describe(first, normals[service])}.`
        : `Went wrong in the same ${duration(first.window_start, first.window_end)}: ${describe(first, normals[service])}.`,
  }));
  const lead = started.find((onset) => onset.service === source) ?? started[0];
  if (lead && lead.worst !== lead.first) {
    story.push({
      at: lead.worst.window_start,
      service: lead.service,
      source: lead.service === source,
      text: `At its worst: ${describe(lead.worst, normals[lead.service])}.`,
    });
  }
  story.sort((a, b) => Date.parse(a.at) - Date.parse(b.at));
  story.push({
    at: incident.last_seen_at,
    text:
      incident.status === "investigating"
        ? "Still unusual at the latest reading. This page updates by itself."
        : `The last unusual reading, ${duration(incident.started_at, incident.last_seen_at)} after it began.`,
  });

  return (
    <main>
      <header className="view-head">
        <h1>
          {started.length > 1
            ? `${started.length} services went wrong in ${duration(incident.started_at, incident.last_seen_at)}.`
            : `${started[0]?.service ?? "A service"} went wrong for ${duration(incident.started_at, incident.last_seen_at)}.`}
        </h1>
        <p>
          The charts show how often each service logged errors, compared with its normal level.
          The list below says what changed, in order.
        </p>
      </header>

      <ErrorRateCharts
        key={`${id} ${source}`}
        signals={signals}
        services={inOrderReached(Object.keys(signals.services), source, evidence)}
        source={source}
        startedAt={incident.started_at}
        endedAt={incident.last_seen_at}
      />

      <section className="moments">
        <h2>What happened, in order</h2>
        <ol>
          {story.map((moment) => (
            <li key={`${moment.at} ${moment.service} ${moment.text}`}>
              <time dateTime={moment.at}>{preciseClock(moment.at)}</time>
              <p>
                {moment.service && <strong data-source={moment.source || undefined}>{moment.service}</strong>}
                {moment.text}
              </p>
            </li>
          ))}
        </ol>
        <p className="aside">All times are UTC. The incident began at {clock(incident.started_at)}.</p>
      </section>
    </main>
  );
}
