# Spotter AI Assessment — Database Schema

Principle: **persist what the user planned and what APIs returned (for cache/reload); compute risk/ranking in code, store results for display.** Small schema, Django ORM, no PostGIS needed (lat/lng as decimals/floats; geometry as JSON).

---

## ER description

```
Trip 1───* RouteOption 1───* Checkpoint
Trip 1───1 HeatmapCache (optional, JSON payload)
GeocodeCache (standalone)
WeatherCache (standalone)
```

- A **Trip** is one plan request (origin, destination, departure, load).
- A Trip has 1–3 **RouteOptions** (whatever routing API really returned).
- A RouteOption has many **Checkpoints** (ordered by mile).
- Caches are standalone lookup tables keyed by normalized inputs.

## Tables

### trips_trip
| Field | Type | Notes |
|---|---|---|
| id | BigAutoField PK | |
| origin_label | CharField(255) | As entered/resolved, e.g. "Denver, CO" |
| origin_lat / origin_lng | FloatField | Geocoded |
| destination_label | CharField(255) | |
| destination_lat / destination_lng | FloatField | |
| departure_at | DateTimeField (UTC) | Display in user's timezone on frontend |
| load_lb | IntegerField | Validated 0–100,000 |
| recommended_route | FK → RouteOption, null, SET_NULL | Set after ranking |
| warnings | JSONField, default list | e.g. ["Only 2 distinct routes found"] |
| created_at | DateTimeField auto_now_add | Index for recent trips |

### trips_routeoption
| Field | Type | Notes |
|---|---|---|
| id | BigAutoField PK | |
| trip | FK → Trip, CASCADE, related_name=routes | Index |
| label | CharField(20) | "Route A/B/C" |
| rank | SmallIntegerField | 1 = recommended |
| distance_mi | FloatField | |
| duration_min | IntegerField | |
| arrival_at | DateTimeField | departure + duration |
| geometry | JSONField | [[lat,lng],…] simplified if huge (cap points, e.g. Douglas-Peucker or stride) |
| severe_mi / high_mi / no_travel_mi | FloatField | Computed at plan time, stored for summary |
| avg_risk | FloatField | Distance-weighted 1–5 |
| spacing_mi | SmallIntegerField | 10/25/50 used for this route |
| provider_ref | CharField(100), blank | Routing provider id/debug, optional |

Unique constraint: (trip, label). Index: (trip, rank).

### trips_checkpoint
| Field | Type | Notes |
|---|---|---|
| id | BigAutoField PK | |
| route | FK → RouteOption, CASCADE, related_name=checkpoints | Index |
| sequence | SmallIntegerField | Order along route |
| mile | FloatField | Distance from origin |
| lat / lng | FloatField | |
| eta | DateTimeField | Estimated arrival at checkpoint |
| wind_mph | FloatField, null | Null if weather unavailable |
| rain_in_hr | FloatField, null | |
| snow_in_hr | FloatField, null | After cm→in conversion |
| temperature_f | FloatField, null | Display only, optional |
| risk_level | CharField(12) | Low/Moderate/High/Severe/No Travel/Unknown; choices + index |
| risk_reason | CharField(255) | e.g. "Wind 48 mph with 35,000 lb load → No Travel" |

Unique constraint: (route, sequence). Index: (route, mile).

### trips_heatmapcache
| Field | Type | Notes |
|---|---|---|
| id | BigAutoField PK | |
| trip | OneToOne → Trip, CASCADE | |
| payload | JSONField | {hours:[{offset, at, points:[[lat,lng,intensity],…]}]} 0–48h |
| created_at | DateTimeField auto_now_add | Regenerate if stale (>1h) and re-requested |

### services_geocodecache
| Field | Type | Notes |
|---|---|---|
| id | BigAutoField PK | |
| query_normalized | CharField(255), unique, index | lowercased, trimmed |
| label | CharField(255) | Resolved display name |
| lat / lng | FloatField | |
| provider | CharField(30) | nominatim/ors |
| created_at | DateTimeField auto_now_add | |

### services_weathercache
| Field | Type | Notes |
|---|---|---|
| id | BigAutoField PK | |
| lat_rounded / lng_rounded | DecimalField(6,2) | ~1 km grid; part of key |
| forecast_hour | DateTimeField | Hour bucket (UTC); part of key |
| wind_mph / rain_in_hr / snow_in_hr / temperature_f | FloatField, null | Converted units stored |
| fetched_at | DateTimeField auto_now_add | TTL check ~1h |

Unique constraint + index: (lat_rounded, lng_rounded, forecast_hour).

## Persisted vs computed on the fly

| Data | Persist? | Why |
|---|---|---|
| Trip inputs, routes, checkpoints, risk, summaries | Yes | Reload/share trip, Loom stability, history later |
| Heatmap grid | Yes (cache JSON) | Expensive to recompute; slider needs all 49h instantly |
| Geocode + weather responses | Yes (cache tables) | API politeness/limits, speed, demo reliability |
| Risk classification / ranking | Computed in code at plan time, results stored | Logic stays testable; stored values freeze what user saw |
| Slider hour view, map emphasis, selected route | Frontend only | Pure UI state |
| Live re-forecast on reload | No (v1) | Show planned snapshot + created_at; "Re-plan" button creates new trip if time |

## Notes

- No user/auth tables (spec doesn't require accounts).
- Geometry JSON can be large for cross-country routes: simplify polyline before storing (keep visual fidelity, cap ~1,000 points/route).
- All datetimes UTC in DB; frontend formats local.
- Migrations from day one; seed/demo data not required (real API demo is stronger).
- SQLite locally; same models work on Postgres host without changes.
