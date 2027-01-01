import { useMemo, useState } from "react";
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

const RISK_SEGMENTS = [
  ["Low", "low_mi"],
  ["Moderate", "moderate_mi"],
  ["High", "high_mi"],
  ["Severe", "severe_mi"],
  ["No Travel", "no_travel_mi"],
  ["Unknown", "unknown_mi"],
];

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
      <button key={w.offset_hours} type="button" className={`window ${w.is_best?"best":""} ${w.is_current?"current":""}`} onClick={()=>onPick(w)}>
        <span className="window-offset">{offsetLabel(w.offset_hours)}</span>
        <span className="window-time">{formatDateTime(w.departure_at)}</span>
        <span className="window-bar"><i style={{width:`${Math.min(100,((w.avg_risk||1)/5)*100)}%`,background:RISK_COLORS[w.avg_risk_label]||"#94a3b8"}}/></span>
        <span>{w.avg_risk_label} risk{w.high_plus_mi?` · ${w.high_plus_mi} High+ mi`:" · no High+ miles"}</span>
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
        <i style={{height:`${18+((cp.score||1)*14)}px`,background:RISK_COLORS[cp.risk]||RISK_COLORS.Unknown}}/>
        <span>{cp.mile}</span>
      </button>))}</div>
    <div className="timeline-scale"><span>Mile 0</span><span>{route.distance_mi} mi</span></div>
  </section>);
}

function CheckpointPanel({cp}){
  if(!cp) return null;
  const rows=[["ETA",formatDateTime(cp.eta)],["Wind",cp.wind_mph==null?"—":`${cp.wind_mph} mph`],["Rain",cp.rain_in_hr==null?"—":`${cp.rain_in_hr} in/hr`],["Snow",cp.snow_in_hr==null?"—":`${cp.snow_in_hr} in/hr`],["Temperature",cp.temp_f==null?"—":`${Math.round(cp.temp_f)}°F`]];
  return (<section className="glass-card checkpoint-panel" aria-live="polite">
    <div className="card-head"><h2>Checkpoint · Mile {cp.mile}</h2><span className="chip" style={{background:RISK_COLORS[cp.risk]||"#94a3b8",color:"#0a1628"}}>{cp.risk}</span></div>
    <p>{cp.reason}</p>
    <dl>{rows.map(([k,v])=><div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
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
      ...trip.routes.map((r) => `${r.label}: ${r.distance_mi} mi · ${formatDuration(r.duration_min)} · avg risk ${r.summary.avg_risk_label || "Unknown"} · High+ ${Math.round((r.summary.high_mi + r.summary.severe_mi + r.summary.no_travel_mi) * 10) / 10} mi`),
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
        <h1>Weather-Aware Truck Routing</h1>
        <p>Choose the safest route by weather risk, load weight and travel time.</p>
      </header>

      <aside className="panel">
        <form onSubmit={handlePlan} className="form">
          <label>
            Origin
            <input
              value={origin}
              onChange={(e) => setOrigin(e.target.value)}
              placeholder="e.g. Denver, CO"
              required
            />
          </label>
          <button
            type="button"
            className="swap"
            onClick={() => {
              setOrigin(destination);
              setDestination(origin);
            }}
          >
            Swap origin / destination
          </button>
          <label>
            Destination
            <input
              value={destination}
              onChange={(e) => setDestination(e.target.value)}
              placeholder="e.g. Salt Lake City, UT"
              required
            />
          </label>
          <label>
            Departure date &amp; time
            <input
              type="datetime-local"
              value={departure}
              onChange={(e) => setDeparture(e.target.value)}
              required
            />
          </label>
          <label>
            Load weight (lb)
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
            {loading ? "Fetching routes & weather…" : "Plan safest route"}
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
            <p className="loading-note">Generating routes, sampling weather along each one, and scoring risk for your load…</p>
            <div className="skeleton" /><div className="skeleton" /><div className="skeleton short" />
          </div>
        )}

        {trip && recommendedRoute && (
          <div className="verdict" role="status">
            <strong>Safest choice: {recommendedRoute.label}</strong>
            <span>
              {recommendedRoute.distance_mi} mi · {formatDuration(recommendedRoute.duration_min)} ·
              average risk {recommendedRoute.summary.avg_risk_label || "Unknown"}
              {fastestRoute && fastestRoute.id !== recommendedRoute.id
                ? ` · ${fastestRoute.label} is faster (${formatDuration(fastestRoute.duration_min)}) but carries more weather risk.`
                : " · it is also the fastest option."}
            </span>
          </div>
        )}

        {trip && trip.routes.length > 1 && (
          <div className="compare">
            <h2>Route comparison</h2>
            <table>
              <thead><tr><th>Route</th><th>Distance</th><th>Drive</th><th>Avg risk</th><th>High+ mi</th></tr></thead>
              <tbody>
                {trip.routes.map((r) => (
                  <tr key={r.id} className={r.id === trip.recommended_route_id ? "best" : ""}>
                    <td>{r.label}{r.id === trip.recommended_route_id ? " ★" : ""}</td>
                    <td>{r.distance_mi} mi</td>
                    <td>{formatDuration(r.duration_min)}</td>
                    <td>{r.summary.avg_risk_label || "Unknown"}</td>
                    <td>{Math.round((r.summary.high_mi + r.summary.severe_mi + r.summary.no_travel_mi) * 10) / 10}</td>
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
            <button type="button" className="ghost" onClick={copySummary}>{copied ? "Copied ✓" : "Copy trip summary"}</button>
            <button type="button" className="ghost" onClick={downloadSummary}>Download summary (.txt)</button>
            <button type="button" className="ghost" onClick={() => window.print()}>Print / save PDF</button>
          </div>
        )}

        {trip && (
          <div className="cards">
            {trip.routes.map((route) => {
              const recommended = route.id === trip.recommended_route_id;
              const selected = route.id === selectedRouteId;
              const s = route.summary;
              return (
                <article
                  key={route.id}
                  className={`card ${selected ? "selected" : ""}`}
                  onClick={() => setSelectedRouteId(route.id)}
                  onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); setSelectedRouteId(route.id); } }}
                  tabIndex={0}
                  role="button"
                  aria-pressed={selected}
                >
                  <div className="card-head">
                    <h3>{route.label}</h3>
                    {recommended && <span className="badge">★ Recommended — safest</span>}
                  </div>
                  <p>
                    {route.distance_mi} mi · {formatDuration(route.duration_min)} drive ·
                    arrives {formatDateTime(route.arrival_at)}
                  </p>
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
                      <span className="chip" style={{ background: RISK_COLORS.Moderate, color: "#1a1200" }}>
                        Moderate {s.moderate_mi} mi
                      </span>
                    )}
                    {s.low_mi > 0 && (
                      <span className="chip" style={{ background: RISK_COLORS.Low, color: "#04241f" }}>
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
        {loading && <div className="map-overlay">Fetching routes &amp; weather…</div>}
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
