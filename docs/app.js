'use strict';

const BANNER_TEXT = {
  operational: 'All systems operational',
  partial_outage: 'Partial outage',
  major_outage: 'Major outage',
};

const el = (tag, attrs = {}, ...children) => {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key === 'class') node.className = value;
    else node.setAttribute(key, value);
  }
  for (const child of children) {
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
};

const fmtPct = (v) => (v === null || v === undefined ? '–' : `${v.toFixed(v === 100 ? 0 : 2)}%`);
const fmtMs = (v) => (v === null || v === undefined ? '–' : `${v} ms`);

function timeAgo(ts) {
  const seconds = Math.max(0, Math.round(Date.now() / 1000 - ts));
  if (seconds < 90) return 'just now';
  const minutes = Math.round(seconds / 60);
  if (minutes < 90) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 36) return `${hours} h ago`;
  return `${Math.round(hours / 24)} days ago`;
}

function duration(start, end) {
  const minutes = Math.max(1, Math.round((end - start) / 60));
  return minutes < 120 ? `${minutes} min` : `${(minutes / 60).toFixed(1)} h`;
}

function barClass(uptime) {
  if (uptime === null) return 'bar';
  if (uptime >= 99.5) return 'bar up';
  if (uptime >= 95) return 'bar warn';
  return 'bar down';
}

function sparkline(values) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('class', 'spark');
  svg.setAttribute('viewBox', '0 0 100 30');
  svg.setAttribute('preserveAspectRatio', 'none');
  svg.setAttribute('role', 'img');
  svg.setAttribute('aria-label', 'Response time, last 48 checks');
  if (values.length < 2) return svg;

  const max = Math.max(...values);
  const min = Math.min(...values);
  const span = max - min || 1;
  const points = values
    .map((v, i) => `${((i / (values.length - 1)) * 100).toFixed(2)},${(28 - ((v - min) / span) * 26).toFixed(2)}`)
    .join(' ');
  const line = document.createElementNS('http://www.w3.org/2000/svg', 'polyline');
  line.setAttribute('points', points);
  line.setAttribute('vector-effect', 'non-scaling-stroke');
  svg.append(line);
  return svg;
}

function renderSite(site) {
  const state = site.last_checked === null ? '' : site.up ? 'up' : 'down';
  const bars = el('div', { class: 'bars', role: 'img', 'aria-label': '30 day uptime history' });
  for (const day of site.days) {
    bars.append(el('div', { class: barClass(day.uptime), title: `${day.date}: ${day.uptime === null ? 'no data' : fmtPct(day.uptime)}` }));
  }

  return el(
    'article',
    { class: 'card' },
    el(
      'div',
      { class: 'card-head' },
      el('span', { class: `dot ${state}`, 'aria-hidden': 'true' }),
      el('h3', {}, el('a', { href: site.url, rel: 'noopener' }, site.name)),
      el('span', { class: 'muted' }, state === 'up' ? 'Operational' : state === 'down' ? 'Down' : 'No data'),
    ),
    bars,
    el('div', { class: 'bars-legend' }, el('span', {}, '30 days ago'), el('span', {}, 'Today')),
    sparkline(site.recent_ms || []),
    el(
      'div',
      { class: 'stats' },
      el('span', {}, '24h ', el('b', {}, fmtPct(site.uptime_24h))),
      el('span', {}, '7d ', el('b', {}, fmtPct(site.uptime_7d))),
      el('span', {}, '30d ', el('b', {}, fmtPct(site.uptime_30d))),
      el('span', {}, 'latency ', el('b', {}, fmtMs(site.latency_ms))),
      el('span', {}, 'avg ', el('b', {}, fmtMs(site.avg_latency_ms))),
    ),
  );
}

function renderIncidents(incidents, list) {
  list.replaceChildren();
  if (!incidents.length) {
    list.append(el('li', { class: 'resolved' }, 'No incidents recorded. 🎉'));
    return;
  }
  for (const inc of incidents) {
    const started = new Date(inc.started * 1000).toLocaleString();
    const status = inc.resolved ? `resolved after ${duration(inc.started, inc.resolved)}` : 'ongoing';
    list.append(
      el(
        'li',
        { class: inc.resolved ? 'resolved' : '' },
        el('b', {}, inc.site),
        ` · ${started} · ${status}`,
        inc.reason ? el('div', { class: 'muted' }, inc.reason) : '',
      ),
    );
  }
}

async function load() {
  const banner = document.getElementById('banner');
  try {
    const res = await fetch(`data/summary.json?ts=${Date.now()}`, { cache: 'no-store' });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();

    banner.className = `banner ${data.overall}`;
    banner.textContent = BANNER_TEXT[data.overall] || data.overall;
    document.getElementById('updated').textContent = `updated ${timeAgo(data.generated)}`;
    document.getElementById('sites').replaceChildren(...data.sites.map(renderSite));
    renderIncidents(data.incidents || [], document.getElementById('incidents'));
  } catch (err) {
    banner.className = 'banner';
    banner.textContent = 'No status data yet. The first check runs within 10 minutes.';
    document.getElementById('updated').textContent = 'waiting for first run';
    console.warn('Could not load status data', err);
  }
}

load();
setInterval(load, 60_000);
