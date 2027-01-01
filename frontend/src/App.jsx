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

        {error && <div className="banner error">{error}</div>}
        {trip?.warnings?.map((warning) => (
          <div key={warning} className="banner warn">
            {warning}
          </div>
        ))}

        {!trip && !loading && (
          <div className="how">
            <h2>How it works</h2>
            <ul>
              <li>3 route options are generated for your trip.</li>
              <li>Weather is checked every 10 / 25 / 50 miles at your estimated arrival time there.</li>
              <li>The safest route is recommended first, fastest breaks ties.</li>
            </ul>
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
                >
                  <div className="card-head">
                    <h3>{route.label}</h3>
                    {recommended && <span className="badge">★ Recommended — safest</span>}
                  </div>
                  <p>
                    {route.distance_mi} mi · {formatDuration(route.duration_min)} drive ·
                    arrives {formatDateTime(route.arrival_at)}
                  </p>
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
                        <div key={cp.mile} className="checkpoint-row">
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
