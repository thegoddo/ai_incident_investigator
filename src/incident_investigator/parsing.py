"""Reads log files in the formats people actually have: JSON, CSV, logfmt and plain text."""

import csv
import json
import re
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

from incident_investigator.schemas import Level, LogEvent

# Names that logging tools use for the same thing, most specific first.
TIME = ("timestamp", "@timestamp", "time", "ts", "datetime", "date")
MESSAGE = ("message", "msg", "text", "log", "event", "body")
SERVICE = (
    "service", "service.name", "service_name", "app", "application", "container", "component",
    "name", "logger",
)  # fmt: skip
LEVEL = ("level", "severity", "levelname", "log.level", "loglevel", "lvl")
TRACE = ("trace_id", "traceid", "trace.id", "request_id", "requestid", "correlation_id")
LATENCY = ("latency_ms", "duration_ms", "response_time_ms", "elapsed_ms")
DETAILS = ("exception", "exc_info", "stack_trace", "stacktrace", "stack", "error")

LEVELS = {
    "TRA": Level.DEBUG, "DEB": Level.DEBUG, "INF": Level.INFO, "NOT": Level.INFO,
    "WAR": Level.WARNING, "ERR": Level.ERROR, "SEV": Level.ERROR, "FAT": Level.CRITICAL,
    "CRI": Level.CRITICAL, "PAN": Level.CRITICAL, "EME": Level.CRITICAL, "ALE": Level.CRITICAL,
}  # fmt: skip

TIMESTAMP = re.compile(
    r"\d{4}[-/]\d\d[-/]\d\d[T ]\d\d:\d\d:\d\d(?:[.,]\d+)?(?: ?(?:Z\b|[+-]\d\d:?\d\d\b))?"
    r"|\d\d/[A-Z][a-z]{2}/\d{4}:\d\d:\d\d:\d\d [+-]\d{4}"
    r"|^[A-Z][a-z]{2} [ \d]\d \d\d:\d\d:\d\d"
)
LEVEL_WORD = (
    r"(?:TRACE|DEBUG|INFO|NOTICE|WARN(?:ING)?|ERR(?:OR)?|SEVERE|FATAL|CRITICAL|PANIC|EMERG|ALERT)"
)
# At most two words, such as a service or thread name, may come before the level.
LEVEL_AFTER_TIME = re.compile(
    rf"(?P<before>(?:\[?[\w./-]++\]?[\s|:-]++){{0,2}}?)"
    rf"(?:\[(?P<boxed>(?i:{LEVEL_WORD}))\]|(?P<plain>{LEVEL_WORD})\b)[\s|:-]*"
)
SERVICE_BEFORE_MESSAGE = re.compile(
    r"\d+ --- (?:\[[^\]]*\]\s*)+(?P<spring>[\w.$]+)\s*: "
    r"|\[(?P<boxed>[A-Za-z][\w./-]*)\]:?\s+"
    r"|(?P<plain>[A-Za-z][\w./-]*)(?:\[\d+\])?(?:: | - )"
)
DOCKER_PREFIX = re.compile(r"([\w.-]+)\s+\|")
LOGFMT_PAIR = re.compile(r'([\w.@]+)=("(?:[^"\\]|\\.)*"|\S*)')
TRACE_IN_TEXT = re.compile(r"(?:trace|request|correlation)[-_ ]?id[\"']?[=: ]+\"?([\w-]+)", re.I)
LATENCY_IN_TEXT = re.compile(
    r"(?:duration|latency|took|elapsed)(?:_ms)?[=: ]+(\d+(?:\.\d+)?) ?(ms|s)?\b", re.I
)
# Already shown as fields of their own, so they only get in the way of reading the message.
TRAILING_FIELDS = re.compile(
    r"(?:\s+(?:(?:trace|request|correlation)_?id|duration|latency|elapsed)(?:_ms)?=\S+)+$", re.I
)
HTTP_STATUS = re.compile(r'HTTP/[\d.]+" ([45])\d\d\b')
LOOKS_FAILED = re.compile(r"\b(?:error|exception|fatal|panic|traceback|failed|failure)\b", re.I)


def parse_time(value: Any) -> datetime:
    """Times without a time zone are taken as UTC."""
    if isinstance(value, str) and re.fullmatch(r"\d{9,}(?:\.\d+)?", value):
        value = float(value)
    if isinstance(value, int | float):
        while value > 1e11:  # milliseconds, microseconds or nanoseconds
            value /= 1000
        return datetime.fromtimestamp(value, UTC)
    if not isinstance(value, str):
        raise ValueError("not a time")
    if value[2:3] == "/":
        return datetime.strptime(value, "%d/%b/%Y:%H:%M:%S %z")
    if value[:1].isalpha():
        value = f"{datetime.now(UTC).year} {value}"
        return datetime.strptime(value, "%Y %b %d %H:%M:%S").replace(tzinfo=UTC)
    at = datetime.fromisoformat(re.sub(r" (?=Z|[+-]\d\d:?\d\d$)", "", value.replace("/", "-")))
    return at if at.tzinfo else at.replace(tzinfo=UTC)


def parse_level(value: Any, message: str) -> Level:
    if isinstance(value, int):  # pino and bunyan count 10, 20, ... 60
        return [Level.DEBUG, Level.INFO, Level.WARNING, Level.ERROR, Level.CRITICAL][
            min(max(value // 10 - 2, 0), 4)
        ]
    known = LEVELS.get(str(value or "").upper()[:3])
    if known:
        return known
    status = HTTP_STATUS.search(message)
    if status:
        return Level.ERROR if status[1] == "5" else Level.WARNING
    return Level.ERROR if LOOKS_FAILED.search(message) else Level.INFO


def build(at: datetime, service: Any, level: Any, message: str, default: str, **known) -> LogEvent:
    trace = known.get("trace") or ((m := TRACE_IN_TEXT.search(message)) and m[1])
    latency = known.get("latency")
    if latency is None and (m := LATENCY_IN_TEXT.search(message)):
        latency = float(m[1]) * (1000 if m[2] and m[2].lower() == "s" else 1)
    return LogEvent(
        timestamp=at,
        service=str(service or default)[:100],
        level=parse_level(level, message),
        message=(TRAILING_FIELDS.sub("", message) or message)[:8000],
        trace_id=str(trace)[:64] if trace else None,
        latency_ms=latency,
    )


def from_record(record: Any, default: str) -> LogEvent | None:
    if not isinstance(record, dict):
        return None
    fields = {str(k).lower(): v for k, v in record.items() if v not in (None, "")}

    def first(names: tuple[str, ...]) -> Any:
        value = next((fields[n] for n in names if n in fields), None)
        return value.get("name") if isinstance(value, dict) else value

    message = first(MESSAGE)
    details = [fields[n] for n in DETAILS if isinstance(fields.get(n), str)]
    text = "\n".join(map(str, [message, *details] if message is not None else details))
    try:
        latency = first(LATENCY)
        return build(
            parse_time(first(TIME)),
            first(SERVICE),
            first(LEVEL),
            text or json.dumps(record, default=str),
            default,
            trace=first(TRACE),
            latency=None if latency is None else float(latency),
        )
    except (ValueError, TypeError, OverflowError, OSError):
        return None


def is_service(name: str) -> bool:
    """`ValueError: ...` and `Timeout: ...` start a message, they do not name a service."""
    looks_like_a_word = name[0].isupper() and name[1:].islower()
    return not looks_like_a_word and not name.endswith(("Error", "Exception"))


def from_text(line: str, default: str) -> LogEvent | None:
    found = TIMESTAMP.search(line, 0, 120)
    if not found:
        return None
    try:
        at = parse_time(found[0])
    except ValueError:
        return None
    if re.search(r"(?:^|\s)(?:time|ts|timestamp)=\"?$", line[: found.start()]):
        pairs = {k: v.strip('"').replace('\\"', '"') for k, v in LOGFMT_PAIR.findall(line)}
        return from_record(pairs, default)

    docker = DOCKER_PREFIX.match(line[: found.start()])
    service = docker and docker[1]
    rest = line[found.end() :].lstrip(" ]|:-\t")
    if found[0][0].isalpha():  # syslog puts the host name first
        rest = rest.partition(" ")[2]

    level = None
    header = LEVEL_AFTER_TIME.match(rest)
    if header:
        level = header["boxed"] or header["plain"]
        names = re.findall(r"[A-Za-z][\w./-]*", header["before"])
        service = names[-1].rstrip("-") if names else service
        rest = rest[header.end() :]
    named = SERVICE_BEFORE_MESSAGE.match(rest)
    if named and is_service(name := named["spring"] or named["boxed"] or named["plain"]):
        service = name
        rest = rest[named.end() :]
        if not level and (header := LEVEL_AFTER_TIME.match(rest)) and not header["before"]:
            level = header["boxed"] or header["plain"]
            rest = rest[header.end() :]
    return build(at, service, level, rest, default)


def records(text: str) -> Iterator[Any] | None:
    """The entries of a JSON document or a CSV file, or None if the text is neither."""
    if text[:1] in ("{", "["):
        try:
            document = json.loads(text)
        except ValueError:
            return None  # Probably one JSON object per line.
        if isinstance(document, dict):
            document = next((v for v in document.values() if isinstance(v, list)), [document])
        return iter(document)

    columns = {c.strip(' "').lower() for c in text.partition("\n")[0].split(",")}
    if columns & set(TIME) and columns & set(MESSAGE):
        return csv.DictReader(text.splitlines(keepends=True), skipinitialspace=True)
    return None


def parse_logs(text: str, default_service: str) -> tuple[list[LogEvent], int]:
    """The logs in time order, and how many entries could not be read."""
    text = text.replace("\x00", "").strip("\ufeff\r\n\t ")
    logs: list[LogEvent] = []
    skipped = 0

    entries = records(text)
    if entries is not None:
        for entry in entries:
            log = from_record(entry, default_service)
            if log:
                logs.append(log)
            else:
                skipped += 1
    else:
        for line in filter(str.strip, text.splitlines()):
            log = None
            if line.lstrip().startswith("{"):
                try:
                    log = from_record(json.loads(line), default_service)
                except ValueError:
                    log = None
            log = log or from_text(line, default_service)
            if log:
                logs.append(log)
            elif logs:  # A stack trace continues the line above it.
                logs[-1].message = f"{logs[-1].message}\n{line}"[:8000]
            else:
                skipped += 1

    logs.sort(key=lambda log: log.timestamp)
    for before, log in zip(logs, logs[1:], strict=False):
        # Many files only have whole seconds. Keep the order the lines were written in.
        if log.timestamp <= before.timestamp:
            log.timestamp = before.timestamp + timedelta(microseconds=1)
    return logs, skipped
