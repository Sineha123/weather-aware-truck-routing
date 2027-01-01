# Spotter AI Assessment — UI Design Spec (no code yet)

Goal: a dispatcher-grade planning screen — map-first, risk readable at a glance, slider buttery smooth. Desktop-first, responsive down to mobile.

---

## 1. Layout

```
┌──────────────────────────────────────────────────────────────┐
│ Header: "Spotter Route Planner" + tagline                    │
│         Weather-Aware Truck Routing                          │
├───────────────┬──────────────────────────────────────────────┤
│ LEFT PANEL    │ MAP (Leaflet, OSM tiles)                     │
│ Trip form     │  3 routes, checkpoints, heatmap              │
│ Route cards   │                                              │
│ Risk legend   │  ┌────────────────────────────────────────┐  │
│               │  │ Forecast slider 0–48h + date/time     │  │
│               │  └────────────────────────────────────────┘  │
├───────────────┴──────────────────────────────────────────────┤
│ Footer: data attributions (OSM, Open-Meteo, ORS)             │
└──────────────────────────────────────────────────────────────┘
```

- Desktop (≥1024px): left panel ~360px fixed, map fills rest, full viewport height.
- Mobile (<768px): stacked — form on top, map 55vh, route cards below, slider sticky above map bottom. Nothing overlaps; tap targets ≥44px.
- Empty state (before first plan): map centered on continental US, panel shows form + short "how it works" (3 bullets) + example route button ("Try Denver → Salt Lake City") — great for evaluators/Loom.

## 2. Trip form

Fields: Origin, Destination (text inputs, geocode on submit — no autocomplete if Nominatim; autocomplete only if ORS geocoding), Departure date+time (datetime-local, default tomorrow 08:00 local), Load weight (number, lb, with quick hint "e.g. 35000").
- Swap origin/destination button.
- Validation inline: required, load 0–100,000, departure not >7 days out (forecast limit message), origin ≠ destination.
- Submit button: "Plan safest route". Loading: button spinner + map overlay "Fetching routes & weather…" (cold-start friendly message if >5s: "Waking server, one moment…").
- Errors: banner in panel, plain language ("Couldn't find 'Xyz'. Check spelling or add state, e.g. 'Denver, CO'.").

## 3. Map view

- Tiles: OSM standard, attribution visible.
- Routes: 3 polylines. Recommended = bold (weight 6) teal/blue; alternatives = thinner (4), muted grey-blue, slightly transparent. Selected route (clicked card/polyline) gets emphasis; others dim further.
- Origin pin (green flag/dot), destination pin (dark pin), labels on hover.
- Checkpoints: circle markers filled by risk color, white border; size ~10px, recommended route's checkpoints full opacity, others smaller/faded until selected.
- Checkpoint popup: "Mile 150 · ETA Tue 11:40 AM · Risk: High — Wind 38 mph · Rain 0.12 in/hr · Snow 0 · Temp 41°F".
- Fit bounds to all routes on result; zoom controls top-right; scale control bottom-left (miles).
- Heatmap toggle (on by default after plan? Decide: ON, since it's a headline feature; toggle to compare). Heat layer under polylines/markers, above tiles.

## 4. Risk colors (consistent everywhere: markers, cards, legend, heatmap)

| Level | Color | Hex (starting point) |
|---|---|---|
| Low | Green | #2e9e5b |
| Moderate | Yellow/amber | #e6b800 (dark text on chips) |
| High | Orange | #ef7d1a |
| Severe | Red | #d92b2b |
| No Travel | Dark maroon/purple | #7a1030 (with ⛔-style label in text, not emoji-dependent) |
| Unknown | Grey | #8a8f98 |

Never color alone: every chip/marker popup also carries text label (accessibility + print/Loom clarity).

## 5. Route cards

One card per route, ranked order, recommended first with badge "★ Recommended — safest".
Contents: Route A/B/C, distance mi, drive time, arrival date/time, risk summary chips (Severe mi, High mi, No Travel mi if >0 in maroon), average risk label, worst segment callout ("Worst: Mile 200, Severe — snow 2.4 in/hr").
- Click card → select route on map + expand checkpoint list (scrollable mini-table: mile, ETA, risk chip, reason). Checkpoint row click → pan map + open popup.
- If all routes have No Travel: red banner above cards "All routes have No Travel conditions. Consider delaying departure." + still show ranking.
- If <3 routes: honest note chip "Only N distinct routes available for this trip."

## 6. Heatmap + 0–48h slider

- Slider bar overlaid bottom of map (desktop) / below map (mobile): range 0–48, step 1h, label shows "+14h · Wed Dec 31, 10:00 PM" (departure + offset, local time).
- Behavior: drag = instant heat update from prefetched data (no network). Play/pause button animates 0→48 (nice-to-have; cut if time).
- Legend next to slider: gradient bar Low → No Travel with caption "Heat = weather risk along corridor".
- Default slider position: 0 (departure). Marker/note when slider hour passes selected route's arrival ("Trip ends +9h" tick) — helps driver read relevance. (Nice detail, cheap.)
- Performance rules: canvas heat layer, capped grid points, radius scales with zoom, no re-render of polylines on slider move.

## 7. Design system notes

- Font: system sans or Inter; headings semibold. Base 15–16px.
- Palette: slate/ink text #17202a, panel white, subtle borders #e3e8ee, primary teal #0e7c86 (matches Sineha's WeSign teal family without copying logo), accent coral #ff6b4a sparingly (recommended badge / CTA hover). Risk colors above are functional, not brand.
- Cards: 12px radius, soft shadow, 16px padding. Chips pill-shaped.
- Spacing scale 4/8/12/16/24. No clutter: correctness/clarity over decoration (per PDF).
- Dark mode: skip (time); map tiles are light, keep UI light and consistent.

## 8. States checklist (must all exist)

Empty (example button) · Loading (form + map overlay) · Success (3 routes) · Partial (1–2 routes, warning) · All No Travel banner · Geocode not found · Weather unavailable (routes shown, grey checkpoints, banner) · Server cold-start/waking · Mobile stacked layout.

## 9. Loom-friendly touches

- Example route button loads a corridor with visible risk variety.
- Recommended badge + worst-segment callout tell the story without narration.
- Slider label with real date/time makes heatmap meaning obvious on video.
- Footer attributions visible (professional + license-correct).
