// Fetch wrapper: CSRF header, JSON handling and consistent error objects.
const csrf = () => document.querySelector('meta[name="csrf-token"]')?.content || "";

export class ApiError extends Error {
  constructor(message, { status = 0, field = null } = {}) {
    super(message);
    this.status = status;
    this.field = field;
  }
}

export async function api(url, { method = "GET", body, form, signal } = {}) {
  const headers = { Accept: "application/json", "X-CSRFToken": csrf() };
  let payload;
  if (form) payload = form; // FormData: browser sets multipart boundary
  else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }
  let res;
  try {
    res = await fetch(url, { method, headers, body: payload, signal, credentials: "same-origin" });
  } catch (err) {
    if (err.name === "AbortError") throw err;
    throw new ApiError("Network error - check your connection and try again.");
  }
  let data = null;
  try {
    data = await res.json();
  } catch {
    /* non-JSON (e.g. proxy error page) */
  }
  if (!res.ok || !data || data.ok === false) {
    const message = data?.error || (res.status === 413 ? "The file is too large." : `Request failed (${res.status}).`);
    throw new ApiError(message, { status: res.status, field: data?.field || null });
  }
  return data;
}

export const get = (url, opts) => api(url, { ...opts, method: "GET" });
export const post = (url, body) => api(url, { method: "POST", body });
export const put = (url, body) => api(url, { method: "PUT", body });
export const patch = (url, body) => api(url, { method: "PATCH", body });
export const del = (url, body) => api(url, { method: "DELETE", body });
export const upload = (url, form) => api(url, { method: "POST", form });
