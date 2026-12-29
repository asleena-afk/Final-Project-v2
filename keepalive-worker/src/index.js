// Requests the backend's /health on a schedule so Render does not put it to sleep.
export default {
  async scheduled(event, env) {
    const started = Date.now();
    const res = await fetch(env.HEALTH_URL, { headers: { "User-Agent": "keepalive-worker" } });
    const seconds = ((Date.now() - started) / 1000).toFixed(1);
    if (!res.ok) throw new Error(`health check returned ${res.status} after ${seconds}s`); // shows as a failed run
    console.log(`health ${res.status} in ${seconds}s`);
  },
};
