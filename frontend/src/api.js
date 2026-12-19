// Same address as the server, so the session cookie rides along and no token is kept in the browser.

export class SignedOutError extends Error {}

async function request(path, options = {}) {
  const response = await fetch(path, {
    credentials: "same-origin",
    ...options,
    // A recording goes as a form, and the browser sets that header itself.
    headers: options.body instanceof FormData ? {} : { "Content-Type": "application/json", ...options.headers },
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
  pushKey: () => request("/api/push/key"),
  safety: () => request("/api/safety"),
  setWrites: (on) => post("/api/safety/writes", { on }),
  pushSubscribe: (subscription) => post("/api/push/subscribe", subscription),
  pushUnsubscribe: (endpoint) => post("/api/push/unsubscribe", { endpoint }),
  ask: (text, place, progressId, mode = "auto") =>
    post("/ask", {
      text,
      mode,
      timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
      progress_id: progressId,
      ...place,
    }),
  askFile: (text, file, place) => {
    const form = new FormData();
    form.append("file", file, file.name);
    form.append("text", text);
    form.append("timezone", Intl.DateTimeFormat().resolvedOptions().timeZone);
    if (place) Object.entries(place).forEach(([key, value]) => form.append(key, String(value)));
    return request("/api/ask-file", { method: "POST", body: form });
  },
  progress: (progressId) => request(`/api/progress/${progressId}`),
  transcribe: (recording, name) => {
    const form = new FormData();
    form.append("file", recording, name);
    return request("/transcribe", { method: "POST", body: form });
  },
  speak: async (text) => {
    const response = await fetch("/speak", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text }),
    });
    if (response.status === 401) throw new SignedOutError("Signed out");
    if (!response.ok) {
      const body = await response.json().catch(() => ({}));
      throw new Error(body.detail ?? `Couldn't speak the reply (HTTP ${response.status})`);
    }
    return response.blob();
  },
  memories: () => request("/api/memories"),
  pinMemory: (id, pinned) => post(`/api/memories/${id}/pin`, { pinned }),
  forgetMemory: (id) => post(`/api/memories/${id}/forget`),
  people: () => request("/api/people"),
  forgetPerson: (id) => post(`/api/people/${id}/forget`),
  forgetLink: (id) => post(`/api/people/links/${id}/forget`),
  forgetNote: (id) => post(`/api/people/notes/${id}/forget`),
  vault: () => request("/api/vault"),
  vaultSetup: (body) => post("/api/vault/setup", body),
  vaultUnlock: (body) => post("/api/vault/unlock", body),
  vaultLock: () => post("/api/vault/lock"),
  vaultMinutes: (minutes) => post("/api/vault/minutes", { minutes }),
  reflections: () => request("/api/reflections"),
  reflect: (text) => post("/api/reflections", { text, timezone: Intl.DateTimeFormat().resolvedOptions().timeZone }),
  forgetReflection: (id) => post(`/api/reflections/${id}/forget`),
  values: () => request("/api/values"),
  addValue: (body) => post("/api/values", body),
  changeValue: (id, body) => post(`/api/values/${id}/change`, body),
  forgetValue: (id) => post(`/api/values/${id}/forget`),
  decisions: () => request("/api/decisions"),
  addDecision: (body) => post("/api/decisions", body),
  forgetDecision: (id) => post(`/api/decisions/${id}/forget`),
  conversation: () => request("/api/conversation"),
  newConversation: () => post("/api/conversation/clear"),
  conversations: () => request("/api/conversations"),
  openConversation: (id) => post(`/api/conversations/${id}/open`),
  deleteConversation: (id) => request(`/api/conversations/${id}`, { method: "DELETE" }),
};
