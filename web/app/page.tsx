import { IncidentView } from "@/components/incident-view";
import { getIncidents } from "@/lib/api";

export default async function Home() {
  const incidents = await getIncidents();
  if (incidents.length > 0) return <IncidentView id={incidents[0].id} incidents={incidents} />;

  return (
    <main className="notice">
      <h1>Nothing has gone wrong yet.</h1>
      <p>
        An incident appears here when a service starts failing, slows down or goes quiet. To see
        one now, replay some traffic with a fault in it:
      </p>
      <pre>incident-investigator demo</pre>
    </main>
  );
}
