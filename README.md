# Serverless Uptime Status Page

[![uptime](https://github.com/dhramns/uptime-status-page/actions/workflows/uptime.yml/badge.svg)](https://github.com/dhramns/uptime-status-page/actions/workflows/uptime.yml)
[![ci](https://github.com/dhramns/uptime-status-page/actions/workflows/ci.yml/badge.svg)](https://github.com/dhramns/uptime-status-page/actions/workflows/ci.yml)

**Live page:** https://dhramns.github.io/uptime-status-page/

A status page with **no servers, no database and no cost**:

- **GitHub Actions** checks each site every 10 minutes
- **Git** is the database. Results are committed to `docs/data/`
- **GitHub Pages** serves a static page that reads the JSON

![Status page preview](assets/preview.png)
<sub>Preview rendered with simulated data. The live page shows real checks.</sub>

## Features

- 30-day uptime bars per service (green ≥ 99.5%, amber ≥ 95%, red below that), with a per-day tooltip
- 24h, 7d and 30d uptime, current and average latency, and a sparkline of the last 48 checks
- **Incidents detected automatically** from up/down transitions, with duration once resolved
- An overall banner: operational, partial outage, or major outage (half or more of the services down)
- Status code **and** keyword checks, so a "200 OK" maintenance page still counts as down
- Dark mode, accessible markup, and zero JavaScript dependencies

## Set it up (5 minutes)

1. Push this repo to GitHub.
2. **Settings → Pages:** deploy from branch `main`, folder `/docs`.
3. **Actions → uptime → Run workflow** to collect the first data point.
4. Edit [`config/sites.yml`](config/sites.yml) to monitor your own services.

## How it works

```mermaid
sequenceDiagram
  participant Cron as GitHub Actions (every 10 min)
  participant Sites as Monitored sites
  participant Repo as docs/data/*.json
  participant Page as GitHub Pages
  Cron->>Sites: GET (parallel, with timeout)
  Cron->>Repo: append history, open/close incidents, recompute summary
  Cron->>Repo: git commit + push
  Page->>Repo: fetch summary.json (every 60s in the browser)
```

`scripts/check_sites.py` uses only the standard library plus PyYAML. History is capped at about 31 days per site, so the repo stays small. The logic (bounded history, incident open/close, uptime windows, daily bars, overall state) is covered by 14 unit tests with a fake HTTP opener.

## Notes

- GitHub's scheduled runs can be delayed by a few minutes at busy times. That's fine for a status page.
- Scheduled workflows pause after 60 days without repo activity. The data commits count as activity, so this one keeps itself alive.
