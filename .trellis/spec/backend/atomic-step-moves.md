# Atomic step moves

## Applicability

Use this contract when changing the step table's stage actions, drag targets, stage migration, or `src/stage_mutation_service.py`.

## Required behavior

`move_steps_to_stage(workflow_id: int, step_ids: Iterable[int], target_stage_uid: str) -> bool` moves selected steps to the end of one real stage. `move_step_to_stage(workflow_id, step_id, target_stage_uid)` delegates with one ID. `migrate_stage_steps(workflow_id, from_stage_uid, to_stage_uid)` selects the source stage in the same session as the move.

1. Resolve unsaved editor changes before refreshing the table. A cancelled prompt ends the operation.
2. Load the workflow, its ordered steps and its own stages in one session. Deduplicate selected IDs in first-seen order. Insert into an empty target at its position among stages.
3. Apply stage assignments and global step order together. Validate the final plan with `compute_batches`. Commit once after validation. Surface failed validation without persisting partial changes.
4. Refresh the main window once and restore the selected step using its new stage. A display-only unassigned group has no writable stage UID.

| Input to `move_steps_to_stage` | Result |
|---|---|
| Empty selection, missing workflow ID or stale selected step | `False`, no commit |
| Missing workflow record or foreign or unknown target UID | `WorkflowError`, no commit |
| Final plan has a cycle or a dependency on a later stage | `DependencyError`, no commit |
| Valid selection, including related steps moving together | `True`, one commit |

## Forbidden behavior

Avoid looping over `move_step_to_stage` for a selection. For example, when B depends on A, moving A alone to a later stage can temporarily place B before A. Use `move_steps_to_stage(workflow_id, [a.id, b.id], target_uid)` so validation sees both new assignments. Never pass the display-only UID as a target or infer a target from another workflow.

## Required validation

Run `python -B -m pytest -p no:cacheprovider -q tests/test_batch_stage_moves.py tests/test_step_table_refresh.py tests/test_ui_batch_ops.py`. Check final order, rollback on invalid dependencies, selection cancellation, and empty-stage placement. For SQL counts, attach SQLAlchemy events to the engine returned by `database.init_db()` that the session factory uses.

## Related contracts

- [Database conventions](./database-guidelines.md)
- [Run-start progress](./workflow-start-progress.md)
