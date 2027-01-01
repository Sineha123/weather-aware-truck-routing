const API_BASE = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";

async function request(path, options = {}) {
  const response = await fetch(`${API_BASE}${path}`, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(data.error || "Something went wrong. Please try again.");
  }
  return data;
}

export function planTrip(payload) {
  return request("/api/trips/plan/", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function fetchHeatmap(tripId) {
  return request(`/api/trips/${tripId}/heatmap/`);
}
