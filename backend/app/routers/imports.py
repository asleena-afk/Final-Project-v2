"""Bulk task import from a spreadsheet. See app/services/task_import.py for how rows are read and planned."""
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from app.activity import log
from app.auth import User, require_user
from app.db import get_db
from app.permissions import require_pm
from app.schemas.task import ImportRows
from app.services import task_import
from app.services.task_queries import SELECT, insert_task

router = APIRouter(prefix="/tasks", tags=["tasks"])  # included before the tasks router, so "import" is never read as a task id

IMPORT_MAX_BYTES = 2 * 1024 * 1024


def _run_import(db, user: User, project: dict, rows: list[dict], dry_run: bool, echo_rows: bool = False) -> dict:
    """Plan the rows against the project's tasks, then (unless dry_run) write the plan in this transaction."""
    existing = db.execute(
        SELECT + " where t.project_id=%s and t.deleted_at is null order by t.created_at",
        (project["id"],),
    ).fetchall()
    members = db.execute(
        "select user_id, name from project_members where project_id=%s", (project["id"],)
    ).fetchall()
    result = task_import.plan(rows, existing, members)

    out = {
        "dry_run": dry_run,
        "totals": result["totals"],
        "created": [task_import.public(e) for e in result["created"]],
        "updated": [task_import.public(e) for e in result["updated"]],
        "unchanged": [task_import.public(e) for e in result["unchanged"][:100]],  # the count is in totals
        "problems": result["problems"],
        "members": [{"id": str(m["user_id"]), "name": m["name"]} for m in sorted(members, key=lambda m: m["name"].lower())],
    }
    if echo_rows:
        out["rows"] = task_import.table_rows(rows)  # what the preview table shows and lets the PM edit
    if dry_run:
        return out

    for entry in result["created"]:
        row = insert_task(db, project["id"], user.id, entry["_data"])
        log(db, project["id"], user, "created", "task", entity_id=row["id"], task_id=row["id"], label=entry["title"])
    for entry in result["updated"]:
        patch = entry["_patch"]
        if not patch:
            continue
        cols = list(patch)
        db.execute(
            f"update tasks set {','.join(f'{c}=%s' for c in cols)}, updated_at=now() where id=%s",
            [*[patch[c] for c in cols], entry["id"]],
        )
        log(db, project["id"], user, "updated", "task", entity_id=entry["id"], task_id=entry["id"],
            label=entry["title"], changes=entry["changes"])
    return out


@router.post("/import")
async def import_tasks(
    project_id: str = Query(...),
    dry_run: bool = Query(False),
    file: UploadFile = File(...),
    user: User = Depends(require_user),
    db=Depends(get_db),
):
    """Bulk import from a spreadsheet: a Redmine export (.xlsx or .csv) or this app's own Excel download.

    Preview first: dry_run=true returns the plan without writing anything, plus the rows for the preview
    table. Rows are matched by ticket number, then by subject; empty cells leave a task unchanged.
    The project manager only.
    """
    project = require_pm(db, project_id, user)
    if not (file.filename or "").lower().endswith((".xlsx", ".csv")):
        raise HTTPException(415, "Upload an .xlsx or .csv file")
    data = await file.read(IMPORT_MAX_BYTES + 1)
    if len(data) > IMPORT_MAX_BYTES:
        raise HTTPException(413, "The file is over 2 MB")
    try:
        rows = task_import.read_rows(file.filename, data)
    except task_import.UnsupportedFile:
        raise HTTPException(415, "Upload an .xlsx or .csv file")
    except task_import.BadFile:
        raise HTTPException(422, "Could not read that file")
    if not rows:
        raise HTTPException(422, "The file has no task rows")
    if len(rows) > task_import.MAX_ROWS:
        raise HTTPException(413, f"The file has over {task_import.MAX_ROWS} task rows")
    return _run_import(db, user, project, rows, dry_run, echo_rows=dry_run)


@router.post("/import/rows")
def import_task_rows(
    body: ImportRows,
    project_id: str = Query(...),
    dry_run: bool = Query(False),
    user: User = Depends(require_user),
    db=Depends(get_db),
):
    """The same import, from the rows of the preview table after the PM edited them.

    dry_run=true re-checks the rows after an edit; without it the rows are written. The project manager only.
    """
    project = require_pm(db, project_id, user)
    try:
        rows = task_import.clean_rows(body.rows)
    except ValueError as e:
        raise HTTPException(422, str(e))
    return _run_import(db, user, project, rows, dry_run)
