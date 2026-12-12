import { redirect } from "next/navigation";
import { RequestFlow } from "@/components/request-flow";
import { getEvidence, getIncident } from "@/lib/api";
import { preciseClock } from "@/lib/format";
import { duration, failed, hops, onsets, traced } from "@/lib/incident";

export default async function DataFlow({ params }: PageProps<"/incidents/[id]/flow">) {
  const { id } = await params;
  if ((await getIncident(id)).status === "clear") redirect(`/incidents/${id}`);
  const [incident, evidence] = await Promise.all([getIncident(id), getEvidence(id)]);
  const source = incident.report?.root_cause_service;
  const requests = traced(evidence);
  const spread = onsets(incident, evidence);
  const firstFailure = requests[0]
    ? hops(requests[0].request).hops.filter(failed).toSorted((a, b) => a.end - b.end)[0]
    : undefined;
  const callers = requests[0]
    ? hops(requests[0].request)
        .hops.filter((hop) => failed(hop) && hop.id !== firstFailure?.id)
        .toSorted((a, b) => a.end - b.end)
    : [];

  return (
    <main>
      <header className="view-head">
        <h1>
          {firstFailure
            ? `The error began in ${firstFailure.service} and travelled back up.`
            : "How the trouble moved between services."}
        </h1>
        <p>
          {firstFailure
            ? callers.length > 0
              ? `Requests reached ${firstFailure.service} and failed there. Then ${callers.map((hop) => hop.service).join(" and ")} failed, because ${callers.length === 1 ? "it was" : "they were"} waiting on it.`
              : `Requests failed in ${firstFailure.service} before anything else went wrong.`
            : "These logs have no trace IDs, so a single request cannot be followed between services. The order the services went wrong in is below."}
        </p>
      </header>

      {requests.length > 0 && <RequestFlow requests={requests} source={source} />}

      {spread.length > 0 && (
        <section className="spread">
          <h2>How it spread</h2>
          <ol>
            {spread.map((onset, index) => {
              const after = duration(spread[0].first.window_start, onset.first.window_start);
              return (
                <li key={onset.service} data-source={onset.service === source || undefined}>
                  <div>
                    <strong>{onset.service}</strong>
                    <span>
                    {index === 0
                      ? `First, at ${preciseClock(onset.first.window_start)}`
                      : after === "0 s"
                        ? "At the same time"
                        : `${after} later`}
                    </span>
                  </div>
                </li>
              );
            })}
          </ol>
          <p className="aside">
            Services whose problems began within the same {duration(spread[0].first.window_start, spread[0].first.window_end)}{" "}
            are shown in the order a failing request reached them.
          </p>
        </section>
      )}
    </main>
  );
}
