# Spotter AI Assessment — Requirements Breakdown

**Project:** Weather-Aware Truck Routing
**Stack required:** React (frontend) + Django (backend)
**Source:** `fs-assessment-spotter.pdf` (Spotter AI, Full Stack Developer assessment)
**Deadline rules from email:** max 4 days, max 16 work hours. Deliver GitHub repo + hosted app + 5–10 min Loom walkthrough.
**Guiding line from PDF:** "Prioritize correctness and clarity over extra features."

---

## 1. What the app does (one paragraph)

A truck driver enters origin, destination, departure date/time, and load weight. The app generates **3 route options** from a routing API, samples the weather along each route at checkpoints (every 10 / 25 / 50 miles), using the truck's **estimated arrival time at each checkpoint** (not the departure time, not "now"). Each checkpoint's weather is classified into a risk level using the given wind/rain/snow thresholds plus load-weight rules. The app recommends the best route (safest first, fastest as tie-breaker), shows everything on a map, and shows a weather heatmap along the trip corridor with a 0–48 hour forecast slider.

## 2. User inputs

| Input | Type | Notes / validation |
|---|---|---|
| Origin | Place name / address → geocoded to lat/lng | Must resolve to coordinates; show error if not found |
| Destination | Place name / address → geocoded to lat/lng | Same; origin ≠ destination |
| Departure date/time | Datetime picker | Should be within forecast range (Open-Meteo hourly up to ~16 days; practically limit to next 7 days). Past times: allow only if forecast data exists, else warn |
| Load weight | Number, **lb** | ≥ 0. US truck context: typical max ~80,000 lb gross. Cap input at e.g. 100,000 lb with validation message |

Units are imperial throughout (miles, mph, in/hr, lb) — the risk table is defined in imperial, so the whole UI should speak imperial to avoid conversion confusion.

## 3. Functional requirements

### FR1 — Generate 3 route options
- Use a third-party routing API (explicitly allowed; do not build a routing engine).
- Request alternatives so the user gets **3 distinct routes** where the road network allows it.
- Edge case: some origin/destination pairs only have 1–2 sensible routes. Handle gracefully: show what exists, label honestly ("Only 2 distinct routes found"), never fabricate a fake third route.
- Each route: geometry (polyline), total distance (miles), total duration, ETA at destination.

### FR2 — Weather sampling at checkpoints
- Sample weather **every 10 / 25 / 50 miles** along each route. Interpretation: spacing adapts to route length so checkpoint count stays sane:
  - Short route (< ~250 mi): every 10 mi
  - Medium (~250–750 mi): every 25 mi
  - Long (> ~750 mi): every 50 mi
  - (Exact cut-offs are our design choice; document them in README. Alternative: let user pick spacing — nice-to-have, only if time.)
- Always include origin (mile 0) and destination (final mile) as checkpoints.
- For each checkpoint compute **estimated arrival time** = departure time + travel time to that point (interpolated from route duration/distance — see ARCHITECTURE.md).
- Fetch **hourly forecast** for that checkpoint location and pick the forecast hour matching the ETA (nearest hour; optionally interpolate between two hours — nearest hour is acceptable and simpler, document it).
- Weather variables needed per checkpoint: wind speed (mph), rain rate (in/hr), snowfall rate (in/hr). Temperature optional for display.

### FR3 — Risk classification (exact rules from PDF)

Thresholds per checkpoint:

| Condition | Low | Moderate | High | Severe | No Travel |
|---|---|---|---|---|---|
| Wind | < 25 mph | 25–34 | 35–44 | 45–54 | ≥ 55 mph |
| Rain | < 0.10 in/hr | 0.10–0.25 | 0.25–0.50 | 0.50–1.00 | > 1.00 |
| Snow | < 0.5 in/hr | 0.5–1.0 | 1.0–2.0 | 2.0–3.0 | > 3.0 |

Load rules (applied on top, wind only):
- Wind ≥ 55 mph → **No Travel** for any load (already in table).
- Wind 45–54 mph **and** load > 30,000 lb → **No Travel** (upgraded from Severe).
- Wind 35–44 mph **and** load > 40,000 lb → **Severe** (upgraded from High).

Rules for combining:
- Checkpoint risk = **worst** of (wind risk after load adjustment, rain risk, snow risk).
- Boundary handling must be exact and unit-tested (e.g. wind = 25.0 → Moderate; rain = 0.10 → Moderate; snow = 0.5 → Moderate; load = exactly 30,000 → NOT upgraded, rule says **>** 30,000).
- Keep the "reason" per checkpoint (which condition drove the level) so UI can explain: "Severe — wind 48 mph with 35,000 lb load".

### FR4 — Route recommendation
Rank routes by this exact priority order from the PDF:
1. Fewest **Severe** miles
2. Fewest **High** miles
3. Lowest **average risk**
4. Shortest travel time

Definitions we must fix and document:
- "Severe miles" = sum of segment lengths whose checkpoint risk is Severe. (Segment = stretch represented by a checkpoint; use spacing-weighted miles, last segment may be shorter.)
- Same for High miles. Also track No Travel miles — a route with any No Travel segment must be flagged clearly; recommendation logic should treat No Travel as worse than Severe (fewest No Travel miles effectively ranks before Severe; document this interpretation — it follows the spirit: No Travel = do not go).
- "Average risk" = distance-weighted average of numeric risk score (Low=1, Moderate=2, High=3, Severe=4, No Travel=5).
- If **all** routes contain No Travel segments: still show ranking but banner: "All routes have No Travel conditions — consider delaying departure."
- Recommended route is highlighted; user can still select/inspect the others.

### FR5 — Map display
Show on one map:
- All 3 routes (distinct colors; recommended emphasized, others muted but visible).
- Checkpoints as markers colored by risk level.
- Risk levels, ETAs, and route summaries (distance, duration, arrival time, severe/high miles, avg risk).
- Clicking a checkpoint → popup: mile marker, ETA, wind/rain/snow values, risk level + reason.
- Clicking a route (or its card) → selects it, shows its checkpoints/summary in detail.

### FR6 — Weather heatmap + 0–48h slider
- Heatmap layer along the trip corridor (around the routes) showing weather intensity.
- Slider 0–48 hours: moving it updates the heatmap to the forecast at departure + slider hours (or now + slider hours — decide and label clearly; recommended: hours from departure time, labelled with actual date/time).
- Must stay smooth (40% of marks include heatmap smoothness/performance): prefetch hourly data once, slider only re-renders from cached data — **no new API call per slider move**.
- Heatmap variable: composite risk or precipitation/wind intensity. Simplest honest approach: heat intensity = checkpoint/grid risk score at that hour. Document what the colors mean with a legend.

### FR7 — Route summaries
Per route card: name (Route A/B/C + "Recommended" badge), distance, duration, departure→arrival, severe miles, high miles, no-travel miles (if any), average risk label, worst checkpoint callout.

## 4. Non-functional requirements

- **Correctness first** (40% logic): risk engine + recommendation must be exactly per spec, with unit tests on boundaries and load rules.
- **Performance/smoothness** (40% UI/map/heatmap): weather calls batched/cached; map interactions must not jank; slider instant.
- **Code quality** (15%): clean Django apps, typed/clear React components, no secrets in repo, README with setup + decisions.
- **Docs/walkthrough** (5%): README + 5–10 min Loom showing a real example end-to-end.
- **Honesty in UI:** if an API fails or returns partial data, say so; never show invented weather.
- **Responsive:** usable on desktop first (dispatcher/driver planning), must not break on mobile.

## 5. Constraints & assumptions

- React + Django are mandatory (named in PDF). Django REST Framework for API is the natural choice.
- Third-party APIs allowed for routing, geocoding, weather. Free tiers only (no budget given).
- Max 16 work hours over 4 days — scope must fit; cut extras before cutting correctness.
- No auth/accounts required by spec → skip login (saves hours). Persisting trip history is optional (see DATABASE_SCHEMA.md).
- US/imperial context implied (mph, lb, miles). Geocoding should bias to US but not hard-block other places.
- Forecast horizon: departure beyond forecast range → clear error message, not fake data.

## 6. Deliverables checklist

- [ ] GitHub repository (public or shared link) with README: setup, architecture, API choices, assumptions, how risk/recommendation works.
- [ ] Hosted application (live URL that works without local setup).
- [ ] Loom video 5–10 min: problem → demo with a real route → risk logic → heatmap slider → code/architecture briefly.
- [ ] Submit links via the Teamtailor question in Spotter's email.

## 7. Evaluation weights (design decisions must serve these)

| Area | Weight | What it means for us |
|---|---|---|
| Routes, weather, risk & recommendation logic | 40% | Exact thresholds, ETA-based sampling, correct ranking, tests |
| UI, map & heatmap smoothness/performance | 40% | Fast map, cached slider, clear risk colors, no jank |
| Code quality | 15% | Structure, naming, tests, no dead code |
| Documentation & walkthrough | 5% | README + Loom that explains decisions |

## 8. Open questions / decisions to confirm with Sineha

1. Demo route for Loom: pick a US corridor likely to show varied weather (e.g. Denver → Salt Lake City, or Chicago → Minneapolis in winter). Final pick depends on live weather on recording day.
2. Heatmap meaning: risk-score heat (recommended) vs raw precipitation. Risk heat ties directly to the assignment.
3. Spacing choice: auto by route length (recommended) vs user-selectable 10/25/50 toggle (extra UI, only if time).
4. Hosting: free tier choice (see ARCHITECTURE.md) — needs her GitHub + a free hosting account (Render/Railway/Vercel). Account creation is hers.
