from PyQt6.QtWidgets import QVBoxLayout, QGroupBox, QFormLayout, QLabel, QPushButton, QHBoxLayout
from .BaseTab import BaseTab
from ColorPicker import ColorPicker

class ColorsTab(BaseTab):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout()
        self.setLayout(layout)

        # Descriptive header
        header = QLabel("Adjust the background and shape color of the overlay.")
        header.setStyleSheet("color: #666; font-style: italic; margin-bottom: 5px;")
        layout.addWidget(header)

        color_group = QGroupBox("Overlay Appearance")
        color_layout = QFormLayout()

        self.colorPicker = ColorPicker()
        self.colorPicker.colorChanged.connect(lambda c: self.panel.on_value_changed())
        color_layout.addRow("Shape Color:", self.colorPicker)

        color_group.setLayout(color_layout)
        layout.addWidget(color_group)
        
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
