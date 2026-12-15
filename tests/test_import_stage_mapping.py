import json

import pytest
from sqlalchemy import event

from _schema_guard_utils import _use_temp_database


def test_import_remaps_stage_uids_locally_and_defaults_to_first_created(monkeypatch, tmp_path):
    db = _use_temp_database(monkeypatch, tmp_path)
    path = tmp_path / "workflows.json"
    seed = {"id": "existing", "stages": [{"uid": "taken", "name": "original"}]}
    path.write_text(json.dumps({"version": 1, "workflows": [seed]}), encoding="utf-8")
    assert db.import_from_json(path) == 1

    workflows = [
        {
            "id": "one",
            "stages": [
                {"uid": " taken ", "name": "first", "order": 9},
                {"uid": "shared", "name": "middle", "order": 1},
                {"uid": "shared", "name": "last", "order": 0},
            ],
            "steps": [{"stage_uid": "taken"}, {"stage_uid": " shared "}, {}, {"stage_uid": "unknown"}],
        },
        {
            "id": "two",
            "stages": [{"uid": "local", "name": "local"}, {"uid": "shared", "name": "other"}],
            "steps": [{"stage_uid": "shared"}, {"stage_uid": "taken"}],
        },
    ]
    path.write_text(json.dumps({"version": 1, "workflows": workflows}), encoding="utf-8")
    result = db.import_from_json_with_warnings(path)
    assert (result.imported_count, result.warnings) == (2, [])
    with db.get_session() as session:
        stages = {stage.name: stage.uid for stage in session.query(db.WorkflowStage)}
    assert len(set(stages.values())) == 6
    assert stages["original"] == "taken"
    assert stages["middle"] == "shared"
    assert stages["local"] == "local"
    for uid, expected in [("one", ["first", "last", "first", "first"]), ("two", ["other", "local"])]:
        steps = db.get_steps_by_workflow(db.get_workflow_by_uid(uid).id)
        assert [step.stage_uid for step in steps] == [stages[name] for name in expected]


def test_import_reserves_legacy_default_and_rechecks_generated_uids(monkeypatch, tmp_path):
    db = _use_temp_database(monkeypatch, tmp_path)
    generated = iter(["legacy", "step", "occupied", "legacy", "free"])
    monkeypatch.setattr(db, "generate_uid", generated.__next__)
    workflows = [
        {"id": "first", "stages": [{"uid": "occupied"}]},
        {"id": "old", "stages": None, "steps": [{"stage_uid": "occupied"}]},
        {"id": "new", "stages": [{"uid": "legacy"}]},
    ]
    path = tmp_path / "legacy.json"
    path.write_text(json.dumps({"version": 1, "workflows": workflows}), encoding="utf-8")
    assert db.import_from_json(path) == len(workflows)
    with db.get_session() as session:
        stages = session.query(db.WorkflowStage).order_by(db.WorkflowStage.id).all()
    assert [stage.uid for stage in stages] == ["occupied", "legacy", "free"]
    steps = db.get_steps_by_workflow(db.get_workflow_by_uid("old").id)
    assert [step.stage_uid for step in steps] == ["legacy"]


def test_import_reads_stage_uids_once_per_file(monkeypatch, tmp_path):
    db = _use_temp_database(monkeypatch, tmp_path)
    stages = [{"uid": f"stage-{index}"} for index in range(32)]
    workflows = [{"id": uid, "stages": stages} for uid in ("first", "second")]
    path = tmp_path / "many.json"
    path.write_text(json.dumps({"version": 1, "workflows": workflows}), encoding="utf-8")
    reads = []

    def capture(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("SELECT") and "workflow_stages" in statement:
            reads.append(statement)

    event.listen(db._engine, "before_cursor_execute", capture)
    try:
        assert db.import_from_json(path) == 2
    finally:
        event.remove(db._engine, "before_cursor_execute", capture)
    assert len(reads) == 1


@pytest.mark.parametrize(("workflow", "field"), [
    ({"steps": [{"depends_on": [12]}]}, "steps[0].depends_on[0]"),
    ({"stages": [{"uid": 42}]}, "stages[0].uid"),
    ({"stages": [{"name": []}]}, "stages[0].name"),
])
def test_invalid_stage_or_dependency_identifies_field_before_writing(monkeypatch, tmp_path, workflow, field):
    db = _use_temp_database(monkeypatch, tmp_path)
    path = tmp_path / "invalid.json"
    path.write_text(json.dumps({"version": 1, "workflows": [{"id": "first"}, workflow]}), encoding="utf8")
    with pytest.raises(ValueError) as error:
        db.import_from_json(path)
    assert f"$.workflows[1].{field}" in str(error.value)
    assert db.list_workflows() == []


def test_null_optional_fields_use_import_defaults(monkeypatch, tmp_path):
    db = _use_temp_database(monkeypatch, tmp_path)
    path = tmp_path / "legacy.json"
    path.write_text(json.dumps({"version": 1, "workflows": None}), encoding="utf8")
    assert db.import_from_json(path) == 0
    workflows = [
        {"id": "one", "parallel": None, "steps": None},
        {"id": "two", "name": None, "steps": [{"id": None, "name": None}]},
    ]
    path.write_text(json.dumps({"version": 1, "workflows": workflows}), encoding="utf8")
    assert db.import_from_json(path) == 2
    assert db.get_workflow_by_uid("one").parallel_enabled is False
    step, = db.get_steps_by_workflow(db.get_workflow_by_uid("two").id)
    assert step.uid and step.name == "步骤 1"
