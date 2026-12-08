// Same address as the server, so the session cookie rides along and no token is kept in the browser.

export class SignedOutError extends Error {}

async function request(path, options = {}) {
  const response = await fetch(path, {
    credentials: "same-origin",
    ...options,
    headers: { "Content-Type": "application/json", ...options.headers },
  });
  const body = await response.json().catch(() => ({}));
  if (response.status === 401) throw new SignedOutError(body.detail ?? "Signed out");
  if (!response.ok) throw new Error(body.detail ?? `Something went wrong (HTTP ${response.status})`);
  return body;
}

const post = (path, body) => request(path, { method: "POST", body: body && JSON.stringify(body) });

export const api = {
  me: () => request("/api/me"),
  signIn: (token) => post("/api/login", { token }),
  signOut: () => post("/api/logout"),
  approvals: (status) => request(status ? `/api/approvals?status=${status}` : "/api/approvals"),
  approve: (id) => post(`/api/approvals/${id}/approve`),
  reject: (id) => post(`/api/approvals/${id}/reject`),
  actions: () => request("/api/actions"),
  ask: (text, place) =>
    post("/ask", { text, timezone: Intl.DateTimeFormat().resolvedOptions().timeZone, ...place }),
  conversation: () => request("/api/conversation"),
  newConversation: () => post("/api/conversation/clear"),
};
