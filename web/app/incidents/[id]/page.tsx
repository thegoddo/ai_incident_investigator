import { AskAgain } from "@/components/ask-again";
import { getIncident, getMentions, getModel, getOverview, type IncidentDetail } from "@/lib/api";
import { clock, date, list, PROVIDER_NAME, preciseClock, readable } from "@/lib/format";

const LEVEL_ORDER = ["CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG"];
const KIND: Record<string, string> = { WARNING: "warning", INFO: "info", DEBUG: "debug" };
const whole = (n: number) => n.toLocaleString("en-GB");

/** An uploaded file in which nothing failed: say so plainly, and show what was checked. */
async function NoProblems({ incident }: { incident: IncidentDetail }) {
  const [overview, mentions] = await Promise.all([
    getOverview("24h", incident.id),
    getMentions(incident.id),
  ]);
  const { totals, levels, services } = overview;
  const mix = LEVEL_ORDER.filter((level) => levels[level])
    .map((level) => `${whole(levels[level])} ${level}`)
    .join(", ");

  return (
    <main className="verdict">
      <h1>No investigation needed as there is no error.</h1>
      <p className="why">
        Nothing in {incident.upload_name} was logged as ERROR or CRITICAL, and no service behaved
        unusually.
      </p>
      <p className="aside">
        {whole(totals.logs)} log {totals.logs === 1 ? "line" : "lines"} from{" "}
        {services.length === 1 ? services[0].service : `${services.length} services`} were checked,
        covering {date(overview.start)}, {clock(overview.start)} to {clock(overview.end)} UTC. By
        level: {mix}.
      </p>

      {mentions.count > 0 && (
        <section className="fix" data-missing>
          <h2>Worth a look</h2>
          <p>
            {mentions.count === 1
              ? "One line mentions a problem"
              : `${whole(mentions.count)} lines mention a problem`}{" "}
            but {mentions.count === 1 ? "was" : "were"} logged below ERROR, so {mentions.count === 1 ? "it was" : "they were"}{" "}
            not counted as {mentions.count === 1 ? "a failure" : "failures"}. If the program recovered on its own, there is nothing to do.
          </p>
          <ol className="mentions">
            {mentions.logs.map((log) => (
              <li key={log.id}>
                <time className="mono" dateTime={log.timestamp}>
                  {preciseClock(log.timestamp)}
                </time>
                <span className="badge" data-level={KIND[log.level] ?? "debug"}>
                  {log.level}
                </span>
                <span className="mono">{log.message}</span>
              </li>
            ))}
          </ol>
          {mentions.count > mentions.logs.length && (
            <p className="aside">
              Showing the first {mentions.logs.length}. Filter the latest lines on the dashboard to
              see more.
            </p>
          )}
        </section>
      )}
    </main>
  );
}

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
  const [incident, choice] = await Promise.all([getIncident(id), getModel()]);
  const model = choice.provider ? PROVIDER_NAME[choice.provider] : null;
  const { report } = incident;
  const source = report?.root_cause_service;
  const others = incident.services.filter((service) => service !== source);

  if (incident.status === "clear") return <NoProblems incident={incident} />;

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
            {model
              ? `This verdict comes from log statistics alone, so there is no fix yet. Ask ${model} to investigate it again; this page updates when the answer is in.`
              : choice.can_change
                ? "This verdict comes from log statistics alone. A suggested fix needs a Claude or Gemini API key, which you can add here."
                : "This verdict comes from log statistics alone. Add your own Claude or Gemini API key to have AI investigate it and suggest a fix; this page updates when the answer is in."}
          </p>
          {(model || choice.can_change || choice.own_key) && <AskAgain id={incident.id} model={model} />}
        </section>
      )}
    </main>
  );
}
