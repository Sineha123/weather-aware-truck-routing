# Weather-Aware Truck Routing

A React + Django web application that helps a truck driver choose the safest route based on weather conditions, load weight, and travel time.

> **The core idea:** the fastest route is not always the safest. This app scores every route by the weather the truck will actually meet — at the time it will be there, with the load it is carrying — and recommends the safest option first. Speed only breaks ties.

**Live app:** https://weather-aware-truck-routing-phi-liard.vercel.app
**Live API:** https://weather-aware-truck-routing-5v8x.onrender.com/api/health/

Open the live app and click **Try Denver to Salt Lake City** to see a full trip plan, or run it locally with the setup steps below. Note: the free backend may take up to a minute to wake up on the first request.

## Screenshots

<!-- Add screenshots here before submission: 1) hero + route cards, 2) map with risk checkpoints, 3) heatmap slider -->
| Route comparison | Map & risk checkpoints | 48-hour heatmap |
|---|---|---|
| _screenshot_ | _screenshot_ | _screenshot_ |

## How a trip is scored

1. **Routes** — up to 3 alternatives are generated (OpenRouteService truck profile, or OSRM fallback).
2. **Checkpoints** — weather is sampled every 10 / 25 / 50 miles (spacing adapts to route length), using the forecast for the truck's estimated arrival time at that point — not the departure-time weather.
3. **Risk** — each checkpoint is scored Low → No Travel from wind, rain and snow, then adjusted for load weight (a heavy load lowers the safe wind limit).
4. **Recommendation** — routes are ranked by fewest No Travel miles, then Severe, then High, then lowest average risk, then shortest time.
5. **Heatmap** — the whole corridor's risk for the next 48 hours is prefetched in one payload, so the slider scrubs instantly with no extra requests.
6. **Departure optimizer** — checkpoints are re-scored at shifted departure times from the same forecast; windows outside the forecast are skipped, never guessed.

## Architecture

```text
React (Vite) + Leaflet                Django + DRF                 External APIs
┌──────────────────────┐   REST    ┌───────────────────────┐
│ Trip form            │ ────────► │ POST /api/trips/plan/ │ ──► Routing (ORS / OSRM)
│ Route cards + compare│           │  geocode → routes     │ ──► Weather (Open-Meteo)
│ Map, checkpoints,    │ ◄──────── │  sample → score → rank│ ──► Geocoding (ORS / Nominatim)
│ heatmap + 0–48h slider│  JSON    │ GET  .../heatmap/     │
└──────────────────────┘           └──────────┬────────────┘
                                              ▼
                                         SQLite (trips,
                                         routes, checkpoints)
```

All scoring lives on the backend, so the rules are unit-tested in one place and the frontend only renders results. External failures degrade honestly: if weather is unavailable, routes still show with **Unknown** risk and a warning — values are never fabricated, and a third route is never invented when only two exist.

## Problem

Truck drivers often choose routes by distance or travel time alone. Bad weather along the way — high wind, heavy rain, or snow — can make a route unsafe, especially with a heavy load. This application checks the forecast along each route and recommends the safest option.

## Features

- Enter origin, destination, departure date/time, and load weight (lb)
- Generate up to 3 route options using a routing API
- Sample weather every 10 / 25 / 50 miles along each route (spacing adapts to route length), using the truck's estimated arrival time at each checkpoint
- Calculate weather risk (Low, Moderate, High, Severe, No Travel) from wind, rain, and snow, adjusted for load weight
- Recommend the best route: fewest No Travel miles, then fewest Severe miles, fewest High miles, lowest average risk, then shortest travel time
- Show routes, checkpoints, risk levels, ETAs, and summaries on an interactive map
- A plain-language verdict ("Safest choice: Route A … Route B is faster but carries more weather risk"), a route comparison table, and a per-route risk bar showing how many miles fall in each risk band
- Weather risk heatmap along the trip corridor with a 0–48 hour forecast slider (all 49 hours are prefetched, so the slider updates instantly)
- **Departure optimizer** — the same routes are re-scored for leaving 6h earlier to 24h later (reusing one weather payload, no extra API calls), so the driver can see if shifting departure avoids the worst weather; one tap re-plans at the safest window
- **Risk timeline** — every checkpoint as a tappable bar, with a detail panel (ETA, wind, rain, snow, temperature, and why that risk level was assigned)
- **Exportable trip summary** — copy, download as text, or print/save as PDF for dispatch
- **Recent trips** — the last five trips are remembered locally for one-tap re-planning
- Charcoal, black, white and grey glassmorphism UI: frosted glass cards, soft white light glows, a dark map with a glowing recommended route and animated light travelling along the selected route, stat tiles, risk charts, smooth rise/hover animations and skeleton loading

## Risk Rules

| Condition | Low | Moderate | High | Severe | No Travel |
|---|---|---|---|---|---|
| Wind | <25 mph | 25–34 | 35–44 | 45–54 | ≥55 mph |
| Rain | <0.10 in/hr | 0.10–0.25 | 0.25–0.50 | 0.50–1.00 | >1.00 |
| Snow | <0.5 in/hr | 0.5–1.0 | 1.0–2.0 | 2.0–3.0 | >3.0 |

Load rules: wind 45–54 mph with load over 30,000 lb is No Travel; wind 35–44 mph with load over 40,000 lb is Severe. Checkpoint risk is the worst of wind, rain, and snow. These rules are unit-tested, including boundary values.

## Tech Stack

- **Frontend:** React (Vite), Leaflet with OpenStreetMap tiles styled as a charcoal basemap, leaflet.heat
- **Backend:** Django + Django REST Framework, SQLite
- **Routing:** OpenRouteService driving-hgv truck profile when `ORS_API_KEY` is set; otherwise the public OSRM demo server with alternatives
- **Weather:** Open-Meteo hourly forecast (wind in mph, precipitation in inches)
- **Geocoding:** OpenRouteService when a key is set, otherwise Nominatim

## Setup

### Backend

```bash
cd backend
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env             # optional: add ORS_API_KEY for truck routing
python manage.py migrate
python manage.py runserver       # http://localhost:8000
```

Run backend tests (13 tests: risk thresholds and boundaries, load rules, ranking, sampling):

```bash
python manage.py test trips
```

### Frontend

```bash
cd frontend
npm install
cp .env.example .env             # VITE_API_BASE_URL, default http://localhost:8000
npm run dev                      # http://localhost:5173
```

Open http://localhost:5173 and click **Try Denver → Salt Lake City**, or enter your own origin, destination, departure time, and load weight.

## API

| Method & path | Purpose |
|---|---|
| `POST /api/trips/plan/` | Body: `origin`, `destination`, `departure_at`, `load_lb`. Returns routes, checkpoints, summaries, and the recommended route. |
| `GET /api/trips/{id}/` | Fetch a previously planned trip. |
| `GET /api/trips/{id}/heatmap/` | Hourly corridor risk heat, 0–48 hours from departure, in one payload. |
| `GET /api/health/` | Health check. |

## Assumptions

- Checkpoint ETA spreads the route duration evenly over distance (average speed). Weather is taken from the forecast hour nearest to each checkpoint ETA.
- Some origin/destination pairs only have 1–2 sensible routes. The app shows what exists and says so; it never invents a route.
- If the weather service is unavailable, routes are still shown with Unknown risk and a clear warning. Weather values are never fabricated.
- Departure must be within the next 7 days (forecast range).

## Documentation

- [Requirements](docs/REQUIREMENTS.md) — full requirement breakdown and risk rules
- [Plan](docs/PLAN.md) — phased development plan
- [Architecture](docs/ARCHITECTURE.md) — system design and data flow
- [Database Schema](docs/DATABASE_SCHEMA.md) — data models and relations
- [UI Design](docs/UI_DESIGN.md) — screens, map, and interaction design
- [Assessment Brief](docs/fs-assessment-spotter.pdf) — original project brief (PDF)

## Author

Sineha Kumari — Software Engineering student, SZABIST Hyderabad.
