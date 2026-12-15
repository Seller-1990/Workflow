"""SQLite history queries with multiple attempts and small variable budgets."""

import sqlite3

from _schema_guard_utils import _use_temp_database
from models import RunHistory


def test_recent_logs_prefer_the_latest_attempt_within_each_run(monkeypatch, tmp_path):
    db = _use_temp_database(monkeypatch, tmp_path)
    workflow = db.create_workflow("recent")
    step = db.create_step(workflow.id, "step")
    old, recent = [db.create_run_history(workflow.id) for _ in range(2)]
    db.create_step_log(old.id, step.id, order=0)
    attempts = [db.create_step_log(recent.id, step.id, order=0) for _ in range(2)]
    logs = db.get_recent_step_logs_for_step(workflow.id, step.id, limit=1)
    assert [log.id for log in logs] == [attempts[1].id, attempts[0].id]


def test_workflow_delete_keeps_large_id_sets_inside_sqlite(monkeypatch, tmp_path):
    db = _use_temp_database(monkeypatch, tmp_path)
    first = db.create_workflow("many")
    other = db.create_workflow("other")
    retained = db.create_run_history(other.id)
    with db.get_session() as session:
        session.add_all(RunHistory(workflow_id=first.id, run_id=str(i)) for i in range(40))
        session.commit()
    with db.init_db().connect() as connection:
        raw = connection.connection.driver_connection
        if hasattr(raw, "setlimit"):
            raw.setlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER, 20)
    assert db.delete_workflow(first.id)
    assert db.get_run_histories_by_workflow(first.id) == []
    assert db.get_latest_run_history(other.id).id == retained.id
