#!/usr/bin/env bash
# Runs the whole app with one command. Needs Docker (or Podman) and nothing else.
#
#   ./run.sh          build and start everything, load a sample incident, open the web app
#   ./run.sh stop     stop it (the data is kept)
#   ./run.sh reset    stop it and delete all its data
#
# For AI investigations, start it with a key:  ANTHROPIC_API_KEY=sk-ant-... ./run.sh
set -euo pipefail
cd "$(dirname "$0")"

WEB=http://127.0.0.1:3000
API=http://127.0.0.1:8000

say() { printf '\033[1m%s\033[0m\n' "$*"; }
fail() { printf '\033[31m%s\033[0m\n' "$*" >&2; exit 1; }

# Whichever compose tool is installed. The services are started in stages below, so older
# podman-compose versions that ignore health conditions work too.
if docker compose version >/dev/null 2>&1; then compose=(docker compose)
elif command -v docker-compose >/dev/null 2>&1; then compose=(docker-compose)
elif podman compose version >/dev/null 2>&1; then compose=(podman compose)
elif command -v podman-compose >/dev/null 2>&1; then compose=(podman-compose)
else fail "Docker is needed. Install Docker Desktop from https://docs.docker.com/get-docker/ and run this again."
fi
command -v curl >/dev/null || fail "curl is needed. Install it and run this again."

case "${1:-start}" in
  stop)
    "${compose[@]}" stop
    say "Stopped. Run ./run.sh to start again."
    exit 0 ;;
  reset)
    "${compose[@]}" down -v
    say "Stopped and deleted all data."
    exit 0 ;;
  start) ;;
  *) fail "Usage: ./run.sh [start|stop|reset]" ;;
esac

wait_for() {  # wait_for <url> <what> <seconds>
  for _ in $(seq "$3"); do
    curl -fsS -o /dev/null "$1" 2>/dev/null && return 0
    sleep 1
  done
  fail "$2 did not start. See the logs with: ${compose[*]} logs"
}

say "1/4 Building the app. The first time takes a few minutes."
"${compose[@]}" build

say "2/4 Starting Kafka, Redis, PostgreSQL and Jaeger"
"${compose[@]}" up -d kafka redis postgres jaeger

say "3/4 Creating the database tables and Kafka topics"
# Kafka needs a little while before it takes connections; try again until it does.
for attempt in $(seq 20); do
  if "${compose[@]}" run --rm init >/dev/null 2>&1; then break; fi
  [ "$attempt" = 20 ] && fail "Setup failed. See the logs with: ${compose[*]} logs kafka postgres"
  sleep 5
done

say "4/4 Starting the API, the workers and the web app"
"${compose[@]}" up -d --no-deps --force-recreate api worker web
wait_for "$API/health" "The API" 120
wait_for "$WEB" "The web app" 120

# A first visit shows a finished investigation rather than an empty page.
if [ "$(curl -fsS "$API/v1/incidents?limit=1")" = "[]" ]; then
  say "Loading the sample log file"
  curl -fsS -o /dev/null -X POST "$API/v1/uploads?name=sample.log" --data-binary @web/public/sample.log
fi

say ""
say "Ready: $WEB"
echo "  Open Investigations to see the sample incident, or upload your own logs."
echo "  API docs: $API/docs    Traces: http://127.0.0.1:16686"
echo "  Stop it with: ./run.sh stop"

for opener in xdg-open open wslview; do
  if command -v "$opener" >/dev/null 2>&1; then "$opener" "$WEB" >/dev/null 2>&1 || true; break; fi
done
