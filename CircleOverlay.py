from PyQt6.QtGui import QPainter, QColor, QBrush
from PyQt6.QtCore import Qt, QPointF
from BaseOverlay import BaseOverlay

class CircleOverlay(BaseOverlay):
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
        
        # Support ellipse: use rectHeight and rectWidth as radii (swapped to match Rectangle)
        radius_x = self.rectHeight / 2
        radius_y = self.rectWidth / 2
        painter.drawEllipse(QPointF(0, 0), radius_x, radius_y)
