"""Batch edits are validated and committed as one workflow plan."""

import json

import pytest

from _schema_guard_utils import _use_temp_database
from exceptions import DependencyError, WorkflowError
from stage_mutation_service import move_steps_to_stage, move_step_to_stage, migrate_stage_steps


@pytest.fixture
def stages(monkeypatch, tmp_path):
    db = _use_temp_database(monkeypatch, tmp_path)
    workflow_id = db.create_workflow("测试").id
    first = db.list_stages(workflow_id)[0].uid
    second = db.create_stage(workflow_id, "目标").uid
    steps = [db.create_step(workflow_id, name, order=i, stage_uid=first) for i, name in enumerate("ABC")]
    db.update_step(steps[2].id, depends_on=json.dumps([steps[1].uid]))
    return db, workflow_id, first, second, steps


def test_invalid_final_dependency_rolls_back_every_step(stages):
    db, workflow_id, first, second, (a, b, c) = stages
    with pytest.raises(DependencyError):
        move_steps_to_stage(workflow_id, [a.id, b.id], second)
    assert [(s.id, s.stage_uid, s.order) for s in db.get_steps_by_workflow(workflow_id)] == [
        (a.id, first, 0), (b.id, first, 1), (c.id, first, 2),
    ]


def test_dependent_steps_can_move_together_into_empty_stage(stages):
    db, workflow_id, first, second, (a, b, c) = stages
    assert move_steps_to_stage(workflow_id, [b.id, c.id, c.id], second)
    assert [(s.id, s.stage_uid) for s in db.get_steps_by_workflow(workflow_id)] == [
        (a.id, first), (b.id, second), (c.id, second),
    ]
    assert migrate_stage_steps(workflow_id, first, second)
    assert [s.id for s in db.get_steps_by_workflow(workflow_id)] == [b.id, c.id, a.id]


def test_stale_selection_or_foreign_target_cannot_partially_apply(stages):
    db, workflow_id, first, second, (a, b, c) = stages
    other_id = db.create_workflow("另一个工作流").id
    with pytest.raises(WorkflowError):
        move_step_to_stage(workflow_id, c.id, db.list_stages(other_id)[0].uid)
    assert not move_steps_to_stage(workflow_id, [a.id, -1], second)
    assert [s.stage_uid for s in db.get_steps_by_workflow(workflow_id)] == [first] * 3
