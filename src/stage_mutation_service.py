# -*- coding: utf-8 -*-
"""Stage and step ordering mutation service."""

from __future__ import annotations

from typing import Iterable

from database import get_session
from engine_core.batch import compute_batches
from exceptions import WorkflowError
from models import Step, Workflow, WorkflowStage


def _load_plan(session, workflow_id: int):
    workflow = session.get(Workflow, workflow_id)
    if not workflow:
        raise WorkflowError("工作流不存在")
    steps = (
        session.query(Step).filter(Step.workflow_id == workflow_id)
        .order_by(Step.order, Step.id).all()
    )
    stages = (
        session.query(WorkflowStage)
        .filter(WorkflowStage.workflow_id == workflow_id)
        .order_by(WorkflowStage.order, WorkflowStage.created_at, WorkflowStage.id)
        .all()
    )
    return workflow, steps, stages


def _save_plan(session, workflow, steps, stages, overrides=None, ordered_ids=()):
    stage_map = {stage.uid: int(stage.order or 0) for stage in stages}
    by_id = {step.id: step for step in steps}
    for index, step_id in enumerate(ordered_ids):
        step = by_id.get(int(step_id))
        if step is None:
            raise WorkflowError("步骤已变更，请刷新后重试")
        step.order = index
    for step_id, stage_uid in (overrides or {}).items():
        if stage_uid not in stage_map or int(step_id) not in by_id:
            raise WorkflowError("步骤或目标阶段已变更，请刷新后重试")
        by_id[int(step_id)].stage_uid = stage_uid
    compute_batches(workflow, steps, stage_map)
    session.commit()
    return True


def apply_orders_and_stage_updates(
    workflow_id: int,
    stage_overrides: dict[int, str] | None,
    step_ids_in_order: Iterable[int],
) -> bool:
    """Apply step order and stage changes in one transaction."""
    if not workflow_id:
        return False

    with get_session() as session:
        plan = _load_plan(session, workflow_id)
        return _save_plan(session, *plan, stage_overrides, step_ids_in_order)


def move_stage_order(workflow_id: int, stage_uid: str, delta: int) -> bool:
    """Move a stage up or down and validate the resulting execution plan."""
    if not workflow_id or delta not in (-1, 1):
        return False

    with get_session() as session:
        workflow, steps, stages = _load_plan(session, workflow_id)
        index = next((i for i, item in enumerate(stages) if item.uid == stage_uid), None)
        if index is None:
            return False

        target_index = index + delta
        if target_index < 0 or target_index >= len(stages):
            return False

        stage, other = stages[index], stages[target_index]
        stage.order, other.order = int(other.order or 0), int(stage.order or 0)
        return _save_plan(session, workflow, steps, stages)


def _plan_move(steps_sorted, moving_ids, target, stage_order):
    """按选择顺序追加到目标阶段，空阶段也保留其在全局顺序中的位置。"""
    overrides = dict.fromkeys(moving_ids, target)
    keep_ids = []
    insert_at = 0
    for step in steps_sorted:
        if step.id in overrides:
            continue
        keep_ids.append(step.id)
        if step.stage_uid == target or stage_order.get(step.stage_uid, 0) < stage_order.get(target, 0):
            insert_at = len(keep_ids)
    keep_ids[insert_at:insert_at] = overrides
    return overrides, keep_ids


def plan_stage_migration(
    steps_sorted: list[Step], from_stage_uid: str, to_stage_uid: str, *, stage_order=None,
) -> tuple[dict[int, str], list[int]]:
    moving_ids = [step.id for step in steps_sorted if step.stage_uid == from_stage_uid]
    return _plan_move(steps_sorted, moving_ids, to_stage_uid, stage_order or {})


def migrate_stage_steps(workflow_id: int, from_stage_uid: str, to_stage_uid: str) -> bool:
    """Move all steps from one stage to another with execution-plan validation."""
    if not workflow_id:
        return False
    if from_stage_uid == to_stage_uid:
        return True

    with get_session() as session:
        workflow, steps, stages = _load_plan(session, workflow_id)
        order = {stage.uid: stage.order for stage in stages}
        steps.sort(key=lambda step: order.get(step.stage_uid, 0))
        changes, ids = plan_stage_migration(steps, from_stage_uid, to_stage_uid, stage_order=order)
        if not changes:
            return True
        return _save_plan(session, workflow, steps, stages, changes, ids)


def move_steps_to_stage(workflow_id: int, step_ids: Iterable[int], target_stage_uid: str) -> bool:
    """Validate the final state of the whole selection before committing any change."""
    if not workflow_id:
        return False
    with get_session() as session:
        workflow, steps, stages = _load_plan(session, workflow_id)
        order = {stage.uid: stage.order for stage in stages}
        steps.sort(key=lambda step: order.get(step.stage_uid, 0))
        changes, ids = _plan_move(steps, step_ids, target_stage_uid, order)
        if not changes or not changes.keys() <= {step.id for step in steps}:
            return False
        return _save_plan(session, workflow, steps, stages, changes, ids)


def move_step_to_stage(workflow_id: int, step_id: int, target_stage_uid: str) -> bool:
    """Move one step to the end of a target stage with execution-plan validation."""
    return move_steps_to_stage(workflow_id, [step_id], target_stage_uid)
