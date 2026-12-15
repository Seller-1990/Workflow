from collections import defaultdict
from heapq import heappop, heappush

from models import Step
from exceptions import DependencyError


def compute_batches(
    workflow,
    steps: list[Step],
    stage_order_by_uid: dict[str, int] | None = None,
) -> list[list[Step]]:
    """按阶段生成执行计划，区间和重试子集以外的依赖视为已完成。"""
    stage_order = stage_order_by_uid or {}
    parallel = bool(getattr(workflow, "parallel_enabled", False))
    stage_by_uid = {
        step.uid: int(stage_order.get(getattr(step, "stage_uid", None), 0) or 0)
        for step in steps
    }
    stages = defaultdict(list)
    dependencies = {}
    for step in steps:
        stage = stage_by_uid[step.uid]
        stages[stage].append(step)
        deps = frozenset(uid for uid in step.get_depends_on() if uid in stage_by_uid)
        for uid in deps:
            if stage_by_uid[uid] > stage:
                raise DependencyError(
                    f"跨阶段依赖不允许：步骤「{step.name}」依赖未来阶段的步骤 uid={uid}"
                )
        dependencies[step.uid] = deps

    batches = []
    for stage in sorted(stages):
        ordered = sorted(stages[stage], key=lambda step: step.order)
        if not parallel and not any(dependencies[step.uid] for step in ordered):
            batches.extend([step] for step in ordered)
        else:
            batches.extend(_schedule_stage(ordered, dependencies, parallel))
    return batches


def _schedule_stage(ordered, dependencies, parallel):
    """同依赖组同时就绪。只更新刚完成步骤的下游，按检查点优先级和原顺序出队。"""
    stage_uids = {step.uid for step in ordered}
    groups = []
    by_dependencies = {}
    waiting = defaultdict(list)
    remaining = []
    ready = []

    for step in ordered:
        deps = dependencies[step.uid]
        if parallel and not step.is_gate:
            if deps in by_dependencies:
                by_dependencies[deps].append(step)
                continue
            by_dependencies[deps] = [step]
            group = by_dependencies[deps]
        else:
            group = [step]

        index = len(groups)
        groups.append(group)
        # 更早阶段的依赖参与分组，但已在阶段边界满足。
        local_deps = deps & stage_uids
        remaining.append(len(local_deps))
        for uid in local_deps:
            waiting[uid].append(index)
        if not local_deps:
            heappush(ready, (not (parallel and step.is_gate), index))

    while ready:
        _, index = heappop(ready)
        yield groups[index]
        for step in groups[index]:
            for child in waiting.get(step.uid, ()):
                remaining[child] -= 1
                if remaining[child] == 0:
                    heappush(ready, (not (parallel and groups[child][0].is_gate), child))

    blocked = [step for group, count in zip(groups, remaining) if count for step in group]
    if blocked:
        names = ', '.join(step.name for step in blocked[:5])
        raise DependencyError(
            f"依赖形成循环或无法满足：{len(blocked)} 个步骤被阻塞 "
            f"({names}{'...' if len(blocked) > 5 else ''})。"
            f"请检查以下步骤的依赖关系是否形成环：{', '.join(step.uid for step in blocked)}"
        )
