import { getIncident } from "@/lib/api";
import { list, readable } from "@/lib/format";

const LEAD = {
  high: "It started in",
  medium: "It probably started in",
  low: "It may have started in",
};

const SURE = {
  high: "The evidence points clearly at one service.",
  medium: "The evidence points at this service, but not conclusively.",
  low: "This is the best guess from the evidence so far.",
};

export default async function Overview({ params }: PageProps<"/incidents/[id]">) {
  const { id } = await params;
  const incident = await getIncident(id);
  const { report } = incident;
  const source = report?.root_cause_service;
  const others = incident.services.filter((service) => service !== source);

  if (!report) {
    return (
      <main className="verdict">
        <h1>Something is wrong in {list(incident.services)}.</h1>
        <p>The cause is being investigated. This page updates by itself.</p>
      </main>
    );
  }

  return (
    <main className="verdict">
      <h1>
        {incident.services.length > 1 ? LEAD[report.confidence] : "Something broke in"} {source}.
      </h1>
      <p className="why">{readable(report.method === "agent" ? report.summary : report.root_cause)}</p>
      <p className="aside">
        {SURE[report.confidence]}
        {others.length > 0 && ` ${list(others)} went wrong too, most likely because of it.`}
        {incident.status === "investigating" && " It has spread since this report was written."}
      </p>

      {report.method === "agent" ? (
        <section className="fix">
          <h2>How to fix it</h2>
          {report.root_cause !== report.summary && <p>{readable(report.root_cause)}</p>}
          <ol>
            {report.next_steps.map((step) => (
              <li key={step}>{step}</li>
            ))}
          </ol>
        </section>
      ) : (
        <section className="fix" data-missing>
          <h2>No fix suggested yet</h2>
          <p>
            This verdict was worked out from log statistics alone. To get a suggested fix, add a
            Claude or Gemini API key to <code>.env</code> in the project folder and restart the API
            and the worker. Investigations after that include a fix; for this one, upload the logs
            again.
          </p>
          <pre>ANTHROPIC_API_KEY=…{"\n"}# or{"\n"}GEMINI_API_KEY=…</pre>
        </section>
      )}
    </main>
  );
}
