from datetime import UTC, datetime

import pytest

from incident_investigator.parsing import parse_logs
from incident_investigator.schemas import Level

T = datetime(2026, 12, 4, 10, 0, 0, tzinfo=UTC)


def only(text):
    logs, skipped = parse_logs(text, "app")
    assert (len(logs), skipped) == (1, 0)
    return logs[0]


@pytest.mark.parametrize(
    "line",
    [
        "2026-12-04 10:00:00 ERROR [payments] card declined",
        "2026-12-04T10:00:00Z ERROR payments: card declined",
        "2026-12-04 10:00:00,000 payments ERROR card declined",
        "[2026-12-04 10:00:00] payments - ERROR - card declined",
        "2026-12-04T12:00:00+02:00 [payments] [ERROR] card declined",
        '{"timestamp": "2026-12-04T10:00:00Z", "service": "payments",'
        ' "level": "error", "message": "card declined"}',
        '{"ts": 1796378400, "app": "payments", "severity": "ERR", "msg": "card declined"}',
        '{"@timestamp": 1796378400000, "service.name": "payments",'
        ' "levelname": "ERROR", "message": "card declined"}',
        '{"logs": [{"timestamp": "2026-12-04T10:00:00Z", "service": "payments",'
        ' "level": "ERROR", "message": "card declined"}]}',
        "timestamp,service,level,message\n2026-12-04T10:00:00Z,payments,ERROR,card declined",
    ],
)
def test_common_formats_give_the_same_log(line):
    log = only(line)
    assert log.timestamp == T
    assert (log.service, log.level, log.message) == ("payments", Level.ERROR, "card declined")


def test_a_json_array_is_accepted():
    logs, _ = parse_logs('[{"time": "2026-12-04T10:00:00Z", "message": "a"}]', "app")
    assert [(x.service, x.message) for x in logs] == [("app", "a")]


def test_stack_traces_stay_with_their_log_line():
    log = only("2026-12-04 10:00:00 ERROR boom\nTraceback:\n  File x.py\nKeyError: 1")
    assert log.message == "boom\nTraceback:\n  File x.py\nKeyError: 1"


def test_trace_and_latency_are_found_in_the_text():
    log = only("2026-12-04 10:00:00 INFO api: done trace_id=abc123 duration=35ms")
    assert (log.trace_id, log.latency_ms, log.message) == ("abc123", 35, "done")


def test_level_is_guessed_from_the_message_when_missing():
    assert only("2026-12-04 10:00:00 Unhandled exception in worker").level == Level.ERROR
    assert only("2026-12-04 10:00:00 worker started").level == Level.INFO


def test_lines_without_a_time_are_counted_as_skipped():
    logs, skipped = parse_logs("hello\nworld\n\n", "app")
    assert (logs, skipped) == ([], 2)


def test_logs_come_out_in_time_order():
    logs, _ = parse_logs("2026-12-04 10:00:05 b\n2026-12-04 10:00:00 a", "app")
    assert [x.message for x in logs] == ["a", "b"]


@pytest.mark.parametrize(
    ("line", "service", "level", "message"),
    [
        (
            '10.0.0.1 - - [04/Dec/2026:10:00:00 +0000] "GET /pay HTTP/1.1" 502 157',
            "app",
            Level.ERROR,
            '"GET /pay HTTP/1.1" 502 157',
        ),
        (
            "2026/12/04 10:00:00 [error] 31#31: *1 connect() failed",
            "app",
            Level.ERROR,
            "31#31: *1 connect() failed",
        ),
        (
            "2026-12-04T10:00:00.000Z  WARN 1 --- [shop] [main] c.e.PayClient  : slow answer",
            "c.e.PayClient",
            Level.WARNING,
            "slow answer",
        ),
        (
            "2026-12-04 10:00:00,000 [main] ERROR com.shop.Pay - card declined",
            "com.shop.Pay",
            Level.ERROR,
            "card declined",
        ),
        (
            "web-1  | 2026-12-04T10:00:00Z ERROR ValueError: bad card",
            "web-1",
            Level.ERROR,
            "ValueError: bad card",
        ),
        (
            'time=2026-12-04T10:00:00Z level=error service=pay msg="card declined"',
            "pay",
            Level.ERROR,
            "card declined",
        ),
        (
            '{"level": 50, "time": 1796378400000, "name": "pay", "msg": "card declined"}',
            "pay",
            Level.ERROR,
            "card declined",
        ),
    ],
    ids=["access log", "nginx", "spring", "log4j", "docker", "logfmt", "pino"],
)
def test_formats_of_well_known_tools(line, service, level, message):
    log = only(line)
    assert (log.timestamp, log.service, log.level, log.message) == (T, service, level, message)


def test_syslog_lines_get_the_current_year():
    log = only("Jan  4 10:00:00 host1 sshd[812]: error: no route")
    assert (log.timestamp.year, log.service) == (datetime.now(UTC).year, "sshd")
    assert log.message == "error: no route"


def test_lines_within_the_same_second_keep_their_order():
    logs, _ = parse_logs("2026-12-04 10:00:00 b\n2026-12-04 10:00:00 a", "app")
    assert [x.message for x in sorted(logs, key=lambda x: x.timestamp)] == ["b", "a"]
    assert logs[0].timestamp < logs[1].timestamp
