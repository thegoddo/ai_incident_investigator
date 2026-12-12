import { IncidentList } from "@/components/incident-list";
import { Upload } from "@/components/upload";
import { getIncidents } from "@/lib/api";

export default async function Investigations() {
  const incidents = await getIncidents();
  return (
    <main>
      <section className="start">
        <div>
          <h1>Find out what broke.</h1>
          <p>
            Give it your logs. It finds where the trouble started, why, and which log lines show it.
          </p>
          <p className="aside">
            Reads JSON, CSV, nginx, syslog, Docker and plain text, up to 20 MB. Every entry needs a
            timestamp.
          </p>
        </div>
        <div id="upload">
          <Upload />
        </div>
      </section>
      <IncidentList title="Investigations" incidents={incidents} />
    </main>
  );
}
