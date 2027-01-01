# Spotter AI Assessment — Phased Plan (16 work hours / 4 days)

Order follows Sineha's instruction: **requirements → planning → design/architecture → DB schema → UI → backend → integration/testing → deployment → Loom.**
(UI before backend: build screens against a mock/fixture API contract first, then wire real Django endpoints. This also de-risks the 40% UI/map marks early.)

Total budget: **16.0 hours**. Buffer is inside phases, not extra. If a phase overruns, cut from the "cut list" at the bottom — never from risk-logic correctness or deployment.

---

## Phase 0 — Requirements (done in this doc set) — 0.5 h
- Read PDF, write REQUIREMENTS.md, fix interpretations (spacing by length, No Travel ranking, average-risk definition).
- **Milestone:** requirements + open questions agreed.

## Phase 1 — Planning + API verification — 0.5 h
- Confirm API choices with tiny live test calls (one route, one geocode, one weather fetch) before building on them.
- Create GitHub repo, folder structure, README skeleton.
- **Milestone:** APIs proven working with free access; repo exists.

### API choices (verified 28 Dec 2026)

| Need | Choice | Key? | Free limits / honesty notes |
|---|---|---|---|
| Weather | **Open-Meteo** forecast API | **No key, no signup** | Free non-commercial, fair use ~10,000 calls/day. Hourly `wind_speed_10m`, `rain`, `snowfall`; supports `wind_speed_unit=mph`, `precipitation_unit=inch`. Snowfall unit is cm by default — convert to inches in code and test it. Attribution required (CC BY 4.0) — put credit in UI footer/README. |
| Routing (3 alternatives) | **OpenRouteService (ORS)** directions, `driving-hgv` profile | **Free API key** (signup, no card) | ~2,000 requests/day free. Supports `alternative_routes` (target_count 3) and truck profile — best fit for a truck app. Key must live in backend env, never in frontend/repo. |
| Routing fallback | OSRM public demo (`router.project-osrm.org`) | No key | Car profile only, ~1 req/s fair use, no uptime promise, `alternatives=3` supported. Use only as fallback if ORS key is delayed; note limitation in README. |
| Geocoding | **Nominatim** (OSM) via backend, or ORS geocoding | Nominatim: no key. ORS: same key | Nominatim policy: max 1 req/s for whole app, **autocomplete forbidden**, must cache + send identifying User-Agent. So: geocode on submit only (no typeahead), cache results in DB. ORS geocoding allows autocomplete within quota — preferred if key exists. |
| Map tiles | OpenStreetMap tiles via Leaflet | No key | Attribution required. Leaflet + react-leaflet; heatmap via `leaflet.heat` or custom canvas layer. No Google/Mapbox key needed. |

**Action for Sineha:** create free OpenRouteService account and share key via local `.env` only (never chat/GitHub). Everything else is keyless.

## Phase 2 — Design & architecture — 1.0 h
- ARCHITECTURE.md + UI_DESIGN.md finalized (this doc set is the draft).
- Freeze API contract (request/response JSON) so UI can be built against fixtures.
- **Milestone:** contract frozen; component list + endpoint list agreed.

## Phase 3 — Database schema — 0.5 h
- DATABASE_SCHEMA.md → Django models/migrations skeleton.
- Keep DB small: trips, routes, checkpoints, weather cache, geocode cache (see schema doc). SQLite local, Postgres on host if free tier provides it, else SQLite file is acceptable for assessment scale — decide at deploy time, document choice.
- **Milestone:** models + migrations run.

## Phase 4 — UI (React) against fixture data — 4.0 h
1. App shell + trip form (origin, destination, departure, load) with validation. (0.75 h)
2. Map view: Leaflet, 3 route polylines, checkpoint markers colored by risk, popups. (1.25 h)
3. Route cards + summary + recommended badge + risk legend. (0.75 h)
4. Heatmap layer + 0–48h slider from prefetched hourly grid. (1.0 h)
5. Loading / error / empty states, responsive pass. (0.25 h)
- **Milestone:** full UI demoable with fixture JSON; slider smooth.

## Phase 5 — Backend (Django + DRF) — 4.5 h
1. Project setup, settings, CORS, env handling. (0.5 h)
2. Geocoding service + cache. (0.5 h)
3. Routing service (ORS alternatives, normalize geometry/distance/duration). (0.75 h)
4. Checkpoint sampler + ETA interpolation. (0.75 h)
5. Weather service (Open-Meteo batching + cache) + risk engine. (1.0 h)
6. Recommendation ranking + trip endpoint assembling everything. (0.5 h)
7. Heatmap grid endpoint (hourly risk grid along corridor). (0.5 h)
- **Milestone:** `POST /api/trips/plan/` returns real routes+checkpoints+risk for a test corridor.

## Phase 6 — Integration + testing — 2.0 h
- Wire React to real API, remove fixtures. (0.5 h)
- Unit tests: risk thresholds boundaries, load rules, ranking order, sampler spacing, ETA interpolation. (0.75 h)
- Manual QA: short route, long route, heavy load, departure tomorrow, bad place name, API failure state. Fix top issues. (0.75 h)
- **Milestone:** end-to-end works; tests green.

## Phase 7 — Deployment — 1.5 h
- Frontend: Vercel/Netlify free. Backend: Render/Railway free (Django + gunicorn; note free-tier cold start in README + wake it before recording Loom).
- Env vars on host (ORS key), CORS locked to frontend domain, collectstatic/WhiteNoise.
- Smoke test live URL with demo corridor.
- **Milestone:** public URL works from a fresh browser.

## Phase 8 — README + Loom + submit — 1.5 h
- README: setup, architecture diagram (text), API choices/limits, risk rules, assumptions, screenshots. (0.5 h)
- Loom script + record 5–10 min (demo route with interesting weather, slider, code peek). Re-record once if needed. (0.75 h)
- Submit GitHub + hosted + Loom links in Teamtailor. (0.25 h)
- **Milestone:** submitted before deadline with buffer.

**Total: 0.5+0.5+1.0+0.5+4.0+4.5+2.0+1.5+1.5 = 16.0 h**

Suggested 4-day split: Day 1 phases 0–3 + UI start; Day 2 UI finish + backend start; Day 3 backend finish + integration/tests; Day 4 deployment + Loom + submit (keep Day 4 light — deployment surprises live there).

---

## Risks & mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| ORS alternatives returns <3 routes for chosen corridor | Looks incomplete vs spec | Test demo corridor early (Phase 1); UI honestly labels count; try `share_factor`/weight settings; OSRM fallback |
| Weather API call explosion (long route, 3 routes × many checkpoints) | Slow, rate limits | Adaptive spacing caps checkpoints (~30/route); batch coordinates; cache by rounded lat/lng + hour; parallel fetch with limits |
| Snowfall unit mistake (cm vs in) | Wrong risk = logic marks lost | Explicit conversion + unit test with known values |
| Free hosting cold start during evaluation | Evaluator sees spinner/timeout | Keep-alive note, loading state with message, wake before Loom; choose host with fastest free wake |
| Heatmap jank | 40% UI marks | Prefetch 49 hourly layers once; canvas heat layer; cap grid points (~300–600); slider only swaps data |
| Scope creep (auth, history, extras) | Blows 16 h | Cut list below; spec says correctness > features |
| Departure time zones | Wrong forecast hour | Store UTC, display local; send timezone explicitly to Open-Meteo; test with evening departure |

## Cut list (in order, if time runs short)
1. User-selectable checkpoint spacing toggle (keep auto spacing).
2. Trip history / saved trips UI (keep DB tables, skip screens).
3. Temperature/extra weather fields in popups (keep wind/rain/snow + risk reason).
4. Route animation / fancy transitions.
5. Mobile polish beyond "doesn't break".
**Never cut:** risk/load rules + tests, 3 routes, ETA-based sampling, heatmap slider, deployment, README, Loom.
