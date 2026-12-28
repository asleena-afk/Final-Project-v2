"""SQL shared by the task endpoints and the spreadsheet import: one place for the column list and the INSERT."""

# The editable task columns. Each one is a plain value on the tasks table.
COLS = ("meeting_id", "assignee_id", "title", "notes", "status", "priority", "due_date", "due_time", "is_blocked",
        "blocker_reason", "ticket_ref", "module", "estimate_hrs", "ticket_stage")

SELECT = """
select t.*, p.name as project_name, a.name as assignee_name, m.role as assignee_role
from tasks t
join projects p on p.id = t.project_id
left join profiles a on a.id = t.assignee_id
left join project_members m on m.project_id = t.project_id and m.user_id = t.assignee_id
"""


def insert_task(db, project_id, created_by, data: dict) -> dict:
    """Insert one task from a dict that has every column in COLS. Returns {'id': ...}."""
    return db.execute(
        f"insert into tasks (project_id,created_by,{','.join(COLS)}) values (%s,%s,{','.join(['%s'] * len(COLS))}) "
        "returning id",
        [project_id, created_by, *[data[c] for c in COLS]],
    ).fetchone()
