# -*- coding: utf-8 -*-
"""Build inspector run controls. Temporary arguments remain session-only state."""

from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QPushButton, QVBoxLayout, QWidget


def create_step_run_controls(panel) -> QWidget:
    controls = QWidget()
    layout = QVBoxLayout(controls)
    layout.setContentsMargins(0, 4, 0, 0)
    layout.setSpacing(9)
    actions = QHBoxLayout()
    actions.setSpacing(8)
    panel.btn_run_only_step = QPushButton("只运行此步骤")
    panel.btn_run_only_step.setObjectName("InspectorPrimary")
    panel.btn_run_only_step.clicked.connect(lambda: panel._request_step_run("only_step"))
    panel.btn_run_from_step = QPushButton("从此步骤开始")
    panel.btn_run_from_step.setObjectName("InspectorRunFrom")
    panel.btn_run_from_step.clicked.connect(lambda: panel._request_step_run("from_step"))
    for button in (panel.btn_run_only_step, panel.btn_run_from_step):
        actions.addWidget(button, 1)
    layout.addLayout(actions)
    panel.check_modify_run_args = QCheckBox("本次修改参数")
    panel.check_modify_run_args.setToolTip("运行前设置本次临时参数，保留步骤默认配置。")
    layout.addWidget(panel.check_modify_run_args)
    return controls
