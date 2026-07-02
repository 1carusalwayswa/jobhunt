const BASE = "/api";

export async function apiFetch<T>(
  path: string,
  options?: RequestInit
): Promise<T> {
  const resp = await fetch(`${BASE}${path}`, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  if (!resp.ok) {
    let message = `API error: ${resp.status}`;
    try {
      const data = await resp.json();
      if (typeof data?.error === "string") message = data.error;
      else if (typeof data?.detail === "string") message = data.detail;
    } catch {
      // non-JSON error body — keep the status message
    }
    throw new Error(message);
  }
  return resp.json();
}

export function apiPut<T>(path: string, body: unknown): Promise<T> {
  return apiFetch(path, { method: "PUT", body: JSON.stringify(body) });
}

export function apiPost<T>(path: string, body: unknown): Promise<T> {
  return apiFetch(path, { method: "POST", body: JSON.stringify(body) });
}

export function apiDelete<T>(path: string): Promise<T> {
  return apiFetch(path, { method: "DELETE" });
}
