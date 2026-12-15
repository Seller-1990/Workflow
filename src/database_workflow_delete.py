# -*- coding: utf-8 -*-
"""Workflow deletion helpers."""

from __future__ import annotations

from typing import Callable

from sqlalchemy import or_, select

from models import (
    RecentWorkflow,
    RunHistory,
    Step,
    StepLog,
    Workflow,
    WorkflowStage,
    WorkflowVersion,
)


def delete_workflow_impl(workflow_id: int, *, get_session: Callable) -> bool:
    """Bulk-delete a workflow and related rows without ORM cascade loading."""

    with get_session() as session:
        workflow_row = (
            session.query(Workflow.id, Workflow.uid)
            .filter(Workflow.id == workflow_id)
            .first()
        )
        if not workflow_row:
            return False

        # Keep large histories inside SQLite instead of expanding an unbounded IN list.
        step_ids = select(Step.id).where(Step.workflow_id == workflow_id)
        history_ids = select(RunHistory.id).where(RunHistory.workflow_id == workflow_id)
        session.query(StepLog).filter(
            or_(StepLog.run_history_id.in_(history_ids), StepLog.step_id.in_(step_ids))
        ).delete(synchronize_session=False)

        for model in (RunHistory, WorkflowVersion, Step, WorkflowStage):
            session.query(model).filter(model.workflow_id == workflow_id).delete(
                synchronize_session=False
            )
        session.query(RecentWorkflow).filter(
            RecentWorkflow.workflow_uid == workflow_row.uid
        ).delete(synchronize_session=False)
        session.query(Workflow).filter(Workflow.id == workflow_id).delete(
            synchronize_session=False
        )
        session.commit()
        # F-06: 删除工作流会移除既有 sub_workflow 边（其它工作流指向本工作流的
        # 步骤随之失效），环检测缓存按 (parent, target) 键可能仍持有旧判定，
        # 必须随其它结构变更路径一并全量失效。
        from database import invalidate_cycle_check_cache
        invalidate_cycle_check_cache()
        return True
