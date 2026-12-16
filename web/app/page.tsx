import Link from "next/link";
import { redirect } from "next/navigation";
import { DashboardControls } from "@/components/dashboard-controls";
import { LogStream } from "@/components/log-stream";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { VolumeChart } from "@/components/volume-chart";
import { getIncidents, getMode, getOverview, type Overview, RANGES, type Range, type Totals } from "@/lib/api";
import { clock, date, preciseClock, readable, shortDate } from "@/lib/format";
import { percent } from "@/lib/incident";

const SPAN: Record<Range, string> = { "1h": "hour", "6h": "6 hours", "24h": "24 hours", "7d": "7 days" };
const whole = (n: number) => n.toLocaleString("en-GB");

const LEVEL_ORDER = ["CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG"];
const LEVEL_KIND: Record<string, string> = {
  CRITICAL: "error",
  ERROR: "error",
  WARNING: "warning",
  INFO: "info",
  DEBUG: "debug",
};

function ago(at: string) {
  const minutes = Math.round((Date.now() - Date.parse(at)) / 60_000);
  if (minutes < 1) return "less than a minute ago";
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 48) return `${hours} h ago`;
  return `${Math.round(hours / 24)} days ago`;
}

/** How a number moved since the period before, in words. */
function change(now: number, before: number | undefined, span: string) {
  if (before === undefined) return null;
  if (before === 0) return now === 0 ? `None in the ${span} before either` : `None in the ${span} before`;
  const moved = Math.round(((now - before) / before) * 100);
  if (moved === 0) return `Same as the ${span} before`;
  return `${moved > 0 ? "Up" : "Down"} ${Math.abs(moved)}% on the ${span} before`;
}

function Sparkline({ values }: { values: number[] }) {
  const top = Math.max(1, ...values);
  const points = values
    .map((v, i) => `${(i / Math.max(1, values.length - 1)) * 100},${30 - (v / top) * 28}`)
    .join(" ");
  return (
    <svg className="spark" viewBox="0 0 100 30" preserveAspectRatio="none" aria-hidden>
      <polyline points={points} />
    </svg>
  );
}

function Lamp({ lit, tone = "lamp" }: { lit: boolean; tone?: "lamp" | "go" }) {
  return <span className="lamp" data-lit={lit || undefined} data-tone={tone} aria-hidden />;
}

function Tiles({ overview, span }: { overview: Overview; span: string }) {
  const { totals, previous, incidents, services } = overview;
  const failing = services.filter((s) => s.errors > 0).length;
  const latest = incidents[incidents.length - 1];
  const before = (key: keyof Totals) => previous?.[key];
  return (
    <section className="tiles" aria-label="Summary">
      <div className="tile">
        <h2>Log lines</h2>
        <p className="reading-big">{whole(totals.logs)}</p>
        <p className="aside">{change(totals.logs, before("logs"), span) ?? `Across the whole file`}</p>
        <Sparkline values={overview.volume.map((bar) => bar.count)} />
      </div>
      <div className="tile">
        <h2>Errors</h2>
        <p className="reading-big" data-alert={totals.errors > 0 || undefined}>
          {whole(totals.errors)}
        </p>
        <p className="aside">
          {totals.logs ? `${percent(totals.errors / totals.logs)} of lines` : "No lines"}
          {previous && `. ${change(totals.errors, before("errors"), span)}`}
        </p>
        <Sparkline values={overview.volume.map((bar) => bar.errors)} />
      </div>
      <div className="tile">
        <h2>
          <Lamp lit={overview.open_incidents > 0} /> Open incidents
        </h2>
        <p className="reading-big">{overview.open_incidents}</p>
        <p className="aside">
          {incidents.length === 0
            ? "None in this range"
            : `${incidents.length} in this range. Latest: `}
          {latest && <Link href={`/incidents/${latest.id}`}>{latest.service}</Link>}
        </p>
      </div>
      <div className="tile">
        <h2>Services reporting</h2>
        <p className="reading-big">{overview.services_reporting}</p>
        <p className="aside">
          {failing === 0 ? "None logged errors" : `${failing} logged errors`}
        </p>
      </div>
    </section>
  );
}

function Levels({ overview }: { overview: Overview }) {
  const total = overview.totals.logs;
  const rows = LEVEL_ORDER.filter((level) => overview.levels[level]).map((level) => ({
    level,
    count: overview.levels[level],
    kind: LEVEL_KIND[level],
  }));
  return (
    <section className="panel span-4" aria-labelledby="levels">
      <h2 id="levels">Lines by level</h2>
      <div className="stack" aria-hidden>
        {rows.map((row) => (
          <span key={row.level} data-level={row.kind} style={{ flexGrow: row.count }} />
        ))}
      </div>
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead scope="col">Level</TableHead>
            <TableHead scope="col">Lines</TableHead>
            <TableHead scope="col">Share</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map((row) => (
            <TableRow key={row.level}>
              <TableCell>
                <i className="swatch" data-level={row.kind} /> {row.level}
              </TableCell>
              <TableCell className="num text-right tabular-nums">{whole(row.count)}</TableCell>
              <TableCell className="num text-right tabular-nums">{percent(row.count / total)}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </section>
  );
}

function Patterns({ overview }: { overview: Overview }) {
  const { patterns, totals } = overview;
  return (
    <section className="panel span-8" aria-labelledby="patterns">
      <h2 id="patterns">Most frequent errors</h2>
      {patterns.length === 0 ? (
        <p className="empty-row">No errors in this range.</p>
      ) : (
        <Table>
            <TableHeader>
              <TableRow>
                <TableHead scope="col">Message</TableHead>
                <TableHead scope="col">Service</TableHead>
                <TableHead scope="col" className="num text-right tabular-nums">
                  Lines
                </TableHead>
                <TableHead scope="col">Share of errors</TableHead>
                <TableHead scope="col">Last seen (UTC)</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {patterns.map((pattern) => {
                const share = pattern.count / Math.max(1, totals.errors);
                return (
                  <TableRow key={`${pattern.service} ${pattern.template}`}>
                    <TableCell className="mono message whitespace-normal" title={pattern.example}>
                      {readable(pattern.template)}
                    </TableCell>
                    <TableCell>{pattern.service}</TableCell>
                    <TableCell className="num text-right tabular-nums">{whole(pattern.count)}</TableCell>
                    <TableCell>
                      <span className="meter">
                        <span data-level="error" style={{ width: `${share * 100}%` }} />
                      </span>{" "}
                      {percent(share)}
                    </TableCell>
                    <TableCell className="mono">
                      {shortDate(pattern.last_seen)} {preciseClock(pattern.last_seen)}
                    </TableCell>
                  </TableRow>
                );
              })}
            </TableBody>
        </Table>
      )}
    </section>
  );
}

function Services({ overview }: { overview: Overview }) {
  const { services, totals } = overview;
  return (
    <section className="panel span-4" aria-labelledby="services">
      <h2 id="services">Volume by service</h2>
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead scope="col">Service</TableHead>
            <TableHead scope="col">Lines</TableHead>
            <TableHead scope="col" className="num text-right tabular-nums">
              Errors
            </TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {services.map((s) => (
            <TableRow key={s.service}>
              <TableCell>{s.service}</TableCell>
              <TableCell>
                <span className="meter">
                  <span data-level="info" style={{ width: `${(s.count / Math.max(1, totals.logs)) * 100}%` }} />
                </span>{" "}
                <span className="num text-right tabular-nums">{whole(s.count)}</span>
              </TableCell>
              <TableCell className="num text-right tabular-nums data-alert:font-bold data-alert:text-[var(--red)]" data-alert={s.errors / s.count >= 0.05 || undefined}>
                {percent(s.errors / s.count)}
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </section>
  );
}

export default async function Dashboard({ searchParams }: PageProps<"/">) {
  const query = await searchParams;
  const range: Range = RANGES.includes(query.range as Range) ? (query.range as Range) : "24h";
  const upload = typeof query.upload === "string" ? query.upload : undefined;
  const [mode, incidents] = await Promise.all([getMode(), getIncidents()]);
  const uploads = incidents
    .filter((incident) => incident.upload_name)
    .map((incident) => ({
      id: incident.id,
      name: incident.upload_name as string,
      when: `logs from ${shortDate(incident.started_at)}`,
    }));
  if (!mode.live && !upload) {
    // Goes to its own address, so the page does not change when someone else uploads a file.
    if (uploads[0]) redirect(`/?upload=${uploads[0].id}`);
    return (
      <main className="dashboard">
        <section className="panel empty-state">
          <h2>No files yet</h2>
          <p>
            <Link href="/investigations#upload">Upload a log file</Link> to see it here.
          </p>
        </section>
      </main>
    );
  }
  const overview = await getOverview(range, upload);
  const span = SPAN[range];
  const live = overview.source === "live";
  const receiving =
    live && overview.last_log_at !== null && Date.now() - Date.parse(overview.last_log_at) < 60_000;

  return (
    <main className="dashboard">
      <header className="dash-head">
        <div>
          <h1>{live ? `Live traffic, last ${span}` : overview.upload_name}</h1>
          <p className="aside status">
            {live ? (
              <>
                <Lamp lit={receiving} tone="go" />
                {receiving
                  ? "Receiving logs"
                  : overview.last_log_at
                    ? `No logs for a while. The last arrived ${ago(overview.last_log_at)}.`
                    : "No logs have arrived yet."}
              </>
            ) : (
              `${date(overview.start)}, ${clock(overview.start)} to ${clock(overview.end)} UTC`
            )}
          </p>
        </div>
        <DashboardControls live={mode.live} range={range} upload={upload} uploads={uploads} />
      </header>

      {overview.totals.logs === 0 ? (
        <section className="panel empty-state">
          <h2>No log lines in the last {span}</h2>
          <p>
            Pick a longer range, choose an uploaded file above, or send simulated traffic with{" "}
            <code>incident-investigator demo</code>.
          </p>
        </section>
      ) : (
        <>
          <Tiles overview={overview} span={span} />
          <div className="panels">
            <section className="panel span-8" aria-labelledby="volume">
              <h2 id="volume">Log volume and incidents</h2>
              <VolumeChart overview={overview} />
              {overview.incidents.length > 0 && (
                <ul className="incident-links">
                  {overview.incidents.map((incident) => (
                    <li key={incident.id}>
                      <Lamp lit={incident.status === "investigating"} />
                      <Link href={`/incidents/${incident.id}`}>{incident.service}</Link>
                      <span className="aside">
                        {shortDate(incident.started_at)}, {clock(incident.started_at)} to{" "}
                        {clock(incident.last_seen_at)}.{" "}
                        {incident.status === "investigating" ? "Being investigated" : "Investigated"}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </section>
            <Levels overview={overview} />
            <Patterns overview={overview} />
            <Services overview={overview} />
            <section className="panel span-12" aria-labelledby="latest">
              <h2 id="latest">Latest log lines</h2>
              <LogStream overview={overview} />
            </section>
          </div>
        </>
      )}
    </main>
  );
}
