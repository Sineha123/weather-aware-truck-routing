"""Risk classification engine.

Thresholds are taken exactly from the assessment brief:

    Condition   Low        Moderate     High         Severe       No Travel
    Wind        <25 mph    25-34        35-44        45-54        >=55 mph
    Rain        <0.10      0.10-0.25    0.25-0.50    0.50-1.00    >1.00 in/hr
    Snow        <0.5       0.5-1.0      1.0-2.0      2.0-3.0      >3.0 in/hr

Load rules (wind only):
    - wind >= 55 mph                     -> No Travel for any load
    - wind 45-54 mph and load > 30,000   -> No Travel
    - wind 35-44 mph and load > 40,000   -> Severe

Checkpoint risk is the worst of wind (after load adjustment), rain and snow.
Boundary values belong to the higher band (e.g. wind 25.0 is Moderate,
rain 0.10 is Moderate), except the top of the Severe band for rain/snow:
rain exactly 1.00 and snow exactly 3.0 are Severe, No Travel is strictly
above those values, matching the ranges in the brief.
"""

LEVELS = ["Low", "Moderate", "High", "Severe", "No Travel"]
SCORE = {name: index + 1 for index, name in enumerate(LEVELS)}


def _band(value, cut_points):
    """Return level name for value given ascending cut points.

    cut_points[i] is the lower bound of LEVELS[i + 1].
    """
    level = LEVELS[0]
    for index, cut in enumerate(cut_points):
        if value >= cut:
            level = LEVELS[index + 1]
    return level


def wind_risk(wind_mph, load_lb=0):
    level = _band(wind_mph, [25, 35, 45, 55])
    if 45 <= wind_mph < 55 and load_lb > 30000:
        level = "No Travel"
    elif 35 <= wind_mph < 45 and load_lb > 40000:
        level = "Severe"
    return level


def rain_risk(rain_in_hr):
    if rain_in_hr > 1.00:
        return "No Travel"
    return _band(rain_in_hr, [0.10, 0.25, 0.50])


def snow_risk(snow_in_hr):
    if snow_in_hr > 3.0:
        return "No Travel"
    return _band(snow_in_hr, [0.5, 1.0, 2.0])


def classify(wind_mph, rain_in_hr, snow_in_hr, load_lb=0):
    """Classify one checkpoint. Returns dict with risk, score and reason."""
    parts = [
        ("Wind", wind_mph, "mph", wind_risk(wind_mph, load_lb)),
        ("Rain", rain_in_hr, "in/hr", rain_risk(rain_in_hr)),
        ("Snow", snow_in_hr, "in/hr", snow_risk(snow_in_hr)),
    ]
    worst = max(parts, key=lambda part: SCORE[part[3]])
    name, value, unit, level = worst
    reason = f"{name} {value:g} {unit}"
    if name == "Wind" and load_lb:
        if 45 <= wind_mph < 55 and load_lb > 30000:
            reason += f" with {load_lb:,.0f} lb load"
        elif 35 <= wind_mph < 45 and load_lb > 40000:
            reason += f" with {load_lb:,.0f} lb load"
    return {"risk": level, "score": SCORE[level], "reason": reason}
