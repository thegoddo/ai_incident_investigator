import Link from "next/link";
import { CaseNav, type View } from "@/components/case-nav";
import { ViewMotion } from "@/components/view-motion";
import { getEvidence, getIncident, getIncidents } from "@/lib/api";
import { clock, date, incidentName, shortDate } from "@/lib/format";
import { duration, failed, hops, traced } from "@/lib/incident";

const MOST_OTHERS = 6;

export default async function CaseFile({ children, params }: LayoutProps<"/incidents/[id]">) {
  const { id } = await params;
  const [incident, evidence, incidents] = await Promise.all([
    getIncident(id),
    getEvidence(id),
    getIncidents(),
  ]);
  const { report } = incident;
  const source = report?.root_cause_service;
  const others = incidents.filter((other) => other.id !== id).slice(0, MOST_OTHERS);

  const request = traced(evidence)[0]?.request;
  const firstFailure = request
    ? hops(request).hops.filter(failed).toSorted((a, b) => a.end - b.end)[0]
    : undefined;
  const cited = evidence.length;
  const affected = incident.services.length;

  // A file where nothing went wrong has nothing to trace, time or cite: one view says so.
  const views: View[] =
    incident.status === "clear"
      ? [{ segment: null, label: "Overview", fact: "No problems found" }]
      : [
          {
            segment: null,
            label: "AI overview",
            fact: !report
              ? "Investigating now"
              : report.method === "agent"
                ? `Points to ${source}`
                : `Points to ${source}, from log statistics`,
          },
          {
            segment: "timeline",
            label: "Timeline",
            fact: `${affected} ${affected === 1 ? "service" : "services"} over ${duration(incident.started_at, incident.last_seen_at)}`,
          },
          {
            segment: "flow",
            label: "Data flow",
            fact: firstFailure ? `Failed first in ${firstFailure.service}` : "No traced requests",
          },
          {
            segment: "evidence",
            label: "Evidence",
            fact: cited ? `${cited} cited log ${cited === 1 ? "line" : "lines"}` : "None cited yet",
          },
        ];

  return (
    <div className="casefile">
      <aside className="drawer">
        <div className="case">
          <p data-source={source ? "" : undefined}>{incidentName(incident)}</p>
          <p className="aside">
            {date(incident.started_at)}, {clock(incident.started_at)} to{" "}
            {clock(incident.last_seen_at)} UTC{" "}
            <br />
            {incident.status === "investigating" ? "Still being investigated" : incident.upload_name ? `From ${incident.upload_name}` : "Live traffic"}
          </p>
        </div>
        <CaseNav id={id} views={views} />
        {incident.upload_name && (
          <p className="file-link">
            <Link href={`/?upload=${id}`}>See this file on the dashboard</Link>
          </p>
        )}
        {others.length > 0 && (
          <nav className="earlier" aria-labelledby="earlier">
            <h2 id="earlier">Other investigations</h2>
            <ul>
              {others.map((other) => (
                <li key={other.id}>
                  <Link href={`/incidents/${other.id}`}>
                    {incidentName(other)}
                  </Link>{" "}
                  <span>
                    {shortDate(other.started_at)}, {clock(other.started_at)}
                  </span>
                </li>
              ))}
            </ul>
          </nav>
        )}
      </aside>
      <div className="sheet">
        <ViewMotion>{children}</ViewMotion>
      </div>
    </div>
  );
}
