"""Departure-time optimizer.

Re-scores the already-fetched routes at shifted departure times, reusing
the same hourly weather payload (no extra API calls). For each offset the
best route (same ranking rules as the main recommendation) is reported, so
the driver can see whether leaving earlier or later avoids the worst
weather. Offsets whose checkpoints fall outside the forecast are skipped
rather than guessed.
"""

from datetime import timedelta

from . import clients, recommendation, risk

DEFAULT_OFFSETS_HOURS = (-6, -3, 0, 3, 6, 9, 12, 18, 24)


def _score_route_at(route, offset_hours, load_lb):
    """Summary for one route if departure shifts by offset_hours.

    route checkpoints must carry "_weather" (hourly dict from
    clients.fetch_weather). Returns None if any checkpoint has no
    forecast at the shifted ETA.
    """
    shifted = []
    for cp in route["checkpoints"]:
        eta = cp["eta"] + timedelta(hours=offset_hours)
        reading = clients.weather_at(cp.get("_weather") or {}, eta)
        if reading is None:
            return None
        verdict = risk.classify(
            reading["wind_mph"], reading["rain_in_hr"], reading["snow_in_hr"], load_lb
        )
        shifted.append(
            {
                "mile": cp["mile"],
                "segment_mi": cp["segment_mi"],
                "risk": verdict["risk"],
                "score": verdict["score"],
                "reason": verdict["reason"],
            }
        )
    return recommendation.summarize(shifted)


def departure_windows(routes, departure_at, load_lb, offsets=DEFAULT_OFFSETS_HOURS):
    """Best-route risk for each departure offset.

    routes: planned route dicts with duration_min + checkpoints (each with
    eta, segment_mi, mile and "_weather"). Returns a list of window dicts
    plus marks the safest window. The 0-offset window mirrors the plan
    itself, which anchors the comparison honestly.
    """
    windows = []
    for offset in offsets:
        candidates = []
        for route in routes:
            summary = _score_route_at(route, offset, load_lb)
            if summary is None:
                continue
            candidates.append(
                {"duration_min": route["duration_min"], "summary": summary}
            )
        if not candidates:
            continue
        best = recommendation.rank_routes(candidates)[0]
        s = best["summary"]
        windows.append(
            {
                "offset_hours": offset,
                "departure_at": (departure_at + timedelta(hours=offset)).isoformat(),
                "avg_risk": s["avg_risk"],
                "avg_risk_label": s["avg_risk_label"],
                "high_plus_mi": round(
                    s["high_mi"] + s["severe_mi"] + s["no_travel_mi"], 1
                ),
                "no_travel_mi": s["no_travel_mi"],
                "severe_mi": s["severe_mi"],
                "is_current": offset == 0,
                "is_best": False,
            }
        )
    if windows:
        def key(w):
            return (
                w["no_travel_mi"],
                w["severe_mi"],
                w["high_plus_mi"],
                w["avg_risk"] if w["avg_risk"] is not None else 99,
                abs(w["offset_hours"]),
            )

        min(windows, key=key)["is_best"] = True
    return windows
