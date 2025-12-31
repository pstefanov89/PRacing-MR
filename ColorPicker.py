from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QSlider, 
                             QSpinBox, QLabel, QPushButton, QGridLayout, QColorDialog)
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont

class ColorPicker(QWidget):
    colorChanged = pyqtSignal(QColor)

    def __init__(self, initial_color=QColor(128, 0, 128)):
        super().__init__()
        self.current_color = initial_color
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout()
        layout.setContentsMargins(5, 5, 5, 5)
        layout.setSpacing(5)
        self.setLayout(layout)

        # Color Preview Area (Square)
        preview_layout = QHBoxLayout()
        self.preview = QWidget()
        self.preview.setFixedSize(50, 50)
        self.update_preview()
        preview_layout.addWidget(self.preview)
        
        self.customBtn = QPushButton("Select Custom...")
        self.customBtn.setFixedWidth(110)
        self.customBtn.setStyleSheet("font-size: 11px; padding: 4px;")
        self.customBtn.clicked.connect(self.open_color_dialog)
        preview_layout.addWidget(self.customBtn)
        layout.addLayout(preview_layout)

        # Sliders and Spinboxes
        grid = QGridLayout()
        layout.addLayout(grid)

        # Red
        self.r_slider, self.r_spin = self.create_color_control("R:", self.current_color.red(), grid, 0)
        # Green
        self.g_slider, self.g_spin = self.create_color_control("G:", self.current_color.green(), grid, 1)
        # Blue
        self.b_slider, self.b_spin = self.create_color_control("B:", self.current_color.blue(), grid, 2)

        # Presets
        presets_layout = QHBoxLayout()
        presets = [
            ("Red", QColor(255, 0, 0)),
            ("Green", QColor(0, 255, 0)),
            ("Blue", QColor(0, 0, 255)),
            ("Purple", QColor(128, 0, 128)),
            ("Yellow", QColor(255, 255, 0)),
            ("White", QColor(255, 255, 255)),
            ("Orange", QColor(255, 165, 0))
        ]
        
        for name, color in presets:
            btn = QPushButton()
            btn.setFixedSize(22, 22)
            btn.setToolTip(name)
            btn.setStyleSheet(f"background-color: {color.name()}; border: 1px solid #555;")
            btn.clicked.connect(lambda checked, c=color: self.set_color(c))
            presets_layout.addWidget(btn)
        
        layout.addLayout(presets_layout)

    def create_color_control(self, label_text, value, grid, row):
        label = QLabel(label_text)
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(0, 255)
        slider.setValue(value)
        
        spin = QSpinBox()
        spin.setRange(0, 255)
        spin.setValue(value)

        slider.valueChanged.connect(spin.setValue)
        spin.valueChanged.connect(slider.setValue)
        slider.valueChanged.connect(self.on_value_changed)

        grid.addWidget(label, row, 0)
        grid.addWidget(slider, row, 1)
        grid.addWidget(spin, row, 2)
        
        return slider, spin

    def open_color_dialog(self):
        color = QColorDialog.getColor(self.current_color, self, "Select Overlay Color")
        if color.isValid():
            self.set_color(color)

    def on_value_changed(self):
        self.current_color = QColor(self.r_slider.value(), self.g_slider.value(), self.b_slider.value())
        self.update_preview()
        self.colorChanged.emit(self.current_color)

    def set_color(self, color):
        for widget in [self.r_slider, self.g_slider, self.b_slider, self.r_spin, self.g_spin, self.b_spin]:
            widget.blockSignals(True)

        self.r_slider.setValue(color.red())
        self.r_spin.setValue(color.red())
        self.g_slider.setValue(color.green())
        self.g_spin.setValue(color.green())
        self.b_slider.setValue(color.blue())
        self.b_spin.setValue(color.blue())

        for widget in [self.r_slider, self.g_slider, self.b_slider, self.r_spin, self.g_spin, self.b_spin]:
            widget.blockSignals(False)

        self.on_value_changed()

    def update_preview(self):
        self.preview.setStyleSheet(f"background-color: {self.current_color.name()}; border: 2px solid #555;")

    def color(self):
        return self.current_color
