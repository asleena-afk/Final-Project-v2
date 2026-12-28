"""Turn a spreadsheet of tasks (a Redmine export or this app's own Excel download) into an import plan.

Pure functions with no database access, so the parsing rules are easy to test. The router loads the
project's tasks and members, calls plan(), then either shows the result (dry run) or writes it.

Three rules keep an import predictable:
- a row is matched by ticket number first, then by subject;
- an empty cell leaves the matching task unchanged, it never clears anything;
- a row that cannot be understood is reported as a problem and skipped, the rest of the file imports.
"""
import csv
import io
import json
import re
from datetime import date, datetime

from openpyxl import load_workbook

from app.activity import diff
from app.services.stages import STAGES, STAGE_TO_STATUS

MAX_ROWS = 5000

COLS = ("meeting_id", "assignee_id", "title", "notes", "status", "priority", "due_date", "due_time",
        "is_blocked", "blocker_reason", "ticket_ref", "module", "estimate_hrs", "ticket_stage")


class UnsupportedFile(Exception):
    """The file is not .xlsx or .csv."""


class BadFile(Exception):
    """The file could not be read as a spreadsheet."""


class RowProblem(Exception):
    """One row cannot be imported; the rest of the file is unaffected."""


# Accepted spellings for each column, lower-case with single spaces. Unknown columns are ignored.
FIELD_ALIASES = {
    "ticket_ref": ("#", "id", "issue", "issue id", "ticket", "ticket ref", "ticket no", "no"),
    "title": ("subject", "title", "task", "summary"),
    "ticket_stage": ("ticket stage", "stage"),
    "status": ("status",),
    "priority": ("priority",),
    "assignee": ("assignee", "assigned to", "owner"),
    "module": ("category", "module"),
    "due_date": ("due date", "due", "deadline"),
    "due_time": ("due time",),
    "estimate_hrs": ("estimated time", "estimated hours", "estimated hrs", "estimated", "estimate hrs", "estimate"),
    "notes": ("description", "notes"),
    "is_blocked": ("blocked", "is blocked"),
    "blocker_reason": ("blocker reason", "block reason", "blocked reason"),
}
HEADER_TO_FIELD = {alias: field for field, aliases in FIELD_ALIASES.items() for alias in aliases}

# Status spellings from Redmine and from this app's own Excel download. A value that matches a ticket
# stage is handled separately and drives the status through STAGE_TO_STATUS.
STAGE_BY_LOWER = {s.casefold(): s for s in STAGES}
STATUS_ALIASES = {
    "to do": "todo", "todo": "todo", "new": "todo",
    "in progress": "in_progress", "in development": "in_progress",
    "pending review": "pending_review", "for review": "pending_review", "feedback": "pending_review",
    "done": "done", "resolved": "done", "closed": "done", "rejected": "done",
}
PRIORITY_ALIASES = {
    "highest": "high", "immediate": "high", "urgent": "high", "high": "high",
    "normal": "medium", "default": "medium", "medium": "medium",
    "low": "low", "lowest": "low",
}
BOOL_WORDS = {"yes": True, "y": True, "true": True, "1": True,
              "no": False, "n": False, "false": False, "0": False}

_DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y/%m/%d", "%d/%m/%y")


def _text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value).strip()


def _cell(value) -> str:
    """One spreadsheet cell as clean text. A real date cell becomes an ISO date."""
    if isinstance(value, datetime):
        return value.date().isoformat()
    return _text(value)


def _norm_header(header) -> str:
    return re.sub(r"\s+", " ", _text(header).casefold())


def read_rows(filename, data: bytes) -> list[dict]:
    """The file as task rows: {'_row': 2, 'title': 'Fix login', 'status': 'FOR TESTING', ...}.

    _row is the spreadsheet row number, so problems can point at it. Columns the importer does not
    know (Tracker, Start date, % Done, ...) are ignored.
    """
    name = (filename or "").lower()
    if name.endswith(".csv"):
        table = list(csv.reader(io.StringIO(_decode(data))))
    elif name.endswith(".xlsx"):
        try:
            wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
            try:
                table = [list(r) for r in wb.active.iter_rows(values_only=True)]
            finally:
                wb.close()
        except Exception:
            raise BadFile("unreadable xlsx")
    else:
        raise UnsupportedFile("not .xlsx or .csv")

    # Keep the real spreadsheet row numbers: blank lines do not shift them.
    lines = [(no, r) for no, r in enumerate(table, start=1) if r and any(_text(c) for c in r)]
    if not lines:
        return []
    headers = lines[0][1]
    cols = {}
    for i, header in enumerate(headers):
        field = HEADER_TO_FIELD.get(_norm_header(header))
        if field and field not in cols:
            cols[field] = i
    rows = []
    for no, values in lines[1:]:
        row = {"_row": no}
        for field, i in cols.items():
            row[field] = _cell(values[i]) if i < len(values) else ""
        rows.append(row)
    return rows


def _decode(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")  # Redmine CSVs start with a BOM
    except UnicodeDecodeError:
        return data.decode("latin-1")


def plan(rows: list[dict], existing: list[dict], members: list[dict]) -> dict:
    """Compare spreadsheet rows with the project's tasks and plan what an import would do.

    existing: task rows from the database (t.* plus assignee_name). members: [{'user_id', 'name'}].
    Returns created / updated / unchanged / problems entries plus totals. Entries starting with an
    underscore carry the values the router writes; everything else is safe to show the user.
    """
    member_id = {m["name"].strip().casefold(): str(m["user_id"]) for m in members}
    member_name = {str(m["user_id"]): m["name"] for m in members}
    tickets: dict[str, list] = {}
    titles: dict[str, list] = {}
    for t in existing:
        if t.get("ticket_ref"):
            tickets.setdefault(str(t["ticket_ref"]).strip().casefold(), []).append(t)
        titles.setdefault((t.get("title") or "").strip().casefold(), []).append(t)

    created, updated, unchanged, problems = [], [], [], []
    file_tickets, file_titles = {}, {}  # what this run has already created
    touched: dict[str, int] = {}        # existing task id -> the row that already matched it

    for row in rows:
        no = row.get("_row", 0)
        title = _text(row.get("title"))
        ticket = _text(row.get("ticket_ref")).lstrip("#").strip()
        label = title or (f"#{ticket}" if ticket else f"row {no}")
        try:
            task = _match(ticket, title, tickets, titles, file_tickets, file_titles)
            if task is None:
                entry = _new_task(row, ticket, title, member_id)
                created.append(entry)
                if entry["_data"]["ticket_ref"]:
                    file_tickets[entry["_data"]["ticket_ref"].casefold()] = no
                file_titles.setdefault(entry["_data"]["title"].casefold(), no)
            else:
                if str(task["id"]) in touched:
                    raise RowProblem(f"Row {touched[str(task['id'])]} already matches this task; "
                                     "keep one of the two rows (otherwise the later row would silently win)")
                entry = _patch_task(row, task, ticket, title, member_id, member_name)
                touched[str(task["id"])] = no
                (updated if entry["_patch"] or entry["warnings"] else unchanged).append(entry)  # a warning keeps the row visible
        except RowProblem as e:
            problems.append({"row": no, "title": label, "reason": str(e)})

    return {
        "created": created,
        "updated": updated,
        "unchanged": [{"row": e["row"], "title": e["title"]} for e in unchanged],
        "problems": problems,
        "totals": {"rows": len(rows), "created": len(created), "updated": sum(1 for e in updated if e["_patch"]),
                   "unchanged": len(unchanged), "problems": len(problems),
                   "warnings": sum(1 for e in created + updated if e["warnings"])},
    }


def _match(ticket, title, tickets, titles, file_tickets, file_titles):
    """The task this row belongs to, or None when it is a new task. Ticket number first, then subject."""
    if ticket:
        if ticket.casefold() in file_tickets:
            raise RowProblem(f"Ticket #{ticket} is already in this file (row {file_tickets[ticket.casefold()]})")
        hits = tickets.get(ticket.casefold(), [])
        if len(hits) > 1:
            raise RowProblem(f"Ticket #{ticket} is on more than one task in this project")
        if hits:
            return hits[0]
    if title:
        hits = titles.get(title.casefold(), [])
        if len(hits) > 1:
            raise RowProblem("More than one task has this subject; add the ticket number to choose one")
        if hits:
            return hits[0]
        if not ticket and title.casefold() in file_titles:
            raise RowProblem(f"A task with this subject was already imported (row {file_titles[title.casefold()]})")
    if not ticket and not title:
        raise RowProblem("A task needs a ticket number or a subject")
    return None


def _resolve_status(row) -> tuple[str | None, str | None]:
    """('ticket_stage', stage) or ('status', status) or (None, None). A stage drives the status."""
    for key in ("ticket_stage", "status"):
        value = _text(row.get(key))
        if value:
            stage = STAGE_BY_LOWER.get(value.casefold())
            if stage:
                return "ticket_stage", stage
            if key == "ticket_stage":
                raise RowProblem(f"'{value}' is not a ticket stage this app knows")
            status = STATUS_ALIASES.get(value.casefold())
            if not status:
                raise RowProblem(f"'{value}' is not a status this app knows")
            return "status", status
    return None, None


def _priority(value) -> str:
    mapped = PRIORITY_ALIASES.get(_text(value).casefold())
    if mapped is None:
        raise RowProblem(f"'{value}' is not a priority this app knows")
    return mapped


def _date(value, what="due date") -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    s = re.split(r"[ T]", str(value).strip())[0]
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    raise RowProblem(f"'{value}' is not a valid {what}")


_SLASH_DATE = re.compile(r"^(\d{1,2})[/.-](\d{1,2})[/.-](\d{2}|\d{4})(?:\s|T|$)")


def _date_warning(value) -> str | None:
    """Dates like 03/04/2026 are read day first. Say so when the reading would differ month first.

    Real date cells arrive as ISO dates and a day above 12 can only be a day, so neither is flagged.
    """
    m = _SLASH_DATE.match(_text(value))
    if not m:
        return None
    a, b = int(m.group(1)), int(m.group(2))
    if a <= 12 and b <= 12 and a != b:
        parsed = _date(value)
        return (f"'{_text(value)}' was read day first, as {parsed.day} {parsed:%B %Y}; "
                "if the file is month first, write the date as YYYY-MM-DD")
    return None


def _number(value):
    if value is None or value == "":
        return None
    s = str(value).strip().rstrip("hH").strip()  # "4h"
    try:
        n = float(s)
    except ValueError:
        raise RowProblem(f"'{value}' is not a number")
    if n < 0:
        raise RowProblem("The estimate cannot be negative")
    return n


def _bool(value):
    if value is None or value == "":
        return None
    mapped = BOOL_WORDS.get(str(value).strip().casefold())
    if mapped is None:
        raise RowProblem(f"'{value}' should be Yes or No")
    return mapped


def _member(value, member_id) -> tuple[str | None, str | None]:
    """(user id, warning). A name that is not on the project is not an error: the row still imports,
    without an assignee, and the warning tells the PM to assign it by hand."""
    name = _text(value)
    if not name:
        return None, None
    uid = member_id.get(name.casefold())
    if uid is None:
        return None, f"'{name}' is not a member of this project"
    return uid, None


def _limited(value, limit: int, what: str) -> str | None:
    s = _text(value)
    if not s:
        return None
    if len(s) > limit:
        raise RowProblem(f"The {what} is over {limit} characters")
    return s


def _notes(value) -> str:
    s = _text(value)
    if len(s) > 5000:
        raise RowProblem("The notes are over 5000 characters")
    return s


def _new_task(row, ticket, title, member_id) -> dict:
    if not title:
        raise RowProblem("A new task needs a subject")
    if len(title) > 160:
        raise RowProblem("The subject is over 160 characters")
    kind, value = _resolve_status(row)
    due = _date(row.get("due_date"))
    if due is None:
        raise RowProblem("A new task needs a due date")  # the same rule as the Add task form
    blocked = _bool(row.get("is_blocked"))
    reason = _text(row.get("blocker_reason"))
    if blocked and not reason:
        raise RowProblem("A blocked task needs a reason")
    assignee, warning = _member(row.get("assignee"), member_id)
    data = {
        "meeting_id": None,
        "assignee_id": assignee,
        "title": title,
        "notes": _notes(row.get("notes")),
        "status": STAGE_TO_STATUS[value] if kind == "ticket_stage" else (value or "todo"),
        "priority": _priority(row.get("priority")) if _text(row.get("priority")) else "medium",
        "due_date": due,
        "due_time": _limited(row.get("due_time"), 20, "due time"),
        "is_blocked": bool(blocked),
        "blocker_reason": reason or None,
        "ticket_ref": _limited(ticket, 40, "ticket ref"),
        "module": _limited(row.get("module"), 60, "module"),
        "estimate_hrs": _number(row.get("estimate_hrs")),
        "ticket_stage": value if kind == "ticket_stage" else None,
    }
    return {"action": "create", "row": row.get("_row", 0), "title": title,
            "ticket_ref": data["ticket_ref"], "warnings": ([f"{warning}; imported without an assignee"] if warning else [])
            + ([w] if (w := _date_warning(row.get("due_date"))) else []),
            "_data": data}


def _patch_task(row, task, ticket, title, member_id, member_name) -> dict:
    patch: dict = {}
    if title:
        if len(title) > 160:
            raise RowProblem("The subject is over 160 characters")
        patch["title"] = title
    if ticket and ticket.casefold() != (task.get("ticket_ref") or "").strip().casefold():
        patch["ticket_ref"] = _limited(ticket, 40, "ticket ref")  # backfills the number on a subject match

    kind, value = _resolve_status(row)
    if kind == "ticket_stage":
        patch["ticket_stage"] = value
        patch["status"] = STAGE_TO_STATUS[value]
    elif kind == "status":
        stage_now = task.get("ticket_stage")
        if stage_now:
            if STAGE_TO_STATUS[stage_now] != value:
                raise RowProblem(f"This task follows its ticket stage {stage_now}; '{value}' does not match a stage")
        else:
            patch["status"] = value

    if _text(row.get("priority")):
        patch["priority"] = _priority(row.get("priority"))
    if _text(row.get("due_date")):
        patch["due_date"] = _date(row.get("due_date"))
    if _text(row.get("due_time")):
        patch["due_time"] = _limited(row.get("due_time"), 20, "due time")
    if _text(row.get("module")):
        patch["module"] = _limited(row.get("module"), 60, "module")
    if _text(row.get("notes")):
        patch["notes"] = _notes(row.get("notes"))
    if _text(row.get("estimate_hrs")):
        patch["estimate_hrs"] = _number(row.get("estimate_hrs"))
    warnings = []
    if _text(row.get("assignee")):
        assignee, warning = _member(row.get("assignee"), member_id)
        if warning:
            warnings.append(f"{warning}; the current assignee is kept")  # never unassign because of an unknown name
        else:
            patch["assignee_id"] = assignee

    blocked = _bool(row.get("is_blocked"))
    if blocked is not None:
        if blocked:
            reason = _text(row.get("blocker_reason")) or (task.get("blocker_reason") if task.get("is_blocked") else None)
            if not reason:
                raise RowProblem("A blocked task needs a reason")
            patch["is_blocked"] = True
            patch["blocker_reason"] = reason
        else:
            patch["is_blocked"] = False
            patch["blocker_reason"] = None

    merged = {c: patch.get(c, task.get(c)) for c in COLS}
    changes = diff(task, merged, COLS)
    if "due_date" in changes and (w := _date_warning(row.get("due_date"))):
        warnings.append(w)
    if "assignee_id" in changes:  # show names, not ids, in the preview and history
        changes["assignee_id"] = [task.get("assignee_name"),
                                  member_name.get(str(merged["assignee_id"])) if merged["assignee_id"] else None]
    return {"action": "update", "row": row.get("_row", 0), "title": title or task.get("title"),
            "ticket_ref": ticket or task.get("ticket_ref") or None, "id": str(task["id"]),
            "changes": changes, "warnings": warnings, "_patch": {k: v for k, v in patch.items() if k in changes}}


# The columns of the preview table: the same ones the Excel download has.
TABLE_FIELDS = ("ticket_ref", "title", "status", "priority", "assignee", "module", "due_date", "due_time",
                "estimate_hrs", "notes", "is_blocked", "blocker_reason")
MAX_CELL = 10_000


def table_rows(rows: list[dict]) -> list[dict]:
    """The rows as the preview table shows them: plain text per column, one Status column.

    A file can have both a ticket stage and a status; the table shows the stage when there is one, because
    the stage decides the status anyway. Editing the cell and sending the rows back plans them again.
    """
    out = []
    for r in rows:
        row = {"_row": r["_row"], **{f: _text(r.get(f)) for f in TABLE_FIELDS}}
        row["status"] = _text(r.get("ticket_stage")) or row["status"]
        out.append(row)
    return out


def clean_rows(raw) -> list[dict]:
    """Rows sent back by the preview table, checked before they reach plan(). Raises ValueError."""
    if not isinstance(raw, list) or not raw:
        raise ValueError("There are no task rows")
    if len(raw) > MAX_ROWS:
        raise ValueError(f"There are over {MAX_ROWS} task rows")
    rows, seen = [], set()
    for r in raw:
        if not isinstance(r, dict) or not isinstance(r.get("_row"), int) or isinstance(r.get("_row"), bool):
            raise ValueError("A row is malformed")
        if r["_row"] in seen:
            raise ValueError("Two rows have the same row number")
        seen.add(r["_row"])
        row = {"_row": r["_row"]}
        for f in TABLE_FIELDS:
            v = r.get(f)
            if v is not None and not isinstance(v, (str, int, float)):
                raise ValueError("A cell has an unsupported value")
            row[f] = _text(v)
            if len(row[f]) > MAX_CELL:
                raise ValueError("A cell is too long")
        rows.append(row)
    return rows


def public(entry: dict) -> dict:
    """An import entry without the underscore-prefixed values the router writes."""
    return {k: v for k, v in entry.items() if not k.startswith("_")}
