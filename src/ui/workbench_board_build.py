# -*- coding: utf-8 -*-
"""Build the board shell and the stage headers."""

from PySide6.QtCore import QSize, Qt

from ui.icons import icon
from ui.text_utils import plain_text_tooltip
from ui.workspace_controls import WorkspaceTitle


def setup_lane(lane, *, ui):
    lane.layout = ui.QVBoxLayout(lane)
    lane.layout.setContentsMargins(0, 0, 0, 0)
    lane.layout.setSpacing(9)

    header = ui.QHBoxLayout()
    header.setContentsMargins(1, 0, 1, 0)
    header.setSpacing(8)
    code = f"S{lane.index + 1}"
    lane.code = ui.QLabel(code)
    lane.code.setObjectName("StageCode")
    lane.code.setAlignment(Qt.AlignCenter)
    header.addWidget(lane.code)
    header.addWidget(WorkspaceTitle(lane.stage_name, "StageTitle"), stretch=1)
    lane.count_label = ui.QLabel("0 步")
    lane.count_label.setObjectName("StageCount")
    header.addWidget(lane.count_label)
    lane.layout.addLayout(header)

    lane.progress = ui.SmoothProgressBar()
    lane.progress.setObjectName("StageProgress")
    lane.progress.setRange(0, 100)
    lane.progress.setValue(0)
    lane.progress.setTextVisible(False)
    lane.progress.setFixedHeight(2)
    lane.progress.setProperty("stageStatus", "idle")
    lane.progress.setToolTip("阶段进度：0/0")
    lane.progress.setAccessibleName(f"阶段进度：{code} {lane.stage_name}")
    lane.layout.addWidget(lane.progress)

    lane.cards_box = ui.QVBoxLayout()
    lane.cards_box.setSpacing(10)
    lane.layout.addLayout(lane.cards_box, stretch=1)
    lane.empty_label = ui.QLabel("暂无步骤")
    lane.empty_label.setObjectName("EmptyLane")
    lane.empty_label.setAlignment(Qt.AlignCenter)
    lane.cards_box.addWidget(lane.empty_label)

    hint = "\n点击选中阶段，拖入步骤可变更阶段或顺序" if lane.stage_uid else ""
    lane.setToolTip(plain_text_tooltip(f"{code} {lane.stage_name}{hint}"))
    lane.setAccessibleName(f"阶段：{code} {lane.stage_name}")


def update_toolbar_icons(panel, colors):
    add = icon("action.add", color=colors["muted"])
    panel.btn_add_step.setIcon(add)
    panel.btn_add_stage.setIcon(add)


def setup_board_ui(panel, *, ui):
    panel.setAccessibleName("阶段看板")
    panel.setAccessibleDescription("左右键选择阶段，上下键选择步骤")
    root = ui.QVBoxLayout(panel)
    root.setContentsMargins(0, 0, 0, 0)
    root.setSpacing(14)

    toolbar = ui.QFrame()
    toolbar.setObjectName("BoardToolbar")
    toolbar_layout = ui.QHBoxLayout(toolbar)
    toolbar_layout.setContentsMargins(0, 0, 0, 0)
    toolbar_layout.setSpacing(8)

    panel.selection_hint = WorkspaceTitle("未选择工作流", "SelectionHint", elide=Qt.ElideMiddle)
    toolbar_layout.addWidget(panel.selection_hint, stretch=1)

    panel.btn_add_step = ui.QPushButton("添加步骤")
    panel.btn_add_step.setIconSize(QSize(14, 14))
    panel.btn_add_step.setObjectName("GhostButton")
    panel.btn_add_step.setToolTip("添加步骤到当前选中的阶段")
    panel.btn_add_step.setAccessibleName("添加步骤")
    panel.btn_add_step.clicked.connect(panel._request_add_step)
    toolbar_layout.addWidget(panel.btn_add_step)

    panel.btn_add_stage = ui.QPushButton("新阶段")
    panel.btn_add_stage.setIconSize(QSize(14, 14))
    panel.btn_add_stage.setObjectName("GhostButton")
    panel.btn_add_stage.setToolTip("在当前阶段之后新增阶段")
    panel.btn_add_stage.setAccessibleName("新增阶段")
    panel.btn_add_stage.clicked.connect(panel._request_add_stage)
    toolbar_layout.addWidget(panel.btn_add_stage)
    root.addWidget(toolbar)
    panel.setFocusPolicy(Qt.StrongFocus)

    panel.batch_warning = ui.QLabel()
    panel.batch_warning.setObjectName("BatchWarning")
    panel.batch_warning.setTextFormat(Qt.PlainText)
    panel.batch_warning.setWordWrap(True)
    panel.batch_warning.setTextInteractionFlags(ui.Qt.TextSelectableByMouse)
    panel.batch_warning.setVisible(False)
    root.addWidget(panel.batch_warning)

    panel.scroll = ui.QScrollArea()
    panel.scroll.setObjectName("StageBoardScroll")
    panel.scroll.setFocusPolicy(Qt.NoFocus)
    panel.scroll.setWidgetResizable(False)
    panel.scroll.setFrameShape(ui.QFrame.NoFrame)
    panel.scroll.setHorizontalScrollBarPolicy(ui.Qt.ScrollBarAsNeeded)
    panel.scroll.setVerticalScrollBarPolicy(ui.Qt.ScrollBarAsNeeded)

    panel.board_widget = ui.QWidget()
    panel.board_widget.setObjectName("StageBoard")
    panel.board_widget.setSizePolicy(ui.QSizePolicy.Minimum, ui.QSizePolicy.Minimum)
    panel.board_layout = ui.QHBoxLayout(panel.board_widget)
    panel.board_layout.setContentsMargins(0, 0, 0, 0)
    panel.board_layout.setSpacing(ui.STAGE_LANE_GAP)
    panel.board_layout.setAlignment(ui.Qt.AlignLeft | ui.Qt.AlignTop)
    panel.scroll.setWidget(panel.board_widget)
    panel.scroll.viewport().installEventFilter(panel)
    root.addWidget(panel.scroll, stretch=1)

    panel.empty_state = ui.QLabel()
    panel.empty_state.setObjectName("EmptyState")
    panel.empty_state.setAlignment(ui.Qt.AlignCenter)
    panel.scroll.hide()
    root.addWidget(panel.empty_state, stretch=1)

    panel.refresh_theme(False)
