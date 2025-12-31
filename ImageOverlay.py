from PyQt6.QtWidgets import QWidget
from PyQt6.QtGui import QPainter, QPixmap, QColor
from PyQt6.QtCore import Qt, QRectF
from BaseOverlay import BaseOverlay
from shared_config import DEFAULT_SETTINGS

class ImageOverlay(BaseOverlay):
    def __init__(self, image_path=None):
        super().__init__()
        self.pixmap = None
        if image_path:
            self.pixmap = QPixmap(image_path)
        
        # Dual opacity
        self.imageOpacity = DEFAULT_SETTINGS.get("imageOpacity", 100)
        self.colorOpacity = DEFAULT_SETTINGS.get("colorOpacity", 100)
        
        # Dimensions
        self.rectWidth = DEFAULT_SETTINGS.get("rectWidth", 200)
        self.rectHeight = DEFAULT_SETTINGS.get("rectHeight", 200)
        
        # Pivot point offset
        self.pivotX = DEFAULT_SETTINGS.get("pivotX", 0)
        self.pivotY = DEFAULT_SETTINGS.get("pivotY", 0)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, self.antialiasing)

        # Translate to center, then apply pivot offset
        painter.translate(self.width() / 2, self.height() / 2)
        painter.rotate(self.angle)
        
        # Apply pivot offset (shifts the rotation center)
        painter.translate(-self.pivotX, -self.pivotY)

        target_rect = QRectF(-self.rectWidth / 2, -self.rectHeight / 2, self.rectWidth, self.rectHeight)
        
        # Layer 1: Color Background with its own opacity
        c = self.color
        alpha = int(self.colorOpacity * 2.55)
        painter.setBrush(QColor(c.red(), c.green(), c.blue(), alpha))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRect(target_rect.toRect())

        # Layer 2: Image with its own opacity
        if self.pixmap and not self.pixmap.isNull():
            painter.setOpacity(self.imageOpacity / 100.0)
            painter.drawPixmap(target_rect.toRect(), self.pixmap)
            painter.setOpacity(1.0)
        else:
            painter.setPen(Qt.GlobalColor.white)
            painter.drawText(target_rect.toRect(), Qt.AlignmentFlag.AlignCenter, "MISSING IMG")
