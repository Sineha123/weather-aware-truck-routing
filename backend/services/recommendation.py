"""Route summary metrics and recommendation ranking.

Ranking follows the brief's priority order, with No Travel miles ranked
before Severe miles (No Travel means do not go, so it is worse than Severe):

1. Fewest No Travel miles
2. Fewest Severe miles
3. Fewest High miles
4. Lowest average risk (distance-weighted, Low=1 ... No Travel=5)
5. Shortest travel time
"""

from .risk import LEVELS, SCORE


def summarize(checkpoints):
    """Compute summary metrics from checkpoints.

    Each checkpoint needs: segment_mi (miles it represents), risk, score.
    Checkpoints with risk "Unknown" are excluded from the average and
    counted separately.
    """
    miles = {level: 0.0 for level in LEVELS}
    weighted = 0.0
    known_mi = 0.0
    unknown_mi = 0.0
    worst = None
    for cp in checkpoints:
        segment = cp.get("segment_mi", 0.0)
        if cp["risk"] == "Unknown":
            unknown_mi += segment
            continue
        miles[cp["risk"]] += segment
        weighted += cp["score"] * segment
        known_mi += segment
        if worst is None or cp["score"] > worst["score"]:
            worst = cp
    avg = round(weighted / known_mi, 2) if known_mi else None
    avg_label = None
    if avg is not None:
        avg_label = LEVELS[min(4, max(0, round(avg) - 1))]
    return {
        "no_travel_mi": round(miles["No Travel"], 1),
        "severe_mi": round(miles["Severe"], 1),
        "high_mi": round(miles["High"], 1),
        "moderate_mi": round(miles["Moderate"], 1),
        "low_mi": round(miles["Low"], 1),
        "unknown_mi": round(unknown_mi, 1),
        "avg_risk": avg,
        "avg_risk_label": avg_label,
        "worst_checkpoint": (
            {
                "mile": worst["mile"],
                "risk": worst["risk"],
                "reason": worst["reason"],
            }
            if worst
            else None
        ),
    }


def rank_routes(routes):
    """Sort route dicts best-first. Each route needs summary + duration_min."""
    def key(route):
        summary = route["summary"]
        avg = summary["avg_risk"]
        return (
            summary["no_travel_mi"],
            summary["severe_mi"],
            summary["high_mi"],
            avg if avg is not None else 99,
            route["duration_min"],
        )

    return sorted(routes, key=key)
