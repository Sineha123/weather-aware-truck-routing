"""External API clients: geocoding, routing and weather.

- Geocoding: OpenRouteService when ORS_API_KEY is set, otherwise
  Nominatim (OpenStreetMap) with an identifying user agent.
- Routing: OpenRouteService driving-hgv (truck profile) when a key is
  set, otherwise the public OSRM demo server with alternatives.
- Weather: Open-Meteo hourly forecast (free, no key). Wind is requested
  in mph and precipitation in inches, matching the brief's units.
  Snowfall units are read from the response and converted from cm to
  inches if the API returns cm.
"""

import os
from datetime import timezone

import requests

USER_AGENT = "weather-aware-truck-routing/1.0 (assessment project)"
TIMEOUT = 30


class ServiceError(Exception):
    pass


def _ors_key():
    return os.environ.get("ORS_API_KEY", "").strip()


def geocode(place):
    """Return {label, lat, lng} or raise ServiceError."""
    key = _ors_key()
    if key:
        response = requests.get(
            "https://api.openrouteservice.org/geocode/search",
            params={"api_key": key, "text": place, "size": 1},
            headers={"User-Agent": USER_AGENT},
            timeout=TIMEOUT,
        )
        response.raise_for_status()
        features = response.json().get("features", [])
        if not features:
            raise ServiceError(f"Could not find '{place}'. Check the spelling or add a state, e.g. 'Denver, CO'.")
        lng, lat = features[0]["geometry"]["coordinates"]
        return {"label": features[0]["properties"].get("label", place), "lat": lat, "lng": lng}

    response = requests.get(
        "https://nominatim.openstreetmap.org/search",
        params={"q": place, "format": "jsonv2", "limit": 1},
        headers={"User-Agent": USER_AGENT},
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    results = response.json()
    if not results:
        raise ServiceError(f"Could not find '{place}'. Check the spelling or add a state, e.g. 'Denver, CO'.")
    first = results[0]
    return {
        "label": first.get("display_name", place),
        "lat": float(first["lat"]),
        "lng": float(first["lon"]),
    }


def _decode_polyline(encoded, precision=5):
    """Decode an encoded polyline (ORS uses precision 5 by default)."""
    factor = 10 ** precision
    index = 0
    lat = lng = 0
    points = []
    while index < len(encoded):
        for is_lng in (False, True):
            shift = 0
            result = 0
            while True:
                byte = ord(encoded[index]) - 63
                index += 1
                result |= (byte & 0x1F) << shift
                shift += 5
                if byte < 0x20:
                    break
            delta = ~(result >> 1) if result & 1 else result >> 1
            if is_lng:
                lng += delta
            else:
                lat += delta
        points.append([lat / factor, lng / factor])
    return points


def fetch_routes(origin, destination):
    """Return up to 3 routes: [{geometry [[lat,lng]...], distance_mi, duration_min}]."""
    key = _ors_key()
    if key:
        response = requests.post(
            "https://api.openrouteservice.org/v2/directions/driving-hgv",
            json={
                "coordinates": [
                    [origin["lng"], origin["lat"]],
                    [destination["lng"], destination["lat"]],
                ],
                "alternative_routes": {"target_count": 3, "share_factor": 0.6},
            },
            headers={"Authorization": key, "User-Agent": USER_AGENT},
            timeout=TIMEOUT,
        )
        response.raise_for_status()
        routes = []
        for route in response.json().get("routes", []):
            summary = route["summary"]
            routes.append(
                {
                    "geometry": _decode_polyline(route["geometry"]),
                    "distance_mi": round(summary["distance"] / 1609.344, 1),
                    "duration_min": round(summary["duration"] / 60),
                }
            )
        if routes:
            return routes

    coords = (
        f"{origin['lng']},{origin['lat']};"
        f"{destination['lng']},{destination['lat']}"
    )
    response = requests.get(
        f"https://router.project-osrm.org/route/v1/driving/{coords}",
        params={"alternatives": 3, "overview": "full", "geometries": "geojson"},
        headers={"User-Agent": USER_AGENT},
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    data = response.json()
    if data.get("code") != "Ok" or not data.get("routes"):
        raise ServiceError("No driving route found between those places.")
    routes = []
    for route in data["routes"][:3]:
        geometry = [[lat, lng] for lng, lat in route["geometry"]["coordinates"]]
        routes.append(
            {
                "geometry": geometry,
                "distance_mi": round(route["distance"] / 1609.344, 1),
                "duration_min": round(route["duration"] / 60),
            }
        )
    return routes


def snowfall_to_inches(value, unit):
    if value is None:
        return 0.0
    if unit and "cm" in unit:
        return value / 2.54
    return value


def fetch_weather(points, forecast_days=7):
    """Hourly weather for a list of (lat, lng) points.

    Returns a list (one entry per point) of dicts keyed by ISO hour string
    in UTC: {"2026-12-30T08:00": {wind_mph, rain_in_hr, snow_in_hr, temp_f}}.
    """
    if not points:
        return []
    results = []
    chunk_size = 50
    for start in range(0, len(points), chunk_size):
        chunk = points[start:start + chunk_size]
        response = requests.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": ",".join(str(p[0]) for p in chunk),
                "longitude": ",".join(str(p[1]) for p in chunk),
                "hourly": "wind_speed_10m,rain,snowfall,temperature_2m",
                "wind_speed_unit": "mph",
                "precipitation_unit": "inch",
                "temperature_unit": "fahrenheit",
                "timezone": "UTC",
                "forecast_days": forecast_days,
            },
            headers={"User-Agent": USER_AGENT},
            timeout=TIMEOUT,
        )
        response.raise_for_status()
        payload = response.json()
        locations = payload if isinstance(payload, list) else [payload]
        for location in locations:
            hourly = location.get("hourly", {})
            units = location.get("hourly_units", {})
            snow_unit = units.get("snowfall", "inch")
            by_hour = {}
            times = hourly.get("time", [])
            for i, stamp in enumerate(times):
                by_hour[stamp] = {
                    "wind_mph": (hourly.get("wind_speed_10m") or [None] * len(times))[i] or 0.0,
                    "rain_in_hr": (hourly.get("rain") or [None] * len(times))[i] or 0.0,
                    "snow_in_hr": snowfall_to_inches(
                        (hourly.get("snowfall") or [None] * len(times))[i], snow_unit
                    ),
                    "temp_f": (hourly.get("temperature_2m") or [None] * len(times))[i],
                }
            results.append(by_hour)
    return results


def weather_at(by_hour, moment):
    """Pick the forecast hour nearest to moment (aware datetime, UTC)."""
    if not by_hour:
        return None
    target = moment.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)
    if moment.minute >= 30:
        from datetime import timedelta

        target += timedelta(hours=1)
    return by_hour.get(target.strftime("%Y-%m-%dT%H:%M"))
