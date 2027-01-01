import { Fragment, useEffect } from "react";
import {
  CircleMarker,
  MapContainer,
  Marker,
  Polyline,
  Popup,
  ScaleControl,
  TileLayer,
  useMap,
} from "react-leaflet";
import L from "leaflet";
import "leaflet.heat";

export const RISK_COLORS = {
  Low: "#2e9e5b",
  Moderate: "#e6b800",
  High: "#ef7d1a",
  Severe: "#d92b2b",
  "No Travel": "#7a1030",
  Unknown: "#8a8f98",
};

function FitBounds({ trip }) {
  const map = useMap();
  useEffect(() => {
    if (!trip) return;
    const points = trip.routes.flatMap((route) => route.geometry);
    if (points.length) map.fitBounds(points, { padding: [30, 30] });
  }, [trip, map]);
  return null;
}

function HeatLayer({ points, visible }) {
  const map = useMap();
  useEffect(() => {
    if (!visible || !points.length) return undefined;
    const layer = L.heatLayer(points, {
      radius: 28,
      blur: 22,
      maxZoom: 10,
      minOpacity: 0.25,
      gradient: {
        0.0: "#2e9e5b",
        0.25: "#e6b800",
        0.5: "#ef7d1a",
        0.75: "#d92b2b",
        1.0: "#7a1030",
      },
    });
    layer.addTo(map);
    return () => {
      map.removeLayer(layer);
    };
  }, [map, points, visible]);
  return null;
}

function formatEta(iso) {
  return new Date(iso).toLocaleString([], {
    weekday: "short",
    hour: "numeric",
    minute: "2-digit",
  });
}

export default function MapView({ trip, selectedRouteId, onSelectRoute, heatPoints, showHeat }) {
  return (
    <MapContainer center={[39.5, -98.35]} zoom={4} className="map" scrollWheelZoom>
      <TileLayer
        attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
        url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
      />
      <ScaleControl position="bottomleft" imperial metric={false} />
      <FitBounds trip={trip} />
      <HeatLayer points={heatPoints} visible={showHeat} />
      {trip && (
        <>
          <Marker position={[trip.origin.lat, trip.origin.lng]}>
            <Popup>Origin: {trip.origin.label}</Popup>
          </Marker>
          <Marker position={[trip.destination.lat, trip.destination.lng]}>
            <Popup>Destination: {trip.destination.label}</Popup>
          </Marker>
          {trip.routes.map((route) => {
            const selected = route.id === selectedRouteId;
            const recommended = route.id === trip.recommended_route_id;
            return (
              <Fragment key={route.id}>
                {/* soft white glow under the recommended route */}
                {recommended && (
                  <Polyline key={`${route.id}-glow`} positions={route.geometry}
                    pathOptions={{ color: "#ffffff", weight: selected ? 15 : 12, opacity: 0.20, lineCap: "round" }} />
                )}
                <Polyline
                  key={route.id}
                  positions={route.geometry}
                  pathOptions={{
                    color: recommended ? "#ffffff" : "#8b8f98",
                    weight: selected ? 6 : recommended ? 5 : 3.5,
                    opacity: selected || recommended ? 0.97 : 0.55,
                    lineCap: "round",
                  }}
                  eventHandlers={{ click: () => onSelectRoute(route.id) }}
                />
                {/* animated light travelling along the selected route */}
                {selected && (
                  <Polyline key={`${route.id}-flow`} positions={route.geometry} className="route-flow"
                    pathOptions={{ color: "#ffffff", weight: 3, opacity: 0.9, lineCap: "round" }} />
                )}
              </Fragment>
            );
          })}
          {trip.routes
            .filter((route) => route.id === selectedRouteId)
            .flatMap((route) =>
              route.checkpoints.map((cp) => (
                <CircleMarker
                  key={`${route.id}-${cp.mile}`}
                  center={[cp.lat, cp.lng]}
                  radius={7}
                  pathOptions={{
                    color: "#ffffff",
                    weight: 2,
                    fillColor: RISK_COLORS[cp.risk] || RISK_COLORS.Unknown,
                    fillOpacity: 0.95,
                  }}
                >
                  <Popup>
                    <strong>Mile {cp.mile}</strong> · ETA {formatEta(cp.eta)}
                    <br />
                    Risk: <strong>{cp.risk}</strong> — {cp.reason}
                    <br />
                    Wind {cp.wind_mph ?? "—"} mph · Rain {cp.rain_in_hr ?? "—"} in/hr ·
                    Snow {cp.snow_in_hr ?? "—"} in/hr
                    {cp.temp_f != null && (
                      <>
                        <br />
                        Temp {Math.round(cp.temp_f)}°F
                      </>
                    )}
                  </Popup>
                </CircleMarker>
              ))
            )}
        </>
      )}
    </MapContainer>
  );
}
