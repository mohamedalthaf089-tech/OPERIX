const TOKEN_KEY = 'operix_auth_token';

export function getStoredToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setStoredToken(token: string | null): void {
  if (token) {
    localStorage.setItem(TOKEN_KEY, token);
  } else {
    localStorage.removeItem(TOKEN_KEY);
  }
}

export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}

let sessionEnded: (message: string) => void = () => {};

/** Sets what happens when the backend no longer accepts the session: it is too old, or access was removed. */
export function onSessionEnded(handler: (message: string) => void): void {
  sessionEnded = handler;
}

async function send(path: string, options: RequestInit, token: string | null): Promise<Response> {
  const headers = new Headers(options.headers || {});
  if (!headers.has('Content-Type') && options.body) {
    headers.set('Content-Type', 'application/json');
  }
  if (token) {
    headers.set('Authorization', `Bearer ${token}`);
  }

  const response = await fetch(path, { ...options, headers });
  if (response.ok) return response;

  let message = `Request failed (${response.status})`;
  try {
    const errData = await response.json();
    if (typeof errData.detail === 'string') {
      message = errData.detail;
    } else if (Array.isArray(errData.detail) && errData.detail[0]?.msg) {
      message = errData.detail[0].msg;
    }
  } catch {
    // keep default message
  }
  throw new ApiError(message, response.status);
}

/** For the sign-in screen. A wrong password there must not count as the end of a session. */
export async function publicRequest<T>(path: string, options: RequestInit = {}): Promise<T> {
  const response = await send(path, options, null);
  return response.json() as Promise<T>;
}

/** Sends the session along, and returns to the sign-in screen when the backend no longer accepts it. */
export async function sessionRequest(path: string, options: RequestInit = {}): Promise<Response> {
  const token = getStoredToken();
  try {
    return await send(path, options, token);
  } catch (err) {
    // A late answer must not end a session that was started since then.
    if (err instanceof ApiError && err.status === 401 && token === getStoredToken()) {
      setStoredToken(null);
      sessionEnded(err.message);
    }
    throw err;
  }
}

export async function apiRequest<T>(path: string, options: RequestInit = {}): Promise<T> {
  const response = await sessionRequest(path, options);
  return response.json() as Promise<T>;
}

export async function downloadCsvReport(reportType: string): Promise<void> {
  const res = await sessionRequest(`/api/reports/export/csv?report_type=${encodeURIComponent(reportType)}`);
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `operix-${reportType}-report.csv`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}
