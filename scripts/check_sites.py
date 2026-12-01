#!/usr/bin/env python3
"""Check every site in config/sites.yml and update the status page data.

State lives in docs/data/ (committed by the workflow), so the "database" is git:
  history.json    raw check results per site (bounded)
  incidents.json  open/closed outages, derived from up/down transitions
  summary.json    everything the web page needs, pre-computed
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config" / "sites.yml"
DATA = ROOT / "docs" / "data"
MAX_POINTS = 4500  # ~31 days at one check per 10 minutes
MAX_INCIDENTS = 100
USER_AGENT = "uptime-status-page/1.0 (+https://github.com/dhramns/uptime-status-page)"

Opener = Callable[..., Any]


@dataclass(frozen=True)
class Site:
    name: str
    url: str
    expect_status: int = 200
    keyword: str | None = None
    timeout: float = 10.0


def load_sites(path: Path = CONFIG) -> list[Site]:
    import yaml  # only needed when reading the real config

    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    sites = [Site(**entry) for entry in raw.get("sites", [])]
    names = [s.name for s in sites]
    if len(names) != len(set(names)):
        raise ValueError("site names must be unique")
    return sites


def check_site(
    site: Site, opener: Opener = urllib.request.urlopen, clock: Callable[[], float] = time.perf_counter
) -> dict:
    request = urllib.request.Request(site.url, headers={"User-Agent": USER_AGENT})
    started = clock()
    status: int | None = None
    body = ""
    error: str | None = None
    try:
        with opener(request, timeout=site.timeout) as response:
            status = response.status
            if site.keyword:
                body = response.read(500_000).decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        status = exc.code
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        error = str(getattr(exc, "reason", exc))
    elapsed_ms = round((clock() - started) * 1000)

    ok = status == site.expect_status and (not site.keyword or site.keyword in body)
    if not ok and error is None:
        error = f"HTTP {status}" if status != site.expect_status else f"keyword '{site.keyword}' not found"
    return {"ok": ok, "status": status, "ms": elapsed_ms if status is not None else None, "error": error}


def record(history: dict, name: str, result: dict, ts: int, max_points: int = MAX_POINTS) -> None:
    points = history.setdefault(name, [])
    points.append({"t": ts, "ok": result["ok"], "ms": result["ms"], "s": result["status"]})
    del points[:-max_points]


def update_incidents(incidents: list, name: str, result: dict, ts: int) -> None:
    open_incident = next((i for i in incidents if i["site"] == name and i["resolved"] is None), None)
    if not result["ok"] and open_incident is None:
        incidents.append({"site": name, "started": ts, "resolved": None, "reason": result["error"]})
    elif result["ok"] and open_incident is not None:
        open_incident["resolved"] = ts
    del incidents[:-MAX_INCIDENTS]


def uptime(points: list[dict], since: int) -> float | None:
    window = [p for p in points if p["t"] >= since]
    if not window:
        return None
    return round(100 * sum(p["ok"] for p in window) / len(window), 2)


def daily_uptime(points: list[dict], now: datetime, days: int = 30) -> list[dict]:
    out = []
    today = now.date()
    for offset in range(days - 1, -1, -1):
        day = today - timedelta(days=offset)
        start = int(datetime(day.year, day.month, day.day, tzinfo=UTC).timestamp())
        end = start + 86400
        window = [p for p in points if start <= p["t"] < end]
        value = round(100 * sum(p["ok"] for p in window) / len(window), 2) if window else None
        out.append({"date": day.isoformat(), "uptime": value})
    return out


def summarise(sites: list[Site], history: dict, incidents: list, now: datetime) -> dict:
    ts = int(now.timestamp())
    cards = []
    for site in sites:
        points = history.get(site.name, [])
        last = points[-1] if points else None
        recent = [p["ms"] for p in points[-48:] if p["ms"] is not None]
        cards.append(
            {
                "name": site.name,
                "url": site.url,
                "up": bool(last and last["ok"]),
                "last_checked": last["t"] if last else None,
                "latency_ms": last["ms"] if last else None,
                "avg_latency_ms": round(sum(recent) / len(recent)) if recent else None,
                "uptime_24h": uptime(points, ts - 86400),
                "uptime_7d": uptime(points, ts - 7 * 86400),
                "uptime_30d": uptime(points, ts - 30 * 86400),
                "days": daily_uptime(points, now),
                "recent_ms": recent,
            }
        )

    down = sum(1 for c in cards if c["last_checked"] is not None and not c["up"])
    if down == 0:
        overall = "operational"
    elif down * 2 >= len(cards):
        overall = "major_outage"
    else:
        overall = "partial_outage"

    return {
        "generated": ts,
        "overall": overall,
        "sites": cards,
        "incidents": sorted(incidents, key=lambda i: i["started"], reverse=True)[:20],
    }


def _load(path: Path, default: Any) -> Any:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def _save(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, separators=(",", ":")) + "\n", encoding="utf-8")


def main() -> int:
    sites = load_sites()
    DATA.mkdir(parents=True, exist_ok=True)
    history = _load(DATA / "history.json", {})
    incidents = _load(DATA / "incidents.json", [])

    # Drop data for sites removed from the config.
    history = {name: pts for name, pts in history.items() if name in {s.name for s in sites}}

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(check_site, sites))

    now = datetime.now(UTC)
    ts = int(now.timestamp())
    for site, result in zip(sites, results, strict=True):
        record(history, site.name, result, ts)
        update_incidents(incidents, site.name, result, ts)
        state = "UP  " if result["ok"] else "DOWN"
        print(f"{state} {site.name:<28} {result['ms'] or '-':>6} ms  {result['error'] or ''}")

    _save(DATA / "history.json", history)
    _save(DATA / "incidents.json", incidents)
    _save(DATA / "summary.json", summarise(sites, history, incidents, now))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
