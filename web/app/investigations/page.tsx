import { IncidentList } from "@/components/incident-list";
import { Upload } from "@/components/upload";
import { getIncidents, getMode } from "@/lib/api";

export default async function Investigations() {
  const [incidents, { live }] = await Promise.all([getIncidents(), getMode()]);
  return (
    <main>
      <section className="start">
        <div>
          <h1>Find out what broke.</h1>
          <p>
            Give it your logs. It finds where the trouble started, why, and which log lines show it.
          </p>
          <p className="aside">
            Reads JSON, CSV, nginx, syslog, Docker and plain text, up to {live ? 20 : 4} MB. Every entry needs a
            timestamp.
          </p>
        </div>
        <div id="upload">
          {!live && (
            <p className="mb-4 font-bold">
              This is a public demo. Uploads are visible to other visitors, so don&apos;t upload
              real logs. For an AI investigation with a suggested fix, first choose Add API key at
              the top and use your own Claude or Gemini key.
            </p>
          )}
          <Upload />
        </div>
      </section>
      <IncidentList title="Investigations" incidents={incidents} />
    </main>
  );
}
