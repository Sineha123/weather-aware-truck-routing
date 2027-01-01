# Spotter AI Assessment — System Architecture

**Stack:** React (Vite) + Leaflet frontend · Django + Django REST Framework backend · SQLite (local) / Postgres or SQLite (host) · OpenRouteService routing · Open-Meteo weather · Nominatim/ORS geocoding · OSM tiles.

Design principle: **backend owns all logic** (sampling, ETA, risk, ranking). Frontend renders and interacts. This keeps the 40% logic marks in testable Python and the frontend fast.

---

## 1. System diagram (text)

```
[React SPA] --HTTPS JSON--> [Django REST API] --> [ORS Directions]  (3 routes)
   Leaflet map                 |   services/     --> [Open-Meteo]      (hourly weather)
   Heatmap layer               |                 --> [Nominatim/ORS]   (geocoding)
   Route cards                 +--> [DB: trips, routes, checkpoints, caches]
```

## 2. Frontend (React)

Pages: single-page app, one main screen (planning tool, not a multi-page site).

Components:
- `App` — layout shell, header, footer with attributions (OSM, Open-Meteo).
- `TripForm` — origin, destination, departure datetime, load weight (lb); validation; submit → loading state.
- `MapView` — Leaflet map; route polylines (recommended bold, others muted), checkpoint markers colored by risk, origin/destination pins, checkpoint popups, fit-bounds on results.
- `HeatmapLayer` — canvas heat layer over corridor; receives hourly grid + selected hour; re-renders on slider change only.
- `ForecastSlider` — 0–48h slider with actual date/time label; play button optional (cut list).
- `RouteCards` / `RouteCard` — per-route summary, recommended badge, select on click (syncs map emphasis).
- `RiskLegend` — Low/Moderate/High/Severe/No Travel colors + meaning.
- `StatusBanner` — errors, "only 2 routes found", "all routes No Travel", API failure honesty.
- `api/client.js` — single API wrapper; fixture mode flag for UI-first development.

State: React state/hooks only (no Redux — unnecessary at this size). Server response is the single source of truth for routes/checkpoints/heatmap.

## 3. Backend (Django)

Apps:
- `trips` — models (Trip, RouteOption, Checkpoint), serializers, views.
- `services` — pure logic + external API clients (no HTTP views):
  - `geocoding.py` — place → lat/lng, cache-first.
  - `routing.py` — ORS alternatives → normalized routes (geometry, distance_mi, duration_s, segments with cumulative distance/time if available).
  - `sampling.py` — checkpoint placement along polyline + ETA interpolation.
  - `weather.py` — Open-Meteo client, batching, unit conversion, cache.
  - `risk.py` — threshold tables, load rules, checkpoint classification + reason. **Pure functions, fully unit-tested.**
  - `recommendation.py` — route metrics (severe/high/no-travel miles, avg risk) + ranking. **Pure functions, unit-tested.**
  - `heatmap.py` — corridor grid generation + hourly risk grid.

Endpoints:
| Method & path | Purpose |
|---|---|
| `POST /api/trips/plan/` | Body: origin, destination, departure_at, load_lb. Returns trip with 3 routes, checkpoints (ETA, weather, risk, reason), summaries, recommended_route_id. Persists trip. |
| `GET /api/trips/{id}/` | Fetch a previously planned trip (share/reload; also helps Loom). |
| `GET /api/trips/{id}/heatmap/` | Hourly heat grid 0–48h from departure: list of {hour_offset, points:[lat,lng,intensity]}. Computed once, cached on trip. |
| `GET /api/health/` | Host wake/health check. |

Response shape (contract frozen before UI build) — sketch:
```json
{
  "trip_id": 12,
  "origin": {"label": "Denver, CO", "lat": 39.74, "lng": -104.99},
  "destination": {"label": "Salt Lake City, UT", "lat": 40.76, "lng": -111.89},
  "departure_at": "2026-12-30T08:00:00Z",
  "load_lb": 35000,
  "recommended_route_id": 2,
  "routes": [{
    "id": 2, "label": "Route B", "distance_mi": 525.4, "duration_min": 512,
    "arrival_at": "2026-12-30T16:32:00Z",
    "geometry": [[lat,lng], "..."],
    "summary": {"severe_mi": 0, "high_mi": 25, "no_travel_mi": 0,
                "avg_risk": 1.8, "avg_risk_label": "Moderate"},
    "checkpoints": [{
      "mile": 100, "lat": 0, "lng": 0, "eta": "2026-12-30T09:41:00Z",
      "wind_mph": 31, "rain_in_hr": 0.05, "snow_in_hr": 0,
      "risk": "Moderate", "reason": "Wind 31 mph"
    }]
  }],
  "warnings": []
}
```

## 4. Data flow for one plan request

1. Validate input (load range, departure within forecast window, origin ≠ destination).
2. Geocode origin + destination (cache → API). Fail clearly if not found.
3. Routing API → up to 3 alternatives (geometry, distance, duration). If <3, proceed with what's real + warning.
4. Per route: choose spacing by length (10/25/50 mi), place checkpoints along polyline by cumulative distance (haversine segment walk + interpolation between vertices).
5. Per checkpoint: ETA = departure + duration × (checkpoint_distance / total_distance). If routing API gives per-segment durations, use cumulative segment time instead (more accurate) — interpolation is the fallback; document which is used.
6. Weather: collect all checkpoints across routes, dedupe by rounded coordinates (~0.05° grid), batch-fetch hourly forecast (wind mph, rain in, snowfall cm→in), pick hour nearest each checkpoint ETA.
7. Risk engine classifies each checkpoint (+ load rules) with reason.
8. Recommendation computes per-route metrics and ranks by PDF priority (No Travel miles first, then Severe, High, avg risk, duration).
9. Persist trip/routes/checkpoints; return JSON. Heatmap computed lazily on first heatmap request, then cached.

## 5. Checkpoint sampling + ETA details

- Polyline vertices from routing API; precompute cumulative haversine distance per vertex.
- Target miles: 0, spacing, 2×spacing, …, plus final total distance. For each target, binary-search segment, linearly interpolate lat/lng.
- ETA interpolation assumes constant average speed unless segment durations exist. State this assumption in README (honest + standard for assessment scope). Optional refinement: weight by segment duration from ORS steps if time permits.
- Checkpoint count cap: spacing rules keep ≤ ~35 checkpoints/route (e.g. 1,500 mi / 50 = 30). 3 routes ≈ ≤105 weather points before dedupe.

## 6. Weather fetching + caching strategy

- Open-Meteo accepts multiple coordinates per request (comma-separated lat/lng lists) — batch checkpoints into as few calls as possible (chunk if needed, e.g. 50 locations/call).
- Request only needed variables: `hourly=wind_speed_10m,rain,snowfall,temperature_2m`, `wind_speed_unit=mph`, `precipitation_unit=inch`, forecast covering departure → departure+48h+trip duration (use `forecast_days` accordingly, max needed ~4).
- **Snowfall caveat:** Open-Meteo snowfall is in **cm** even with precipitation_unit=inch (verify in Phase 1 test call). Convert cm → inches (÷2.54) in `weather.py`, unit-test the conversion. Rain with inch unit is already in/hr for hourly values.
- Cache table `WeatherCache`: key = rounded lat/lng (2 decimals ≈ 1 km… use 2dp) + forecast hour; TTL ~1 hour (forecasts update). Repeat/demo requests become instant and API-friendly.
- Geocode cache similarly (place string normalized → lat/lng), no expiry needed for assessment.
- Failure handling: weather API down → return routes with `weather_available: false` + warning banner; never invent values. Partial failure → mark affected checkpoints "Unknown" risk (grey), exclude from avg risk, warn.

## 7. Risk engine design

Pure module, table-driven:
```python
WIND_BANDS = [(25,'Low'),(35,'Moderate'),(45,'High'),(55,'Severe'),(inf,'No Travel')]
RAIN_BANDS = [(0.10,'Low'),(0.25,'Moderate'),(0.50,'High'),(1.00,'Severe'),(inf,'No Travel')]  # >1.00 No Travel; exactly 1.00 = Severe per PDF "0.50–1.00"
SNOW_BANDS = [(0.5,'Low'),(1.0,'Moderate'),(2.0,'High'),(3.0,'Severe'),(inf,'No Travel')]    # >3.0 No Travel; exactly 3.0 = Severe
```
Careful with boundary semantics per PDF ranges; encode as "value < upper bound" checks and test every boundary ±epsilon. Load adjustments applied to wind band before combining. Final = max severity; reason = driving condition(s).

## 8. Recommendation algorithm

Per route compute:
- `no_travel_mi`, `severe_mi`, `high_mi`: sum of segment miles per risk (segment miles = spacing, except final partial segment; origin checkpoint represents first segment, etc. — define once, test it).
- `avg_risk`: distance-weighted mean of scores Low1…NoTravel5.
- `duration_min`.
Sort ascending by `(no_travel_mi, severe_mi, high_mi, avg_risk, duration_min)`. First = recommended. This matches PDF order with No Travel logically before Severe (documented interpretation).

## 9. Heatmap approach

- Grid: sample points along each route polyline every ~15–25 mi plus small perpendicular offsets (±~10 mi) to form a corridor; dedupe; cap ~400 points.
- For each grid point fetch hourly weather once (batched, cached), compute risk score per hour 0–48 from departure → intensity 0–1.
- API returns all 49 hours in one payload (400×49 numbers ≈ small JSON). Slider swaps layer data client-side → instant, smooth.
- Rendering: `leaflet.heat` canvas layer, gradient matching risk colors (green→yellow→orange→red→dark red/purple). Radius/blur tuned so corridor reads as weather band, not blobs. Legend explains intensity = risk.
- Performance: precompute on backend once per trip; frontend never refetches on slider move.

## 10. Deployment (free tiers)

| Part | Options | Notes |
|---|---|---|
| Frontend | Vercel or Netlify (free) | Vite build, env `VITE_API_BASE_URL` |
| Backend | Render free web service or Railway trial/free | Gunicorn + WhiteNoise; free tier cold-starts (~30–60s) — health endpoint + loading message; wake before Loom/eval |
| DB | Render Postgres free (if available) else SQLite file | Assessment scale fine either way; migrations must run on deploy |
| Secrets | Host env vars only | `ORS_API_KEY`, `DJANGO_SECRET_KEY`, `ALLOWED_HOSTS`, CORS origin |
| Repo | GitHub (Sineha123) | `.env.example` committed, real `.env` gitignored |

## 11. Testing strategy

- `risk.py`: every threshold boundary, load-rule edges (30,000/40,000 exact), combined worst-of, reason text.
- `recommendation.py`: ranking order cases (severe vs high vs avg vs time tie-breaks, No Travel first).
- `sampling.py`: spacing selection, checkpoint miles incl. endpoints, ETA monotonic increasing.
- `weather.py`: unit conversion (snow cm→in), hour picking.
- API smoke test with mocked external calls (no network in tests).
- Manual QA checklist in PLAN Phase 6.
