import React, { useCallback, useEffect, useMemo, useState } from "react";
import { createRoot } from "react-dom/client";
import "./style.css";

const EMPTY_THRESHOLDS = {
  temperature_min_c: 2,
  temperature_max_c: 8,
  humidity_min_pct: 30,
  humidity_max_pct: 80,
};

async function request(path, options) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(body.detail || `Request failed (${response.status})`);
  }
  return response.json();
}

function formatTime(value) {
  if (!value) return "Waiting for first reading";
  return new Intl.DateTimeFormat("en", {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(value));
}

function MetricCard({ label, value, unit, hint, tone = "neutral" }) {
  return (
    <article className={`metric-card ${tone}`}>
      <div className="metric-label">{label}<span className="metric-dot" /></div>
      <div className="metric-value">{value}<span>{unit}</span></div>
      <p>{hint}</p>
    </article>
  );
}

function TrendChart({ readings, field, label, unit, minimum, maximum, color, decimals = 1 }) {
  const values = readings.map((reading) => reading[field]);
  const low = Math.min(minimum, ...values);
  const high = Math.max(maximum, ...values);
  const padding = Math.max((high - low) * 0.16, 1);
  const min = low - padding;
  const max = high + padding;
  const x = (index) => (readings.length < 2 ? 50 : 50 + index * (700 / (readings.length - 1)));
  const y = (value) => 18 + ((max - value) / (max - min)) * 144;
  const points = readings.map((reading, index) => `${x(index)},${y(reading[field])}`).join(" ");
  const newest = values.at(-1);
  const outOfRange = newest !== undefined && (newest < minimum || newest > maximum);
  return (
    <section className="trend-card">
      <div className="trend-heading">
        <div><p className="eyebrow">{label} TREND</p><h3>Recent readings</h3></div>
        <div className="trend-latest" style={{ color }}>
          {newest === undefined ? "—" : newest.toFixed(decimals)}<span>{unit}</span>
        </div>
      </div>
      {readings.length < 2 ? (
        <div className="chart-empty">Waiting for more readings to draw a trend.</div>
      ) : (
        <div className="chart-wrap">
          <svg viewBox="0 0 760 190" role="img" aria-label={`${label} readings trend with configured limits`}>
            <rect x="50" y={y(maximum)} width="700" height={Math.max(0, y(minimum) - y(maximum))} rx="8" fill={color} opacity=".08" />
            <line x1="50" x2="750" y1={y(maximum)} y2={y(maximum)} stroke={color} strokeDasharray="4 5" opacity=".55" />
            <line x1="50" x2="750" y1={y(minimum)} y2={y(minimum)} stroke={color} strokeDasharray="4 5" opacity=".55" />
            <line x1="50" x2="750" y1="162" y2="162" stroke="#e9eeeb" />
            <polyline points={points} fill="none" stroke={color} strokeWidth="3" strokeLinejoin="round" strokeLinecap="round" />
            {values.map((value, index) => (
              <circle key={`${readings[index].id}-${field}`} cx={x(index)} cy={y(value)} r={index === values.length - 1 ? 5 : 2.3} fill={color} />
            ))}
            <text x="50" y="183" className="axis-label">{formatTime(readings[0].measured_at)}</text>
            <text x="750" y="183" textAnchor="end" className="axis-label">{formatTime(readings.at(-1).measured_at)}</text>
            <text x="750" y={Math.max(14, y(maximum) - 5)} textAnchor="end" className="limit-label">{maximum}{unit} max</text>
            <text x="750" y={Math.min(158, y(minimum) + 13)} textAnchor="end" className="limit-label">{minimum}{unit} min</text>
          </svg>
        </div>
      )}
      <div className={`range-caption ${outOfRange ? "is-alert" : ""}`}>
        <span className="range-marker" /> Configured range: {minimum}–{maximum}{unit}
      </div>
    </section>
  );
}

function App() {
  const [summary, setSummary] = useState(null);
  const [readings, setReadings] = useState([]);
  const [alerts, setAlerts] = useState([]);
  const [thresholds, setThresholds] = useState(EMPTY_THRESHOLDS);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [saving, setSaving] = useState(false);

  const refresh = useCallback(async (includeThresholds = false) => {
    try {
      const requests = [
        request("/api/summary"),
        request("/api/readings?limit=48"),
        request("/api/alerts?limit=20"),
      ];
      if (includeThresholds) requests.push(request("/api/thresholds"));
      const [nextSummary, nextReadings, nextAlerts, nextThresholds] = await Promise.all(requests);
      setSummary(nextSummary);
      setReadings(nextReadings);
      setAlerts(nextAlerts);
      if (includeThresholds) setThresholds(nextThresholds);
      setError("");
    } catch (reason) {
      setError(reason.message || "The monitoring service is unavailable.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refresh(true);
    const timer = window.setInterval(() => refresh(), 5000);
    return () => window.clearInterval(timer);
  }, [refresh]);

  const latest = summary?.latest;
  const activeAlerts = summary?.active_alerts || 0;
  const healthy = latest && activeAlerts === 0;
  const chartReadings = useMemo(() => readings.slice(-36), [readings]);

  function changeThreshold(event) {
    const { name, value } = event.target;
    setThresholds((current) => ({ ...current, [name]: value }));
  }

  async function saveThresholds(event) {
    event.preventDefault();
    setSaving(true);
    setNotice("");
    try {
      const saved = await request("/api/thresholds", {
        method: "PUT",
        body: JSON.stringify({
          temperature_min_c: Number(thresholds.temperature_min_c),
          temperature_max_c: Number(thresholds.temperature_max_c),
          humidity_min_pct: Number(thresholds.humidity_min_pct),
          humidity_max_pct: Number(thresholds.humidity_max_pct),
        }),
      });
      setThresholds(saved);
      setNotice("Thresholds saved. New readings will use these limits.");
      await refresh();
    } catch (reason) {
      setNotice(reason.message || "Could not save thresholds.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <main className="app-shell">
      <header className="topbar">
        <a className="brand" href="/" aria-label="ColdChain Monitor home">
          <span className="brand-mark"><span /><span /><span /></span>
          <span>coldchain<span className="brand-light"> monitor</span></span>
        </a>
        <div className="demo-tag"><span /> LOCAL DEMO <b>·</b> SYNTHETIC DATA</div>
      </header>

      <section className="hero">
        <div className="hero-copy">
          <p className="eyebrow">COLD ROOM OVERVIEW <span className="eyebrow-divider">/</span> DEMO-COLD-ROOM-01</p>
          <h1>Keep a closer eye<br />on the cold.</h1>
          <p className="hero-description">A clear, live view of temperature and humidity—with excursions that are hard to miss.</p>
        </div>
        <div className={`status-card ${activeAlerts ? "status-alert" : ""}`}>
          <div className="status-icon">{activeAlerts ? "!" : latest ? "✓" : "…"}</div>
          <div><p className="eyebrow">CURRENT STATUS</p><h2>{activeAlerts ? "Attention needed" : latest ? "Within configured range" : "Waiting for data"}</h2><p>{activeAlerts ? `${activeAlerts} active excursion${activeAlerts > 1 ? "s" : ""}` : latest ? `Last reading ${formatTime(latest.measured_at)}` : "The simulator is connecting…"}</p></div>
          <span className="status-live"><i /> LIVE</span>
        </div>
      </section>

      {error && <div className="error-banner" role="alert"><strong>Connection issue</strong><span>{error} · Retrying automatically.</span></div>}
      {notice && <div className="notice-banner" role="status">{notice}</div>}

      <section className="metrics-grid" aria-label="Current measurements">
        <MetricCard label="TEMPERATURE" value={latest ? latest.temperature_c.toFixed(1) : "—"} unit="°C" hint={latest ? `Limit ${thresholds.temperature_min_c}–${thresholds.temperature_max_c}°C` : loading ? "Loading latest reading…" : "No readings yet"} tone={latest && (latest.temperature_c < thresholds.temperature_min_c || latest.temperature_c > thresholds.temperature_max_c) ? "alert" : "temperature"} />
        <MetricCard label="HUMIDITY" value={latest ? latest.humidity_pct.toFixed(1) : "—"} unit="%" hint={`Limit ${thresholds.humidity_min_pct}–${thresholds.humidity_max_pct}%`} tone={latest && (latest.humidity_pct < thresholds.humidity_min_pct || latest.humidity_pct > thresholds.humidity_max_pct) ? "alert" : "humidity"} />
        <MetricCard label="READINGS STORED" value={summary?.reading_count ?? "—"} unit="" hint="Saved locally in SQLite" />
        <MetricCard label="ACTIVE ALERTS" value={summary?.active_alerts ?? "—"} unit="" hint={activeAlerts ? "An excursion is in progress" : "No active excursions"} tone={activeAlerts ? "alert" : "healthy"} />
      </section>

      <section className="section-heading">
        <div><p className="eyebrow">SENSOR TELEMETRY</p><h2>Conditions over time</h2></div>
        <div className="updated-label"><span className="pulse-dot" /> Refreshes every 5 seconds</div>
      </section>
      <section className="charts-grid">
        <TrendChart readings={chartReadings} field="temperature_c" label="TEMPERATURE" unit="°C" minimum={Number(thresholds.temperature_min_c)} maximum={Number(thresholds.temperature_max_c)} color="#23856d" />
        <TrendChart readings={chartReadings} field="humidity_pct" label="HUMIDITY" unit="%" minimum={Number(thresholds.humidity_min_pct)} maximum={Number(thresholds.humidity_max_pct)} color="#4774b8" />
      </section>

      <section className="lower-grid">
        <section className="panel alerts-panel">
          <div className="panel-heading"><div><p className="eyebrow">EVENT LOG</p><h2>Alerts & history</h2></div><span className="count-pill">{alerts.length} recent</span></div>
          {alerts.length === 0 ? (
            <div className="empty-state"><span className="empty-check">✓</span><div><strong>All quiet</strong><p>When a reading crosses a limit, it will appear here.</p></div></div>
          ) : (
            <div className="alert-list">
              {alerts.map((alert) => (
                <article className="alert-row" key={alert.id}>
                  <span className={`alert-indicator ${alert.status}`} />
                  <div className="alert-copy"><strong>{alert.message}</strong><p>Opened {formatTime(alert.opened_at)}{alert.resolved_at ? ` · Resolved ${formatTime(alert.resolved_at)}` : ""}</p></div>
                  <span className={`alert-status ${alert.status}`}>{alert.status}</span>
                </article>
              ))}
            </div>
          )}
        </section>

        <section className="panel settings-panel">
          <div className="panel-heading"><div><p className="eyebrow">ROOM CONFIGURATION</p><h2>Alert thresholds</h2></div><span className="settings-symbol">⌘</span></div>
          <p className="panel-description">Choose the acceptable range for this demo room. Limits are applied to each incoming reading.</p>
          <form onSubmit={saveThresholds}>
            <fieldset>
              <legend>Temperature <span>°C</span></legend>
              <label>Minimum<input type="number" step="0.1" required name="temperature_min_c" value={thresholds.temperature_min_c} onChange={changeThreshold} /></label>
              <label>Maximum<input type="number" step="0.1" required name="temperature_max_c" value={thresholds.temperature_max_c} onChange={changeThreshold} /></label>
            </fieldset>
            <fieldset>
              <legend>Humidity <span>%</span></legend>
              <label>Minimum<input type="number" step="0.1" min="0" max="100" required name="humidity_min_pct" value={thresholds.humidity_min_pct} onChange={changeThreshold} /></label>
              <label>Maximum<input type="number" step="0.1" min="0" max="100" required name="humidity_max_pct" value={thresholds.humidity_max_pct} onChange={changeThreshold} /></label>
            </fieldset>
            <button className="save-button" type="submit" disabled={saving}>{saving ? "Saving…" : "Save thresholds"}<span>→</span></button>
          </form>
        </section>
      </section>

      <footer className="footer">
        <span>ColdChain Monitor <b>·</b> Local prototype</span>
        <span>Synthetic sensor readings <b>·</b> Not for food-safety decisions</span>
      </footer>
    </main>
  );
}

createRoot(document.getElementById("root")).render(<App />);
