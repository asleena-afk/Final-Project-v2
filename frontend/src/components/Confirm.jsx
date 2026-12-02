// An in-app "Are you sure?" box that replaces the browser's window.confirm (whose title shows the site address).
// Use:  if (!(await confirmDialog({ title: "Delete project?", message: "...", confirmLabel: "Delete" }))) return;
// <ConfirmHost /> is mounted once in main.jsx.
import { useEffect, useRef, useState } from "react";

let open = null; // set by ConfirmHost while it is mounted

export function confirmDialog({ title = "Are you sure?", message = "", confirmLabel = "OK", cancelLabel = "Cancel", danger = true } = {}) {
  if (!open) return Promise.resolve(window.confirm(message || title)); // fallback if the host is missing
  return new Promise((resolve) => open({ title, message, confirmLabel, cancelLabel, danger, resolve }));
}

export default function ConfirmHost() {
  const [req, setReq] = useState(null);
  const cancelRef = useRef(null);
  useEffect(() => { open = setReq; return () => { open = null; }; }, []);
  useEffect(() => { if (req) cancelRef.current?.focus(); }, [req]);

  if (!req) return null;
  const close = (answer) => { req.resolve(answer); setReq(null); };
  return (
    <div className="overlay confirm-overlay" onMouseDown={(e) => e.target === e.currentTarget && close(false)}
      onKeyDown={(e) => e.key === "Escape" && close(false)}>
      <div className="modal confirm-box" role="alertdialog" aria-modal="true" aria-labelledby="confirm-title" aria-describedby="confirm-msg">
        <h2 id="confirm-title">{req.title}</h2>
        {req.message && <p id="confirm-msg" className="confirm-msg">{req.message}</p>}
        <div className="modal-actions">
          <button type="button" className="btn" ref={cancelRef} onClick={() => close(false)}>{req.cancelLabel}</button>
          <button type="button" className={`btn ${req.danger ? "danger-solid" : "primary"}`} onClick={() => close(true)}>{req.confirmLabel}</button>
        </div>
      </div>
    </div>
  );
}
