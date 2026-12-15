"""Regression coverage for ordered, dependency-driven scheduling."""

from types import SimpleNamespace

import pytest

from engine import WorkflowEngine
from exceptions import DependencyError
from models import Step


def _step(uid, order, *deps, stage="a", gate=False):
    step = Step(uid=uid, order=order, name=uid, stage_uid=stage, is_gate=gate)
    step.set_depends_on(list(deps))
    return step


def _plan(steps, *, parallel=True):
    workflow = SimpleNamespace(parallel_enabled=parallel)
    batches = WorkflowEngine.compute_batches(workflow, steps, {"a": 0, "b": 1})
    return [[step.uid for step in batch] for batch in batches]


def test_newly_ready_gate_precedes_lower_order_ready_steps():
    steps = [
        _step("waiting", 0, "gate"), _step("first", 1), _step("other", 2, "first"),
        _step("gate", 3, "first", gate=True), _step("also", 4, "first", "first"),
    ]
    assert _plan(steps) == [["first"], ["gate"], ["waiting"], ["other", "also"]]
    assert _plan(steps, parallel=False) == [["first"], ["other"], ["gate"], ["waiting"], ["also"]]


def test_equal_order_uses_input_order_and_preserves_cross_stage_dependency_groups():
    steps = [
        _step("z", 1), _step("a", 1),
        _step("child-a", 1, "a", "outside", stage="b"),
        _step("child-z", 1, "z", stage="b"), _step("child-a2", 1, "a", stage="b"),
    ]
    assert _plan(steps) == [["z", "a"], ["child-a", "child-a2"], ["child-z"]]
    assert _plan(steps, parallel=False) == [[step.uid] for step in steps]


def test_cycle_reports_only_unresolved_steps_including_downstream():
    with pytest.raises(DependencyError) as error:
        _plan([_step("done", 0), _step("loop", 1, "loop"), _step("tail", 2, "loop")])
    assert "2 个步骤被阻塞" in str(error.value)
    assert "loop, tail" in str(error.value)
    assert "done" not in str(error.value)
