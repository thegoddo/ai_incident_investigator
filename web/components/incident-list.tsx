import Link from "next/link";
import type { Incident } from "@/lib/api";
import { clock, date, list } from "@/lib/format";

export function IncidentList({ title, incidents }: { title: string; incidents: Incident[] }) {
  if (incidents.length === 0) return null;
  return (
    <nav className="others" aria-labelledby="others">
      <h2 id="others">{title}</h2>
      <ul>
        {incidents.map((incident) => (
          <li key={incident.id}>
            <Link href={`/incidents/${incident.id}`}>
              {incident.report?.root_cause_service ?? list(incident.services)}
            </Link>
            <span>
              {date(incident.started_at)}, {clock(incident.started_at)}
            </span>
            <span>{incident.upload_name ?? "Live traffic"}</span>
          </li>
        ))}
      </ul>
    </nav>
  );
}
