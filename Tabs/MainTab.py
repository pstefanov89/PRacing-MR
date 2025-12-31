import os
from PyQt6.QtWidgets import (QVBoxLayout, QGroupBox, QPushButton, QLabel, 
                             QFormLayout, QComboBox, QCheckBox, QHBoxLayout, 
                             QGridLayout, QSpinBox)
from PyQt6.QtCore import Qt
from .BaseTab import BaseTab
from shared_config import STYLES

class MainTab(BaseTab):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout()
        self.setLayout(layout)

        # 1. Process Control Group
        proc_group = QGroupBox("Process & Visibility")
        proc_layout = QVBoxLayout()
        self.toggleProcBtn = QPushButton("START OVERLAY")
        self.toggleProcBtn.setStyleSheet("background-color: #27ae60; color: white; font-weight: bold; height: 35px;")
        proc_layout.addWidget(self.toggleProcBtn)

        self.toggleVisBtn = QPushButton("HIDE OVERLAY")
        self.toggleVisBtn.setEnabled(False)
        proc_layout.addWidget(self.toggleVisBtn)
        proc_group.setLayout(proc_layout)
        layout.addWidget(proc_group)

        # 2. Appearance Group
        app_group = QGroupBox("Appearance")
        app_layout = QFormLayout()
        
        self.styleCombo = QComboBox()
        self.styleCombo.addItems(STYLES)
        app_layout.addRow("Style:", self.styleCombo)

        self.imageLabel = QLabel("Image:")
        self.imageCombo = QComboBox()
        app_layout.addRow(self.imageLabel, self.imageCombo)

        # AI-powered auto-size button
        self.autoSizeBtn = QPushButton("AUTO-SIZE FROM WHEEL (AI)")
        self.autoSizeBtn.setStyleSheet("background-color: #16a085; color: white;")
        self.imageBtnLabel = QLabel("")
        app_layout.addRow(self.imageBtnLabel, self.autoSizeBtn)

        # Blend Slider (for Image only)
        self.blendSlider = self.createSlider(0, 100, 0, lambda v: self.panel.on_value_changed())
        self.blendLabel = QLabel("IMG: 100% | COLOR: 0%")
        self.blendSlider.valueChanged.connect(self.update_blend_label)
        bl_h = QHBoxLayout()
        bl_h.addWidget(self.blendSlider)
        bl_h.addWidget(self.blendLabel)
        self.blendRowLabel = QLabel("Blend Mode:")
        app_layout.addRow(self.blendRowLabel, bl_h)

        self.аntialiasingCheck = QCheckBox("Enable Antialiasing")
        self.аntialiasingCheck.toggled.connect(lambda: self.panel.on_value_changed())
        app_layout.addRow("", self.аntialiasingCheck)

        app_group.setLayout(app_layout)
        layout.addWidget(app_group)

        # 3. Dimensions & Position Group
        dim_group = QGroupBox("Dimensions & Position")
        dim_layout = QVBoxLayout()

        self.lockAspectCheck = QCheckBox("Lock Aspect Ratio")
        self.lockAspectCheck.setChecked(True)
        dim_layout.addWidget(self.lockAspectCheck)

        self.widthLabel = QLabel("Width: 200px")
        self.widthSlider = self.createSlider(10, 1000, 200, lambda v: self.panel.updateWidth(v))
        dim_layout.addWidget(self.widthLabel)
        dim_layout.addWidget(self.widthSlider)

        self.heightLabel = QLabel("Height: 200px")
        self.heightSlider = self.createSlider(10, 1000, 200, lambda v: self.panel.updateHeight(v))
        dim_layout.addWidget(self.heightLabel)
        dim_layout.addWidget(self.heightSlider)

        # Position Offsets
        pos_layout = QGridLayout()
        pos_layout.addWidget(QLabel("Offset X:"), 0, 0)
        self.offsetXSpin = QSpinBox()
        self.offsetXSpin.setRange(-2000, 2000)
        self.offsetXSpin.valueChanged.connect(lambda: self.panel.on_value_changed())
        pos_layout.addWidget(self.offsetXSpin, 0, 1)

        pos_layout.addWidget(QLabel("Offset Y:"), 1, 0)
        self.offsetYSpin = QSpinBox()
        self.offsetYSpin.setRange(-2000, 2000)
        self.offsetYSpin.valueChanged.connect(lambda: self.panel.on_value_changed())
        pos_layout.addWidget(self.offsetYSpin, 1, 1)

        # Move buttons
        move_grid = QGridLayout()
        self.btnUp = QPushButton("▲")
        self.btnDown = QPushButton("▼")
        self.btnLeft = QPushButton("◀")
        self.btnRight = QPushButton("▶")
        
        for btn in [self.btnUp, self.btnDown, self.btnLeft, self.btnRight]:
            btn.setFixedSize(30, 30)

        move_grid.addWidget(self.btnUp, 0, 1)
        move_grid.addWidget(self.btnLeft, 1, 0)
        move_grid.addWidget(self.btnDown, 2, 1)
        move_grid.addWidget(self.btnRight, 1, 2)
        pos_layout.addLayout(move_grid, 0, 2, 3, 1)

        dim_layout.addLayout(pos_layout)
        dim_group.setLayout(dim_layout)
        layout.addWidget(dim_group)

        # 4. Performance Settings Group
        glob_group = QGroupBox("Performance Settings")
        glob_layout = QFormLayout()
        self.fpsSlider = self.createSlider(30, 240, 60, lambda v: self.panel.on_value_changed())
        self.fpsLabel = QLabel("60")
        self.fpsSlider.valueChanged.connect(lambda v: self.fpsLabel.setText(f"{v}"))
        glob_layout.addRow("FPS Target:", self.fpsSlider)
        glob_layout.addRow("", self.fpsLabel)
        glob_group.setLayout(glob_layout)
        layout.addWidget(glob_group)

        # Save/Reset Buttons
        btn_h = QHBoxLayout()
        self.saveBtn = QPushButton("SAVE ALL")
        self.saveBtn.setStyleSheet("background-color: #2c3e50; color: white; height: 35px; font-weight: bold;")
        self.resetBtn = QPushButton("RESET")
        self.resetBtn.setStyleSheet("height: 35px;")
        btn_h.addWidget(self.saveBtn)
        btn_h.addWidget(self.resetBtn)
        layout.addLayout(btn_h)

        # Core connections
        self.btnUp.clicked.connect(lambda: self.panel.update_offset(0, -5))
        self.btnDown.clicked.connect(lambda: self.panel.update_offset(0, 5))
        self.btnLeft.clicked.connect(lambda: self.panel.update_offset(-5, 0))
        self.btnRight.clicked.connect(lambda: self.panel.update_offset(5, 0))

    def update_blend_label(self, val):
        self.blendLabel.setText(f"IMG: {100-val}% | COLOR: {val}%")

    def update_image_ui_visibility(self):
        style = self.styleCombo.currentText()
        is_image = (style == "Image")
        
        self.imageLabel.setVisible(is_image)
        self.imageCombo.setVisible(is_image)
        self.imageBtnLabel.setVisible(is_image)
        self.autoSizeBtn.setVisible(is_image)
        
        self.blendRowLabel.setVisible(is_image)
        self.blendSlider.setVisible(is_image)
        self.blendLabel.setVisible(is_image)
