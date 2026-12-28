import io
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill, Border, Side
from openpyxl.utils import get_column_letter


def _put(ws, row, col, value):
    """Write a cell. Text is always stored as a string: openpyxl would turn text that starts with "=" into a
    live formula, and task titles, notes and AI summaries are user-controlled (formula injection)."""
    cell = ws.cell(row, col, value)
    if isinstance(value, str):
        cell.data_type = "s"
    return cell


def _attendees(meeting: dict) -> str:
    """Two lines: Internal and Client. A line is left out when it has no names."""
    lines = []
    for label, key in (("Internal", "attendees_internal"), ("Client", "attendees_client")):
        names = [n for n in (meeting.get(key) or []) if n]
        if names:
            lines.append(f"{label}: {', '.join(names)}")
    return "\n".join(lines)


def build_mom(meeting: dict) -> bytes:
    """Excel in the MOM layout: title, header lines, 4-column table, numbered Next action list."""
    wb = Workbook()
    ws = wb.active
    ws.title = (meeting["title"] or "MOM")[:31].translate({ord(c): " " for c in r"[]:*?/\\"})
    bold = Font(bold=True)
    thin = Side(style="thin")
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    wrap = Alignment(wrap_text=True, vertical="top")

    _put(ws, 1, 1, meeting["title"]).font = Font(bold=True, size=14)
    d = meeting.get("meeting_date")
    for r, (label, val) in enumerate(
        [("Date", d.strftime("%d %B %Y") if d else ""), ("Time", meeting.get("meeting_time") or ""),
         ("Location", meeting.get("location") or ""), ("Attendees", _attendees(meeting))], start=3):
        ws.cell(r, 1, label).font = bold
        _put(ws, r, 2, val).alignment = wrap
        ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=4)
    ws.row_dimensions[6].height = 32  # Internal and Client on two lines

    head = 8
    for c, h in enumerate(["No.", "Topic", "Details", "Action Items"], 1):
        cell = ws.cell(head, c, h)
        cell.font = bold; cell.border = box
        cell.fill = PatternFill("solid", fgColor="D9D9D9")
    r = head
    for row in meeting["summary_rows"] or []:
        r += 1
        vals = [row["no"], row["topic"], row.get("details", ""), "\n".join(f"- {a}" for a in row.get("action_items", []))]
        for c, v in enumerate(vals, 1):
            cell = _put(ws, r, c, v); cell.alignment = wrap; cell.border = box

    r += 2
    ws.cell(r, 1, "Next action:").font = bold
    for i, a in enumerate(meeting["next_actions"] or [], 1):
        r += 1
        ws.cell(r, 1, i)
        _put(ws, r, 2, a).alignment = wrap
        ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=4)

    for col, width in zip("ABCD", (8, 28, 70, 50)):
        ws.column_dimensions[col].width = width
    buf = io.BytesIO(); wb.save(buf)
    return buf.getvalue()


TASK_HEADERS = ["#", "Subject", "Status", "Priority", "Assignee", "Category", "Due date", "Due time",
                "Estimated time", "Description", "Blocked", "Blocker reason"]

_STATUS_LABEL = {"todo": "To Do", "in_progress": "In Progress", "pending_review": "Pending Review", "done": "Done"}
_PRIORITY_LABEL = {"high": "High", "medium": "Medium", "low": "Low"}


def build_tasks(rows: list[dict]) -> bytes:
    """The project's tasks as a plain table: one header row, one row per task.

    The columns are the ones task_import.py reads back, so the file can be edited and uploaded
    again without any conversion. No title lines above the table, on purpose: the importer takes
    the first row as the header.
    """
    wb = Workbook()
    ws = wb.active
    ws.title = "Tasks"
    thin = Side(style="thin")
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    wrap = Alignment(wrap_text=True, vertical="top")

    for c, h in enumerate(TASK_HEADERS, 1):
        cell = ws.cell(1, c, h)
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="D9D9D9")
        cell.border = box

    for r, t in enumerate(rows, 2):
        due = t.get("due_date")
        estimate = t.get("estimate_hrs")
        vals = [
            t.get("ticket_ref") or "",
            t.get("title") or "",
            t.get("ticket_stage") or _STATUS_LABEL.get(t.get("status"), ""),
            _PRIORITY_LABEL.get(t.get("priority"), ""),
            t.get("assignee_name") or "",
            t.get("module") or "",
            due.isoformat() if due else "",
            t.get("due_time") or "",
            estimate if estimate is not None else "",
            t.get("notes") or "",
            "Yes" if t.get("is_blocked") else "",
            t.get("blocker_reason") or "",
        ]
        for c, v in enumerate(vals, 1):
            cell = _put(ws, r, c, v)
            cell.border = box
            if c in (2, 10):  # Subject, Description
                cell.alignment = wrap

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(TASK_HEADERS))}{max(len(rows) + 1, 2)}"
    for c, width in enumerate((9, 36, 24, 10, 20, 16, 12, 10, 8, 46, 9, 26), 1):
        ws.column_dimensions[get_column_letter(c)].width = width
    buf = io.BytesIO(); wb.save(buf)
    return buf.getvalue()
