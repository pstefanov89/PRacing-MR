from PyQt6.QtGui import QPainter, QColor
from PyQt6.QtCore import Qt
from BaseOverlay import BaseOverlay

class RectOverlay(BaseOverlay):
    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, self.antialiasing)

        painter.translate(self.width() / 2, self.height() / 2)
        painter.rotate(self.angle + 90.0)

        # Apply opacity to color
        color_with_opacity = QColor(self.color)
        color_with_opacity.setAlpha(int(self.opacity * 2.55))
        
        painter.setBrush(color_with_opacity)
        painter.setPen(Qt.PenStyle.NoPen)
        
        # SWAPPED: rectHeight is now width, rectWidth is now height
        painter.drawRoundedRect(
            int(-self.rectHeight / 2), 
            int(-self.rectWidth / 2), 
            int(self.rectHeight), 
            int(self.rectWidth), 
            5, 5
        )
