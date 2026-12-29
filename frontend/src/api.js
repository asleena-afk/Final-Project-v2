import { supabase } from "./supabase";

const BASE = import.meta.env.VITE_API_URL || "http://localhost:8000";
export const TASK_CHANGED_EVENT = "task-changed";
const WAKE_RETRY_MS = [3000, 5000, 8000, 10000, 12000, 15000]; // about 53 seconds in all

export function subscribeTaskChanges(listener) {
  window.addEventListener(TASK_CHANGED_EVENT, listener);
  return () => window.removeEventListener(TASK_CHANGED_EVENT, listener);
}

function notifyTaskChanged() {
  window.dispatchEvent(new Event(TASK_CHANGED_EVENT));
}

// A read that is still unanswered after this long usually means the server is waking up from sleep.
const SLOW_AFTER_MS = 4000;
let slowReads = 0;
const wakingListeners = new Set();
function changeSlowReads(by) {
  slowReads += by;
  wakingListeners.forEach((f) => f());
}
export const isServerWaking = () => slowReads > 0;
export function subscribeServerWaking(listener) {
  wakingListeners.add(listener);
  return () => wakingListeners.delete(listener);
}

function message(data, status) {
  const d = data && data.detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d)) return d.map((e) => `${(e.loc || []).slice(1).join(".") || "field"}: ${e.msg}`).join("; ");
  return `Something went wrong (${status})`;
}

async function token() {
  if (!supabase) return null;
  const { data } = await supabase.auth.getSession(); // refreshed automatically when close to expiry
  return data.session?.access_token ?? null;
}

async function request(path, { method = "GET", body, form, blob } = {}) {
  const headers = {};
  const t = await token();
  if (t) headers.Authorization = `Bearer ${t}`;
  let payload;
  if (form) payload = form;
  else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }
  // Render's free plan sleeps; while it wakes (up to about a minute) requests fail or get a 502/503/504 without
  // CORS headers, which the browser reports as a network error. Reads are safe to repeat, so they wait it out.
  // Writes are never repeated: a retry could save or import twice.
  let res;
  let slow = false;
  const slowTimer = method === "GET" ? setTimeout(() => { slow = true; changeSlowReads(1); }, SLOW_AFTER_MS) : undefined;
  try {
    for (let attempt = 0; ; attempt++) {
      const wait = method === "GET" ? WAKE_RETRY_MS[attempt] : undefined;
      try {
        res = await fetch(`${BASE}${path}`, { method, headers, body: payload });
      } catch {
        if (wait === undefined) throw new Error("Cannot reach the server. If it was idle, wait a minute and try again.");
        await new Promise((r) => setTimeout(r, wait));
        continue;
      }
      if (wait !== undefined && [502, 503, 504].includes(res.status)) {
        await new Promise((r) => setTimeout(r, wait));
        continue;
      }
      break;
    }
  } finally {
    clearTimeout(slowTimer);
    if (slow) changeSlowReads(-1);
  }
  if (res.status === 401 && t) {
    await supabase.auth.signOut();
    throw new Error("Your session has expired. Please sign in again.");
  }
  if (!res.ok) {
    let data = null;
    try { data = await res.json(); } catch { /* no body */ }
    throw new Error(message(data, res.status));
  }
  if (res.status === 204) return null;
  return blob ? res.blob() : res.json();
}

export const api = {
  get: (p) => request(p),
  async post(p, body) {
    const result = await request(p, { method: "POST", body });
    const importApplied = /^\/tasks\/import\/rows/.test(p) && !/[?&]dry_run=true/.test(p); // not a re-check
    if (p === "/tasks" || /^\/tasks\/[^/]+\/restore$/.test(p) || importApplied) notifyTaskChanged();
    return result;
  },
  put: (p, body) => request(p, { method: "PUT", body }),
  async patch(p, body) {
    const result = await request(p, { method: "PATCH", body });
    if (/^\/tasks\/[^/]+$/.test(p)) notifyTaskChanged();
    return result;
  },
  async del(p) {
    const result = await request(p, { method: "DELETE" });
    if (/^\/tasks\/[^/]+/.test(p)) notifyTaskChanged();
    return result;
  },
  upload: async (p, form) => {
    const result = await request(p, { method: "POST", form });
    if (/^\/tasks\/import/.test(p) && !/[?&]dry_run=true/.test(p)) notifyTaskChanged(); // applied, not a preview
    return result;
  },
  async download(p, filename) {
    const blob = await request(p, { blob: true });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url; a.download = filename; a.click();
    URL.revokeObjectURL(url);
  },
};

export const qs = (obj) => {
  const p = new URLSearchParams();
  Object.entries(obj).forEach(([k, v]) => {
    if (v !== "" && v !== null && v !== undefined && v !== false) p.set(k, v);
  });
  return p.toString();
};
