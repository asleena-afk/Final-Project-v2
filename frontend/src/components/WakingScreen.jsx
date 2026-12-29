import { useEffect, useState, useSyncExternalStore } from "react";
import { useLocation } from "react-router-dom";
import { isServerWaking, subscribeServerWaking } from "../api";
import "./waking.css";

// Shown over a page while the API (Render free plan) wakes up. It goes away as soon as the server answers.
export default function WakingScreen() {
  const waking = useSyncExternalStore(subscribeServerWaking, isServerWaking);
  const { pathname } = useLocation();
  if (!waking || pathname === "/") return null; // the landing page needs no server, so never cover it
  return <Waiting />;
}

function Waiting() {
  const [seconds, setSeconds] = useState(0);
  useEffect(() => {
    const timer = setInterval(() => setSeconds((s) => s + 1), 1000);
    return () => clearInterval(timer);
  }, []);
  return (
    <div className="waking">
      <Fox />
      <div role="status">
        <h2>Waking up the server…</h2>
        <p>It was having a nap. This can take up to a minute.</p>
      </div>
      <p className="waking-time" aria-hidden="true">{seconds}s</p>
    </div>
  );
}

function Fox() {
  return (
    <svg className="fox" viewBox="0 0 240 150" width="260" aria-hidden="true">
      <line className="fox-ground" x1="0" y1="132" x2="240" y2="132" />
      <g className="fox-body">
        <path className="fox-tail" d="M78 78 C52 80 34 70 18 46 C14 74 36 104 80 96 Z" fill="#f97316" />
        <path className="fox-tail" d="M18 46 C16 58 19 68 25 76 C29 68 33 66 37 66 C30 61 24 55 18 46 Z" fill="#fff7ed" />
        <g className="leg leg-back far"><rect x="84" y="90" width="9" height="36" rx="4.5" /></g>
        <g className="leg leg-front far"><rect x="142" y="90" width="9" height="36" rx="4.5" /></g>
        <ellipse cx="116" cy="86" rx="46" ry="24" fill="#f97316" />
        <ellipse cx="128" cy="97" rx="28" ry="11" fill="#fff7ed" />
        <g className="leg leg-back"><rect x="94" y="92" width="10" height="36" rx="5" /></g>
        <g className="leg leg-front"><rect x="134" y="92" width="10" height="36" rx="5" /></g>
        <path d="M150 48 L152 18 L172 40 Z M176 38 L196 20 L196 52 Z" fill="#ea580c" />
        <path d="M140 66 C142 38 184 28 200 56 L222 74 C212 88 190 94 170 92 C150 92 140 82 140 66 Z" fill="#f97316" />
        <path d="M168 76 C186 80 204 76 222 74 C212 88 190 94 170 92 Z" fill="#fff7ed" />
        <circle cx="185" cy="60" r="4" fill="#1f2937" />
        <circle cx="221" cy="74" r="5" fill="#1f2937" />
      </g>
    </svg>
  );
}
