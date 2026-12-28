import { useEffect, useMemo, useRef, useState } from "react";
import { FileSpreadsheet, X } from "lucide-react";
import Modal from "./Modal";
import { ErrorText } from "./Bits";
import { api, qs } from "../api";
import { PRIORITIES, STAGES, STATUSES } from "../constants";

// The columns of the Excel download, in the same order. [field, heading, width, suggestions list]
const COLUMNS = [
  ["ticket_ref", "#", 70], ["title", "Subject", 260], ["status", "Status", 170, "imp-status"],
  ["priority", "Priority", 90, "imp-priority"], ["assignee", "Assignee", 140, "imp-members"],
  ["module", "Category", 120], ["due_date", "Due date", 105], ["due_time", "Due time", 85],
  ["estimate_hrs", "Estimate", 75], ["notes", "Description", 240], ["is_blocked", "Blocked", 75, "imp-yesno"],
  ["blocker_reason", "Blocker reason", 170],
];
// Which table column a changed field belongs to (the plan names database fields).
const FIELD_COLUMN = { assignee_id: "assignee", ticket_stage: "status" };
const PAGE = 50;
const CHECK_DELAY = 600; // ms after the last keystroke before the rows are checked again

// PM only. Upload a file, edit it like a spreadsheet, and the rows are checked again as you type. Nothing is
// written until Import: the server plans the rows you see, so what you see is what is imported.
export default function TaskImportModal({ projectId, onApplied, onClose }) {
  const [file, setFile] = useState(null);
  const [rows, setRows] = useState([]);       // [{ _row, ticket_ref, title, ... }] as text
  const [result, setResult] = useState(null); // the server's plan for `rows`
  const [phase, setPhase] = useState("pick"); // pick -> edit -> done
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [checking, setChecking] = useState(false);
  const [rev, setRev] = useState(0);          // bumps on every edit
  const [page, setPage] = useState(0);
  const [onlyIssues, setOnlyIssues] = useState(false);
  const input = useRef(null);
  const rowsRef = useRef(rows);
  const seq = useRef(0);
  rowsRef.current = rows;

  // Check the edited rows again, a moment after the last keystroke. An older answer never overwrites a newer one.
  useEffect(() => {
    if (rev === 0) return undefined;
    setChecking(true);
    const timer = setTimeout(async () => {
      const mine = ++seq.current;
      try {
        const r = await api.post(`/tasks/import/rows?${qs({ project_id: projectId, dry_run: true })}`, { rows: rowsRef.current });
        if (mine !== seq.current) return;
        setResult(r);
        setError("");
        setChecking(false);
      } catch (e) {
        if (mine !== seq.current) return;
        setError(e.message);
        setChecking(false);
      }
    }, CHECK_DELAY);
    return () => clearTimeout(timer);
  }, [rev, projectId]);

  async function pick(e) {
    const f = e.target.files?.[0] || null;
    setFile(f);
    setError("");
    if (!f) return;
    setBusy(true);
    try {
      const form = new FormData();
      form.append("file", f);
      const r = await api.upload(`/tasks/import?${qs({ project_id: projectId, dry_run: true })}`, form);
      setRows(r.rows);
      setResult(r);
      setPage(0);
      setOnlyIssues(false);
      setRev(0);
      setPhase("edit");
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  function edit(rowNo, field, value) {
    setRows((rs) => rs.map((r) => (r._row === rowNo ? { ...r, [field]: value } : r)));
    setRev((n) => n + 1);
  }

  function skip(rowNo) {
    setRows((rs) => rs.filter((r) => r._row !== rowNo));
    setRev((n) => n + 1);
  }

  async function apply() {
    setBusy(true);
    setError("");
    try {
      seq.current += 1; // drop any check still on its way
      const r = await api.post(`/tasks/import/rows?${qs({ project_id: projectId })}`, { rows });
      setResult(r);
      setPhase("done");
      onApplied();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  function reset() {
    setFile(null); setRows([]); setResult(null); setError(""); setRev(0); setChecking(false);
    setPhase("pick");
    if (input.current) input.current.value = "";
  }

  // What the plan says about each row: its state, the reason text, and which cells changed.
  const info = useMemo(() => {
    const m = new Map();
    if (!result) return m;
    result.created.forEach((e) => m.set(e.row, { state: e.warnings?.length ? "warn" : "new", warnings: e.warnings || [] }));
    result.updated.forEach((e) => {
      const changed = {};
      Object.entries(e.changes || {}).forEach(([k, [a]]) => { changed[FIELD_COLUMN[k] || k] = a; });
      m.set(e.row, { state: e.warnings?.length ? "warn" : "update", warnings: e.warnings || [], changed });
    });
    result.problems.forEach((p) => m.set(p.row, { state: "problem", reason: p.reason }));
    return m;
  }, [result]);

  const t = result?.totals || {};
  const toImport = (t.created || 0) + (t.updated || 0);
  const shown = onlyIssues ? rows.filter((r) => ["problem", "warn"].includes(info.get(r._row)?.state)) : rows;
  const pages = Math.max(1, Math.ceil(shown.length / PAGE));
  const at = Math.min(page, pages - 1);
  const visible = shown.slice(at * PAGE, at * PAGE + PAGE);
  const members = result?.members || [];

  return (
    <Modal title="Import tasks" onClose={onClose} wide={phase === "edit" ? "xl" : true}>
      {phase === "pick" && (
        <>
          <p className="hint">
            Upload an Excel export (.xlsx or .csv), or the project's own Excel file (the <b>Excel</b> button
            on the project page) with your edits. You can edit every cell in the preview before importing.
            Rows are matched by ticket number, then by subject. Empty cells leave a task unchanged.
          </p>
          <label className="span2" style={{ display: "block", margin: "14px 0 4px" }}>
            File
            <input ref={input} type="file" accept=".xlsx,.csv" disabled={busy} onChange={pick} />
          </label>
          {busy && <p className="hint">Reading {file?.name}…</p>}
          <ErrorText error={error} />
          <div className="modal-actions">
            <button type="button" className="btn" onClick={onClose}>Cancel</button>
          </div>
        </>
      )}

      {phase === "edit" && (
        <>
          <div className="import-bar">
            <span className="hint grow">
              {file?.name}: {rows.length} rows — {t.created} new, {t.updated} to update, {t.unchanged} unchanged,
              {" "}{t.problems} skipped{t.warnings ? `, ${t.warnings} with a warning` : ""}
              {checking ? " · checking…" : ""}
            </span>
            <label className="row gap" style={{ fontSize: 13, width: "auto" }}>
              <input type="checkbox" checked={onlyIssues} onChange={(e) => { setOnlyIssues(e.target.checked); setPage(0); }} />
              Only rows needing attention
            </label>
          </div>
          <p className="small muted" style={{ margin: "0 0 8px" }}>
            Click any cell to edit it. Rows are checked again as you type. Skipped rows are not imported; a warning
            row imports without the part it names. The ✕ removes a row from this import (the file is not changed).
          </p>
          <datalist id="imp-status">{[...STATUSES.map(([, l]) => l), ...STAGES].map((v) => <option key={v} value={v} />)}</datalist>
          <datalist id="imp-priority">{PRIORITIES.map(([, l]) => <option key={l} value={l} />)}</datalist>
          <datalist id="imp-members">{members.map((m) => <option key={m.id} value={m.name} />)}</datalist>
          <datalist id="imp-yesno"><option value="Yes" /><option value="No" /></datalist>
          <div className="import-sheet">
            <table>
              <thead>
                <tr>
                  <th>Row</th><th>Result</th>
                  {COLUMNS.map(([f, label, w]) => <th key={f} style={{ minWidth: w }}>{label}</th>)}
                  <th />
                </tr>
              </thead>
              <tbody>
                {visible.map((r) => {
                  const i = info.get(r._row);
                  const state = i?.state || "same";
                  return (
                    <tr key={r._row} className={state}>
                      <td className="rn">{r._row}</td>
                      <td className="res">
                        {state === "new" && <span className="tag">New</span>}
                        {state === "update" && <span className="tag">Update</span>}
                        {state === "same" && "No change"}
                        {state === "problem" && <><span className="tag problem">Skipped</span> {i.reason}</>}
                        {state === "warn" && <span className="tag warn">⚠ Warning</span>}
                        {(i?.warnings || []).map((w) => <div key={w} className="warn-text">{w}</div>)}
                      </td>
                      {COLUMNS.map(([f, , w, list]) => (
                        <td key={f} className={i?.changed && f in i.changed ? "chg" : undefined}
                            title={i?.changed && f in i.changed ? `Was: ${i.changed[f] ?? "empty"}` : undefined}>
                          <input className="cell" style={{ minWidth: w }} list={list} value={r[f] ?? ""}
                                 onChange={(e) => edit(r._row, f, e.target.value)} aria-label={`${f} row ${r._row}`} />
                        </td>
                      ))}
                      <td><button type="button" className="x" title="Leave this row out" onClick={() => skip(r._row)}><X size={14} /></button></td>
                    </tr>
                  );
                })}
                {visible.length === 0 && (
                  <tr><td colSpan={COLUMNS.length + 3} className="muted" style={{ padding: 16 }}>
                    {rows.length === 0 ? "Every row was removed." : "No rows need attention."}
                  </td></tr>
                )}
              </tbody>
            </table>
          </div>
          {pages > 1 && (
            <div className="import-pager" style={{ marginTop: 8 }}>
              <button type="button" className="btn" disabled={at === 0} onClick={() => setPage(at - 1)}>Previous</button>
              Page {at + 1} of {pages}
              <button type="button" className="btn" disabled={at >= pages - 1} onClick={() => setPage(at + 1)}>Next</button>
            </div>
          )}
          <ErrorText error={error} />
          <div className="modal-actions">
            <button type="button" className="btn" onClick={reset} disabled={busy}>Choose another file</button>
            <button type="button" className="btn primary" disabled={busy || checking || toImport === 0 || Boolean(error)} onClick={apply}>
              {busy ? "Importing…" : checking ? "Checking…" : toImport === 0 ? "Nothing to import" : `Import ${toImport} task${toImport === 1 ? "" : "s"}`}
            </button>
          </div>
        </>
      )}

      {phase === "done" && (
        <>
          <p className="ok-text">
            <FileSpreadsheet size={15} style={{ verticalAlign: -3 }} /> Imported {t.created} new and updated {t.updated} task
            {(t.created + t.updated) === 1 ? "" : "s"}{t.problems ? `; ${t.problems} row${t.problems === 1 ? "" : "s"} skipped` : ""}.
          </p>
          <div className="modal-actions">
            <button type="button" className="btn" onClick={reset}>Import another file</button>
            <button type="button" className="btn primary" onClick={onClose}>Done</button>
          </div>
        </>
      )}
    </Modal>
  );
}
