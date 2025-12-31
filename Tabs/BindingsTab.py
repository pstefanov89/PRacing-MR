from PyQt6.QtWidgets import (QVBoxLayout, QGroupBox, QGridLayout, 
                             QLabel, QPushButton, QHBoxLayout)
from .BaseTab import BaseTab

class BindingsTab(BaseTab):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout()
        self.setLayout(layout)

        bind_group = QGroupBox("Button & Key Assignments")
        grid = QGridLayout()

        # Labels for current bindings
        self.toggleVisibilityLabel = QLabel("-")
        self.moveUpLabel = QLabel("-")
        self.moveDownLabel = QLabel("-")
        self.moveLeftLabel = QLabel("-")
        self.moveRightLabel = QLabel("-")
        self.recenterLabel = QLabel("-")

        # Buttons
        self.toggleVisibilityBtn = QPushButton("BIND")
        self.moveUpBtn = QPushButton("BIND")
        self.moveDownBtn = QPushButton("BIND")
        self.moveLeftBtn = QPushButton("BIND")
        self.moveRightBtn = QPushButton("BIND")
        self.recenterBtn = QPushButton("BIND")

        # Clear Buttons
        self.toggleVisibilityClearBtn = QPushButton("CLEAR")
        self.moveUpClearBtn = QPushButton("CLEAR")
        self.moveDownClearBtn = QPushButton("CLEAR")
        self.moveLeftClearBtn = QPushButton("CLEAR")
        self.moveRightClearBtn = QPushButton("CLEAR")
        self.recenterClearBtn = QPushButton("CLEAR")

        actions = [
            ("Toggle Visibility", self.toggleVisibilityBtn, self.toggleVisibilityLabel, self.toggleVisibilityClearBtn, "toggleVisibility"),
            ("Move Up", self.moveUpBtn, self.moveUpLabel, self.moveUpClearBtn, "moveUp"),
            ("Move Down", self.moveDownBtn, self.moveDownLabel, self.moveDownClearBtn, "moveDown"),
            ("Move Left", self.moveLeftBtn, self.moveLeftLabel, self.moveLeftClearBtn, "moveLeft"),
            ("Move Right", self.moveRightBtn, self.moveRightLabel, self.moveRightClearBtn, "moveRight"),
            ("Recenter Overlay", self.recenterBtn, self.recenterLabel, self.recenterClearBtn, "recenter")
        ]

        for i, (name, btn, lbl, clr, action_key) in enumerate(actions):
            grid.addWidget(QLabel(f"{name}:"), i, 0)
            grid.addWidget(lbl, i, 1)
            grid.addWidget(btn, i, 2)
            grid.addWidget(clr, i, 3)
            # Connecting bind button
            btn.clicked.connect(lambda checked, ak=action_key: self.panel.start_capture(ak))
            # Connecting clear button
            clr.clicked.connect(lambda checked, ak=action_key: self.panel.clear_binding(ak))

        bind_group.setLayout(grid)
        layout.addWidget(bind_group)
        
        hint = QLabel("Click BIND and press any key or steering wheel button.\nPress ESC to cancel. CLEAR to remove.")
        hint.setStyleSheet("color: #666; font-size: 10px; margin-top: 10px;")
        layout.addWidget(hint)
        
        # Save/Reset Buttons
        btn_h = QHBoxLayout()
        self.saveBtn = QPushButton("SAVE")
        self.saveBtn.setStyleSheet("height: 35px;")
        self.saveBtn.setEnabled(False)
        self.resetBtn = QPushButton("RESET")
        self.resetBtn.setStyleSheet("height: 35px;")
        btn_h.addWidget(self.saveBtn)
        btn_h.addWidget(self.resetBtn)
        layout.addLayout(btn_h)
        
        layout.addStretch()



