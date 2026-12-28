"""The import endpoints against a real database: who may import, preview writes nothing, and the edited rows are what is saved."""
CSV = ("Subject,Due date,Assignee,Priority\n"
       "Fix A,2026-12-30,dev,High\n"
       "Fix B,2026-12-31,Nobody,\n").encode()


def _preview(call, pid, who="pm"):
    return call("POST", f"/tasks/import?project_id={pid}&dry_run=true", who, files={"file": ("t.csv", CSV)})


def _tasks(call, pid):
    return call("GET", f"/tasks?project_id={pid}&page_size=100", "pm").json()["items"]


def test_import_is_for_the_project_manager_only(world):
    call, pid = world["call"], world["pid"]
    assert _preview(call, pid, "dev").status_code == 403     # a member, not the PM
    assert _preview(call, pid, "zed").status_code == 403     # not a member
    assert _preview(call, pid, None).status_code == 401      # visitor
    assert call("POST", f"/tasks/import/rows?project_id={pid}", "dev", json={"rows": [{"_row": 2}]}).status_code == 403


def test_preview_writes_nothing_and_returns_editable_rows(world):
    call, pid = world["call"], world["pid"]
    r = _preview(call, pid)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["totals"]["created"] == 2 and body["totals"]["warnings"] == 1
    assert [row["title"] for row in body["rows"]] == ["Fix A", "Fix B"]
    assert "Nobody" in body["created"][1]["warnings"][0]
    assert {m["name"] for m in body["members"]} >= {"Dev", "Qa"}
    assert _tasks(call, pid) == []                            # nothing was saved


def test_edited_rows_are_what_gets_imported(world):
    call, pid = world["call"], world["pid"]
    rows = _preview(call, pid).json()["rows"]
    rows[1]["assignee"] = "qa"                                # the PM fixes the unknown name in the table
    check = call("POST", f"/tasks/import/rows?project_id={pid}&dry_run=true", "pm", json={"rows": rows})
    assert check.json()["totals"]["warnings"] == 0 and _tasks(call, pid) == []
    done = call("POST", f"/tasks/import/rows?project_id={pid}", "pm", json={"rows": rows})
    assert done.status_code == 200 and done.json()["totals"]["created"] == 2
    saved = {t["title"]: t for t in _tasks(call, pid)}
    assert saved["Fix A"]["assignee_name"] == "Dev" and saved["Fix A"]["priority"] == "high"
    assert saved["Fix B"]["assignee_name"] == "Qa"
    logs = call("GET", f"/logs?project_id={pid}", "pm").json()["items"]
    assert sum(1 for entry in logs if entry["action"] == "created" and entry["entity"] == "task") == 2


def test_importing_the_same_file_again_changes_nothing(world):
    call, pid = world["call"], world["pid"]
    rows = _preview(call, pid).json()["rows"]
    assert call("POST", f"/tasks/import/rows?project_id={pid}", "pm", json={"rows": rows}).status_code == 200
    again = call("POST", f"/tasks/import/rows?project_id={pid}&dry_run=true", "pm", json={"rows": rows}).json()
    assert again["totals"]["created"] == 0 and again["totals"]["problems"] == 0
    assert len(_tasks(call, pid)) == 2


def test_bad_rows_are_rejected_before_planning(world):
    call, pid = world["call"], world["pid"]
    for body in ({"rows": []}, {"rows": [{"title": "no row number"}]}, {"rows": "x"}):
        assert call("POST", f"/tasks/import/rows?project_id={pid}", "pm", json=body).status_code == 422
