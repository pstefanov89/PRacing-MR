from PyQt6.QtWidgets import QVBoxLayout, QGroupBox, QFormLayout, QLabel, QComboBox, QSpinBox, QGridLayout, QPushButton, QHBoxLayout
from .BaseTab import BaseTab

class SteeringTab(BaseTab):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout()
        self.setLayout(layout)

        # 1. Device Selection
        dev_group = QGroupBox("Active Device")
        dev_layout = QFormLayout()
        self.deviceCombo = QComboBox()
        dev_layout.addRow("Select Steering Wheel:", self.deviceCombo)
        dev_group.setLayout(dev_layout)
        layout.addWidget(dev_group)

        # 2. Steering Angle Group
        angle_group = QGroupBox("Steering Angle Settings")
        angle_layout = QFormLayout()
        
        self.degreeSlider = self.createSlider(180, 1080, 1080, lambda v: self.panel.on_value_changed())
        self.degreeLabel = QLabel("1080°")
        self.degreeSlider.valueChanged.connect(lambda v: self.degreeLabel.setText(f"{v}°"))
        angle_layout.addRow("Steering Lock:", self.degreeSlider)
        angle_layout.addRow("", self.degreeLabel)
        
        angle_group.setLayout(angle_layout)
        layout.addWidget(angle_group)

        # 3. Pivot Point (for Image overlay rotation center)
        pivot_group = QGroupBox("Image Rotation Center")
        pivot_layout = QGridLayout()
        
        pivot_layout.addWidget(QLabel("Pivot X:"), 0, 0)
        self.pivotXSpin = QSpinBox()
        self.pivotXSpin.setRange(-500, 500)
        self.pivotXSpin.setValue(0)
        self.pivotXSpin.valueChanged.connect(lambda: self.panel.on_value_changed())
        pivot_layout.addWidget(self.pivotXSpin, 0, 1)
        
        pivot_layout.addWidget(QLabel("Pivot Y:"), 0, 2)
        self.pivotYSpin = QSpinBox()
        self.pivotYSpin.setRange(-500, 500)
        self.pivotYSpin.setValue(0)
        self.pivotYSpin.valueChanged.connect(lambda: self.panel.on_value_changed())
        pivot_layout.addWidget(self.pivotYSpin, 0, 3)
        
        hint = QLabel("Adjust rotation center for image overlays (0,0 = center)")
        hint.setStyleSheet("color: #666; font-size: 9px;")
        pivot_layout.addWidget(hint, 1, 0, 1, 4)
        
        pivot_group.setLayout(pivot_layout)
        layout.addWidget(pivot_group)
        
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
