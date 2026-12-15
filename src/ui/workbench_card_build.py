# -*- coding: utf-8 -*-
"""Build step-card labels and accessibility metadata."""

from pathlib import PureWindowsPath

from ui.workspace_controls import WorkspaceTitle


def setup_card_content(card, step, order_label, dep_text, *, ui):
    layout = ui.QVBoxLayout(card)
    layout.setContentsMargins(12, 10, 12, 10)
    layout.setSpacing(5)

    top = ui.QHBoxLayout()
    top.setSpacing(6)
    card.step_name = step.name or "未命名步骤"
    top.addWidget(WorkspaceTitle(card.step_name, "StepTitle"), stretch=1)
    card._step_type = step.step_type
    card._is_gate = bool(getattr(step, "is_gate", False))
    if card._is_gate:
        card.gate_icon_label = ui.QLabel()
        card.gate_icon_label.setAccessibleName("检查点")
        top.addWidget(card.gate_icon_label)

    card.status_badge = ui.QLabel()
    card.status_badge.setObjectName("StatusBadge")
    card.status_badge.setProperty("stepStatus", "idle")
    card.status_badge.setAlignment(ui.Qt.AlignCenter)
    card.status_badge.hide()
    top.addWidget(card.status_badge)
    layout.addLayout(top)

    script = getattr(step, "script_path", "") or ""
    filename = PureWindowsPath(script).name if script else "未设置文件"
    card.subtitle = WorkspaceTitle(filename, "StepSubtitle", elide=ui.Qt.ElideMiddle)
    layout.addWidget(card.subtitle)

    meta = ui.QHBoxLayout()
    meta.setSpacing(5)
    type_name = ui.TYPE_LABELS.get(step.step_type, step.step_type)
    card.type_icon_label = ui.QLabel()
    card.type_icon_label.setAccessibleName(f"类型：{type_name}")
    meta.addWidget(card.type_icon_label)
    card.refresh_theme(card._dark)
    meta.addWidget(WorkspaceTitle(type_name, "StepType"), stretch=1)
    batch_tip = (
        f"{order_label} 是执行批次。\n"
        "批次由阶段顺序、上游依赖和检查点自动计算。\n"
        "同一批次的步骤在依赖满足后可一起执行；启用自动并行时可并行运行。"
    )
    if order_label == "B?":
        batch_tip = "执行批次不可用；看板仅供顺序浏览。请检查上方的批次诊断信息。"
    order = ui.QLabel(order_label)
    order.setObjectName("StepOrder")
    order.setToolTip(batch_tip)
    order.setAccessibleName(f"执行批次 {order_label}")
    order.setAlignment(ui.Qt.AlignCenter)
    meta.addWidget(order)
    layout.addLayout(meta)

    card.duration_badge = ui.QLabel("")
    card.duration_badge.setObjectName("DurationBadge")
    card.duration_badge.setVisible(False)
    layout.addWidget(card.duration_badge)

    gate = " · 检查点" if card._is_gate else ""
    details = f"类型：{type_name}{gate}\n文件：{script or '未设置'}\n{dep_text}"
    card.setToolTip(ui.plain_text_tooltip(f"{card.step_name}\n{details}\n{batch_tip}"))
    card.setAccessibleName(f"步骤：{card.step_name}")
    card.setAccessibleDescription(f"{order_label} · {details}")
    for label in card.findChildren(ui.QLabel):
        label.setAttribute(ui.Qt.WA_TransparentForMouseEvents, True)
