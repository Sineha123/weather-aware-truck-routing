import { useEffect, useMemo, useRef, useState } from "react";
import MapView, { RISK_COLORS } from "./components/MapView.jsx";
import { fetchHeatmap, planTrip } from "./api/client.js";

function defaultDeparture() {
  const date = new Date(Date.now() + 24 * 60 * 60 * 1000);
  date.setHours(8, 0, 0, 0);
  const pad = (n) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

function formatDuration(minutes) {
  const hours = Math.floor(minutes / 60);
  const mins = minutes % 60;
  return hours ? `${hours}h ${mins}m` : `${mins}m`;
}

function formatDateTime(iso) {
  return new Date(iso).toLocaleString([], {
    weekday: "short",
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}


const ICON_PATHS = {
  route: "M4 19c6 0 4-6 8-6s2-6 8-6M4 19a2 2 0 1 0 0-4 2 2 0 0 0 0 4Zm16-8a2 2 0 1 0 0-4 2 2 0 0 0 0 4Z",
  pin: "M12 21s-7-5.5-7-11a7 7 0 0 1 14 0c0 5.5-7 11-7 11Zm0-8.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5Z",
  flag: "M5 21V4m0 1h11l-2.5 3.5L16 12H5",
  clock: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18Zm0-13v5l3.5 2",
  weight: "M7 8a5 5 0 0 1 10 0M5 8h14l1.5 12a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2L5 8Z",
  shield: "M12 3l7 3v6c0 4.5-3 7.5-7 9-4-1.5-7-4.5-7-9V6l7-3Zm-3 9 2 2 4-4",
  wind: "M3 8h10a3 3 0 1 0-3-3M3 12h14a3 3 0 1 1-3 3M3 16h7",
  rain: "M7 15a5 5 0 1 1 1.5-9.8A6 6 0 0 1 20 8a4 4 0 0 1-1 7.9M8 18l-1 3m5-3-1 3m5-3-1 3",
  snow: "M12 3v18M5 7l14 10M19 7L5 17M12 3l-2 2m2-2 2 2M12 21l-2-2m2 2 2-2",
  temp: "M10 4a2 2 0 0 1 4 0v9.3a4.5 4.5 0 1 1-4 0V4Zm2 13a1.8 1.8 0 1 0 0-3.6A1.8 1.8 0 0 0 12 17Z",
  swap: "M7 4v13m0 0-3.5-3.5M7 17l3.5-3.5M17 20V7m0 0 3.5 3.5M17 7l-3.5 3.5",
  gauge: "M4 15a8 8 0 1 1 16 0M12 15l4.5-5M4 19h16",
  copy: "M9 9h10v11H9zM5 15V4h10",
  download: "M12 4v11m0 0 4-4m-4 4-4-4M5 20h14",
  print: "M7 8V4h10v4M7 16H4V8h16v8h-3M7 13h10v7H7z",
  spark: "M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8L12 3Z",
  layers: "M12 3 3 8l9 5 9-5-9-5ZM3 13l9 5 9-5",
  calendar: "M5 6h14v14H5zM5 10h14M9 3v4m6-4v4",
  check: "m5 12.5 4.5 4.5L19 7.5",
};
function Icon({ name, className = "icon" }) {
  return (
    <svg className={className} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={ICON_PATHS[name]} />
    </svg>
  );
}
function StatTile({ icon, value, label }) {
  return (<div className="stat-tile"><Icon name={icon} /><b>{value}</b><small>{label}</small></div>);
}

const RISK_SEGMENTS = [
  ["Low", "low_mi"],
  ["Moderate", "moderate_mi"],
  ["High", "high_mi"],
  ["Severe", "severe_mi"],
  ["No Travel", "no_travel_mi"],
  ["Unknown", "unknown_mi"],
];

const highOrWorse = (s) => Math.round(((s.high_mi||0)+(s.severe_mi||0)+(s.no_travel_mi||0))*10)/10;

function RiskBar({ summary, distance }) {
  const total = Math.max(distance || 0, 1);
  return (
    <div className="risk-bar" role="img" aria-label="Share of route miles by risk level">
      {RISK_SEGMENTS.map(([level, key]) => {
        const miles = summary[key] || 0;
        if (!miles) return null;
        return (
          <span
            key={level}
            title={`${level}: ${miles} mi`}
            style={{ width: `${Math.max((miles / total) * 100, 1.5)}%`, background: RISK_COLORS[level] }}
          />
        );
      })}
    </div>
  );
}


function toLocalInput(iso){const d=new Date(iso);const pad=n=>String(n).padStart(2,"0");return `${d.getFullYear()}-${pad(d.getMonth()+1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;}
function offsetLabel(h){return h===0?"Planned time":h>0?`+${h}h later`:`${Math.abs(h)}h earlier`;}

function DepartureOptimizer({windows,onPick}){
  if(!windows?.length) return null;
  const best=windows.find(w=>w.is_best);
  return (<section className="glass-card optimizer" aria-label="Departure time optimizer">
    <h2>Departure optimizer</h2>
    <p className="hint">{best&&!best.is_current?`Leaving ${offsetLabel(best.offset_hours).toLowerCase()} looks safest (${best.avg_risk_label} average risk). Tap a window to re-plan at that time.`:"Your planned departure is already the safest window we checked."}</p>
    <div className="window-grid">{windows.map(w=>(
      <button key={w.offset_hours} type="button" style={{animationDelay:`${windows.indexOf(w)*60}ms`}} className={`window ${w.is_best?"best":""} ${w.is_current?"current":""}`} onClick={()=>onPick(w)}>
        <span className="window-offset">{offsetLabel(w.offset_hours)}</span>
        <span className="window-time">{formatDateTime(w.departure_at)}</span>
        <span className="window-bar"><i style={{width:`${Math.min(100,((w.avg_risk||1)/5)*100)}%`,background:RISK_COLORS[w.avg_risk_label]||"#94a3b8"}}/></span>
        <span>{w.avg_risk_label} risk{w.high_plus_mi?` · ${w.high_plus_mi} mi High or worse`:" · 0 mi High or worse"}</span>
        {w.is_best&&<strong>Safest window</strong>}{w.is_current&&<em>Current plan</em>}
      </button>))}</div>
  </section>);
}

function RiskTimeline({route,onSelect,selected}){
  if(!route) return null;
  return (<section className="glass-card timeline" aria-label="Risk timeline">
    <h2>Risk timeline — {route.label}</h2>
    <p className="hint">Each bar is a weather checkpoint. Tap one for full conditions.</p>
    <div className="timeline-bars">{route.checkpoints.map(cp=>(
      <button key={cp.mile} type="button" title={`Mile ${cp.mile}: ${cp.risk}`} aria-label={`Mile ${cp.mile}, ${cp.risk}`}
        className={selected?.mile===cp.mile?"active":""} onClick={()=>onSelect(cp)}>
        <i style={{height:`${18+((cp.score||1)*14)}px`,background:RISK_COLORS[cp.risk]||RISK_COLORS.Unknown,animationDelay:`${route.checkpoints.indexOf(cp)*35}ms`}}/>
        <span>{cp.mile}</span>
      </button>))}</div>
    <div className="timeline-scale"><span>Mile 0</span><span>{route.distance_mi} mi</span></div>
  </section>);
}

function CheckpointPanel({cp}){
  if(!cp) return null;
  const rows=[["ETA",formatDateTime(cp.eta),"clock",null],["Wind",cp.wind_mph==null?"—":`${cp.wind_mph} mph`,"wind",cp.wind_mph==null?null:Math.min(100,(cp.wind_mph/55)*100)],["Rain",cp.rain_in_hr==null?"—":`${cp.rain_in_hr} in/hr`,"rain",cp.rain_in_hr==null?null:Math.min(100,(cp.rain_in_hr/1)*100)],["Snow",cp.snow_in_hr==null?"—":`${cp.snow_in_hr} in/hr`,"snow",cp.snow_in_hr==null?null:Math.min(100,(cp.snow_in_hr/3)*100)],["Temperature",cp.temp_f==null?"—":`${Math.round(cp.temp_f)}°F`,"temp",null]];
  return (<section className="glass-card checkpoint-panel" aria-live="polite">
    <div className="card-head"><h2>Checkpoint · Mile {cp.mile}</h2><span className="chip" style={{background:RISK_COLORS[cp.risk]||"#94a3b8",color:"#111"}}>{cp.risk}</span></div>
    <p>{cp.reason}</p>
    <dl>{rows.map(([k,v,icon,meter])=><div key={k}><dt><Icon name={icon} className="icon sm" />{k}</dt><dd>{v}</dd>{meter!=null&&<div className="meter"><i style={{width:`${meter}%`}}/></div>}</div>)}</dl>
  </section>);
}

export default function App() {
  const [origin, setOrigin] = useState("");
  const [destination, setDestination] = useState("");
  const [departure, setDeparture] = useState(defaultDeparture());
  const [load, setLoad] = useState("35000");
  const [trip, setTrip] = useState(null);
  const [heatmap, setHeatmap] = useState(null);
  const [hour, setHour] = useState(0);
  const [showHeat, setShowHeat] = useState(true);
  const [selectedRouteId, setSelectedRouteId] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [recent, setRecent] = useState(() => { try { return JSON.parse(localStorage.getItem("wtr-recent") || "[]"); } catch { return []; } });
  const [selectedCheckpoint, setSelectedCheckpoint] = useState(null);
  const [copied, setCopied] = useState(false);

  const resultsRef = useRef(null);
  /* Results render below the form inside the scrolling panel; bring the
     verdict into view so the panel never looks blank after planning. */
  useEffect(() => {
    if (trip) resultsRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [trip]);

  const heatPoints = useMemo(() => {
    if (!heatmap) return [];
    const entry = heatmap.hours.find((h) => h.hour_offset === hour);
    return entry ? entry.points : [];
  }, [heatmap, hour]);

  async function handlePlan(event, preset) {
    event?.preventDefault();
    const payload = preset || {
      origin,
      destination,
      departure_at: new Date(departure).toISOString(),
      load_lb: Number(load),
    };
    setLoading(true);
    setError("");
    setHeatmap(null);
    setHour(0);
    try {
      const result = await planTrip(payload);
      setTrip(result);
      setSelectedCheckpoint(null);
      setCopied(false);
      setRecent((prev) => {
        const entry = { origin: payload.origin, destination: payload.destination, load_lb: payload.load_lb };
        const next = [entry, ...prev.filter((r) => r.origin !== entry.origin || r.destination !== entry.destination)].slice(0, 5);
        try { localStorage.setItem("wtr-recent", JSON.stringify(next)); } catch {}
        return next;
      });
      setSelectedRouteId(result.recommended_route_id);
      fetchHeatmap(result.trip_id)
        .then(setHeatmap)
        .catch(() => setHeatmap(null));
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  function tryExample() {
    setOrigin("Denver, CO");
    setDestination("Salt Lake City, UT");
    handlePlan(null, {
      origin: "Denver, CO",
      destination: "Salt Lake City, UT",
      departure_at: new Date(departure).toISOString(),
      load_lb: Number(load) || 35000,
    });
  }

  const recommendedRoute = trip?.routes.find((r) => r.id === trip.recommended_route_id);
  const fastestRoute = trip?.routes.reduce(
    (best, r) => (!best || r.duration_min < best.duration_min ? r : best),
    null
  );

  const selectedRoute = trip?.routes.find((r) => r.id === selectedRouteId) || recommendedRoute;

  function pickWindow(w) {
    setDeparture(toLocalInput(w.departure_at));
    handlePlan(null, { origin, destination, departure_at: w.departure_at, load_lb: Number(load) || 0 });
  }

  function summaryText() {
    if (!trip || !recommendedRoute) return "";
    const lines = [
      "Weather-Aware Truck Routing — trip summary",
      `${trip.origin.label} -> ${trip.destination.label}`,
      `Departure: ${formatDateTime(trip.departure_at)} · Load: ${Number(trip.load_lb).toLocaleString()} lb`,
      `Safest choice: ${recommendedRoute.label} — ${recommendedRoute.distance_mi} mi, ${formatDuration(recommendedRoute.duration_min)}, arrives ${formatDateTime(recommendedRoute.arrival_at)}, average risk ${recommendedRoute.summary.avg_risk_label || "Unknown"}`,
      "",
      ...trip.routes.map((r) => `${r.label}: ${r.distance_mi} mi · ${formatDuration(r.duration_min)} · avg risk ${r.summary.avg_risk_label || "Unknown"} · Moderate ${r.summary.moderate_mi || 0} mi · High or worse ${highOrWorse(r.summary)} mi`),
    ];
    const best = trip.departure_windows?.find((w) => w.is_best);
    if (best) lines.push("", `Safest departure window checked: ${offsetLabel(best.offset_hours)} (${formatDateTime(best.departure_at)}), ${best.avg_risk_label} average risk.`);
    if (trip.warnings?.length) lines.push("", ...trip.warnings.map((w) => `Note: ${w}`));
    return lines.join("\n");
  }

  async function copySummary() {
    try { await navigator.clipboard.writeText(summaryText()); setCopied(true); } catch { setCopied(false); }
  }
  function downloadSummary() {
    const blob = new Blob([summaryText()], { type: "text/plain" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url; a.download = "trip-summary.txt"; a.click();
    URL.revokeObjectURL(url);
  }

  const sliderLabel = heatmap
    ? `+${hour}h · ${formatDateTime(heatmap.hours[hour].at)}`
    : `+${hour}h`;

  return (
    <div className="layout">
      <header className="header">
        <div className="hero-row">
          <div className="brand-mark"><Icon name="route" /></div>
          <div>
            <h1>Weather-Aware Truck Routing</h1>
            <p>Choose the safest route by weather risk, load weight and travel time.</p>
          </div>
          <div className="hero-pills">
            <span className="hero-pill"><span className="live-dot" />Live forecast</span>
            <span className="hero-pill"><Icon name="shield" className="icon sm" />Safety first</span>
            <span className="hero-pill"><Icon name="layers" className="icon sm" />48-hour heatmap</span>
          </div>
        </div>
      </header>

      <aside className="panel">
        <form onSubmit={handlePlan} className="form form-card">
          <div className="section-head"><span className="icon-badge"><Icon name="route" /></span><div><h2>Plan your trip</h2><small>Routes scored by the weather you will actually meet</small></div></div>
          <label>
            <span className="lab"><Icon name="pin" />Origin</span>
            <input
              value={origin}
              onChange={(e) => setOrigin(e.target.value)}
              placeholder="e.g. Denver, CO"
              required
            />
          </label>
          <div className="swap-row"><button type="button" className="swap" aria-label="Swap origin and destination" title="Swap origin / destination"
            onClick={() => { setOrigin(destination); setDestination(origin); }}><Icon name="swap" /></button></div>
          <label>
            <span className="lab"><Icon name="flag" />Destination</span>
            <input
              value={destination}
              onChange={(e) => setDestination(e.target.value)}
              placeholder="e.g. Salt Lake City, UT"
              required
            />
          </label>
          <label>
            <span className="lab"><Icon name="calendar" />Departure date &amp; time</span>
            <input
              type="datetime-local"
              value={departure}
              onChange={(e) => setDeparture(e.target.value)}
              required
            />
          </label>
          <label>
            <span className="lab"><Icon name="weight" />Load weight (lb)</span>
            <input
              type="number"
              min="0"
              max="100000"
              step="500"
              value={load}
              onChange={(e) => setLoad(e.target.value)}
              required
            />
          </label>
          <button type="submit" className="primary" disabled={loading}>
            {loading ? <span className="btn-in"><span className="spinner" />Fetching routes &amp; weather…</span> : <span className="btn-in"><Icon name="shield" />Plan safest route</span>}
          </button>
          <button type="button" className="ghost" onClick={tryExample} disabled={loading}>
            Try Denver → Salt Lake City
          </button>
        </form>

        {recent.length > 0 && !loading && (
          <div className="recent">
            <h2>Recent trips</h2>
            {recent.map((r, i) => (
              <button key={i} type="button" className="recent-item" onClick={() => { setOrigin(r.origin); setDestination(r.destination); setLoad(String(r.load_lb)); handlePlan(null, { origin: r.origin, destination: r.destination, departure_at: new Date(departure).toISOString(), load_lb: r.load_lb }); }}>
                {r.origin} → {r.destination}<span>{Number(r.load_lb).toLocaleString()} lb</span>
              </button>
            ))}
          </div>
        )}

        {error && <div className="banner error">{error}</div>}
        {trip?.warnings?.map((warning) => (
          <div key={warning} className="banner warn">
            {warning}
          </div>
        ))}

        {!trip && !loading && (
          <div className="how empty-state">
            <h2>How it works</h2>
            <ol className="steps">
              <li><strong>Enter the trip</strong><span>Origin, destination, departure time and load weight.</span></li>
              <li><strong>We check the weather en route</strong><span>Forecast sampled every 10 / 25 / 50 miles, at your estimated arrival time at each checkpoint.</span></li>
              <li><strong>Drive the safest route</strong><span>Ranked by No Travel, Severe and High miles first — speed only breaks ties.</span></li>
            </ol>
            <p className="hint">No trip planned yet. Try the Denver example above to see routes, risk checkpoints and the 48-hour heatmap.</p>
          </div>
        )}

        {loading && (
          <div className="skeleton-wrap" aria-live="polite">
            <p className="loading-note"><span className="spinner" />Generating routes, sampling weather along each one, and scoring risk for your load…</p>
            <div className="skeleton" /><div className="skeleton" /><div className="skeleton short" />
          </div>
        )}

        {trip && recommendedRoute && (
          <section className="print-report" aria-hidden="true">
            <h2>Trip summary</h2>
            <p><strong>{trip.origin.label} to {trip.destination.label}</strong></p>
            <p>Departure: {formatDateTime(trip.departure_at)} · Load: {Number(trip.load_lb).toLocaleString()} lb</p>
            <p>Safest choice: {recommendedRoute.label} — {recommendedRoute.distance_mi} mi, {formatDuration(recommendedRoute.duration_min)}, arrives {formatDateTime(recommendedRoute.arrival_at)}, average risk {recommendedRoute.summary.avg_risk_label || "Unknown"}.</p>
            {trip.routes.map((r) => (
              <div key={r.id} className="print-route">
                <h3>{r.label}{r.id === trip.recommended_route_id ? " — safest" : ""}</h3>
                <p>{r.distance_mi} mi · {formatDuration(r.duration_min)} · arrives {formatDateTime(r.arrival_at)} · average risk {r.summary.avg_risk_label || "Unknown"} · Low {r.summary.low_mi || 0} mi · Moderate {r.summary.moderate_mi || 0} mi · High or worse {highOrWorse(r.summary)} mi</p>
                <table><thead><tr><th>Mile</th><th>ETA</th><th>Risk</th><th>Conditions</th></tr></thead>
                <tbody>{r.checkpoints.map((cp) => <tr key={cp.mile}><td>{cp.mile}</td><td>{formatDateTime(cp.eta)}</td><td>{cp.risk}</td><td>{cp.reason}</td></tr>)}</tbody></table>
              </div>
            ))}
            {trip.warnings?.map((w) => <p key={w}>Note: {w}</p>)}
          </section>
        )}

        {trip && recommendedRoute && (
          <div className="verdict" role="status" ref={resultsRef}>
            <div className="verdict-top">
              <span className="shield"><Icon name="shield" /></span>
              <div>
                <strong>Safest choice: {recommendedRoute.label}</strong>
                <span>{fastestRoute && fastestRoute.id !== recommendedRoute.id
                  ? `${fastestRoute.label} is faster (${formatDuration(fastestRoute.duration_min)}) but carries more weather risk.`
                  : "It is also the fastest option."}</span>
              </div>
            </div>
            <div className="stat-tiles">
              <StatTile icon="route" value={`${recommendedRoute.distance_mi} mi`} label="Distance" />
              <StatTile icon="clock" value={formatDuration(recommendedRoute.duration_min)} label="Drive time" />
              <StatTile icon="flag" value={formatDateTime(recommendedRoute.arrival_at)} label="Arrival" />
              <StatTile icon="gauge" value={recommendedRoute.summary.avg_risk_label || "Unknown"} label="Avg risk" />
            </div>
          </div>
        )}

        {trip && trip.routes.length > 1 && (
          <div className="compare">
            <h2>Route comparison</h2><p className="hint">“High or worse” means High + Severe + No Travel miles. 0 mi is good news: no part of that route is High risk or worse.</p>
            <table>
              <thead><tr><th>Route</th><th>Distance</th><th>Drive</th><th>Avg risk</th><th>Moderate mi</th><th>High or worse</th></tr></thead>
              <tbody>
                {trip.routes.map((r) => (
                  <tr key={r.id} className={r.id === trip.recommended_route_id ? "best" : ""}>
                    <td>{r.label}{r.id === trip.recommended_route_id ? " — safest" : ""}</td>
                    <td>{r.distance_mi} mi</td>
                    <td>{formatDuration(r.duration_min)}</td>
                    <td>{r.summary.avg_risk_label || "Unknown"}</td>
                    <td>{r.summary.moderate_mi || 0} mi</td>
                    <td>{highOrWorse(r.summary)} mi
                      <div className="mini-bar"><i style={{ width: `${Math.min(100, (highOrWorse(r.summary) / Math.max(r.distance_mi, 1)) * 100)}%` }} /></div></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {trip && <DepartureOptimizer windows={trip.departure_windows} onPick={pickWindow} />}
        {trip && <RiskTimeline route={selectedRoute} selected={selectedCheckpoint} onSelect={setSelectedCheckpoint} />}
        <CheckpointPanel cp={selectedCheckpoint} />
        {trip && (
          <div className="export-row">
            <button type="button" className="ghost" onClick={copySummary}><Icon name={copied ? "check" : "copy"} className="icon sm" />{copied ? "Copied" : "Copy trip summary"}</button>
            <button type="button" className="ghost" onClick={downloadSummary}><Icon name="download" className="icon sm" />Download summary (.txt)</button>
            <button type="button" className="ghost" onClick={() => window.print()}><Icon name="print" className="icon sm" />Print / save PDF</button>
          </div>
        )}

        {trip && (
          <div className="cards">
            {trip.routes.map((route, routeIndex) => {
              const recommended = route.id === trip.recommended_route_id;
              const selected = route.id === selectedRouteId;
              const s = route.summary;
              return (
                <article
                  key={route.id}
                  className={`card ${selected ? "selected" : ""}`} style={{ animationDelay: `${routeIndex * 90}ms` }}
                  onClick={() => setSelectedRouteId(route.id)}
                  onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); setSelectedRouteId(route.id); } }}
                  tabIndex={0}
                  role="button"
                  aria-pressed={selected}
                >
                  <div className="card-head">
                    <span className={`route-dot ${recommended ? "" : "alt"}`} /><h3>{route.label}</h3>
                    {recommended && <span className="badge"><Icon name="check" className="icon sm" />Recommended — safest</span>}
                  </div>
                  <div className="metric-row">
                    <div className="metric"><b>{route.distance_mi} mi</b><small>Distance</small></div>
                    <div className="metric"><b>{formatDuration(route.duration_min)}</b><small>Drive</small></div>
                    <div className="metric"><b>{formatDateTime(route.arrival_at)}</b><small>Arrival</small></div>
                  </div>
                  <RiskBar summary={s} distance={route.distance_mi} />
                  <div className="chips">
                    {s.no_travel_mi > 0 && (
                      <span className="chip" style={{ background: RISK_COLORS["No Travel"], color: "#fff" }}>
                        No Travel {s.no_travel_mi} mi
                      </span>
                    )}
                    {s.severe_mi > 0 && (
                      <span className="chip" style={{ background: RISK_COLORS.Severe, color: "#fff" }}>
                        Severe {s.severe_mi} mi
                      </span>
                    )}
                    {s.high_mi > 0 && (
                      <span className="chip" style={{ background: RISK_COLORS.High, color: "#fff" }}>
                        High {s.high_mi} mi
                      </span>
                    )}
                    {s.moderate_mi > 0 && (
                      <span className="chip" style={{ background: RISK_COLORS.Moderate, color: "#111" }}>
                        Moderate {s.moderate_mi} mi
                      </span>
                    )}
                    {s.low_mi > 0 && (
                      <span className="chip" style={{ background: RISK_COLORS.Low, color: "#111" }}>
                        Low {s.low_mi} mi
                      </span>
                    )}
                    <span className="chip neutral">
                      Average risk: {s.avg_risk_label || "Unknown"}
                      {s.avg_risk != null && ` (${s.avg_risk})`}
                    </span>
                  </div>
                  {s.worst_checkpoint && (
                    <p className="worst">
                      Worst: Mile {s.worst_checkpoint.mile}, {s.worst_checkpoint.risk} —{" "}
                      {s.worst_checkpoint.reason}
                    </p>
                  )}
                  {selected && (
                    <div className="checkpoint-list">
                      {route.checkpoints.map((cp) => (
                        <div key={cp.mile} className="checkpoint-row clickable" onClick={(e) => { e.stopPropagation(); setSelectedCheckpoint(cp); }}>
                          <span
                            className="dot"
                            style={{ background: RISK_COLORS[cp.risk] || RISK_COLORS.Unknown }}
                          />
                          <span>Mile {cp.mile}</span>
                          <span>{formatDateTime(cp.eta)}</span>
                          <span>
                            {cp.risk} — {cp.reason}
                          </span>
                        </div>
                      ))}
                    </div>
                  )}
                </article>
              );
            })}
          </div>
        )}

        <div className="legend">
          <h2>Risk legend</h2>
          {Object.entries(RISK_COLORS).map(([level, color]) => (
            <span key={level} className="legend-item">
              <span className="dot" style={{ background: color }} /> {level}
            </span>
          ))}
        </div>
      </aside>

      <main className="map-wrap">
        <MapView
          trip={trip}
          selectedRouteId={selectedRouteId}
          onSelectRoute={setSelectedRouteId}
          heatPoints={heatPoints}
          showHeat={showHeat}
        />
        {loading && <div className="map-overlay"><div className="overlay-card"><span className="spinner" />Fetching routes &amp; weather…</div></div>}
        {!trip && !loading && <div className="map-empty"><b>Your safest route will appear here</b><span>Plan a trip, or try the Denver example to see it in action.</span></div>}
        {trip && (
          <div className="slider-bar">
            <label className="heat-toggle">
              <input
                type="checkbox"
                checked={showHeat}
                onChange={(e) => setShowHeat(e.target.checked)}
              />
              Weather heatmap
            </label>
            <input
              type="range"
              min="0"
              max="48"
              step="1"
              value={hour}
              onChange={(e) => setHour(Number(e.target.value))}
              aria-label="Forecast hour offset"
            />
            <span className="slider-label">
              {heatmap ? sliderLabel : "Loading heatmap…"}
            </span>
          </div>
        )}
      </main>

      <footer className="footer">
        Map data © OpenStreetMap contributors · Weather by Open-Meteo · Routing by
        OpenRouteService / OSRM · Geocoding by Nominatim
      </footer>
    </div>
  );
}
