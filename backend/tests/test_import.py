"""No database needed: spreadsheet reading, the import plan and the Excel export round-trip."""
import io
from datetime import date
from decimal import Decimal

import pytest
from openpyxl import Workbook, load_workbook

from app.services import task_import
from app.services.excel import TASK_HEADERS, build_tasks

MEMBERS = [{"user_id": "u-ali", "name": "Ali Baba"}, {"user_id": "u-sara", "name": "Sara Lee"}]


def sheet(headers, *rows):
    """A tiny .xlsx in memory: one header row plus data rows."""
    wb = Workbook(); ws = wb.active
    ws.append(headers)
    for r in rows:
        ws.append(r)
    buf = io.BytesIO(); wb.save(buf)
    return buf.getvalue()


def csv_bytes(text):
    return text.encode("utf-8-sig")  # Redmine CSVs start with a BOM


def task_row(**over):
    """A task the way the database returns it (t.* plus assignee_name from the SELECT)."""
    base = {"id": "t-1", "title": "Fix login", "ticket_ref": "100", "status": "in_progress",
            "priority": "medium", "due_date": date(2026, 11, 30), "due_time": "10:00",
            "assignee_id": "u-ali", "assignee_name": "Ali Baba", "notes": "keep me", "module": "Auth",
            "estimate_hrs": Decimal("4"), "ticket_stage": None, "is_blocked": False, "blocker_reason": None}
    return {**base, **over}


# ------------------------------------------------------------------ reading the file
def test_read_rows_csv_columns_and_row_numbers():
    data = csv_bytes("#,Subject,Status,Priority,Assignee,Category,Due date,Estimated time\r\n"
                     "100,Fix login,FOR TESTING,High,Ali Baba,Auth,2026-12-15,4\r\n"
                     ",Fresh task,New,Normal,,,,\r\n")
    rows = task_import.read_rows("redmine.csv", data)
    assert rows[0]["_row"] == 2 and rows[0]["ticket_ref"] == "100"
    assert rows[0]["title"] == "Fix login" and rows[0]["status"] == "FOR TESTING"
    assert rows[1]["_row"] == 3 and rows[1]["ticket_ref"] == "" and rows[1]["priority"] == "Normal"


def test_read_rows_ignores_unknown_columns_and_empty_rows():
    data = csv_bytes("Tracker,#,Subject,Project,Start date,% Done\r\n"
                     "\r\n"
                     "Bug,100,Fix login,Web,2026-01-01,50\r\n")
    rows = task_import.read_rows("redmine.csv", data)
    assert len(rows) == 1 and set(rows[0]) == {"_row", "ticket_ref", "title"}
    assert rows[0]["_row"] == 3  # the blank row keeps the real spreadsheet numbering


def test_read_rows_xlsx_numbers_and_date_cells():
    data = sheet(["#", "Subject", "Due date", "Estimated time"],
                 [100, "Fix login", date(2026, 12, 15), 4.5])
    rows = task_import.read_rows("tasks.xlsx", data)
    assert rows[0]["ticket_ref"] == "100"          # a whole number does not become "100.0"
    assert rows[0]["due_date"] == "2026-12-15"     # a date cell becomes an ISO date
    assert rows[0]["estimate_hrs"] == "4.5"


def test_read_rows_rejects_other_file_types_and_broken_files():
    with pytest.raises(task_import.UnsupportedFile):
        task_import.read_rows("a.pdf", b"x")
    with pytest.raises(task_import.BadFile):
        task_import.read_rows("a.xlsx", b"not an excel file")
    with pytest.raises(task_import.BadFile):
        task_import.read_rows("a.xlsx", None)


# ------------------------------------------------------------------ the plan
def test_plan_updates_by_ticket_and_blank_cells_keep_values():
    rows = [{"_row": 2, "ticket_ref": "100", "title": "Fix login page", "status": "FOR TESTING",
             "priority": "Urgent", "due_date": "15/12/2026", "module": "", "notes": "", "estimate_hrs": "6"}]
    result = task_import.plan(rows, [task_row()], MEMBERS)
    assert result["totals"] == {"rows": 1, "created": 0, "updated": 1, "unchanged": 0, "problems": 0, "warnings": 0}
    patch = result["updated"][0]["_patch"]
    assert patch["title"] == "Fix login page"
    assert patch["status"] == "pending_review"           # FOR TESTING decides the status
    assert patch["priority"] == "high"                   # Urgent
    assert patch["due_date"] == date(2026, 12, 15)       # day-first, like a Redmine export
    assert patch["estimate_hrs"] == 6.0
    assert "module" not in patch and "notes" not in patch and "assignee_id" not in patch  # blank keeps
    changes = result["updated"][0]["changes"]
    assert changes["status"] == ["in_progress", "pending_review"]
    assert changes["estimate_hrs"] == [4.0, 6.0]         # Decimal 4 from the database
    assert "notes" not in changes


def test_plan_creates_with_defaults():
    rows = [{"_row": 2, "ticket_ref": "#200", "title": "Fresh task", "status": "New", "priority": "Normal",
             "assignee": "sara lee", "due_date": "2026-12-01", "module": "Pay", "estimate_hrs": "4",
             "notes": "From Redmine"}]
    result = task_import.plan(rows, [], MEMBERS)
    assert result["totals"]["created"] == 1 and result["created"][0]["ticket_ref"] == "200"
    data = result["created"][0]["_data"]
    assert data["status"] == "todo" and data["ticket_stage"] is None
    assert data["priority"] == "medium"
    assert data["assignee_id"] == "u-sara"               # the name is matched case-insensitively
    assert data["due_date"] == date(2026, 12, 1)
    assert data["estimate_hrs"] == 4.0 and data["notes"] == "From Redmine"
    assert data["is_blocked"] is False and data["meeting_id"] is None


def test_plan_matches_by_title_and_backfills_the_ticket():
    rows = [{"_row": 2, "ticket_ref": "100", "title": "Fix login", "status": "", "due_date": ""}]
    result = task_import.plan(rows, [task_row(ticket_ref=None)], MEMBERS)
    entry = result["updated"][0]
    assert entry["_patch"] == {"ticket_ref": "100"}
    assert entry["changes"] == {"ticket_ref": [None, "100"]}


def test_plan_unchanged_when_nothing_differs():
    rows = [{"_row": 2, "ticket_ref": "100", "title": "Fix login", "status": "In Progress",
             "priority": "Medium", "due_date": "2026-11-30", "assignee": "Ali Baba", "module": "Auth",
             "estimate_hrs": "4", "notes": "keep me"}]
    result = task_import.plan(rows, [task_row()], MEMBERS)
    assert result["totals"] == {"rows": 1, "created": 0, "updated": 0, "unchanged": 1, "problems": 0, "warnings": 0}


def test_plan_stage_update_drives_status():
    rows = [{"_row": 2, "ticket_ref": "100", "status": "CLOSED"}]
    task = task_row(ticket_stage="FOR DEVELOPMENT", status="todo")
    entry = task_import.plan(rows, [task], MEMBERS)["updated"][0]
    assert entry["_patch"]["ticket_stage"] == "CLOSED"
    assert entry["_patch"]["status"] == "done"
    assert entry["changes"]["ticket_stage"] == ["FOR DEVELOPMENT", "CLOSED"]


def test_plain_status_on_a_staged_task_is_a_problem():
    rows = [{"_row": 2, "ticket_ref": "100", "status": "In Progress"}]
    task = task_row(ticket_stage="FOR TESTING")
    result = task_import.plan(rows, [task], MEMBERS)
    assert result["totals"]["problems"] == 1
    assert "ticket stage" in result["problems"][0]["reason"]


def test_plan_problems_are_collected_not_fatal():
    rows = [
        {"_row": 2, "title": ""},
        {"_row": 3, "ticket_ref": "100", "status": "Banana"},
        {"_row": 4, "ticket_ref": "999"},
        {"_row": 5, "title": "New one", "due_date": ""},
        {"_row": 6, "title": "New one", "due_date": "2026-12-01", "assignee": "Nobody"},
    ]
    result = task_import.plan(rows, [task_row()], MEMBERS)
    assert result["totals"]["problems"] == 4 and not result["updated"]
    assert len(result["created"]) == 1  # the unknown assignee is a warning, not a problem
    reasons = " | ".join(p["reason"] for p in result["problems"])
    assert "ticket number or a subject" in reasons
    assert "not a status" in reasons
    assert "A new task needs a subject" in reasons
    assert "A new task needs a due date" in reasons
    assert "Nobody" not in reasons


def test_duplicate_ticket_inside_the_file_is_a_problem():
    rows = [{"_row": 2, "ticket_ref": "300", "title": "A", "due_date": "2026-12-01"},
            {"_row": 3, "ticket_ref": "300", "title": "A again", "due_date": "2026-12-02"}]
    result = task_import.plan(rows, [], MEMBERS)
    assert result["totals"]["created"] == 1 and result["totals"]["problems"] == 1
    assert "already in this file" in result["problems"][0]["reason"]


def test_ambiguous_title_match_is_a_problem():
    rows = [{"_row": 2, "title": "Fix login", "due_date": "2026-12-01"}]
    result = task_import.plan(rows, [task_row(), task_row(id="t-2", ticket_ref=None)], MEMBERS)
    assert result["totals"]["problems"] == 1
    assert "More than one task" in result["problems"][0]["reason"]


def test_blocked_needs_a_reason_and_unblocking_clears_it():
    rows = [{"_row": 2, "title": "B", "due_date": "2026-12-01", "is_blocked": "Yes"}]
    assert task_import.plan(rows, [], MEMBERS)["totals"]["problems"] == 1

    rows = [{"_row": 2, "ticket_ref": "100", "is_blocked": "No"}]
    task = task_row(is_blocked=True, blocker_reason="waiting on client")
    entry = task_import.plan(rows, [task], MEMBERS)["updated"][0]
    assert entry["_patch"] == {"is_blocked": False, "blocker_reason": None}

    # blank Blocked keeps the flag and the reason; a new reason is still applied
    rows = [{"_row": 2, "ticket_ref": "100", "is_blocked": "Yes", "blocker_reason": "still waiting"}]
    entry = task_import.plan(rows, [task], MEMBERS)["updated"][0]
    assert entry["_patch"] == {"blocker_reason": "still waiting"}


def test_due_date_formats():
    rows = [{"_row": 2 + i, "title": f"T{i}", "due_date": d}
            for i, d in enumerate(["2026-12-15", "15/12/2026", "15-12-2026", "15.12.2026", "15/12/26",
                                   "15/12/2026 14:30"])]
    rows.append({"_row": 9, "title": "Bad", "due_date": "31/31/2026"})
    result = task_import.plan(rows, [], MEMBERS)
    assert result["totals"]["created"] == 6
    assert all(e["_data"]["due_date"] == date(2026, 12, 15) for e in result["created"])
    assert result["totals"]["problems"] == 1


def test_assignee_changes_show_names():
    rows = [{"_row": 2, "ticket_ref": "100", "assignee": "Sara Lee"}]
    entry = task_import.plan(rows, [task_row()], MEMBERS)["updated"][0]
    assert entry["_patch"]["assignee_id"] == "u-sara"
    assert entry["changes"]["assignee_id"] == ["Ali Baba", "Sara Lee"]


# ------------------------------------------------------------------ the Excel round trip
def test_build_tasks_layout():
    ws = load_workbook(io.BytesIO(build_tasks([task_row()]))).active
    assert [c.value for c in ws[1]] == TASK_HEADERS
    assert ws["A2"].value == "100" and ws["B2"].value == "Fix login"
    assert ws["C2"].value == "In Progress" and ws["D2"].value == "Medium"
    assert ws["E2"].value == "Ali Baba" and ws["F2"].value == "Auth"
    assert ws["G2"].value == "2026-11-30" and ws["I2"].value == 4
    assert (ws["K2"].value or "") == ""                  # not blocked (openpyxl reads "" as None)
    assert ws.freeze_panes == "A2"


def test_export_import_round_trip():
    tasks = [
        task_row(),
        task_row(id="t-2", ticket_ref=None, title="Write docs", status="done", priority="low",
                 assignee_id=None, assignee_name=None, notes="", module=None, estimate_hrs=None,
                 due_date=date(2026, 10, 5), due_time=None),
        task_row(id="t-3", title="UAT fixes", ticket_ref="103", ticket_stage="UAT FIXPACK", status="pending_review",
                 is_blocked=True, blocker_reason="waiting on client", assignee_id="u-sara",
                 assignee_name="Sara Lee"),
    ]
    rows = task_import.read_rows("tasks.xlsx", build_tasks(tasks))
    result = task_import.plan(rows, tasks, MEMBERS)
    assert result["totals"] == {"rows": 3, "created": 0, "updated": 0, "unchanged": 3, "problems": 0, "warnings": 0}


def test_unknown_assignee_imports_unassigned_with_a_warning():
    new = {"_row": 2, "title": "Chase vendor", "due_date": "2026-12-01", "assignee": "Jerry"}
    known = {"_row": 3, "title": "Write docs", "due_date": "2026-12-01", "assignee": "sara lee"}
    result = task_import.plan([new, known], [], MEMBERS)
    assert result["totals"]["problems"] == 0 and result["totals"]["created"] == 2 and result["totals"]["warnings"] == 1
    by_title = {e["title"]: e for e in result["created"]}
    assert by_title["Chase vendor"]["_data"]["assignee_id"] is None
    assert "'Jerry' is not a member" in by_title["Chase vendor"]["warnings"][0]
    assert by_title["Write docs"]["_data"]["assignee_id"] == "u-sara" and by_title["Write docs"]["warnings"] == []


def test_unknown_assignee_on_an_update_keeps_the_current_assignee():
    rows = [{"_row": 2, "ticket_ref": "100", "assignee": "Jerry", "priority": "Low"}]
    entry = task_import.plan(rows, [task_row()], MEMBERS)["updated"][0]
    assert "assignee_id" not in entry["_patch"] and entry["_patch"]["priority"] == "low"
    assert "current assignee is kept" in entry["warnings"][0]


def test_table_rows_show_one_status_column_with_the_stage_first():
    rows = [{"_row": 2, "ticket_ref": "7", "title": "A", "status": "New", "ticket_stage": "FOR TESTING", "assignee": "Sara"},
            {"_row": 3, "title": "B", "status": "Done"}]
    out = task_import.table_rows(rows)
    assert out[0] == {"_row": 2, "ticket_ref": "7", "title": "A", "status": "FOR TESTING", "priority": "", "assignee": "Sara",
                      "module": "", "due_date": "", "due_time": "", "estimate_hrs": "", "notes": "", "is_blocked": "",
                      "blocker_reason": ""}
    assert out[1]["status"] == "Done"


def test_edited_rows_plan_like_the_file_did():
    rows = [{"_row": 2, "title": "Chase vendor", "due_date": "2026-12-01", "assignee": "Jerry"}]
    first = task_import.plan(task_import.clean_rows(task_import.table_rows(rows)), [], MEMBERS)
    assert first["totals"]["warnings"] == 1 and first["created"][0]["_data"]["assignee_id"] is None
    edited = task_import.clean_rows([{**task_import.table_rows(rows)[0], "assignee": "Sara Lee"}])
    second = task_import.plan(edited, [], MEMBERS)
    assert second["totals"]["warnings"] == 0 and second["created"][0]["_data"]["assignee_id"] == "u-sara"


def test_clean_rows_rejects_malformed_input():
    import pytest
    good = {"_row": 2, "title": "A"}
    assert task_import.clean_rows([good])[0]["estimate_hrs"] == ""
    assert task_import.clean_rows([{**good, "estimate_hrs": 4.0}])[0]["estimate_hrs"] == "4"
    for bad in ([], "x", [1], [{"title": "A"}], [{"_row": "2"}], [{"_row": True}], [good, good],
                [{**good, "title": ["x"]}], [{**good, "notes": "x" * 10_001}]):
        with pytest.raises(ValueError):
            task_import.clean_rows(bad)


def test_two_rows_cannot_change_the_same_task():
    by_ticket = [{"_row": 2, "ticket_ref": "100", "priority": "High"}, {"_row": 3, "ticket_ref": "100", "priority": "Low"}]
    result = task_import.plan(by_ticket, [task_row()], MEMBERS)
    assert [e["row"] for e in result["updated"]] == [2]
    assert result["problems"][0]["row"] == 3 and "Row 2 already matches this task" in result["problems"][0]["reason"]
    # one row by subject and one by ticket reach the same task as well
    mixed = [{"_row": 2, "title": "Fix login", "priority": "High"}, {"_row": 3, "ticket_ref": "100", "priority": "Low"}]
    assert task_import.plan(mixed, [task_row()], MEMBERS)["totals"]["problems"] == 1
    # a row that was itself skipped does not block the next one
    bad_then_good = [{"_row": 2, "ticket_ref": "100", "priority": "Banana"}, {"_row": 3, "ticket_ref": "100", "priority": "Low"}]
    result = task_import.plan(bad_then_good, [task_row()], MEMBERS)
    assert [e["row"] for e in result["updated"]] == [3] and result["problems"][0]["row"] == 2


def test_ambiguous_dates_get_a_warning_and_clear_ones_do_not():
    def warned(text):
        row = {"_row": 2, "title": "New one", "due_date": text}
        return task_import.plan([row], [], MEMBERS)["created"][0]["warnings"]

    assert "read day first, as 3 April 2026" in warned("03/04/2026")[0]
    assert "as 4 March 2026" in warned("04/03/26")[0]  # two-digit year
    assert warned("2026-04-03") == []   # ISO: no doubt
    assert warned("13/04/2026") == []   # 13 can only be a day
    assert warned("05/05/2026") == []   # same either way


def test_date_warning_on_an_update_only_when_the_date_changes():
    changed = task_import.plan([{"_row": 2, "ticket_ref": "100", "due_date": "03/04/2026"}], [task_row()], MEMBERS)
    assert "read day first" in changed["updated"][0]["warnings"][0]
    same = task_row(due_date=date(2026, 4, 3))
    result = task_import.plan([{"_row": 2, "ticket_ref": "100", "due_date": "03/04/2026"}], [same], MEMBERS)
    assert result["totals"]["warnings"] == 0 and result["totals"]["unchanged"] == 1
