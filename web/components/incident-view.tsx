import Link from "next/link";
import { Evidence } from "@/components/evidence";
import { type Measure, Seismograph } from "@/components/seismograph";
import {
  type CitedLog,
  getEvidence,
  getIncident,
  getSignals,
  type Incident,
  type IncidentDetail,
} from "@/lib/api";
import { clock, date, list, readable } from "@/lib/format";

const LEAD = {
  high: "It started in",
  medium: "It probably started in",
  low: "It may have started in",
};

const MEASURE_OF = { error_rate: "errors", p95_latency_ms: "latency", log_count: "volume" } as const;

/** Show the signal that gave the source away. */
function tellingMeasure(incident: IncidentDetail): Measure {
  const source = incident.report?.root_cause_service;
  const deviations = incident.anomalies
    .filter((anomaly) => !source || anomaly.service === source)
    .flatMap((anomaly) => anomaly.deviations)
    .sort((a, b) => Math.abs(b.z_score) - Math.abs(a.z_score));
  return deviations.length > 0 ? MEASURE_OF[deviations[0].metric] : "errors";
}

/** The source first, then the others in the order the failure reached them. */
function inOrderReached(services: string[], source: string | undefined, evidence: CitedLog[]) {
  const reached = evidence[0]?.request.map((log) => log.service) ?? [];
  const rank = (service: string) => {
    if (service === source) return -1;
    const position = reached.indexOf(service);
    return position === -1 ? reached.length : position;
  };
  return services.toSorted((a, b) => rank(a) - rank(b));
}

export async function IncidentView({ id, incidents }: { id: string; incidents: Incident[] }) {
  const [incident, signals, evidence] = await Promise.all([
    getIncident(id),
    getSignals(id),
    getEvidence(id),
  ]);
  const { report } = incident;
  const source = report?.root_cause_service;
  const others = incident.services.filter((service) => service !== source);
  const earlier = incidents.filter((other) => other.id !== id);

  return (
    <main>
      <section className="finding">
        <div>
          <h1>
            {report
              ? `${LEAD[report.confidence]} ${source}.`
              : `Something is wrong in ${list(incident.services)}.`}
          </h1>
          {report?.method === "agent" && <p>{report.summary}</p>}
          <p>
            {report
              ? readable(report.root_cause)
              : "The cause is being investigated. This page updates by itself."}
          </p>
          <p className="aside">
            {date(incident.started_at)}, {clock(incident.started_at)} to{" "}
            {clock(incident.last_seen_at)} UTC.
            {report && others.length > 0 && ` Also affected: ${list(others)}.`}
            {report && incident.status === "investigating" && " It has spread since this report."}
          </p>
        </div>
        {report && (
          <div className="steps">
            <h2>What to do</h2>
            <ul>
              {report.next_steps.map((step) => (
                <li key={step}>{step}</li>
              ))}
            </ul>
          </div>
        )}
      </section>

      <Seismograph
        key={`${id} ${source}`}
        signals={signals}
        services={inOrderReached(Object.keys(signals.services), source, evidence)}
        source={source}
        startedAt={incident.started_at}
        initialMeasure={tellingMeasure(incident)}
      />

      {evidence.length > 0 && <Evidence key={id} evidence={evidence} />}

      {report?.method === "statistical" && (
        <p className="aside provenance">
          This report was ranked from log statistics. Add an Anthropic API key to have Claude
          investigate.
        </p>
      )}

      {earlier.length > 0 && (
        <nav className="others" aria-labelledby="others">
          <h2 id="others">Other incidents</h2>
          <ul>
            {earlier.map((other) => (
              <li key={other.id}>
                <Link href={`/incidents/${other.id}`}>
                  {other.report?.root_cause_service ?? list(other.services)}
                </Link>
                <span>
                  {date(other.started_at)}, {clock(other.started_at)}
                </span>
              </li>
            ))}
          </ul>
        </nav>
      )}
    </main>
  );
}
