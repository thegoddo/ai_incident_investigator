# AI Incident Investigator

Upload a log file, or stream logs to it. It notices when a service starts misbehaving, groups related problems into one incident, and works out the root cause.

![An investigation. The headline reads "It probably started in payments." Below it, charts show errors rising in payments, checkout and gateway during the incident.](docs/screenshot.png)

```mermaid
flowchart LR
    apps[Applications] -->|POST /v1/logs| api[FastAPI]
    files[Log files] -->|POST /v1/uploads| api
    api --> logs[[logs]]
    api -->|uploaded incidents| incidents
    logs --> storage --> pg[(PostgreSQL)]
    logs --> detector <--> redis[(Redis)]
    detector --> anomalies[[anomalies]] --> correlator --> pg
    correlator --> incidents[[incidents]] --> investigator
    investigator <-->|LangGraph tools| pg
    investigator <--> llm[Claude or Gemini]
    pg --> web[Next.js]
```

Double-edged boxes are Kafka topics. Each worker is its own consumer group.

## Try it

All you need is Docker (or Podman). One command builds and starts everything, loads a sample
incident and opens the web app:

```bash
git clone https://github.com/thegoddo/ai_incident_investigator.git
cd ai_incident_investigator
./run.sh                      # ./run.sh stop to stop it, ./run.sh reset to also delete its data
```

The first run takes a few minutes to build. For AI-suggested fixes, start it with a key:
`ANTHROPIC_API_KEY=sk-ant-... ./run.sh`, or add one in the app later. On Windows, run it from WSL
or Git Bash.

Open http://127.0.0.1:3000 for the dashboard. To investigate a file, choose **Upload logs** and pick a log file, paste some lines, or try the sample. It reads JSON, CSV, logfmt, nginx, syslog, Docker, Spring Boot and plain text. Every entry needs a timestamp. To get suggested fixes, choose **Add API key** at the top and paste a Claude or Gemini key: the app checks it, keeps it in its database and shows only its last four characters. A key added there takes the place of one in `.env`, and **Ask Claude for a fix** on an incident investigates it again. If an API key is set, parts of your logs are sent to that provider.

To see live detection instead, send simulated traffic:

```bash
pip install -e ".[dev]"
incident-investigator demo    # or: --service cache --fault crash
```

The demo replays eight minutes of traffic from a simulated eight-service shop, with a fault in the last minute:

```text
Sending 19322 logs. Injected fault: errors in payments
Waiting for the investigation...

Affected services: checkout, gateway, payments
Root cause: payments (medium confidence)

Anomalies in checkout, gateway, payments.
payments fails first in the affected traces. Surging error in payments: card provider returned HTTP <*> for charge <*>

Evidence:
  - card provider returned HTTP 503 for charge 7072  [log b120de1d-4145-14ad-b6a9-c5dab753e328]
  - card provider returned HTTP 503 for charge 8249  [log b84e3675-c4a8-0935-f9b8-7b1e212b3d87]
  - card provider returned HTTP 503 for charge 2597  [log 4d2d17d3-3071-bd80-e15c-d1452449b87d]

Next steps:
  - Check the health, recent deploys and dependencies of payments.
```

This is the statistical report, which is what you get without an API key.

## Send your own logs

Live logs come in through one endpoint, `POST /v1/logs`. There is no agent to install: your app, or a script that follows your log files, posts them in batches.

```bash
curl -X POST http://127.0.0.1:8000/v1/logs -H 'Content-Type: application/json' -d '{
  "logs": [
    {
      "timestamp": "2026-12-13T10:15:02.123Z",
      "service": "payments",
      "level": "ERROR",
      "message": "card provider returned HTTP 503",
      "trace_id": "4bf92f3577b34da6",
      "latency_ms": 812
    }
  ]
}'
```

It answers `202 {"accepted": 1}`.

- `timestamp`, `service` and `message` are required. The timestamp needs a time zone. A batch with a timestamp more than a minute in the future is rejected.
- `level` is one of `DEBUG`, `INFO`, `WARNING`, `ERROR` or `CRITICAL`, in capitals, so convert `warn` or `error` before sending. It defaults to `INFO`.
- `trace_id` is optional, but it is how the app learns which services call each other and where a failure started. Use the same id in every service that handles one request.
- `latency_ms` is optional. Without it, slowdowns are not detected.
- A batch holds 1 to 1000 logs.

**No open connection is needed.** It is plain HTTP, not a WebSocket: each request stands on its own, and the sender can stop and start at any time. Do send promptly, every second or two:

- Time comes from the logs. A 10-second window closes once any service has sent logs 5 seconds past its end, and logs that arrive for a closed window are dropped. Keep clocks in sync and don't hold logs back for long.
- If logs stop arriving for a while, the windows next to the gap are skipped rather than reported as an outage.
- Each service needs about 5 minutes of logs before anything can be flagged for it.

The API has no authentication and listens only on `127.0.0.1:8000`. To send logs from another machine, put a proxy with authentication in front of it.

- Web app: http://127.0.0.1:3000
- API docs: http://127.0.0.1:8000/docs
- Traces: http://127.0.0.1:16686. One trace follows a request from `POST /v1/logs` through Kafka to the investigation.

## How it works

**Detection.** Logs are counted in 10-second windows per service: volume, error rate and 95th-percentile latency. A window is anomalous when its Mahalanobis distance from that service's own history is too large (scikit-learn's `LedoitWolf` covariance). Time comes from the logs, not the clock, so replayed logs give the same result.

**Correlation.** Services that appear in the same traces depend on each other. Anomalies that are close in time and in connected services become one incident.

**Investigation.** A LangGraph agent gets the anomalies and read-only tools to search logs, compare error patterns with the time before the incident, and follow single requests. It must cite log lines. A citation that does not exist in the database is rejected and the agent has to correct it. If the model is unavailable, declines or never finishes, a statistical ranking writes the report.

**Uploaded files.** A file goes through the same detector in one pass. If it is too short to show what is normal, every service that logged errors is suspected. Its logs never mix with live ones.

**Web app.** The home page is a dashboard of live traffic over the last hour to seven days, or of one uploaded file: totals against the period before, log volume with incidents marked, the mix of levels, the most frequent errors, volume per service, and the latest lines with filters. It has a dark and a light theme. Each incident opens on the verdict, and the fix when an AI model wrote the report; without an API key it offers to add one and ask again. A file in which nothing failed says no investigation is needed, and lists any lines that mention a failure without being logged as errors. A sidebar leads to the timeline (each service's error rate against its own average before the incident, and what changed in order), the data flow (one failing request as a waterfall across services, and the order the trouble spread in) and the cited log lines.

**Delivery.** Kafka delivers at least once, so every step can safely run twice. A batch that keeps failing is retried for about a minute and then moved to a dead-letter topic.

## Results

Measured by `python -m incident_investigator.evaluate` on simulated traffic: 280 injected faults and 44,800 fault-free service-windows. The alarm threshold was chosen on separate traffic (`--tune`).

I started with an Isolation Forest and replaced it after measuring. It cannot extrapolate beyond the values it was trained on, which is where faults are.

| Detector | Subtle fault windows caught at a 0.1% false-alarm rate |
|---|---|
| Isolation Forest | 3% |
| Largest z-score | 73% |
| Mahalanobis (used) | 80% |

At the shipped threshold (100) the false-alarm rate is 0.009%.

| Fault | Severity | Detected within 60 s | Median delay | Root cause ranked first |
|---|---|---|---|---|
| errors | 10% | 21/40 | 30 s | 22/40 |
| errors | 20% | 39/40 | 10 s | 39/40 |
| errors | 100% | 40/40 | 10 s | 40/40 |
| latency | 10% | 40/40 | 10 s | 38/40 |
| latency | 20% | 40/40 | 10 s | 40/40 |
| latency | 100% | 40/40 | 10 s | 37/40 |
| crash | 100% | 40/40 | 10 s | 35/40 |

Severity 100% is an outage. At 10%, 6% of the service's requests fail, or its own processing takes 3.4 times as long. The root-cause column scores the statistical ranking, not the agent.

## Limits

- The numbers come from simulated traffic. Real logs are messier.
- The detector runs as a single instance on a one-partition topic, because it needs logs in order.
- If every service stops logging at once, it looks like a gap in the data and raises no alarm.
- "Which service failed first" relies on reasonably synchronised clocks.
- The API has no authentication, so the compose file binds it to localhost.

## Deploying the upload-only demo

With `LIVE=false` the app only takes uploaded files, and needs nothing but PostgreSQL: no Kafka, Redis, Jaeger or workers. The API investigates uploads itself, three at a time, and finishes interrupted investigations when it restarts. `POST /v1/logs` answers 503.

**1. Neon.** Create a project and copy the *direct* connection string: turn off **Connection pooling**, so the host has no `-pooler` in it. Then change its start and its end, because asyncpg does not understand `sslmode` or `channel_binding`:

```text
Neon gives you:  postgresql://USER:PASSWORD@HOST.neon.tech/neondb?sslmode=require&channel_binding=require
DATABASE_URL:    postgresql+asyncpg://USER:PASSWORD@HOST.neon.tech/neondb?ssl=require
```

**2. Render.** Create a Web Service from this repository, with Docker as the language and the Root Directory left empty.

| Setting | Value |
|---|---|
| Docker Command | Leave it empty. The image starts the API on port 10000 by itself |
| Pre-Deploy Command | `init` (paid instances only) |
| Health Check Path | Leave it empty. `/health` queries the database, so frequent checks would keep Neon from going to sleep |

| Environment variable | Value |
|---|---|
| `DATABASE_URL` | The one from step 1 |
| `LIVE` | `false` |
| `ALLOW_KEY_CHANGES` | `false`, so visitors cannot replace or delete your model key. They can use their own instead, see below |
| `OTLP_ENDPOINT` | Empty |
| `GEMINI_API_KEY` | Optional. Without it, visitors get the statistical report. With it, every upload spends your quota, so set a limit at Google |

If Render reports that `init` was not found, use `incident-investigator init`.

Render's free instances have no pre-deploy command. Run `init` once from your own machine instead, in the repository root, before the first deploy and after any change to the tables:

```bash
pip install -e .
LIVE=false OTLP_ENDPOINT= DATABASE_URL='postgresql+asyncpg://...?ssl=require' incident-investigator init
```

`init` creates the tables and, if there are no uploads yet, loads and investigates `web/public/sample.log`. It can safely run again.

**3. Vercel.** Import the repository, set the Root Directory to `web`, and add the environment variable `API_URL` with the address of the Render service, such as `https://your-service.onrender.com` (no slash at the end). Vercel refuses uploads over 4.5 MB, so the demo says 4 MB where the full app takes 20 MB.

**4. Cleanup.** This deletes files uploaded more than 7 days ago, with their logs, anomalies and incidents, and leaves live data alone. If no uploads are left, it loads the sample again. Run it on a schedule with the same variables as `init`:

```bash
incident-investigator cleanup --days 7
```

**Visitors' own keys.** With `LIVE=false` and `ALLOW_KEY_CHANGES=false`, **Add API key** lets each visitor use their own Claude or Gemini key. It stays in their browser tab (`sessionStorage`) and goes along with their own uploads and questions in a header. The API holds it in memory for that one investigation and never writes it to the database or the logs. If the API restarts halfway, the investigation finishes without it, with the statistical report.

Good to know:

- Render's free tier sleeps after 15 minutes without visitors, so the first request after that takes about 50 seconds.
- Everyone sees every upload, and nothing limits how many files a visitor can send. The Render address is public too, not only the Vercel one.

## Development

```bash
docker compose up -d kafka redis postgres
ruff check . && pytest              # tests use their own database and topics
pytest -m "not integration"         # no services needed

cd web && bun install && bun --bun run dev   # http://localhost:3000, needs the API
```
