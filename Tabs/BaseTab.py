from PyQt6.QtWidgets import QWidget, QSlider
from PyQt6.QtCore import Qt

class BaseTab(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.panel = parent

    def createSlider(self, min_v, max_v, curr_v, callback):
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(min_v, max_v)
        slider.setValue(curr_v)
        slider.valueChanged.connect(callback)
        return slider
