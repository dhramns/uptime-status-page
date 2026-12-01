from __future__ import annotations

import io
import sys
import urllib.error
from datetime import UTC, datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_sites as cs  # noqa: E402

NOW = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)
TS = int(NOW.timestamp())


class FakeResponse:
    def __init__(self, status: int, body: str = "") -> None:
        self.status = status
        self._body = io.BytesIO(body.encode())

    def read(self, n: int = -1) -> bytes:
        return self._body.read(n)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def opener_returning(status=200, body="", raises=None):
    def opener(_request, timeout):
        if raises:
            raise raises
        return FakeResponse(status, body)

    return opener


def ticking_clock(step=0.123):
    t = [0.0]

    def clock():
        t[0] += step
        return t[0]

    return clock


def test_up_site():
    result = cs.check_site(cs.Site("a", "https://a"), opener_returning(200), ticking_clock())

    assert result == {"ok": True, "status": 200, "ms": 123, "error": None}


def test_wrong_status_is_down():
    err = urllib.error.HTTPError("https://a", 503, "Service Unavailable", {}, None)

    result = cs.check_site(cs.Site("a", "https://a"), opener_returning(raises=err), ticking_clock())

    assert result["ok"] is False
    assert result["status"] == 503
    assert result["error"] == "HTTP 503"


def test_expected_non_200_counts_as_up():
    err = urllib.error.HTTPError("https://a", 401, "Unauthorized", {}, None)

    assert cs.check_site(cs.Site("a", "https://a", expect_status=401), opener_returning(raises=err))["ok"]


def test_missing_keyword_is_down():
    result = cs.check_site(cs.Site("a", "https://a", keyword="Welcome"), opener_returning(200, "Maintenance"))

    assert result["ok"] is False
    assert "keyword" in result["error"]


def test_network_error_is_down_without_latency():
    result = cs.check_site(cs.Site("a", "https://a"), opener_returning(raises=urllib.error.URLError("timed out")))

    assert result == {"ok": False, "status": None, "ms": None, "error": "timed out"}


def test_history_is_bounded():
    history: dict = {}
    for i in range(10):
        cs.record(history, "a", {"ok": True, "ms": i, "status": 200}, TS + i, max_points=3)

    assert [p["ms"] for p in history["a"]] == [7, 8, 9]


def test_incident_opens_once_and_resolves():
    incidents: list = []
    down = {"ok": False, "error": "HTTP 500"}
    up = {"ok": True, "error": None}

    cs.update_incidents(incidents, "a", down, 100)
    cs.update_incidents(incidents, "a", down, 200)
    assert len(incidents) == 1 and incidents[0]["resolved"] is None

    cs.update_incidents(incidents, "a", up, 300)
    assert incidents[0]["resolved"] == 300

    cs.update_incidents(incidents, "a", down, 400)
    assert len(incidents) == 2


def test_uptime_window():
    points = [{"t": TS - 100, "ok": True}, {"t": TS - 50, "ok": False}, {"t": TS - 10_000_000, "ok": False}]

    assert cs.uptime(points, TS - 1000) == 50.0
    assert cs.uptime([], TS) is None


def test_daily_uptime_has_one_entry_per_day_with_gaps_as_none():
    points = [{"t": TS, "ok": True}, {"t": TS - 60, "ok": False}]

    days = cs.daily_uptime(points, NOW, days=3)

    assert [d["date"] for d in days] == ["2026-11-28", "2026-11-29", "2026-11-30"]
    assert days[-1]["uptime"] == 50.0
    assert days[0]["uptime"] is None


@pytest.mark.parametrize(
    ("states", "expected"),
    [
        ([True, True, True, True], "operational"),
        ([True, True, True, False], "partial_outage"),
        ([False, False, True, True], "major_outage"),
    ],
)
def test_overall_status(states, expected):
    sites = [cs.Site(f"s{i}", f"https://s{i}") for i in range(len(states))]
    history = {f"s{i}": [{"t": TS, "ok": ok, "ms": 100, "s": 200}] for i, ok in enumerate(states)}

    assert cs.summarise(sites, history, [], NOW)["overall"] == expected


def test_summary_card_fields():
    site = cs.Site("a", "https://a")
    history = {"a": [{"t": TS - 600, "ok": True, "ms": 100, "s": 200}, {"t": TS, "ok": True, "ms": 300, "s": 200}]}

    card = cs.summarise([site], history, [], NOW)["sites"][0]

    assert card["up"] is True
    assert card["avg_latency_ms"] == 200
    assert card["uptime_24h"] == 100.0
    assert len(card["days"]) == 30


def test_config_file_is_valid():
    sites = cs.load_sites()

    assert len(sites) >= 1
    assert all(s.url.startswith("https://") for s in sites)
