/** The only place that talks to the Python API. Paths and replies are checked against schema.d.ts. */
import createClient from "openapi-fetch";
import type { components, paths } from "./schema";

export type Account = components["schemas"]["Account"];
export type Role = Account["role"];

// ---------- The login token ----------
// sessionStorage: survives a page reload, and is gone when the tab is closed.
const KEY = "logistics-token";
export const getToken = () => sessionStorage.getItem(KEY);
export const setToken = (token: string | null) =>
  token ? sessionStorage.setItem(KEY, token) : sessionStorage.removeItem(KEY);

let whenRefused = () => {};
/** Choose what happens when the server no longer accepts the token. */
export const onRefused = (action: () => void) => {
  whenRefused = action;
};

// ---------- Calls ----------
export const api = createClient<paths>({
  baseUrl: window.location.origin,
  fetch: (request) => fetch(request),
});

api.use({
  onRequest({ request }) {
    const token = getToken();
    if (token) request.headers.set("Authorization", `Bearer ${token}`);
    return request;
  },
  onResponse({ request, response }) {
    // Compare tokens: a late answer to an old login must not end the new one.
    const token = getToken();
    if (response.status === 401 && token && request.headers.get("Authorization") === `Bearer ${token}`) whenRefused();
  },
});

export class ApiError extends Error {
  constructor(
    public status: number, // 0 = no answer at all
    message: string,
  ) {
    super(message);
  }
}

function explain(status: number, error: unknown): string {
  const detail = (error as { detail?: unknown } | undefined)?.detail;
  if (typeof detail === "string") return detail;
  if (status === 422) return "Some of the values are not valid. Please check them.";
  if (status >= 500) return "The server is not answering. Is the API running?";
  return `The request failed (${status}).`;
}

/** Wait for a call and return its data, or throw an ApiError with a message people can read. */
export async function ask<T>(call: Promise<{ data?: T; error?: unknown; response: Response }>): Promise<T> {
  let reply;
  try {
    reply = await call;
  } catch {
    throw new ApiError(0, "The server could not be reached. Is the API running?");
  }
  if (!reply.response.ok) throw new ApiError(reply.response.status, explain(reply.response.status, reply.error));
  return reply.data as T;
}
