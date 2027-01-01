import logging
from datetime import timedelta

logger = logging.getLogger(__name__)

from django.db import DatabaseError
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework.decorators import api_view
from rest_framework.response import Response

from services import clients, optimizer, recommendation, risk, sampling
from services.clients import ServiceError

from .models import Checkpoint, GeocodeCache, RouteOption, Trip


@api_view(["GET"])
def health(request):
    return Response({"status": "ok"})


def _geocode_cached(place):
    """Geocode with a best-effort database cache.

    The cache must never break trip planning: if its table is missing
    (for example, migrations have not run yet on a fresh deploy) or the
    database is briefly unavailable, fall through to the live geocoder
    and skip caching the result.
    """
    key = place.strip().lower()
    try:
        cached = GeocodeCache.objects.filter(query=key).first()
    except DatabaseError:
        logger.warning("Geocode cache read failed; geocoding without cache", exc_info=True)
        cached = None
    if cached:
        return {"label": cached.label, "lat": cached.lat, "lng": cached.lng}
    result = clients.geocode(place)
    try:
        GeocodeCache.objects.update_or_create(
            query=key,
            defaults={"label": result["label"], "lat": result["lat"], "lng": result["lng"]},
        )
    except DatabaseError:
        logger.warning("Geocode cache write failed; result not cached", exc_info=True)
    return result


def _serialize_trip(trip):
    routes = []
    for route in trip.routes.all().order_by("id"):
        checkpoints = [
            {
                "mile": cp.mile,
                "lat": cp.lat,
                "lng": cp.lng,
                "eta": cp.eta.isoformat(),
                "segment_mi": cp.segment_mi,
                "wind_mph": cp.wind_mph,
                "rain_in_hr": cp.rain_in_hr,
                "snow_in_hr": cp.snow_in_hr,
                "temp_f": cp.temp_f,
                "risk": cp.risk,
                "score": cp.score,
                "reason": cp.reason,
            }
            for cp in route.checkpoints.all().order_by("mile")
        ]
        routes.append(
            {
                "id": route.id,
                "label": route.label,
                "distance_mi": route.distance_mi,
                "duration_min": route.duration_min,
                "arrival_at": route.arrival_at.isoformat(),
                "geometry": route.geometry,
                "summary": route.summary,
                "checkpoints": checkpoints,
            }
        )
    return {
        "trip_id": trip.id,
        "origin": {"label": trip.origin_label, "lat": trip.origin_lat, "lng": trip.origin_lng},
        "destination": {
            "label": trip.destination_label,
            "lat": trip.destination_lat,
            "lng": trip.destination_lng,
        },
        "departure_at": trip.departure_at.isoformat(),
        "load_lb": trip.load_lb,
        "recommended_route_id": trip.recommended_route_id,
        "routes": routes,
        "warnings": trip.warnings,
    }


@api_view(["POST"])
def plan_trip(request):
    origin_text = (request.data.get("origin") or "").strip()
    destination_text = (request.data.get("destination") or "").strip()
    departure_raw = request.data.get("departure_at") or ""
    try:
        load_lb = float(request.data.get("load_lb") or 0)
    except (TypeError, ValueError):
        return Response({"error": "Load weight must be a number (lb)."}, status=400)

    if len(origin_text) > 200 or len(destination_text) > 200:
        return Response({"error": "Origin and destination must be under 200 characters."}, status=400)
    if not origin_text or not destination_text:
        return Response({"error": "Origin and destination are required."}, status=400)
    if origin_text.lower() == destination_text.lower():
        return Response({"error": "Origin and destination must be different."}, status=400)
    if load_lb < 0 or load_lb > 100000:
        return Response({"error": "Load weight must be between 0 and 100,000 lb."}, status=400)

    departure_at = parse_datetime(departure_raw)
    if departure_at is None:
        return Response({"error": "Departure date/time is required."}, status=400)
    if timezone.is_naive(departure_at):
        departure_at = timezone.make_aware(departure_at, timezone.utc)
    now = timezone.now()
    if departure_at > now + timedelta(days=7):
        return Response(
            {"error": "Departure is too far ahead. Weather forecast covers the next 7 days."},
            status=400,
        )
    if departure_at < now - timedelta(hours=6):
        return Response(
            {"error": "Departure time is in the past. Pick a future departure time."},
            status=400,
        )

    warnings = []
    try:
        origin = _geocode_cached(origin_text)
        destination = _geocode_cached(destination_text)
        raw_routes = clients.fetch_routes(origin, destination)
    except ServiceError as exc:
        return Response({"error": str(exc)}, status=400)
    except Exception:
        logger.exception("Trip planning failed for %r -> %r", origin_text, destination_text)
        return Response(
            {"error": "Routing service is unavailable right now. Please try again."},
            status=502,
        )

    if len(raw_routes) < 3:
        warnings.append(f"Only {len(raw_routes)} distinct route(s) available for this trip.")

    # Build checkpoints for every route, then batch one weather request.
    planned = []
    all_points = []
    for raw in raw_routes:
        checkpoints = sampling.build_checkpoints(
            raw["geometry"], raw["distance_mi"], raw["duration_min"], departure_at
        )
        planned.append({**raw, "checkpoints": checkpoints})
        all_points.extend((cp["lat"], cp["lng"]) for cp in checkpoints)

    weather_available = True
    try:
        weather = clients.fetch_weather(all_points)
    except Exception:
        weather = [{} for _ in all_points]
        weather_available = False
        warnings.append("Weather service is unavailable. Routes are shown without weather risk.")

    index = 0
    for route in planned:
        for cp in route["checkpoints"]:
            cp["_weather"] = weather[index] if weather_available else {}
            reading = clients.weather_at(weather[index], cp["eta"]) if weather_available else None
            index += 1
            if reading is None:
                cp.update(
                    wind_mph=None, rain_in_hr=None, snow_in_hr=None, temp_f=None,
                    risk="Unknown", score=None, reason="Weather unavailable",
                )
            else:
                verdict = risk.classify(
                    reading["wind_mph"], reading["rain_in_hr"], reading["snow_in_hr"], load_lb
                )
                cp.update(
                    wind_mph=round(reading["wind_mph"], 1),
                    rain_in_hr=round(reading["rain_in_hr"], 3),
                    snow_in_hr=round(reading["snow_in_hr"], 3),
                    temp_f=reading["temp_f"],
                    **verdict,
                )
        route["summary"] = recommendation.summarize(route["checkpoints"])
        route["arrival_at"] = departure_at + timedelta(minutes=route["duration_min"])

    ranked = recommendation.rank_routes(planned)
    if ranked and all(r["summary"]["no_travel_mi"] > 0 for r in ranked):
        warnings.append("All routes have No Travel conditions. Consider delaying departure.")

    trip = Trip.objects.create(
        origin_label=origin["label"], origin_lat=origin["lat"], origin_lng=origin["lng"],
        destination_label=destination["label"],
        destination_lat=destination["lat"], destination_lng=destination["lng"],
        departure_at=departure_at, load_lb=load_lb, warnings=warnings,
    )
    labels = ["Route A", "Route B", "Route C"]
    recommended_id = None
    for position, route in enumerate(ranked):
        saved = RouteOption.objects.create(
            trip=trip, label=labels[position], distance_mi=route["distance_mi"],
            duration_min=route["duration_min"], arrival_at=route["arrival_at"],
            geometry=route["geometry"], summary=route["summary"],
        )
        if position == 0:
            recommended_id = saved.id
        Checkpoint.objects.bulk_create(
            [
                Checkpoint(
                    route=saved, mile=cp["mile"], lat=cp["lat"], lng=cp["lng"],
                    eta=cp["eta"], segment_mi=cp["segment_mi"],
                    wind_mph=cp["wind_mph"], rain_in_hr=cp["rain_in_hr"],
                    snow_in_hr=cp["snow_in_hr"], temp_f=cp["temp_f"],
                    risk=cp["risk"], score=cp["score"], reason=cp["reason"],
                )
                for cp in route["checkpoints"]
            ]
        )
    trip.recommended_route_id = recommended_id
    trip.save(update_fields=["recommended_route_id"])
    payload = _serialize_trip(trip)
    # Departure optimizer reuses the same weather payload: no extra calls.
    payload["departure_windows"] = (
        optimizer.departure_windows(planned, departure_at, load_lb)
        if weather_available
        else []
    )
    return Response(payload, status=201)


@api_view(["GET"])
def get_trip(request, trip_id):
    trip = Trip.objects.filter(id=trip_id).first()
    if not trip:
        return Response({"error": "Trip not found."}, status=404)
    return Response(_serialize_trip(trip))


@api_view(["GET"])
def get_heatmap(request, trip_id):
    """Risk heat along the corridor for 0-48 hours from departure.

    Grid points are sampled along every route (plus small side offsets).
    All 49 hours come back in one payload so the slider never refetches.
    """
    trip = Trip.objects.filter(id=trip_id).first()
    if not trip:
        return Response({"error": "Trip not found."}, status=404)
    if trip.heatmap:
        return Response(trip.heatmap)

    points = []
    seen = set()
    for route in trip.routes.all():
        cumulative = sampling.cumulative_distances(route.geometry)
        mile = 0.0
        while mile <= route.distance_mi:
            lat, lng = sampling.point_at_mile(route.geometry, cumulative, mile)
            for offset in (0.0, 0.12, -0.12):
                key = (round(lat + offset, 2), round(lng, 2))
                if key not in seen:
                    seen.add(key)
                    points.append((round(lat + offset, 4), round(lng, 4)))
            mile += 20
    points = points[:400]

    try:
        weather = clients.fetch_weather(points)
    except Exception:
        return Response(
            {"error": "Weather service is unavailable for the heatmap."}, status=502
        )

    hours = []
    for offset in range(49):
        moment = trip.departure_at + timedelta(hours=offset)
        heat_points = []
        for (lat, lng), by_hour in zip(points, weather):
            reading = clients.weather_at(by_hour, moment)
            if reading is None:
                continue
            verdict = risk.classify(
                reading["wind_mph"], reading["rain_in_hr"], reading["snow_in_hr"], trip.load_lb
            )
            intensity = round((verdict["score"] - 1) / 4, 2)
            heat_points.append([lat, lng, intensity])
        hours.append({"hour_offset": offset, "at": moment.isoformat(), "points": heat_points})

    payload = {"trip_id": trip.id, "departure_at": trip.departure_at.isoformat(), "hours": hours}
    trip.heatmap = payload
    trip.save(update_fields=["heatmap"])
    return Response(payload)
